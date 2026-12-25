"""Evaluate rule extraction (passage -> Rule IR) and its downstream effect on MixedRule-QA (paper 2, RQ1/RQ2).

  LLM_BACKEND=hf LLM_MODEL=Qwen/Qwen2.5-7B-Instruct python -m agrisme_open.eval_rule_ir \
      --bench benchmark/mixedrule_qa.jsonl --db data/agriprice_eval.db --out results/rule_ir_qwen7b
  python -m agrisme_open.eval_rule_ir --oracle --out results/rule_ir_oracle      # sanity check of the scorer

For every distinct passage in the benchmark (a rule as written in the corpus, or a perturbed rewrite stored in the
item) the extractor is called once; the extracted IR is scored against the reference IR slot by slot
(metric, window.length, window.unit, reference.scope, operator, threshold.value, threshold.unit, aggregate_over)
and then executed with rules.answer_mixed on every item that uses that passage. Reported:
  ir_exact         share of passages whose IR matches on all scored slots
  slot_accuracy    per-slot accuracy
  e2e_accuracy     share of items whose verdict / count / number (within 1 %) equals the gold
  by_family, by_perturbation, by_lang breakdowns
  -> summary.json, extractions.jsonl, per_item.csv
"""
import argparse
import copy
import csv
import json
import os
import sqlite3
from collections import Counter, defaultdict

from .rules import answer_mixed, apply_question_scope, extract_rule, validate_rule

# aggregate_over is not scored: whether to count over markets is asked by the question, not stated in the passage
SLOTS = ["metric", "window.length", "window.unit", "reference.scope", "operator", "threshold.value", "threshold.unit"]


def get(d, path):
    cur = d
    for k in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(k)
    return cur


def norm(v):
    if isinstance(v, str):
        v = v.strip().lower()
        return {"months": "month", "quarters": "quarter", "years": "year", "none": None, "null": None, "": None}.get(v, v)
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


def corpus_passage(rule, doc_dir):
    """Line of the source document that contains the rule's first keyword."""
    p = os.path.join(doc_dir, rule.get("source", ""))
    if not os.path.exists(p):
        return None
    kw = [k.lower() for k in rule.get("passage_keywords", rule.get("keywords", []))]
    for line in open(p, encoding="utf-8"):
        if any(k in line.lower() for k in kw):
            return line.strip().lstrip("- ")
    return None


def gold_holds(item):
    if item.get("gold_holds") is not None:
        return item["gold_holds"]
    labels = (item.get("gold_ir") or {}).get("verdict_labels") or {}
    return str(item.get("gold_text")).lower() == str(labels.get("true", "")).lower()


def correct(item, res):
    """Compare the logic, not the wording: the boolean outcome for comparison rules (an extracted IR may name its
    verdicts differently), the count for count rules and the number (within 1 %) for formula rules."""
    out = res["result"]
    fam = item["family"]
    if out.get("error"):
        return False
    if fam == "formula":
        v = out.get("result")
        return isinstance(v, (int, float)) and bool(item["gold_value"]) and abs(v - item["gold_value"]) / abs(item["gold_value"]) <= 0.01
    if fam == "count":
        return out.get("verdict") == item["gold_value"]
    return out.get("holds") is not None and bool(out["holds"]) == gold_holds(item)


def score_slots(ir, gold_ir):
    return {s: (ir is not None and norm(get(ir, s)) == norm(get(gold_ir, s))) for s in SLOTS}


def run_items(conn, items, key):
    rows = []
    for it in items:
        ir, ok, err = it[key], False, None
        if ir is not None:
            try:
                res = answer_mixed(conn, apply_question_scope(ir, it["question"], it["slots"].get("market")), it["slots"])
                ok = correct(it, res)
                err = res["result"].get("error")
            except Exception as e:  # noqa: BLE001
                err = str(e)
        else:
            err = "no extraction"
        rows.append({"id": it["id"], "family": it["family"], "perturbation": it["perturbation"], "lang": it["lang"],
                     "rule_id": it["rule_id"], "correct": int(bool(ok)), "error": err or ""})
    return rows


