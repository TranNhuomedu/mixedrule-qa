"""Stronger baselines for mixed questions (paper 2, revision): the language model is given the rule and is free to
plan, write SQL or code, and compare by itself. None of them uses docs/rules.json or the rule module.

  hybrid_passage  Hybrid RAG of paper 1 whose text-to-SQL model and generator are both shown the governing passage
                  (the rewritten passage of the item, otherwise the retrieved chunks). Removes the objection that the
                  baseline "never sees the rule".
  react           ReAct agent (Yao et al., 2023) with tools search[], sql[], calc[] and finish[]; the retrieved chunks are
                  its first observation, so it starts with the same evidence as the hybrid system. Up to MAX_STEPS steps.
  pot             Program-of-Thought / PAL (Chen et al., 2023; Gao et al., 2023): the model writes a Python function
                  solve(conn) over the SQLite connection; the program's return value is the answer (one repair round).
  t2sql_decomp    Decomposed text-to-SQL in the spirit of DIN-SQL (Pourreza & Rafiei, 2023): the model first lists the
                  quantities the rule needs, the text-to-SQL model writes one query per quantity, and the generator
                  applies the rule to the executed values. The same decomposition as the rule module, but planned and
                  compared by the language model instead of by code.

All four share the retriever, the text-to-SQL model and the generator of the hybrid system and return the same result
dictionary as HybridRAG.answer, so run_experiments scores them identically.
"""
import ast
import json
import operator as op
import os
import re
import sqlite3
import threading
import time
import traceback

from .llm import parse_json
from .pipeline import DocRetriever, SQLRetriever
from .prompts import GEN_SYSTEM, SCHEMA_TEXT

MAX_STEPS = int(os.environ.get("REACT_MAX_STEPS", 8))

REACT_SYSTEM = """You are a REACT agent answering a manager's question about food prices in Viet Nam. You can use tools.
""" + SCHEMA_TEXT + """
Tools (write the input inside the brackets):
  search[query]      returns passages from the company's policy documents
  sql[SELECT ...]    runs ONE SQLite SELECT query and returns its columns and up to 20 rows
  calc[expression]   evaluates an arithmetic expression (e.g. calc[100*(8576.0-7569.8)/7569.8])
  finish[answer | value]   ends with the final answer (same language as the question) and, after '|', the single key
                     number of the answer (a plain number without thousands separators, or null)
Use exactly this format, one step at a time, and wait for the Observation after each Action:
Thought: <reasoning>
Action: <tool>[<input>]
When a policy passage states a threshold, window or formula, compute every quantity it mentions with sql[] or calc[]
and apply it exactly as written before you finish. Do not invent numbers. Finish within {max_steps} steps."""

POT_SYSTEM = """You solve a manager's question about food prices by writing a PROGRAM. Return only Python code in a ```python block
that defines a function solve(conn) where conn is an open sqlite3 connection to this database:
""" + SCHEMA_TEXT + """
The policy passages given with the question define the rule to apply (thresholds, windows, formulas): compute each
quantity with SQL through conn.execute(...) and apply the rule in Python exactly as the passage states it.
solve(conn) must return a dict {"answer": <concise answer in the language of the question, citing the numbers>,
"value": <the single key number of the answer as a float, or None>}. Use only the sqlite3 connection and the math
module; do not import anything else, do not read files."""

DECOMPOSE_SYSTEM = """You DECOMPOSE a manager's question about food prices into the numeric quantities needed to answer it.
""" + SCHEMA_TEXT + """
The policy passages given with the question define the rule to apply. List every quantity the rule needs (for example a
market's average price over the rule's window, the national average over the same window, the price 12 months earlier,
the same quarter of the previous year), each as a precise natural-language description that a text-to-SQL model can turn
into ONE query (name the commodity, market, price type, dates and aggregation explicitly). Then state how the quantities
are combined and compared with the rule's threshold or formula.
Return JSON only: {"quantities": [{"name": "<short_name>", "description": "<query description>"}, ...],
                   "comparison": "<how to combine the quantities and decide>"}
Use at most 4 quantities."""


