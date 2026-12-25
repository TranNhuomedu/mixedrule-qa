"""Rule-grounded evaluation for mixed questions (paper 2).

A mixed question applies a quantitative rule found in a document to values in the database. Paper 1 showed that
leaving this to the language model fails whatever the model size, because the SQL module never sees the rule and
the comparison is done in prose. This module takes the step out of the language model:

  1. extract   : retrieved passage -> Rule IR (structured JSON; LLM with constrained output, or the hand-written
                 rule table in docs/rules.json used as a reference / upper bound)
  2. plan      : Rule IR + question -> list of quantities to compute, each described in structured form
  3. compute   : each quantity -> SQL (text-to-SQL model fed with the structured description, not the question)
                 -> executed value
  4. evaluate  : compare / combine the values in code according to the Rule IR -> verdict + trace
  5. the generator receives the verdict, the intermediate numbers and the trace as evidence and only phrases them.

Rule IR (all fields optional except metric, operator, threshold):
  {"rule_id": str, "source": str,
   "metric": "avg_price|price|count|pct_change", "entity": "market|commodity", "filters": {...},
   "window": {"length": int, "unit": "month|quarter|year", "anchor": "latest|year:2021|quarter:1"},
   "reference": {"scope": "national|group|previous_window|previous_year_same_window"} | null,
   "operator": ">|>=|<|<=|between", "threshold": {"value": float, "unit": "percent|absolute", "relative_to": "reference|null"},
   "aggregate_over": "market|null"  (for count-type rules: apply per entity, then count),
   "formula": str | null  (for formula rules; python expression over named quantities),
   "change_mode": "point_to_point"|"window_average"  (for pct_change: latest value vs value N months earlier, or
                  mean of the window vs mean of the preceding window; policy texts are usually read point-to-point)}
"""
import ast
import json
import os
import re
import sqlite3

from .prompts import SCHEMA_TEXT

RULE_EXTRACT_SYSTEM = """You extract ONE quantitative business rule from a policy passage into JSON. Return only JSON.
Schema:
{"metric": "avg_price"|"price"|"pct_change"|"count", "entity": "market"|"commodity",
 "window": {"length": <int>, "unit": "month"|"quarter"|"year", "anchor": "latest"|"year:<YYYY>"|"quarter:<n>"},
 "reference": {"scope": "national"|"group"|"previous_window"|"previous_year_same_window"} or null,
 "operator": ">"|">="|"<"|"<="|"between",
 "threshold": {"value": <number>, "unit": "percent"|"absolute", "relative_to": "reference"|null},
 "aggregate_over": "market" or null,
 "formula": "<python expression over quantity names>" or null,
 "verdict_labels": {"true": "<label when condition holds>", "false": "<label otherwise>"},
 "coverage": "full"|"partial", "unsupported": <null, or the clause of the passage that this schema cannot express, e.g. an
   exception for certain months, a comparison with one named market instead of the national average, a weekly window,
   a median or weighted average, a condition that must hold for several consecutive periods, a second condition joined by AND/OR>}
If the passage defines a formula rather than a comparison (e.g. a budget), put the formula in "formula", set operator to
null, and define every name used in the formula under "quantities", each with its own window, e.g.
 "formula": "a * (b / c)", "quantities": {"a": {"window": {"length": 1, "unit": "quarter", "anchor": "same_quarter_previous_year"}},
   "b": {"window": {"length": 12, "unit": "month", "anchor": "latest"}},
   "c": {"window": {"length": 12, "unit": "month", "anchor": "previous_window"}}}
Quantities are always AVERAGE PRICES over a window; a rate of change, growth or inflation over a period is therefore
expressed with TWO quantities, the window and the preceding window, e.g. inflation over the last 12 months =
(last_12m / prior_12m) with "prior_12m" anchored at "previous_window"; never invent a percentage-valued quantity.
Thresholds are SIGNED deviations: "more than 8 percent above" -> operator ">" value 8; "more than 8 percent below" ->
operator "<" value -8; "rises by more than 10 percent" -> ">" 10; "falls by more than 10 percent" -> "<" -10.
Window anchors: "latest" (ending at the reference month), "previous_window" (the window just before it),
"previous_year_same_window", "same_quarter_previous_year" (for rules about the NEXT quarter: that quarter one year
earlier), "quarter:<n>" (quarter n of the reference year), "year:<YYYY>" (a literal year such as "year:2020").
Never output placeholders such as <current_year>; use the relative anchors instead."""

