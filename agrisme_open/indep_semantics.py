"""Independent re-implementation of the rule semantics by a person OUTSIDE the team (paper 2, pre-submission item 5).

The reviewer's objection: the benchmark ground truth and its pandas oracle (oracle_check.py) were written by the same
team from the same Definition 3. This script lets a third person implement the semantics from the POLICY TEXT alone and
compares their outputs with the benchmark, so that agreement (or disagreement) is evidence about the reading of the
policy, not about one team's code.

Two sub-commands:

  export   writes a blind package for the implementer -- nothing in it contains a gold value or the Rule IR:
             <out>/items.jsonl    id, question, slots (commodity, market, pricetype, as_of), the governing passage,
                                  the kind of answer expected (verdict | count | number) and the two verdict labels
             <out>/prices.csv     the price table (date, commodity, pricetype, market, price) -- observed rows only
             <out>/policy/*.md    the policy documents of the corpus
             <out>/README.md      the task description (copied from docs_indep/TASK_FOR_INDEPENDENT_IMPLEMENTER.md)
           python -m agrisme_open.indep_semantics export --bench benchmark/mixedrule_qa_v4_test.jsonl --db data/agriprice_eval.db --docs docs --out indep_vnm

  compare  reads the implementer's outputs.jsonl (one line per item: {"id", "outcome", "quantities", "note"}) and the
           full benchmark; reports agreement by family, lists disagreements with the passage for adjudication.
           python -m agrisme_open.indep_semantics compare --bench benchmark/mixedrule_qa_v4_test.jsonl --outputs indep_vnm/outputs.jsonl --out results/indep_vnm

Output format expected from the implementer (outputs.jsonl):
  {"id": "MR0001", "outcome": {"holds": true},                    "quantities": {"market_avg": 8847.33, "national_avg": 8721.51}, "note": ""}
  {"id": "MR0042", "outcome": {"count": 2, "matched": ["An Giang", "Bac Lieu"]}, "quantities": {...}}
  {"id": "MR0100", "outcome": {"number": 1.0432}, "quantities": {...}}
  {"id": "MR0120", "outcome": {"holds": null}, "note": "no observation in the window"}     <- unevaluable
Quantity names are the implementer's own; values are compared as sorted sets within a relative tolerance.
"""
import argparse
import csv
import json
import os
import shutil
import sqlite3


def _kind(item):
    fam = item["family"]
    if fam == "count":
        return "count"
    if fam == "formula":
        return "number"
    return "verdict"