def _common_result(question, mode, t0, answer, value, evidence, docs, extra=None):
    if answer is not None and not isinstance(answer, str):
        answer = json.dumps(answer, ensure_ascii=False) if isinstance(answer, (dict, list)) else str(answer)
    out = {"question": question, "mode": mode, "route": None, "answer": answer, "value": value, "evidence": evidence,
           "sql": None, "docs": docs, "forecast": None, "rule": None, "latency_s": round(time.time() - t0, 3)}
    out.update(extra or {})
    return out


class _Base:
    """Shared retrieval and generation; subclasses implement _solve(question, passage, docs) -> (answer, value, evidence, extra)."""

    mode = None

    def __init__(self, db_path, doc_dir, llm, sql_llm=None, k_docs=4):
        self.llm, self.k, self.db_path = llm, k_docs, db_path
        self.docs = DocRetriever(doc_dir)
        self.sql = SQLRetriever(db_path, sql_llm or llm)
        self.conn = sqlite3.connect(db_path, check_same_thread=False)

    def retrieve(self, question, passage):
        hits = self.docs.retrieve(question, self.k)
        if passage:
            hits = [("policy_override.md", passage, 1.0)] + list(hits)[: max(self.k - 1, 0)]
        return hits

    def answer(self, question, passage=None):
        t0 = time.time()
        docs = self.retrieve(question, passage)
        answer, value, evidence, extra = self._solve(question, passage, docs)
        return _common_result(question, self.mode, t0, answer, value, evidence, docs, extra)

    def generate(self, question, evidence):
        out = parse_json(self.llm.chat(GEN_SYSTEM, "Evidence:\n" + "\n\n".join(evidence) + f"\n\nQuestion: {question}"))
        return out.get("answer"), out.get("value")


# --------------------------------------------------------------------------------------------------------------------
class PassageHybrid(_Base):
    """Hybrid RAG whose text-to-SQL prompt contains the governing passage(s)."""

    mode = "hybrid_passage"

    def _solve(self, question, passage, docs):
        passages = "\n".join(f"- {c}" for _, c, _ in docs)
        sql_question = (f"{question}\n\nPolicy passages that define the rule to apply (use their thresholds, windows and "
                        f"formulas; compute every quantity the rule needs, e.g. the market and the national average over "
                        f"the same window, in one query):\n{passages}")
        sql_res = self.sql.retrieve(sql_question)
        evidence = [f"[SQL] query: {sql_res['sql']}\ncolumns: {sql_res['columns']}\nrows: {sql_res['rows']}" if sql_res["error"] is None
                    else f"[SQL] query failed: {sql_res['error']}"]
        evidence += [f"[DOC:{src}] {chunk}" for src, chunk, _ in docs]
        ans, val = self.generate(question, evidence)
        return ans, val, evidence, {"sql": sql_res}


# --------------------------------------------------------------------------------------------------------------------
_OPS = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv, ast.Pow: op.pow, ast.USub: op.neg, ast.Mod: op.mod}


def safe_calc(expr):
    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.operand))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("abs", "round", "min", "max"):
            return {"abs": abs, "round": round, "min": min, "max": max}[n.func.id](*[ev(a) for a in n.args])
        raise ValueError("unsupported expression")
    return ev(ast.parse(re.sub(r"(?<=\d),(?=\d{3}\b)", "", expr), mode="eval"))


