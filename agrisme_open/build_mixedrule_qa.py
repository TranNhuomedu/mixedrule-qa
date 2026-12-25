"""Build MixedRule-QA: a benchmark of *mixed* questions that apply a quantitative rule from a document to values in
the price database (paper 2).

Usage:
  python -m agrisme_open.build_mixedrule_qa --db data/agriprice_eval.db --rules docs/rules.json \
        --out benchmark/mixedrule_qa.jsonl --per_rule 40 --domain vnm

Ground truth is computed by rules.answer_mixed with the reference Rule IR and the deterministic template SQL, so it
is independent of any language model. Every item stores the reference IR, the intermediate quantities and the
verdict, which lets an evaluation score (a) the final answer, (b) the extracted IR and (c) each computed quantity.

Item fields: id, domain, question, lang, rule_id, gold_doc, slots, evidence="mixed", decision_type,
  gold_value  (verdict label / count / number), gold_text, gold_ir (reference Rule IR), gold_quantities ({name: value}),
  gold_sql ({name: sql}), family ("subject_compare" | "count" | "pct_change" | "formula"),
  perturbation (null | "threshold" | "window" | "operator"): perturbed copies of a rule test whether a system reads the
  rule that is actually in the document instead of a memorised one; the perturbed passage is stored in `passage`.
"""
import argparse
import copy
import json
import os
import random
import sqlite3

from .rules import RuleTable, answer_mixed

# question templates per rule family; {c} commodity, {m} market, {pt} price type (lower case), {y} year, {qn} quarter
TEMPLATES = {
    "subject_compare": {
        "en": ["According to our procurement policy, is {m} currently an expensive market for {c}?",
               "Is {m} classified as expensive for {c} under the policy in our documents?",
               "Does the {pt} price of {c} in {m} make it an expensive market according to our rules?",
               "Using the definition in the procurement policy, would you call {m} expensive for {c}?"],
        "vi": ["Theo chính sách mua hàng của chúng ta, {m} hiện có phải là thị trường đắt đối với {c} không?",
               "Dựa trên quy tắc trong tài liệu, {m} có được xếp loại đắt cho {c} không?"]},
    "count": {
        "en": ["According to our procurement policy, how many markets are currently classified as expensive for {c}?",
               "Under the rule in our documents, how many markets count as expensive for {c} right now?",
               "How many markets meet the policy's definition of an expensive market for {c}?"],
        "vi": ["Theo chính sách mua hàng, hiện có bao nhiêu thị trường được xếp loại đắt đối với {c}?",
               "Có bao nhiêu thị trường đáp ứng định nghĩa thị trường đắt cho {c} theo quy tắc trong tài liệu?"]},
    "pct_change": {
        "en": ["Under our forward-contract approval rule, does a new {c} contract need management approval right now?",
               "Does the recent change in the {pt} price of {c} trigger the approval rule for forward contracts?",
               "According to the export policy summary, is management approval required for {c} forward contracts today?"],
        "vi": ["Theo quy tắc phê duyệt hợp đồng kỳ hạn, hợp đồng {c} mới hiện có cần lãnh đạo phê duyệt không?",
               "Biến động giá {pt} gần đây của {c} có kích hoạt quy tắc phê duyệt hợp đồng kỳ hạn không?"]},
    "formula": {
        "en": ["Using our budgeting rule, what {pt} price of {c} should we budget for next quarter?",
               "According to the procurement policy, what is the budget price for {c} next quarter?",
               "Apply the quarterly budgeting rule in our documents to {c}: what price should we plan with?"],
        "vi": ["Theo quy tắc lập ngân sách, chúng ta nên dự trù giá {pt} của {c} cho quý tới là bao nhiêu?",
               "Áp dụng quy tắc ngân sách quý trong tài liệu cho {c}: nên lập kế hoạch với mức giá nào?"]},
}

PERTURB_TEXT = {  # how a perturbed rule is phrased when its passage is rewritten
    "expensive_market": "A market is classified as \"expensive\" for a commodity when its average {pt} price over the last {n} months is more than {th} percent {dirw} the national average over the same period.",
    "count_expensive_markets": "A market is classified as \"expensive\" for a commodity when its average {pt} price over the last {n} months is more than {th} percent {dirw} the national average over the same period.",
    "forward_contract_approval": "Forward contracts require management approval when the {pt} price of the commodity {verb} by more than {th} percent over {n} months.",
}