QUANTITY_SQL_SYSTEM = """You write ONE SQLite query that computes a single numeric quantity described in structured form. Return only the SQL.
""" + SCHEMA_TEXT + """
The description gives: metric, filters (commodity, market, pricetype), window (months relative to the latest date in the
table, or a fixed year/quarter) and the reference scope. 'latest' means MAX(date) over the table. Return exactly one row
with one column named value, unless per_entity is set, in which case return (entity, value) rows."""


class RuleTable:
    """Hand-written Rule IRs keyed by rule_id (docs/rules.json). Used as reference labels and as a fallback."""

    def __init__(self, path="docs/rules.json"):
        self.rules = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}

    def best_passage(self, rule, hits):
        """Among retrieved (source, chunk, score) hits, the chunk that carries the rule's own wording (passage
        keywords); None when no chunk does. Used so that the LLM extractor reads the governing passage and not the
        top-ranked chunk of another document."""
        kws = [k.lower() for k in rule.get("passage_keywords", rule.get("keywords", []))]
        best, best_n = None, 0
        for _, chunk, _ in hits:
            n = sum(1 for k in kws if k in chunk.lower())
            if n > best_n:
                best, best_n = chunk, n
        return best

    def match(self, passage, question=""):
        """Best rule for a (retrieved passage, question) pair: keywords are scored on both texts, question cues weigh
        double, so that e.g. a 'how many markets' question selects the count-type variant of a rule."""
        best, best_score = (None, None), (0, 0)
        text_p, text_q = passage.lower(), question.lower()
        for rid, r in self.rules.items():
            # question cues decide first (they distinguish variants of one passage), passage keywords break ties
            score = (sum(1 for k in r.get("question_cues", []) if k.lower() in text_q),
                     sum(1 for k in r.get("keywords", []) if k.lower() in text_p))
            if score > best_score:
                best, best_score = (rid, r), score
        return best


WORDNUM_VI = {"một": 1, "hai": 2, "ba": 3, "bốn": 4, "năm": 5, "sáu": 6, "bảy": 7, "tám": 8, "chín": 9, "mười": 10,
              "mười hai": 12, "mười hai tháng": 12}
WORDNUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "nine": 9, "twelve": 12, "twenty-four": 24, **WORDNUM_VI}


def patch_rule_from_text(rule, passage):
    """Cheap reference extractor: keep the shape of a table rule but read threshold, window length and direction from
    the passage with regular expressions (used when a benchmark item supplies a rewritten passage and RULE_SOURCE=table)."""
    import copy
    r = copy.deepcopy(rule)
    t = passage.lower()
    m = re.search(r"(?:more than|above|exceeds?|over|at least|by|trên|hơn|ít nhất)\s+(\d+(?:[.,]\d+)?)\s*(?:percent|%|phần trăm)", t)
    if m and r.get("threshold"):
        r["threshold"]["value"] = float(m.group(1).replace(",", "."))
    m = re.search(r"(?:last|over|previous|past|trailing)\s+(\d+|[a-z\-]+)\s+(month|quarter|year)s?", t) or \
        re.search(r"(?:trong|qua)\s+(\d+|[a-zđư]+)\s+(tháng|quý|năm)", t)   # Vietnamese passages
    if m and r.get("window"):
        unit = {"tháng": "month", "quý": "quarter", "năm": "year"}.get(m.group(2), m.group(2))
        n = WORDNUM.get(m.group(1)) if not m.group(1).isdigit() else int(m.group(1))
        if n:
            r["window"]["length"], r["window"]["unit"] = n, unit
    if r.get("metric") == "pct_change" and r.get("threshold"):
        if re.search(r"\b(falls|drops|declines|decreases|fallen|dropped|declined|decreased|giảm)\b", t):
            r["operator"], r["threshold"]["value"] = "<", -abs(r["threshold"]["value"])
        elif re.search(r"\b(rises|increases|grows|risen|increased|grown|tăng)\b", t):
            r["operator"], r["threshold"]["value"] = ">", abs(r["threshold"]["value"])
    elif r.get("operator") and (re.search(r"percent (below|under|beneath)", t) or re.search(r"\bthấp hơn\b", t)):
        r["operator"] = "<"
        if r.get("threshold"):
            r["threshold"]["value"] = -abs(float(r["threshold"]["value"]))
    elif r.get("operator") and (re.search(r"percent (above|over)", t) or re.search(r"\bcao hơn\b", t)) and r["operator"] == "<":
        r["operator"] = ">"
        if r.get("threshold"):
            r["threshold"]["value"] = abs(float(r["threshold"]["value"]))
    r, _ = flag_unsupported(r, passage)
    return r