class ReActAgent(_Base):
    mode = "react"

    def _tool(self, name, arg):
        name = name.lower()
        if name == "search":
            return "\n".join(f"[DOC:{s}] {c}" for s, c, _ in self.docs.retrieve(arg, 3)) or "(nothing found)"
        if name == "sql":
            q = re.sub(r"```(?:sql)?", "", arg).strip().rstrip(";")
            if not q.lower().startswith(("select", "with")):
                return "error: only SELECT queries are allowed"
            try:
                cur = self.conn.execute(q)
                cols = [d[0] for d in cur.description]
                rows = cur.fetchmany(20)
                return f"columns: {cols}\nrows: {rows}" if rows else "columns: %s\nrows: [] (no rows)" % cols
            except sqlite3.Error as e:
                return f"error: {e}"
        if name == "calc":
            try:
                return str(safe_calc(arg))
            except Exception as e:  # noqa: BLE001
                return f"error: {e}"
        return f"error: unknown tool {name}; use search, sql, calc or finish"

    def _solve(self, question, passage, docs):
        system = REACT_SYSTEM.replace("{max_steps}", str(MAX_STEPS))
        transcript = f"Question: {question}\nObservation: " + "\n".join(f"[DOC:{s}] {c}" for s, c, _ in docs) + "\n"
        steps, answer, value = [], None, None
        for _ in range(MAX_STEPS):
            text = self.llm.chat(system, transcript, max_tokens=350)
            text = text.split("Observation:")[0].strip()  # the model must not hallucinate observations
            m = re.search(r"Action:\s*(\w+)\s*\[(.*)\]", text, re.S)
            if not m:
                transcript += text + "\nObservation: error: write 'Action: tool[input]'\n"
                steps.append({"text": text, "obs": "format error"})
                continue
            tool, arg = m.group(1), m.group(2).strip()
            if tool.lower() == "finish":
                a, _, v = arg.rpartition("|") if "|" in arg else (arg, None, "")
                answer = a.strip() or arg
                try:
                    value = float(v.strip().replace(",", ""))
                except ValueError:
                    value = None
                steps.append({"text": text, "obs": None})
                break
            obs = self._tool(tool, arg)
            steps.append({"text": text, "obs": obs})
            transcript += text + f"\nObservation: {obs}\n"
        if answer is None:  # ran out of steps: ask for the final answer from the transcript
            out = parse_json(self.llm.chat(GEN_SYSTEM, "Evidence (agent transcript):\n" + transcript + f"\n\nQuestion: {question}"))
            answer, value = out.get("answer"), out.get("value")
        evidence = [f"[AGENT step {i+1}] {s['text']}" + (f"\nObservation: {s['obs']}" if s["obs"] else "") for i, s in enumerate(steps)]
        return answer, value, evidence, {"agent_steps": len(steps)}


# --------------------------------------------------------------------------------------------------------------------
class ProgramOfThought(_Base):
    mode = "pot"

    def _run(self, code):
        import builtins
        import math
        allowed = ("abs", "round", "min", "max", "sum", "len", "float", "int", "str", "dict", "list", "tuple", "range", "sorted",
                   "enumerate", "zip", "any", "all", "isinstance", "print", "Exception", "ValueError", "TypeError",
                   "ZeroDivisionError", "KeyError", "IndexError")
        safe_mods = {"math", "sqlite3", "datetime", "statistics", "re"}

        def _imp(name, *args, **kw):
            if name.split(".")[0] not in safe_mods:
                raise ImportError(f"import of {name} is not allowed (only {sorted(safe_mods)})")
            return __import__(name, *args, **kw)
        ns = {"__builtins__": {**{k: getattr(builtins, k) for k in allowed}, "__import__": _imp}, "math": math, "sqlite3": sqlite3}
        result, err = {}, {}

        def target():
            try:
                exec(code, ns)
                if "solve" not in ns:
                    raise ValueError("no function solve(conn) defined")
                conn = sqlite3.connect(self.db_path)
                conn.set_progress_handler(lambda: 0, 100000)
                result["out"] = ns["solve"](conn)
            except Exception:  # noqa: BLE001
                err["tb"] = traceback.format_exc(limit=3)

        th = threading.Thread(target=target, daemon=True)
        th.start()
        th.join(float(os.environ.get("POT_TIMEOUT", 60)))
        if th.is_alive():
            return None, "error: the program did not finish within the time limit"
        if err:
            return None, err["tb"]
        return result.get("out"), None

    def _solve(self, question, passage, docs):
        passages = "\n".join(f"- {c}" for _, c, _ in docs)
        user = f"Question: {question}\n\nPolicy passages:\n{passages}"
        evidence, out = [f"[DOC:{src}] {chunk}" for src, chunk, _ in docs], None
        code = ""
        for attempt in range(2):
            text = self.llm.chat(POT_SYSTEM, user, max_tokens=700)
            m = re.search(r"```(?:python)?\s*(.*?)```", text, re.S)
            code = (m.group(1) if m else text).strip()
            out, err = self._run(code)
            evidence.append(f"[PROGRAM attempt {attempt+1}]\n{code}\n-> " + (f"error: {err}" if err else f"result: {out}"))
            if err is None and isinstance(out, dict):
                break
            user += f"\n\nYour previous program:\n{code}\nfailed with:\n{err or 'it did not return a dict'}\nWrite a corrected program."
        if isinstance(out, dict) and out.get("answer") is not None:
            value = out.get("value")
            try:
                value = None if value is None else float(value)
            except (TypeError, ValueError):
                value = None
            return out.get("answer"), value, evidence, {"program": code}
        ans, val = self.generate(question, evidence)  # the program failed twice: fall back to the generator
        return ans, val, evidence, {"program": code, "program_failed": True}


