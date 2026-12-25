"""A sheet for the independent author to confirm, by hand, that the module applied their rules as they meant them
(revision 2). Draws N items at random from a prediction file of Hybrid + rules, and writes question, the rule passage,
every computed quantity with its value, the computed verdict/number and the system's answer, with two empty columns
(agree: yes/no; note). No source code is needed to fill it in.

  python -m agrisme_open.make_verification_sheet --pred results/human_qwen7b_direct/predictions_hybrid_rules.jsonl \
      --bench benchmark/mixedrule_human.jsonl --n 20 --out results/human_verification_sheet.csv
"""
import argparse
import csv
import json
import random


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pred", required=True)
    ap.add_argument("--bench", required=True)
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--out", required=True)
    ap.add_argument("--rules", default=None, help="rules.json of the corpus: the governing passage is located by its keywords (round 16)")
    ap.add_argument("--docs", default=None, help="corpus folder, used with --rules")
    a = ap.parse_args()
    ref_rules, doc_text = {}, ""
    if a.rules and a.docs:
        import os
        ref_rules = json.load(open(a.rules, encoding="utf-8"))
        doc_text = "\n".join(open(os.path.join(a.docs, fn), encoding="utf-8").read() for fn in sorted(os.listdir(a.docs)) if fn.endswith(".md"))

    def governing_passage(rule_id):
        """The paragraph of the corpus that carries the most keywords of the reference rule (the passage the rule table
        selects), so that the author checks the system against the rule they wrote and not the top retrieved chunk."""
        kws = [k.lower() for k in (ref_rules.get(rule_id) or {}).get("keywords", [])]
        best, best_n = "", 0
        for para in doc_text.split("\n"):
            n = sum(1 for k in kws if k in para.lower())
            if n > best_n:
                best, best_n = para.strip("- ").strip(), n
        return best
    bench = {}
    for l in open(a.bench, encoding="utf-8"):
        it = json.loads(l); bench[it["id"]] = it
    # predictions are matched by item id (a question text can occur twice in a benchmark)
    preds = [p for p in (json.loads(l) for l in open(a.pred, encoding="utf-8")) if p.get("rule") and (p.get("metrics") or {}).get("id") in bench]
    rng = random.Random(a.seed)
    # stratified: about equal numbers per rule
    by_rule = {}
    for p in preds:
        by_rule.setdefault(bench[p["metrics"]["id"]]["rule_id"], []).append(p)
    picks = []
    rules = sorted(by_rule)
    while len(picks) < a.n and any(by_rule.values()):
        for r in rules:
            if by_rule[r] and len(picks) < a.n:
                picks.append(by_rule[r].pop(rng.randrange(len(by_rule[r]))))
    with open(a.out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["id", "rule", "rule selected by the system", "question", "governing rule passage", "computed quantities (name = value; window, reference month)", "computed result", "system answer", "agree? (yes/no)", "note"])
        for p in picks:
            it = bench[p["metrics"]["id"]]; r = p["rule"]
            # each quantity with its value and the window it was computed over (the author asked for the time window)
            qs = "; ".join(f"{q.get('name')} = {q.get('value')} [{q.get('description', '')}]" for q in r.get("quantities") or [] if not isinstance(q.get("value"), dict))
            res = r.get("result") or {}
            out = res.get("verdict") if res.get("verdict") is not None else res.get("result")
            passage = governing_passage(it["rule_id"]) if ref_rules else ""
            if not passage:
                passage = next((e.split("] ", 1)[-1] for e in p.get("evidence") or [] if e.startswith("[DOC:") and "human_policy" in e), "")
            det = r.get("detection") or {}
            selected = det.get("ref_rule_id") or str(r.get("rule_id") or "").replace("llm:", "")
            w.writerow([it["id"], it["rule_id"], selected, p["question"], passage[:500], qs, out, str(p.get("answer"))[:300], "", ""])
    print(f"wrote {len(picks)} rows to {a.out}")


if __name__ == "__main__":
    main()