def family_of(rule):
    if rule.get("formula"):
        return "formula"
    if rule.get("aggregate_over"):
        return "count"
    if rule.get("metric") == "pct_change":
        return "pct_change"
    return "subject_compare"


def perturb(rule, kind, rng):
    """Return (perturbed rule, description). Perturbed rules keep the same shape but a different threshold / window /
    direction, so the correct answer can only be obtained by reading the passage."""
    r = copy.deepcopy(rule)
    if kind == "threshold" and r.get("threshold"):
        choices = [v for v in (3, 5, 8, 10, 12, 15, 20) if v != r["threshold"]["value"]]
        r["threshold"]["value"] = rng.choice(choices)
    elif kind == "window" and r.get("window"):
        choices = [v for v in (3, 6, 9, 12) if v != r["window"]["length"]]
        r["window"]["length"] = rng.choice(choices)
        if r.get("quantities"):
            return None
    elif kind == "operator" and r.get("operator") in (">", ">="):
        # thresholds are signed deviations: "falls by more than X percent" / "more than X percent below" -> value < -X
        r["operator"] = "<"
        r["threshold"]["value"] = -abs(r["threshold"]["value"])
        # the verdict keeps the document's own term: a counterfactual passage that calls a market "expensive" when it
        # is 8 % BELOW average must be answered "expensive", which is exactly what tests reading over prior knowledge
    else:
        return None
    return r


def perturb_threshold(conn, rule, slots, rng):
    """Data-aware threshold: half of the time pick the candidate just below the observed deviation (rule fires),
    otherwise the one just above (rule does not fire), so verdicts are balanced and cannot be guessed from the base."""
    r = copy.deepcopy(rule)
    if not r.get("threshold") or r.get("formula"):
        return None
    try:
        out = answer_mixed(conn, rule, slots)["result"]
    except (sqlite3.Error, KeyError, ValueError):
        return None
    if rule.get("aggregate_over"):
        devs = [d.get("deviation_percent") for d in out.get("details", {}).values() if d.get("deviation_percent") is not None]
        dev = sorted(devs)[len(devs) // 2] if devs else None          # median market -> count changes around it
    else:
        dev = out.get("deviation_percent", out.get("subject"))
    if dev is None:
        return None
    sign = -1 if rule["operator"] in ("<", "<=") else 1
    cands = sorted(v * sign for v in (0.5, 1, 1.5, 2, 3, 5, 8, 10, 12, 15, 20, 25))
    below = [v for v in cands if v < dev] if sign > 0 else [v for v in cands if v > dev]
    above = [v for v in cands if v > dev] if sign > 0 else [v for v in cands if v < dev]
    pick = (below[-1] if sign > 0 else below[0]) if below and rng.random() < 0.5 else ((above[0] if sign > 0 else above[-1]) if above else (below[-1] if below else None))
    if pick is None or pick == rule["threshold"]["value"]:
        return None
    r["threshold"]["value"] = float(pick)
    return r


def passage_for(rid, rule, pt):
    t = rule.get("passage_template") or PERTURB_TEXT.get(rid)  # a rules.json entry may carry its own wording (second domain)
    if not t:
        return None
    up = rule.get("operator", ">") in (">", ">=")
    unit_months = {"month": 1, "quarter": 3, "year": 12}.get(str(rule["window"].get("unit", "month")).rstrip("s"), 1)
    return t.format(pt=pt.lower(), n=rule["window"]["length"], n_months=rule["window"]["length"] * unit_months, th=abs(rule["threshold"]["value"]),
                    dirw="above" if up else "below", verb="rises" if up else "falls", verb_pp="risen" if up else "fallen",
                    dirw_vi="cao hơn" if up else "thấp hơn", verb_vi="tăng" if up else "giảm",
                    pt_vi={"wholesale": "bán buôn", "retail": "bán lẻ"}.get(pt.lower(), pt.lower()))


MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
             "November", "December"]


def with_as_of(q, as_of, lang):
    """Append the reference month to a question ('..., as of March 2019?' / '..., tính đến tháng 3/2019?')."""
    if not as_of:
        return q
    y, m = int(as_of[:4]), int(as_of[5:7])
    tail = f", as of {MONTHS_EN[m-1]} {y}?" if lang == "en" else f", tính đến tháng {m}/{y}?"
    return q.rstrip(" ?") + tail