# --------------------------------------------------------------------------------------------------------------------
class DecomposedT2SQL(_Base):
    mode = "t2sql_decomp"

    def _solve(self, question, passage, docs):
        passages = "\n".join(f"- {c}" for _, c, _ in docs)
        plan = parse_json(self.llm.chat(DECOMPOSE_SYSTEM, f"Question: {question}\n\nPolicy passages:\n{passages}", max_tokens=500))
        quantities = plan.get("quantities") if isinstance(plan, dict) else None
        if not isinstance(quantities, list) or not quantities:
            quantities = [{"name": "q1", "description": question}]
        evidence = [f"[PLAN] quantities: {json.dumps(quantities, ensure_ascii=False)}\ncomparison: {plan.get('comparison') if isinstance(plan, dict) else ''}"]
        sqls = []
        for q in quantities[:4]:
            if not isinstance(q, dict):
                continue
            desc = f"{q.get('description', '')} (return a single number)"
            r = self.sql.retrieve(desc)
            sqls.append({"name": q.get("name"), "description": q.get("description"), **r})
            evidence.append(f"[SQL:{q.get('name')}] {q.get('description')}\nquery: {r['sql']}\n" +
                            (f"columns: {r['columns']}\nrows: {r['rows']}" if r["error"] is None else f"query failed: {r['error']}"))
        evidence += [f"[DOC:{src}] {chunk}" for src, chunk, _ in docs]
        ans, val = self.generate(question, evidence)
        return ans, val, evidence, {"sql": sqls[0] if sqls else None, "plan": plan, "sql_all": sqls}


BASELINES = {c.mode: c for c in (PassageHybrid, ReActAgent, ProgramOfThought, DecomposedT2SQL)}


def make_system(mode, db_path, doc_dir, llm, sql_llm=None, k_docs=4):
    """HybridRAG for the modes of pipeline.py, one of the baselines above otherwise."""
    if mode in BASELINES:
        return BASELINES[mode](db_path, doc_dir, llm, sql_llm=sql_llm, k_docs=k_docs)
    from .pipeline import HybridRAG
    return HybridRAG(db_path, doc_dir, llm, sql_llm=sql_llm, mode=mode, k_docs=k_docs)