UNSUPPORTED_CUES = [r"\bunless\b", r"\bexcept\b", r"\bexcluding\b", r"\bonly if\b", r"\bprovided that\b", r"\bbut not\b",
                    r"\bother than\b", r"\bmedian\b", r"\bweighted\b", r"\bconsecutive\b", r"\bweeks?\b", r"\bdaily\b",
                    r"\band (?:its|the) price\b", r"\bor (?:its|the) price\b", r"\bhighest\b", r"\blowest\b", r"\branked?\b",
                    r"\bthan (?:the )?(?:price|average) (?:in|of) [A-Z][a-z]+\b", r"\bretail price exceeds the wholesale\b",
                    r"\bmarkets? (?:in|of) the [A-Z][a-z]+ [A-Z][a-z]+ only\b", r"\babove the (?:average|price)[^.]{0,30}\bin [A-Z]",
                    r"\b(?:VND|KES|USD) per\b"]


def flag_unsupported(ir, passage):
    """Mark an IR as partial when the passage contains a clause the IR cannot express (exceptions, another market as
    the reference, weekly windows, medians, persistence over several periods, conjunctions). The clause is kept in
    `unsupported` so that the generator can state it. Returns the (possibly updated) IR and the matched cue or None."""
    if not ir or not passage:
        return ir, None
    for cue in UNSUPPORTED_CUES:
        m = re.search(cue, passage, re.I)
        if m:
            s = max(0, m.start() - 40)
            ir["coverage"] = "partial"
            if not ir.get("unsupported"):
                ir["unsupported"] = passage[s:m.end() + 60].strip()
            return ir, m.group(0)
    if str(ir.get("coverage", "full")).lower() != "partial":
        ir["coverage"] = "full"
    return ir, None


def _ir_ok(ir):
    """A usable IR names a metric and either an operator (comparison rules) or a formula with its quantities. A formula
    rule whose quantities are window averages may omit the metric, which then defaults to avg_price."""
    if not isinstance(ir, dict):
        return False
    if ir.get("formula") and isinstance(ir.get("quantities"), dict) and ir["quantities"]:
        ir.setdefault("metric", "avg_price")
        return True
    return "metric" in ir and bool(ir.get("operator"))


def extract_rule(llm, passage, retries=1, return_raw=False):
    """LLM extraction with one repair round: an output that is not valid JSON or lacks metric/operator is sent back
    with the parse problem. return_raw=True also returns the raw outputs (for error analysis)."""
    from .llm import parse_json
    raws, ir = [], None
    user = f"PASSAGE:\n{passage}"
    for attempt in range(1 + retries):
        raw = llm.chat(RULE_EXTRACT_SYSTEM, user, max_tokens=500, adapter=True)   # the fine-tuned extractor, when EXTRACT_ADAPTER is set
        raws.append(raw)
        ir = parse_json(raw)
        if _ir_ok(ir):
            break
        user = (f"PASSAGE:\n{passage}\n\nYour previous output could not be used (it must be ONE valid JSON object with "
                f"\"metric\" and either \"operator\" or \"formula\"). Previous output:\n{raw[:600]}\nReturn only the corrected JSON.")
        ir = None
    ir = ir if _ir_ok(ir) else None
    return (ir, raws) if return_raw else ir


