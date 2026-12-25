"""Independent check of the benchmark ground truth (paper 2, revision).

The reference quantities of MixedRule-QA are produced by the module's own planner (templated SQL) and evaluator, so
the module's agreement with them is not evidence that they are right. This script recomputes every reference quantity
of every item with a separate implementation in pandas over the raw price table -- no SQL, no import from rules.py --
written from the definitions of Section 3 of the paper, and compares:
  * each quantity within a relative tolerance (default 1e-4),
  * the verdict / count / number of the item.

  python -m agrisme_open.oracle_check --bench benchmark/mixedrule_qa_v4.jsonl --db data/agriprice_eval.db --out results/oracle_vnm
  python -m agrisme_open.oracle_check --bench benchmark/mixedrule_qa_ken_v2.jsonl --db data/agriprice_ken_eval.db --out results/oracle_ken

Definitions used (independent of the planner):
  window(n months, anchor latest, as_of t): observations with t - n months < date <= t, where "t - n months" is the same
      day n calendar months earlier; previous_window: the n months before that; previous_year_same_window: the same
      window shifted back 12 months; same_quarter_previous_year: the calendar quarter after the one containing t,
      one year earlier.
  avg over a window: mean of all observations (all rows) in the window, for the commodity, price type and (if given)
      market; the national average is the mean over all markets' rows.
  pct_change (point to point): value at the last observed date <= t vs the value at the last observed date <= t - n
      months, 100 * (new - old) / old.
  compare: deviation = 100 * (subject - reference) / reference, holds = deviation <op> threshold (signed);
  count: per market, mean over the window where the market has data; count markets whose deviation satisfies the rule;
  formula: Python expression over the named quantities (window averages).
"""
import argparse
import csv
import json
import os
import sqlite3
from datetime import date

import pandas as pd


def _arith(expr, env):
    """Arithmetic over named quantities without eval (independent of rules.safe_formula): AST walk, + - * / ** only."""
    import ast
    ops = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b, ast.Div: lambda a, b: a / b,
           ast.Pow: lambda a, b: a ** b, ast.USub: lambda a: -a}

    def ev(n):
        if isinstance(n, ast.Expression): return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)): return float(n.value)
        if isinstance(n, ast.Name): return float(env[n.id])
        if isinstance(n, ast.BinOp): return ops[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp): return ops[type(n.op)](ev(n.operand))
        raise ValueError(type(n).__name__)
    return ev(ast.parse(expr, mode="eval"))


def shift_months(d, k):
    """Same day-of-month k months later (k may be negative); the 15th never overflows."""
    y, m = d.year + (d.month - 1 + k) // 12, (d.month - 1 + k) % 12 + 1
    return date(y, m, min(d.day, 28))