def export(a):
    os.makedirs(os.path.join(a.out, "policy"), exist_ok=True)
    items = [json.loads(l) for l in open(a.bench, encoding="utf-8")]
    n = 0
    with open(os.path.join(a.out, "items.jsonl"), "w", encoding="utf-8") as f:
        for it in items:
            labels = (it.get("gold_ir") or {}).get("verdict_labels")
            f.write(json.dumps({
                "id": it["id"], "question": it["question"], "lang": it.get("lang"),
                "slots": {k: it["slots"].get(k) for k in ("commodity", "market", "pricetype", "as_of")},
                "policy_document": it.get("gold_doc"), "governing_passage": it.get("passage"),
                "answer_kind": _kind(it), "verdict_labels": labels if _kind(it) == "verdict" else None,
            }, ensure_ascii=False) + "\n"); n += 1
    conn = sqlite3.connect(a.db)
    rows = conn.execute("SELECT p.date, c.commodity, p.pricetype, m.market, p.price FROM prices p "
                        "JOIN commodities c ON p.commodity_id=c.commodity_id JOIN markets m ON p.market_id=m.market_id "
                        "WHERE p.priceflag='actual' ORDER BY p.date, m.market").fetchall()
    with open(os.path.join(a.out, "prices.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["date", "commodity", "pricetype", "market", "price"]); w.writerows(rows)
    for fn in os.listdir(a.docs):
        if fn.endswith(".md"):
            shutil.copy(os.path.join(a.docs, fn), os.path.join(a.out, "policy", fn))
    here = os.path.dirname(os.path.abspath(__file__))
    task = os.path.join(os.path.dirname(here), "docs_indep", "TASK_FOR_INDEPENDENT_IMPLEMENTER.md")
    if os.path.exists(task):
        shutil.copy(task, os.path.join(a.out, "README.md"))
    print(f"exported {n} items, {len(rows)} price rows, policy documents from {a.docs} -> {a.out} (no gold value, no Rule IR)")


def _close(x, y, tol):
    try:
        x, y = float(x), float(y)
    except (TypeError, ValueError):
        return False
    return abs(x - y) <= tol * max(1.0, abs(y))


def compare(a):
    os.makedirs(a.out, exist_ok=True)
    gold = {json.loads(l)["id"]: json.loads(l) for l in open(a.bench, encoding="utf-8")}
    outs = {}
    for l in open(a.outputs, encoding="utf-8"):
        if l.strip():
            o = json.loads(l); outs[o["id"]] = o
    rows, by = [], {}
    for gid, it in gold.items():
        fam = it["family"]; o = outs.get(gid)
        d = by.setdefault(fam, {"n": 0, "answered": 0, "outcome": 0, "quantities": 0, "unevaluable_both": 0})
        d["n"] += 1
        if o is None:
            rows.append({"id": gid, "family": fam, "answered": 0, "outcome_agree": 0, "quantities_agree": 0, "note": "missing"}); continue
        d["answered"] += 1
        oc = o.get("outcome") or {}
        if fam == "count":
            ok = oc.get("count") == it["gold_value"]
        elif fam == "formula":
            ok = oc.get("number") is not None and _close(oc["number"], it["gold_value"], 1e-3)
        else:
            ok = oc.get("holds") is not None and bool(oc["holds"]) == bool(it["gold_holds"])
        gq = sorted(v for v in (it.get("gold_quantities") or {}).values() if isinstance(v, (int, float)))
        mq = sorted(v for v in (o.get("quantities") or {}).values() if isinstance(v, (int, float)))
        if fam == "pct_change":   # the planner stores the change itself; accept either the change or the two point values
            qok = any(_close(m, g, a.tol) for m in mq for g in gq) if mq and gq else False
        else:
            qok = bool(gq) and all(any(_close(m, g, a.tol) for m in mq) for g in gq)
        d["outcome"] += int(ok); d["quantities"] += int(qok)
        rows.append({"id": gid, "family": fam, "answered": 1, "outcome_agree": int(ok), "quantities_agree": int(qok),
                     "note": "" if ok and qok else json.dumps({"theirs": oc, "their_q": o.get("quantities"), "their_note": o.get("note"),
                                                              "gold_value": it["gold_value"], "gold_holds": it.get("gold_holds"),
                                                              "gold_q": it.get("gold_quantities"), "passage": it.get("passage")}, ensure_ascii=False, default=str)[:1200]})
    with open(os.path.join(a.out, "per_item.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
    tot = {"n": len(gold), "answered": sum(r["answered"] for r in rows), "outcome_agree": sum(r["outcome_agree"] for r in rows),
           "quantities_agree": sum(r["quantities_agree"] for r in rows)}
    # disagreements grouped by (rule passage) so that one reading difference is counted once, not per question
    groups = {}
    for r in rows:
        if r["answered"] and not r["outcome_agree"]:
            p = gold[r["id"]].get("passage"); groups.setdefault(p, []).append(r["id"])
    summary = {"totals": tot, "by_family": by, "n_disagreeing_passages": len(groups),
               "disagreements_by_passage": [{"passage": p, "n_items": len(ids), "items": ids[:20]} for p, ids in groups.items()]}
    json.dump(summary, open(os.path.join(a.out, "summary.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print(f"items {tot['n']}: answered {tot['answered']}, outcome agrees on {tot['outcome_agree']}, quantities agree on {tot['quantities_agree']}")
    for fam, d in by.items():
        print(f"  {fam:16s} n={d['n']:4d} outcome {d['outcome']:4d} quantities {d['quantities']:4d}")
    print(f"  disagreements concern {len(groups)} distinct passages (see summary.json for adjudication)")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export"); e.add_argument("--bench", required=True); e.add_argument("--db", required=True)
    e.add_argument("--docs", default="docs"); e.add_argument("--out", required=True)
    c = sub.add_parser("compare"); c.add_argument("--bench", required=True); c.add_argument("--outputs", required=True)
    c.add_argument("--out", default="results/indep"); c.add_argument("--tol", type=float, default=1e-3)
    a = ap.parse_args()
    (export if a.cmd == "export" else compare)(a)


if __name__ == "__main__":
    main()