def validate_rule(ir, passage):
    """Check an extracted IR against the passage text and repair two error types observed with 7B models:
    a percentage threshold given as a fraction (8 percent -> 0.08) and a falling-price rule encoded as a rise
    (operator '>' for 'falls by more than X percent'). Returns (ir, list of repairs)."""
    import copy
    if not ir or not passage:
        return ir, []
    ir, fixes, t = copy.deepcopy(ir), [], passage.lower()
    # Vietnamese patterns (round 17, control: VALIDATE_VI=1): the same four checks with Vietnamese verbs and phrases.
    # Written after the Vietnamese change rules of controls (v)-(vii) were seen to pass unrepaired; reported before/after.
    vi = os.environ.get("VALIDATE_VI", "0") == "1"
    change_verbs = r"\b(rises|falls|increases|decreases|drops|grows|declines|changes|risen|fallen|increased|decreased|dropped|grown|declined|changed)\b[^.]{0,30}\b(percent|%)"
    if vi:
        change_verbs += r"|\b(tăng|giảm|biến động|thay đổi)\b[^.]{0,40}(phần trăm|%)[^.]{0,60}\b(so với|trong vòng|trong)\b"
    if re.search(change_verbs, t) and ir.get("metric") != "pct_change" and not ir.get("formula") and not (vi and re.search(r"\b(cao hơn|thấp hơn)\b[^.]{0,40}(bình quân|trung bình)", t)):
        ir["metric"] = "pct_change"; fixes.append("change-over-period rule -> pct_change")
    # a rule stated over an average price across a window of more than one month is an avg_price rule; 7B models
    # extract "price" when a qualifier (retail / wholesale) separates "average" from "price" (observed on the Kenya corpus)
    win = ir.get("window") or {}
    if ir.get("metric") == "price" and (re.search(r"\baverage\b", t) or (vi and re.search(r"\b(bình quân|trung bình)\b", t))) and not ir.get("formula"):
        try:
            long_window = int(win.get("length", 1)) > 1 or str(win.get("unit", "month")).startswith(("quarter", "year"))
        except (TypeError, ValueError):
            long_window = False
        if long_window:
            ir["metric"] = "avg_price"; fixes.append("average over a window -> avg_price")
    th = ir.get("threshold") or {}
    if isinstance(th, dict) and isinstance(th.get("value"), (list, tuple, dict)):
        # a model may return several thresholds for a passage with two conditions ("above 120 ... below 90"); the IR
        # holds one, so the value is dropped and the rule reported as not evaluable rather than crashing
        th["value"] = None; fixes.append("non-scalar threshold dropped")
    nums = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*(?:percent|%)", t)]
    try:
        v = float(str(th.get("value")).replace("%", "")) if th.get("value") is not None else None
    except (ValueError, TypeError):
        v = None
    if v is not None and nums and abs(v) not in nums and round(abs(v) * 100, 6) in nums:
        th["value"] = v * 100; fixes.append("threshold fraction -> percent")
    if ir.get("metric") == "pct_change" and v is not None:
        falls = re.search(r"\b(falls|drops|declines|decreases|fallen|dropped|declined|decreased|giảm)\b", t)
        if vi and re.search(r"\btăng\b", t) and not re.search(r"\bgiảm\b", t):
            falls = None
        val = float(str(th["value"]).replace("%", ""))
        if falls and (ir.get("operator") in (">", ">=") or val > 0):
            ir["operator"], th["value"] = "<", -abs(val); fixes.append("falling rule -> negative change")
        if not falls and str(th.get("relative_to")).lower() in ("reference", "null", "none"):
            th["relative_to"] = None
    below = re.search(r"percent (below|under|beneath)", t) or (vi and re.search(r"\bthấp hơn\b[^.]{0,60}(phần trăm|%)|(phần trăm|%)[^.]{0,20}\bthấp hơn\b", t))
    if below and v is not None:
        val = float(str(th["value"]).replace("%", ""))
        if val > 0 or ir.get("operator") in (">", ">="):
            ir["operator"], th["value"] = "<", -abs(val); fixes.append("below-average rule -> negative deviation")
    if th:
        ir["threshold"] = th
    ir, cue = flag_unsupported(ir, passage)
    if cue:
        fixes.append("unsupported clause flagged")
    return ir, fixes


# ---------------------------------------------------------------- planning: rule -> quantities
def apply_question_scope(rule, question, market=None):
    """'How many markets ...' asks to apply the rule to every market and count: that is decided by the question, not by
    the policy passage, so it is set here and not expected from the extractor. A rule that is itself a count (the
    passage counts markets) stays a count unless the question names one market (round 16: a question such as
    'is maize a narrow-supply commodity?' applies the count rule without a count cue)."""
    import copy
    q = (question or "").lower()
    r = copy.deepcopy(rule)
    # "how many markets" / "bao nhiêu chợ|thị trường" (a count over entities), not "how many percent" / "bao nhiêu phần trăm"
    count_q = re.search(r"\bhow many (?:markets?|of the markets)\b|bao nhiêu (?:chợ|thị trường)|số chợ|những chợ nào|which markets|số thị trường", q)
    if count_q and r.get("entity", "market") == "market" and not r.get("formula"):
        r["aggregate_over"] = "market"
    elif r.get("aggregate_over") and not count_q and market is not None:
        r["aggregate_over"] = None
    return r