def window_bounds(as_of, n, unit, anchor):
    months = n * {"month": 1, "quarter": 3, "year": 12}[unit.rstrip("s")]
    if anchor in (None, "latest"):
        return shift_months(as_of, -months), as_of
    if anchor == "previous_window":
        return shift_months(as_of, -2 * months), shift_months(as_of, -months)
    if anchor == "previous_year_same_window":
        return shift_months(as_of, -12 - months), shift_months(as_of, -12)
    if anchor == "previous_calendar_quarter":
        q_start = date(as_of.year, 3 * ((as_of.month - 1) // 3) + 1, 1)
        return shift_months(q_start, -3), q_start, "closed_open"
    if anchor == "same_quarter_previous_year":
        q_start = date(as_of.year, 3 * ((as_of.month - 1) // 3) + 1, 1)      # start of the quarter containing t
        nq_start = shift_months(q_start, 3)                                     # next quarter
        lo, hi = shift_months(nq_start, -12), shift_months(nq_start, -9)        # that quarter one year earlier
        return lo, hi, "closed_open"
    raise ValueError(anchor)


def rows_in(df, as_of, win, market=None):
    b = window_bounds(as_of, int(win["length"]), win["unit"], win.get("anchor"))
    if len(b) == 3:
        lo, hi, _ = b
        sel = (df["date"] >= pd.Timestamp(lo)) & (df["date"] < pd.Timestamp(hi))
    else:
        lo, hi = b
        sel = (df["date"] > pd.Timestamp(lo)) & (df["date"] <= pd.Timestamp(hi))
    if market:
        sel &= df["market"] == market
    return df[sel]


def point_value(df, as_of, market=None):
    d = df if not market else df[df["market"] == market]
    d = d[d["date"] <= pd.Timestamp(as_of)]
    if d.empty:
        return None
    last = d["date"].max()
    return float(d[d["date"] == last]["price"].mean())


def compute(df, item):
    """-> (quantities dict, outcome) with the independent definitions."""
    ir, slots = item["gold_ir"], item["slots"]
    sub = df[(df["commodity"] == slots["commodity"]) & (df["pricetype"] == slots.get("pricetype", df["pricetype"].mode()[0]))]
    as_of = date.fromisoformat(slots["as_of"]) if slots.get("as_of") else df["date"].max().date()
    fam = item["family"]
    q = {}
    if fam == "formula":
        for name, spec in ir["quantities"].items():
            r = rows_in(sub, as_of, spec["window"], slots.get("market") if spec.get("scope") == "subject" else None)
            q[name] = float(r["price"].mean()) if not r.empty else None
        out = _arith(ir["formula"], q) if all(v is not None for v in q.values()) else None
        return q, {"result": out}
    win = ir["window"]
    th = float(ir["threshold"]["value"]); op = ir["operator"]
    absolute = str(ir["threshold"].get("unit", "percent")).startswith("abs")   # difference in currency, not in percent
    def holds(dev):
        return {">": dev > th, ">=": dev >= th, "<": dev < th, "<=": dev <= th}[op]
    def deviation(x, ref):
        return (x - ref) if absolute else 100.0 * (x - ref) / ref
    if fam == "pct_change":
        months = int(win["length"]) * {"month": 1, "quarter": 3, "year": 12}[win["unit"].rstrip("s")]
        if ir.get("change_mode") == "window_average":
            # mean of the window vs. mean of the preceding window or of the same window one year earlier (round 16)
            prev_anchor = (ir.get("reference") or {}).get("scope") or "previous_window"
            cur_rows = rows_in(sub, as_of, win, slots.get("market"))
            old_rows = rows_in(sub, as_of, dict(win, anchor=prev_anchor), slots.get("market"))
            new = float(cur_rows["price"].mean()) if not cur_rows.empty else None
            old = float(old_rows["price"].mean()) if not old_rows.empty else None
        else:
            new, old = point_value(sub, as_of, slots.get("market")), point_value(sub, shift_months(as_of, -months), slots.get("market"))
        q = {"current": new, "previous": old}
        if new is None or old is None or old == 0:
            return q, {"holds": None}
        dev = 100.0 * (new - old) / old
        return q, {"holds": holds(dev), "deviation": dev}
    ref_rows = rows_in(sub, as_of, win)
    ref = float(ref_rows["price"].mean()) if not ref_rows.empty else None
    if fam == "count":
        per = ref_rows.groupby("market")["price"].mean()
        q = {"reference": ref, "per_entity": {m: float(v) for m, v in per.items()}}
        matched = [m for m, v in per.items() if ref and holds(deviation(float(v), ref))]
        return q, {"verdict": len(matched), "matched": sorted(matched)}
    s_rows = rows_in(sub, as_of, win, slots.get("market"))
    s = float(s_rows["price"].mean()) if not s_rows.empty else None
    q = {"subject": s, "reference": ref}
    if s is None or not ref:
        return q, {"holds": None}
    dev = deviation(s, ref)
    return q, {"holds": holds(dev), "deviation": dev}


def close(a, b, tol):
    try:
        a, b = float(a), float(b)
    except (TypeError, ValueError):
        return a == b
    return abs(a - b) <= tol * max(1.0, abs(b))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bench", required=True)
    ap.add_argument("--db", required=True)
    ap.add_argument("--out", default="results/oracle")
    ap.add_argument("--tol", type=float, default=1e-4)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    conn = sqlite3.connect(a.db)
    df = pd.read_sql("SELECT p.date, p.price, p.pricetype, c.commodity, m.market FROM prices p JOIN commodities c ON p.commodity_id=c.commodity_id "
                     "JOIN markets m ON p.market_id=m.market_id WHERE p.priceflag='actual'", conn)
    df["date"] = pd.to_datetime(df["date"])
    items = [json.loads(l) for l in open(a.bench, encoding="utf-8")]
    rows, agree_q, agree_o, n_q = [], 0, 0, 0
    for it in items:
        try:
            q, out = compute(df, it)
        except Exception as e:  # noqa: BLE001
            rows.append({"id": it["id"], "family": it["family"], "quantities_agree": 0, "outcome_agree": 0, "note": f"oracle error: {e}"}); continue
        gq = it.get("gold_quantities") or {}
        # quantity comparison: by name where names coincide, else by sorted values (planner names differ per family)
        mine = {k: v for k, v in q.items() if k != "per_entity"}
        if it["family"] == "count":
            mine = {"reference": q["reference"]}
        if it["family"] == "pct_change":  # the planner stores the change itself as the single quantity "subject"
            mine = {"subject": out.get("deviation")}
        pairs = [(k, mine[k], gq[k]) for k in mine if k in gq]
        if not pairs:  # names differ (e.g. change rule): compare value sets
            gv = sorted(v for v in gq.values() if isinstance(v, (int, float)))
            mv = sorted(v for v in mine.values() if isinstance(v, (int, float)))
            pairs = [(str(i), x, y) for i, (x, y) in enumerate(zip(mv, gv))]
        ok_q = all(close(x, y, a.tol) for _, x, y in pairs) and bool(pairs)
        fam = it["family"]
        if fam == "formula":
            ok_o = out["result"] is not None and close(out["result"], it["gold_value"], 1e-3)
        elif fam == "count":
            ok_o = out["verdict"] == it["gold_value"]
        else:
            ok_o = out.get("holds") is not None and bool(out["holds"]) == bool(it["gold_holds"])
        n_q += len(pairs); agree_q += ok_q; agree_o += ok_o
        rows.append({"id": it["id"], "family": fam, "quantities_agree": int(ok_q), "outcome_agree": int(ok_o),
                     "note": "" if ok_q and ok_o else json.dumps({"mine": {k: v for k, v in q.items() if k != "per_entity"}, "mine_out": out, "gold": gq, "gold_value": it["gold_value"], "gold_holds": it.get("gold_holds")}, default=str)[:400]})
    with open(os.path.join(a.out, "per_item.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
    by = {}
    for r in rows:
        d = by.setdefault(r["family"], [0, 0, 0]); d[0] += r["quantities_agree"]; d[1] += r["outcome_agree"]; d[2] += 1
    summary = {"n_items": len(items), "quantities_agree": agree_q, "outcome_agree": agree_o,
               "by_family": {k: {"quantities": v[0], "outcome": v[1], "n": v[2]} for k, v in by.items()},
               "disagreements": [r for r in rows if not (r["quantities_agree"] and r["outcome_agree"])][:50]}
    json.dump(summary, open(os.path.join(a.out, "summary.json"), "w", encoding="utf-8"), indent=2)
    print(f"items {len(items)}: quantities agree on {agree_q}, outcome agrees on {agree_o}; by family {summary['by_family']}")
    for r in summary["disagreements"][:10]:
        print("  DISAGREE", r["id"], r["family"], r["note"][:300])


if __name__ == "__main__":
    main()