def build(conn, rules, per_rule, domain, seed, perturb_frac, as_of_frac=0.8, min_history=24, vi_frac=0.3, max_markets=0, exclude_categories=()):
    """Items are drawn over (rule, commodity, market, reference month, perturbation). Evaluating a rule as of a past
    month multiplies the number of distinct, data-grounded questions on short or narrow series (e.g. one commodity in
    three markets) and spreads the verdicts over periods where the rule does and does not fire."""
    rng = random.Random(seed)
    PT = conn.execute("SELECT pricetype FROM prices WHERE priceflag='actual' GROUP BY 1 ORDER BY COUNT(*) DESC").fetchone()[0]
    excl = " AND ".join(f"COALESCE(c.category,'') NOT LIKE '%{x}%'" for x in exclude_categories) or "1=1"
    commodities = [r[0] for r in conn.execute(
        "SELECT c.commodity FROM prices p JOIN commodities c ON p.commodity_id=c.commodity_id "
        f"WHERE p.pricetype='{PT}' AND {excl} GROUP BY 1 HAVING COUNT(DISTINCT p.date)>=24 ORDER BY COUNT(*) DESC")]
    markets = [r[0] for r in conn.execute(
        "SELECT m.market FROM prices p JOIN markets m ON p.market_id=m.market_id "
        f"WHERE p.pricetype='{PT}' GROUP BY 1 HAVING COUNT(DISTINCT p.date)>=12 ORDER BY COUNT(*) DESC")]
    first = conn.execute(f"SELECT MIN(date) FROM prices WHERE pricetype='{PT}'").fetchone()[0]
    dates = [r[0] for r in conn.execute(
        f"SELECT DISTINCT date FROM prices WHERE pricetype='{PT}' AND date >= date(?, '+{min_history} months') ORDER BY date", (first,))]
    latest = conn.execute("SELECT MAX(date) FROM prices").fetchone()[0]
    if max_markets and len(markets) > max_markets:  # questions name the best-covered markets; the count rule still sees all
        markets = markets[:max_markets]
    print(f"generator: price type {PT}; {len(commodities)} commodities, {len(markets)} markets, {len(dates)} reference months")
    items, skipped, seen = [], 0, set()
    for rid, rule in rules.items():
        fam = family_of(rule)
        at_market = fam == "subject_compare" or (rule.get("entity") == "market" and fam in ("pct_change", "formula"))
        combos = [(c, m) for c in commodities for m in markets] if at_market else [(c, None) for c in commodities]
        if not combos:
            continue
        kinds = ["threshold", "window", "operator"] if fam != "formula" else ["window"]
        if not rule.get("perturb", True):   # a rules.json entry may opt out of rewriting (e.g. an absolute threshold)
            kinds = []
        made, attempts = 0, 0
        target = None
        while made < per_rule and attempts < 300 * per_rule:
            attempts += 1
            if target is None:  # balance outcomes: about half of the items where the rule fires / the count is > 0
                target = rng.random() < 0.5
            c, m = rng.choice(combos)
            as_of = rng.choice(dates) if (dates and rng.random() < as_of_frac) else None
            if as_of == latest:
                as_of = None
            slots = {"commodity": c, "market": m, "pricetype": PT}
            if as_of:
                slots["as_of"] = as_of
            pert = rng.choice(kinds) if (kinds and rng.random() < perturb_frac) else None
            r = rule
            if pert == "threshold":
                r = perturb_threshold(conn, rule, slots, rng)
            elif pert:
                r = perturb(rule, pert, rng)
            if r is None:
                r, pert = rule, None
            key = (rid, c, m, as_of, json.dumps(r.get("threshold")), json.dumps(r.get("window")), r.get("operator"))
            if key in seen:
                continue
            try:
                res = answer_mixed(conn, r, slots)
            except (sqlite3.Error, KeyError, ValueError, ZeroDivisionError, TypeError):
                skipped += 1; continue
            out = res["result"]
            if out.get("error") or any(t["value"] is None for t in res["quantities"]) or \
                    (fam == "formula" and out.get("result") is None) or \
                    (fam == "count" and not out.get("details")):
                skipped += 1; continue
            fired = (out.get("holds") if fam in ("subject_compare", "pct_change") else
                     (out.get("verdict", 0) > 0) if fam == "count" else None)
            if fired is not None and fired != target and attempts < 250 * per_rule:
                continue
            target = None
            seen.add(key)
            if fam == "formula":
                gold_value, gold_text, holds, dtype = float(out["result"]), None, None, "predictive"
            elif fam == "count":
                gold_value, gold_text, holds, dtype = int(out["verdict"]), ", ".join(out["matched_entities"]) or "none", None, "compliance"
            else:
                gold_value, gold_text, holds, dtype = float(out.get("deviation_percent", out.get("subject") or 0.0)), out["verdict"], bool(out["holds"]), "compliance"
            lang = "vi" if rng.random() < vi_frac else "en"
            own = rule.get("question_templates") or {}
            if own and not own.get(lang):      # a rule written in one language keeps its own questions
                lang = "vi" if own.get("vi") else "en"
            tmpl = own.get(lang) or TEMPLATES[fam][lang]
            q = with_as_of(rng.choice(tmpl).format(c=c, m=m or "", pt=PT.lower()), as_of, lang)
            items.append({
                "id": f"MR{len(items)+1:04d}", "domain": domain, "question": q, "lang": lang, "rule_id": rid,
                "gold_doc": rule.get("source"), "slots": slots, "evidence": "mixed", "decision_type": dtype, "family": fam,
                "perturbation": pert, "passage": passage_for(rid, r, PT) if pert else None,
                "gold_ir": {k: v for k, v in r.items() if k not in ("keywords", "question_cues", "source", "passage_keywords", "passage_template")},
                "gold_quantities": {t["name"]: t["value"] for t in res["quantities"]},
                "gold_sql": {t["name"]: t["sql"] for t in res["quantities"]},
                "gold_value": gold_value, "gold_text": gold_text, "gold_holds": holds})
            made += 1
    return items, skipped


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/agriprice_eval.db")
    ap.add_argument("--rules", default="docs/rules.json")
    ap.add_argument("--out", default="benchmark/mixedrule_qa.jsonl")
    ap.add_argument("--per_rule", type=int, default=40)
    ap.add_argument("--perturb_frac", type=float, default=0.5, help="share of items per rule that use a perturbed rule")
    ap.add_argument("--domain", default="vnm")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--as_of_frac", type=float, default=0.8, help="share of items evaluated at a past reference month")
    ap.add_argument("--append", action="store_true", help="append to an existing file (second domain)")
    ap.add_argument("--vi_frac", type=float, default=0.3, help="share of Vietnamese questions (0 for an English-only domain)")
    ap.add_argument("--max_markets", type=int, default=0, help="name only the N best-covered markets in questions (0 = all)")
    ap.add_argument("--exclude_categories", nargs="*", default=[], help="commodity categories to leave out, e.g. non-food")
    a = ap.parse_args()
    conn = sqlite3.connect(a.db)
    rules = RuleTable(a.rules).rules
    items, skipped = build(conn, rules, a.per_rule, a.domain, a.seed, a.perturb_frac, a.as_of_frac, vi_frac=a.vi_frac,
                           max_markets=a.max_markets, exclude_categories=a.exclude_categories)
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    mode = "a" if a.append else "w"
    if a.append and os.path.exists(a.out):
        n0 = sum(1 for _ in open(a.out, encoding="utf-8"))
        for i, it in enumerate(items):
            it["id"] = f"MR{n0+i+1:04d}"
    with open(a.out, mode, encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    from collections import Counter
    print(f"wrote {len(items)} items to {a.out} (skipped {skipped})")
    print("by family:", dict(Counter(i["family"] for i in items)))
    print("by perturbation:", dict(Counter(str(i["perturbation"]) for i in items)))
    print("by language:", dict(Counter(i["lang"] for i in items)))
    for fam in ("subject_compare", "pct_change"):
        if any(i["family"] == fam for i in items):
            print(f"rule holds ({fam}):", dict(Counter(i["gold_holds"] for i in items if i["family"] == fam)))
    if any(i["family"] == "count" for i in items):
        print("count values:", dict(Counter(i["gold_value"] for i in items if i["family"] == "count")))


if __name__ == "__main__":
    main()