# --------------------------------------------------------------------------------------------------------------------
# Fair-baseline variants (revision): the baselines are given the structural help the module enjoys.
WINDOW_FEWSHOT = """
Examples of queries for rules stated over a time window ending at a reference month (NOT a calendar year):
Q: average {pt} price of Rice in An Giang over the 12 months ending 2014-08-15, and the national average over the same months
SQL: SELECT (SELECT AVG(p.price) FROM prices p JOIN commodities c ON p.commodity_id=c.commodity_id JOIN markets m ON p.market_id=m.market_id
     WHERE p.priceflag='actual' AND p.pricetype='{PT}' AND c.commodity='Rice' AND m.market='An Giang'
       AND p.date > date('2014-08-15','-12 months') AND p.date <= '2014-08-15') AS market_avg,
     (SELECT AVG(p.price) FROM prices p JOIN commodities c ON p.commodity_id=c.commodity_id
     WHERE p.priceflag='actual' AND p.pricetype='{PT}' AND c.commodity='Rice'
       AND p.date > date('2014-08-15','-12 months') AND p.date <= '2014-08-15') AS national_avg
Q: percentage change of the {pt} price of Rice between the last observation up to 2019-03-15 and the last observation 3 months earlier
SQL: SELECT 100.0*(cur.v-prev.v)/prev.v FROM
     (SELECT AVG(p.price) v FROM prices p JOIN commodities c ON p.commodity_id=c.commodity_id WHERE p.priceflag='actual' AND p.pricetype='{PT}' AND c.commodity='Rice'
        AND p.date=(SELECT MAX(date) FROM prices WHERE date<='2019-03-15')) cur,
     (SELECT AVG(p.price) v FROM prices p JOIN commodities c ON p.commodity_id=c.commodity_id WHERE p.priceflag='actual' AND p.pricetype='{PT}' AND c.commodity='Rice'
        AND p.date=(SELECT MAX(date) FROM prices WHERE date<=date('2019-03-15','-3 months'))) prev
Q: for each market, the average {pt} price of Rice over the 6 months ending 2017-02-15
SQL: SELECT m.market, AVG(p.price) FROM prices p JOIN commodities c ON p.commodity_id=c.commodity_id JOIN markets m ON p.market_id=m.market_id
     WHERE p.priceflag='actual' AND p.pricetype='{PT}' AND c.commodity='Rice' AND p.date > date('2017-02-15','-6 months') AND p.date <= '2017-02-15'
     GROUP BY m.market
"""


def _pt(conn):
    return conn.execute("SELECT pricetype FROM prices GROUP BY 1 ORDER BY COUNT(*) DESC").fetchone()[0]


class PassageHybridFewShot(PassageHybrid):
    """Hybrid RAG + passage whose text-to-SQL prompt also carries three window-query exemplars (the pattern the
    fine-tuned model never saw in training). Answers the objection that the baseline's dominant error, a calendar-year
    filter, is a simple pattern a few exemplars would remove."""

    mode = "hybrid_passage_fs"

    def _solve(self, question, passage, docs):
        pt = _pt(self.conn)
        shots = WINDOW_FEWSHOT.replace("{PT}", pt).replace("{pt}", pt.lower())
        passages = "\n".join(f"- {c}" for _, c, _ in docs)
        sql_question = (f"{question}\n\nPolicy passages that define the rule to apply (use their thresholds, windows and formulas; "
                        f"compute every quantity the rule needs in one query):\n{passages}\n{shots}")
        sql_res = self.sql.retrieve(sql_question)
        evidence = [f"[SQL] query: {sql_res['sql']}\ncolumns: {sql_res['columns']}\nrows: {sql_res['rows']}" if sql_res["error"] is None
                    else f"[SQL] query failed: {sql_res['error']}"]
        evidence += [f"[DOC:{src}] {chunk}" for src, chunk, _ in docs]
        ans, val = self.generate(question, evidence)
        return ans, val, evidence, {"sql": sql_res}


DECOMPOSE_TPL_SYSTEM = """You DECOMPOSE a manager's question about food prices into the numeric quantities needed to answer it, as structured
specifications that a template will turn into SQL (you do not write SQL). The policy passages given with the question define the
rule (thresholds, windows, formulas). The question may name a reference month ("as of March 2019"): all windows end at it.
Return JSON only:
{"reference_month": "<YYYY-MM-15 or null for the latest month>",
 "quantities": [{"name": "<short_name>", "kind": "window_average"|"point_value"|"per_market_window_average",
                 "commodity": "<exact commodity name>", "market": "<exact market name or null for all markets (national)>",
                 "months": <window length in months, or for point_value the number of months before the reference month (0 = at the reference month)>,
                 "anchor": "latest"|"previous_window"|"previous_year_same_window"|"same_quarter_previous_year"}, ...],
 "comparison": "<how to combine the quantities and decide, with the threshold or formula from the passage>"}
Use at most 4 quantities."""