def plan(rule, question_slots):
    """Return a list of quantity descriptions. question_slots: {commodity, market, pricetype, as_of} parsed from the
    question; as_of (a date present in the table, e.g. '2019-03-15') evaluates the rule at that point in time instead of
    at the latest month."""
    c, m, pt = question_slots.get("commodity"), question_slots.get("market"), question_slots.get("pricetype", "Wholesale")
    w = rule.get("window") or {"length": 12, "unit": "month", "anchor": "latest"}
    base = {"metric": rule.get("metric", "avg_price"), "commodity": c, "pricetype": pt, "window": w,
            "change_mode": rule.get("change_mode", "point_to_point"), "as_of": question_slots.get("as_of"),
            # window_average change rules compare the window mean with the mean of an earlier window: the window
            # before it (default) or the same window one year earlier, as the rule's reference scope says (round 16)
            "change_ref": (rule.get("reference") or {}).get("scope") if (rule.get("reference") or {}).get("scope") in
                          ("previous_window", "previous_year_same_window") else "previous_window"}
    qs = []
    if rule.get("formula"):
        # formula rules name their quantities explicitly: {"quantities": {name: description}}
        for name, desc in (rule.get("quantities") or {}).items():
            q = dict(base); q.update(desc or {}); q["name"] = name
            q.setdefault("window", w)
            if q.pop("scope", None) == "subject":   # a formula quantity at the market the question names (revision 2)
                q["market"] = m
            qs.append(q)
        return qs
    if rule.get("aggregate_over"):  # count-type: per-entity value + reference
        qs.append(dict(base, name="per_entity", per_entity=rule["aggregate_over"]))
    else:
        qs.append(dict(base, name="subject", market=m))
    ref = rule.get("reference")
    if ref:
        r = dict(base, name="reference")
        if ref.get("scope") == "national":
            r["market"] = None
        elif ref.get("scope") in ("previous_window", "previous_year_same_window"):
            r["market"] = m; r["window"] = dict(w, anchor=ref["scope"])
        qs.append(r)
    return qs


def describe(q):
    win = q["window"]
    parts = [f"metric={q['metric']}", f"commodity={q.get('commodity')}", f"pricetype={q.get('pricetype')}",
             f"market={q.get('market') or 'ALL (national)'}", f"window={win['length']} {win['unit']}s, anchor={win.get('anchor', 'latest')}",
             f"as_of={q.get('as_of') or 'latest date in the table'}"]
    if q.get("per_entity"):
        parts.append(f"per_entity={q['per_entity']}")
    return "; ".join(parts)


# ---------------------------------------------------------------- compute: quantity -> SQL -> value
LATEST = "(SELECT MAX(date) FROM prices)"


def _latest(q):
    return f"'{q['as_of']}'" if q.get("as_of") else LATEST


def _window_clause(win, latest=LATEST):
    n, unit, anchor = int(win["length"]), win["unit"].rstrip("s"), win.get("anchor") or "latest"
    months = n * {"month": 1, "quarter": 3, "year": 12}[unit]
    if anchor == "latest":
        return f"p.date > date({latest}, '-{months} months') AND p.date <= {latest}"
    if anchor == "previous_window":
        return f"p.date > date({latest}, '-{2*months} months') AND p.date <= date({latest}, '-{months} months')"
    if anchor == "previous_year_same_window":
        return f"p.date > date({latest}, '-{12+months} months') AND p.date <= date({latest}, '-12 months')"
    if anchor == "same_quarter_previous_year":
        # budgeting rules look one quarter ahead: the quarter AFTER the one containing the reference month, one year
        # earlier (reference March 2019 -> next quarter Q2 2019 -> Apr-Jun 2018)
        qs = f"date({latest}, 'start of month', printf('-%d months', (CAST(strftime('%m', {latest}) AS INTEGER) - 1) % 3))"
        return f"p.date >= date({qs}, '-9 months') AND p.date < date({qs}, '-6 months')"
    if anchor == "previous_calendar_quarter":
        # the last calendar quarter completed before the reference month (reference May 2019 -> Jan-Mar 2019;
        # reference March 2019 -> Oct-Dec 2018); added for the independent rule set of revision 2
        qs = f"date({latest}, 'start of month', printf('-%d months', (CAST(strftime('%m', {latest}) AS INTEGER) - 1) % 3))"
        return f"p.date >= date({qs}, '-3 months') AND p.date < {qs}"
    if anchor.startswith("year:"):
        return f"p.year={int(anchor[5:])}"
    if anchor.startswith("quarter:"):
        qn = int(anchor[8:])
        return (f"p.month IN ({','.join(str(3*(qn-1)+i) for i in (1,2,3))}) "
                f"AND p.year=CAST(strftime('%Y', {latest}) AS INTEGER)")
    raise ValueError(anchor)