def breakdown(rows):
    by = defaultdict(lambda: [0, 0])
    for r in rows:
        for g in ("family", "perturbation", "lang"):
            by[(g, str(r[g]))][0] += r["correct"]; by[(g, str(r[g]))][1] += 1
    out = {"e2e_accuracy": sum(r["correct"] for r in rows) / len(rows)}
    for g in ("family", "perturbation", "lang"):
        out["by_" + g] = {k: v[0] / v[1] for (gg, k), v in by.items() if gg == g}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bench", default="benchmark/mixedrule_qa.jsonl")
    ap.add_argument("--db", default="data/agriprice_eval.db")
    ap.add_argument("--rules", default="docs/rules.json")
    ap.add_argument("--docs", default="docs")
    ap.add_argument("--out", default="results/rule_ir")
    ap.add_argument("--oracle", action="store_true", help="use the reference IR as the extraction (scorer self-test)")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    items = [json.loads(l) for l in open(a.bench, encoding="utf-8")]
    if a.limit:
        items = items[:a.limit]
    ref_rules = json.load(open(a.rules, encoding="utf-8"))
    conn = sqlite3.connect(a.db)
    llm = None if a.oracle else __import__("agrisme_open.llm", fromlist=["get_llm"]).get_llm()

    # one extraction per distinct passage (a count question and a yes/no question on the same passage share it)
    groups = defaultdict(list)
    for it in items:
        passage = it.get("passage") or corpus_passage(ref_rules.get(it["rule_id"], {}), a.docs)
        # one extraction per distinct passage; a passage that states two reference rules (a formula and a threshold on
        # it, round 16) is extracted once per rule, so that each rule's items are scored against their own IR
        groups[(passage, it["rule_id"] if it.get("passage") is None else None)].append(it)
    extractions, hits_raw, hits_val, exact_raw, exact_val = [], Counter(), Counter(), 0, 0
    for (passage, _rid), its in groups.items():
        gold_ir = dict(its[0]["gold_ir"])   # aggregate_over is kept (round 16): a count passage is a count rule; it is not a scored field
        raws, fixes = [], []
        if a.oracle:
            ir = copy.deepcopy(gold_ir)
        elif passage is None:
            ir = None
        else:
            ir, raws = extract_rule(llm, passage, return_raw=True)
        ir_val, fixes = validate_rule(ir, passage) if ir else (ir, [])
        sr, sv = score_slots(ir, gold_ir), score_slots(ir_val, gold_ir)
        for k in SLOTS:
            hits_raw[k] += sr[k]; hits_val[k] += sv[k]
        exact_raw += all(sr.values()); exact_val += all(sv.values())
        extractions.append({"rule_id": its[0]["rule_id"], "n_items": len(its), "passage": passage, "raw_output": raws,
                            "extracted": ir, "validated": ir_val, "repairs": fixes, "gold": gold_ir,
                            "slots_ok": sr, "slots_ok_validated": sv, "exact": all(sr.values()), "exact_validated": all(sv.values())})
        for it in its:
            it["_ir"], it["_ir_val"] = copy.deepcopy(ir), copy.deepcopy(ir_val)
    with open(os.path.join(a.out, "extractions.jsonl"), "w", encoding="utf-8") as f:
        for e in extractions:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")

    rows_raw, rows_val = run_items(conn, items, "_ir"), run_items(conn, items, "_ir_val")
    with open(os.path.join(a.out, "per_item.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows_val[0].keys()) + ["correct_raw"]); w.writeheader()
        for rv, rr in zip(rows_val, rows_raw):
            w.writerow(dict(rv, correct_raw=rr["correct"]))
    n_pass = len(groups)
    summary = {"model": "oracle" if a.oracle else getattr(llm, "model", None), "n_items": len(items), "n_passages": n_pass,
               "extraction_failed": sum(1 for e in extractions if e["extracted"] is None),
               "raw": {"ir_exact": exact_raw / n_pass, "slot_accuracy": {k: hits_raw[k] / n_pass for k in SLOTS}, **breakdown(rows_raw)},
               "validated": {"ir_exact": exact_val / n_pass, "slot_accuracy": {k: hits_val[k] / n_pass for k in SLOTS},
                             "n_repairs": sum(len(e["repairs"]) for e in extractions), **breakdown(rows_val)}}
    json.dump(summary, open(os.path.join(a.out, "summary.json"), "w", encoding="utf-8"), indent=2)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