class DecomposedTemplate(_Base):
    """Decomposed baseline with the module's SQL templates: the LLM plans the quantities (commodity, market, window,
    anchor) and the templates render and execute the SQL; the generator applies the rule to the values. Separates the
    benefit of the Rule IR from the benefit of hand-written SQL."""

    mode = "t2sql_decomp_tpl"

    def _solve(self, question, passage, docs):
        from .rules import template_sql
        pt = _pt(self.conn)
        passages = "\n".join(f"- {c}" for _, c, _ in docs)
        plan = parse_json(self.llm.chat(DECOMPOSE_TPL_SYSTEM, f"Question: {question}\n\nPolicy passages:\n{passages}", max_tokens=600))
        qs = plan.get("quantities") if isinstance(plan, dict) else None
        evidence = [f"[PLAN] {json.dumps(plan, ensure_ascii=False)[:1500]}"]
        sqls = []
        as_of = (plan.get("reference_month") if isinstance(plan, dict) else None) or None
        if as_of and not re.match(r"^\d{4}-\d{2}-\d{2}$", str(as_of)):
            as_of = None
        if as_of:
            r = self.conn.execute("SELECT MAX(date) FROM prices WHERE date<=?", (as_of,)).fetchone()
            as_of = r[0] if r and r[0] else None
        for q in (qs or [])[:4]:
            if not isinstance(q, dict):
                continue
            try:
                months = int(q.get("months") or 1)
                kind = q.get("kind") or "window_average"
                ref = as_of or self.conn.execute("SELECT MAX(date) FROM prices").fetchone()[0]
                if kind == "point_value":  # the last observation up to `months` months before the reference month
                    head = ("FROM prices p JOIN commodities c ON p.commodity_id=c.commodity_id JOIN markets m ON p.market_id=m.market_id "
                            f"WHERE p.priceflag='actual' AND p.pricetype='{pt}' AND c.commodity='{q.get('commodity')}'")
                    if q.get("market"):
                        head += f" AND m.market='{q['market']}'"
                    sql = (f"SELECT AVG(p.price) AS value {head} AND p.date=(SELECT MAX(date) FROM prices WHERE date<=date('{ref}', '-{max(months, 0)} months'))")
                else:
                    spec = {"metric": "avg_price", "commodity": q.get("commodity"), "market": q.get("market") or None, "pricetype": pt,
                            "window": {"length": max(months, 1), "unit": "month", "anchor": q.get("anchor") or "latest"}, "as_of": as_of}
                    if kind == "per_market_window_average":
                        spec["per_entity"] = "market"
                    sql = template_sql(spec)
                cur = self.conn.execute(sql)
                cols = [d[0] for d in cur.description]; rows_ = cur.fetchmany(60)
                sqls.append({"name": q.get("name"), "sql": sql, "columns": cols, "rows": rows_, "error": None})
                evidence.append(f"[SQL:{q.get('name')}] query: {sql}\ncolumns: {cols}\nrows: {rows_}")
            except Exception as e:  # noqa: BLE001
                sqls.append({"name": q.get("name"), "sql": None, "columns": [], "rows": [], "error": str(e)})
                evidence.append(f"[SQL:{q.get('name')}] could not render the quantity: {e}")
        evidence += [f"[DOC:{src}] {chunk}" for src, chunk, _ in docs]
        ans, val = self.generate(question, evidence)
        return ans, val, evidence, {"sql": sqls[0] if sqls else None, "plan": plan, "sql_all": sqls}


BASELINES[PassageHybridFewShot.mode] = PassageHybridFewShot
BASELINES[DecomposedTemplate.mode] = DecomposedTemplate