def template_sql(q):
    """Deterministic SQL for the common quantity shapes (used as the reference and as a fallback for the LLM planner)."""
    L = _latest(q)
    head = ("FROM prices p JOIN commodities c ON p.commodity_id=c.commodity_id JOIN markets m ON p.market_id=m.market_id "
            f"WHERE p.priceflag='actual' AND p.pricetype='{q.get('pricetype','Wholesale')}' AND c.commodity='{q['commodity']}'")
    if q.get("market"):
        head += f" AND m.market='{q['market']}'"
    base = head + " AND " + _window_clause(q["window"], L)
    if q.get("per_entity") == "market":
        return f"SELECT m.market AS entity, AVG(p.price) AS value {base} GROUP BY m.market"
    if q["metric"] == "pct_change":
        months = int(q["window"]["length"]) * {"month": 1, "quarter": 3, "year": 12}[q["window"]["unit"].rstrip("s")]
        if q.get("change_mode", "point_to_point") == "point_to_point":
            # value in the reference month vs. value `length` months earlier (how the policy text is usually read)
            cur_d = f"(SELECT MAX(date) FROM prices WHERE date <= {L})"
            prev_d = f"(SELECT MAX(date) FROM prices WHERE date <= date({L}, '-{months} months'))"
            cur = f"(SELECT AVG(p.price) {head} AND p.date={cur_d})"
            prev = f"(SELECT AVG(p.price) {head} AND p.date={prev_d})"
        else:  # window_average: mean of the window vs. mean of the preceding window
            cur = f"(SELECT AVG(p.price) {base})"
            prev = f"(SELECT AVG(p.price) {head} AND {_window_clause(dict(q['window'], anchor=q.get('change_ref', 'previous_window')), L)})"
        return f"SELECT 100.0*({cur}-{prev})/{prev} AS value"
    return f"SELECT AVG(p.price) AS value {base}"


def compute(conn, quantities, sql_llm=None, use_llm=False):
    out, trace = {}, []
    for q in quantities:
        sql = None
        if use_llm and sql_llm is not None:
            sql = re.sub(r"```(?:sql)?", "", sql_llm.chat(QUANTITY_SQL_SYSTEM, "QUANTITY: " + describe(q), max_tokens=400)).strip().rstrip(";")
            try:
                rows = conn.execute(sql).fetchall()
            except sqlite3.Error as e:
                trace.append({"name": q["name"], "sql": sql, "error": str(e), "fallback": "template"}); sql = None
        if sql is None:
            sql = template_sql(q); rows = conn.execute(sql).fetchall()
        if q.get("per_entity"):
            out[q["name"]] = {r[0]: r[1] for r in rows}
        else:
            out[q["name"]] = rows[0][0] if rows else None
        trace.append({"name": q["name"], "description": describe(q), "sql": sql, "value": out[q["name"]]})
    return out, trace


# ---------------------------------------------------------------- evaluate: values + rule -> verdict
OPS = {">": lambda a, b: a > b, ">=": lambda a, b: a >= b, "<": lambda a, b: a < b, "<=": lambda a, b: a <= b}


def _num(x):
    return float(str(x).replace("%", "").replace(",", "").strip())


def _compare(subject, reference, rule):
    """Raises ValueError for an IR that cannot be evaluated (missing operator / threshold), caught by evaluate()."""
    th = rule.get("threshold") or {}
    op = OPS.get(str(rule.get("operator")).strip())
    if op is None or th.get("value") is None:
        raise ValueError(f"rule has no usable operator/threshold: {rule.get('operator')!r} {th!r}")
    tv = _num(th["value"])
    if th.get("relative_to") == "reference" and reference is not None:
        if str(th.get("unit", "percent")).startswith("percent"):
            deviation = 100.0 * (subject - reference) / reference
            return op(deviation, tv), {"deviation_percent": round(deviation, 2)}
        return op(subject - reference, tv), {"difference": subject - reference}
    return op(subject, tv), {}


def evaluate(rule, values):
    try:
        return _evaluate(rule, values)
    except (ValueError, TypeError, ZeroDivisionError, KeyError) as e:
        return {"verdict": None, "error": f"rule could not be evaluated: {e}", "inputs": values}


_FORMULA_OPS = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b,
                ast.Div: lambda a, b: a / b, ast.Pow: lambda a, b: a ** b, ast.USub: lambda a: -a, ast.UAdd: lambda a: a}


def safe_formula(expr, env):
    """Evaluate an arithmetic expression over named quantities WITHOUT Python's eval: the expression is parsed into
    an AST and only numbers, names bound in `env`, parentheses and the operators + - * / ** (unary +/-) are accepted;
    anything else (calls, attributes, subscripts, comparisons, lambdas, strings) raises ValueError. Division by zero
    raises ZeroDivisionError, which the caller reports as an unevaluable rule."""
    tree = ast.parse(str(expr).strip(), mode="eval")

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return float(n.value)
        if isinstance(n, ast.Name):
            if n.id not in env or env[n.id] is None:
                raise ValueError(f"unknown or missing quantity {n.id!r}")
            return float(env[n.id])
        if isinstance(n, ast.BinOp) and type(n.op) in _FORMULA_OPS:
            if isinstance(n.op, ast.Pow) and abs(ev(n.right)) > 8:
                raise ValueError("exponent too large")
            return _FORMULA_OPS[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in _FORMULA_OPS:
            return _FORMULA_OPS[type(n.op)](ev(n.operand))
        raise ValueError(f"unsupported construct in formula: {type(n).__name__}")

    return ev(tree)


def _evaluate(rule, values):
    labels = rule.get("verdict_labels") or {}
    labels = {"true": labels.get("true") or "yes", "false": labels.get("false") or ("not " + labels["true"] if labels.get("true") else "no")}
    if rule.get("formula"):
        env = {k: v for k, v in values.items() if not isinstance(v, dict)}
        try:
            result = safe_formula(rule["formula"], env)
        except (ValueError, SyntaxError, ZeroDivisionError, TypeError) as e:
            return {"verdict": None, "error": f"formula failed: {e}", "inputs": env}
        return {"verdict": None, "result": result, "inputs": env, "formula": rule["formula"]}
    if rule.get("aggregate_over"):
        per, ref = values.get("per_entity", {}), values.get("reference")
        hits = {e: _compare(v, ref, rule) for e, v in per.items() if v is not None and ref}
        matched = [e for e, (ok, _) in hits.items() if ok]
        return {"verdict": len(matched), "matched_entities": matched, "reference": ref,
                "details": {e: d for e, (_, d) in hits.items()}}
    subj, ref = values.get("subject"), values.get("reference")
    if subj is None:
        return {"verdict": None, "error": "subject quantity not available", "inputs": values}
    ok, detail = _compare(subj, ref, rule)
    return {"verdict": labels["true"] if ok else labels["false"], "holds": ok, "subject": subj, "reference": ref, **detail}


def _fmt(x):
    return f"{x:.1f}" if isinstance(x, (int, float)) else str(x)   # no thousands separators: the generator copies them into JSON


def verbalize(res):
    """Rendering of a rule result for the generator: a RESULT sentence first, then the computed values as compact
    JSON. Run 4 on MixedRule-QA showed that the sentence alone lets the generator pick an input instead of the result
    (formula rules) or override a verdict it finds implausible, while a raw dump with per-market values lets it
    recount; the combination keeps the explicit result keys and drops the per-entity details."""
    rule, out = res.get("rule", {}), res.get("result", {})
    as_of = next((q.get("description", "").split("as_of=")[1].split(";")[0] for q in res.get("quantities", [])
                  if "as_of=" in q.get("description", "")), "latest month")
    th = rule.get("threshold") or {}
    win = rule.get("window") or {}
    cond = (f"{rule.get('metric')} over {win.get('length')} {win.get('unit')}(s) {rule.get('operator')} "
            f"{th.get('value')} {th.get('unit', '')}" + (" relative to the national average" if th.get("relative_to") == "reference" else ""))
    caveat = ""
    if str(rule.get("coverage", "full")).lower() == "partial":
        caveat = (f" CAVEAT: the document also states \"{rule.get('unsupported') or 'a further condition'}\", which the module "
                  f"cannot evaluate; say explicitly that the result covers only the main condition and that this part of the "
                  f"rule was not checked.")
    if out.get("error"):
        return f"RESULT: the rule could not be evaluated ({out['error']}). Say that the data are insufficient." + caveat
    if rule.get("formula"):
        comp = {"result": out.get("result"), "formula": rule["formula"], "inputs": out.get("inputs", {}), "reference_month": as_of}
        return (f"RESULT: {_fmt(out.get('result'))} - this is the answer, computed in code with the formula {rule['formula']} "
                f"(reference month {as_of}). Do not report an input as the answer. Computed values: {json.dumps(comp)}" + caveat)
    if rule.get("aggregate_over"):
        comp = {"count": out.get("verdict"), "matching_markets": out.get("matched_entities", []), "rule": cond,
                "national_average": out.get("reference"), "reference_month": as_of}
        return (f"RESULT: {out.get('verdict')} market(s) satisfy the rule; this count is final, do not recount. "
                f"Rule as written in the document: {cond}. Computed values: {json.dumps(comp)}" + caveat)
    yes_no = "YES" if out.get("holds") else "NO"
    comp = {"verdict": out.get("verdict"), "condition_holds": bool(out.get("holds")), "rule": cond, "subject_value": out.get("subject"),
            "reference_value": out.get("reference"), "deviation_percent": out.get("deviation_percent"), "reference_month": as_of}
    return (f"RESULT: {yes_no} - the rule condition {'holds' if out.get('holds') else 'does not hold'}, verdict '{out.get('verdict')}'. "
            f"The threshold and direction come from the document as written ({cond}); apply them even if they differ from "
            f"what you expect. Computed values: {json.dumps(comp)}" + caveat)


def direct_answer(res):
    """Template answer from a rule result (no LLM): {'answer', 'value'} in the generator's output format."""
    out, rule = res.get("result", {}), res.get("rule", {})
    cav = (f" (partial: the clause \"{rule.get('unsupported') or 'a further condition'}\" could not be evaluated)"
           if str(rule.get("coverage", "full")).lower() == "partial" else "")
    if out.get("error"):
        return {"answer": f"The rule could not be evaluated: {out['error']} [RULE]" + cav, "value": None}
    if rule.get("formula"):
        return {"answer": f"{_fmt(out.get('result'))} [RULE]" + cav, "value": out.get("result")}
    if rule.get("aggregate_over"):
        return {"answer": f"{out.get('verdict')} market(s) [RULE]" + cav, "value": out.get("verdict")}
    lab = rule.get("verdict_labels") or {}
    word = lab.get("true", "yes") if out.get("holds") else (lab.get("false") or "not " + str(lab.get("true", "yes")))
    value = out.get("deviation_percent", out.get("difference", out.get("subject")))
    # the computed quantity is stated with the verdict (round 16): the deviation or change in percent (or the currency
    # difference for an absolute threshold), and for a comparison also the subject as a percentage of the reference
    num = ""
    if value is not None:
        unit = "%" if (out.get("deviation_percent") is not None or out.get("difference") is None) else ""
        num = f" ({_fmt(value)}{unit}"
        if out.get("deviation_percent") is not None:
            num += f"; {_fmt(100.0 + float(out['deviation_percent']))}% of the reference"
        num += ")"
    return {"answer": f"{'Yes' if out.get('holds') else 'No'} - {word}{num} [RULE]" + cav, "value": value}


def answer_mixed(conn, rule, question_slots, sql_llm=None, use_llm_sql=False):
    """Full rule-grounded pipeline for one question; returns evidence dict for the generator."""
    qs = plan(rule, question_slots)
    values, trace = compute(conn, qs, sql_llm, use_llm_sql)
    result = evaluate(rule, values)
    return {"rule": rule, "quantities": trace, "result": result}