# --------------------------------------------------------------------------------------------------------------------
# Revision 2: prompt parity. The decomposed-with-templates baseline receives the SAME conventions and worked examples
# that the module's extraction prompt contains (signed thresholds, anchor semantics, inflation as a ratio of two window
# averages, a worked formula example, how a count over markets and a change rule are decomposed), so that the only
# difference left between it and the module is the Rule IR as an intermediate object.
DECOMPOSE_TPL_SYSTEM_PARITY = DECOMPOSE_TPL_SYSTEM + """

Conventions (the same ones the rule module uses):
- The rule in the passage, not your prior knowledge, fixes the threshold, the window and the direction. If the passage says "more than 0.5 percent above", use 0.5, not a usual value such as 8. "More than 8 percent below" means the market must be at least 8 percent BELOW the reference; "falls by more than 10 percent" means a NEGATIVE change of more than 10 percent.
- "The national average over the same period" is a separate quantity: the same window average with "market": null. A rule that compares a market with the national average therefore needs TWO quantities (the market, and all markets).
- "How many markets ..." needs ONE per-market quantity ("kind": "per_market_window_average", "market": null), which returns one average per market, PLUS the national average; the answer counts the markets whose deviation from the national average satisfies the rule.
- A rule about a price "rising/falling by more than X percent over N months" needs TWO point values: "kind": "point_value" with "months": 0 (the reference month) and "months": N (N months earlier); the change is 100*(new-old)/old.
- Anchors: "latest" = the window ending at the reference month; "previous_window" = the window just before it; "previous_year_same_window" = the same window one year earlier; "same_quarter_previous_year" = for a rule about the NEXT quarter, that quarter one year earlier (3 months).
- A rate of change, growth or inflation over a period is always the RATIO of two window averages, the window and the preceding window, never a percentage-valued quantity.

Worked example (formula rule). Passage: "Purchase budgets for the next quarter are set from the average price of the same quarter in the previous year, adjusted by the trailing twelve-month inflation of that commodity." Question: "What wholesale price of Rice should we budget for next quarter, as of November 2018?"
{"reference_month": "2018-11-15",
 "quantities": [{"name": "same_quarter_last_year", "kind": "window_average", "commodity": "Rice", "market": null, "months": 3, "anchor": "same_quarter_previous_year"},
                {"name": "last_12m", "kind": "window_average", "commodity": "Rice", "market": null, "months": 12, "anchor": "latest"},
                {"name": "prior_12m", "kind": "window_average", "commodity": "Rice", "market": null, "months": 12, "anchor": "previous_window"}],
 "comparison": "budget = same_quarter_last_year * (last_12m / prior_12m)"}

Worked example (compare rule). Passage: "A market is classified as expensive when its average price over the last 6 months is more than 3 percent above the national average for the same period." Question: "Is Dong Thap an expensive market for Rice, as of May 2017?"
{"reference_month": "2017-05-15",
 "quantities": [{"name": "market_avg", "kind": "window_average", "commodity": "Rice", "market": "Dong Thap", "months": 6, "anchor": "latest"},
                {"name": "national_avg", "kind": "window_average", "commodity": "Rice", "market": null, "months": 6, "anchor": "latest"}],
 "comparison": "expensive if 100*(market_avg-national_avg)/national_avg > 3"}"""


class DecomposedTemplateParity(DecomposedTemplate):
    """DecomposedTemplate with the extractor's conventions and worked examples in its prompt (prompt parity)."""

    mode = "t2sql_decomp_tpl2"

    def _solve(self, question, passage, docs):
        global DECOMPOSE_TPL_SYSTEM
        saved = DECOMPOSE_TPL_SYSTEM
        try:
            DECOMPOSE_TPL_SYSTEM = DECOMPOSE_TPL_SYSTEM_PARITY
            return super()._solve(question, passage, docs)
        finally:
            DECOMPOSE_TPL_SYSTEM = saved


BASELINES[DecomposedTemplateParity.mode] = DecomposedTemplateParity
