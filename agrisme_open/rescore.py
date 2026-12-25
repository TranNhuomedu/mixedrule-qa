"""Re-score prediction files with the current scorer (no model calls) and rebuild per_question.csv / summary.json.
  python -m agrisme_open.rescore results/mixedrule4c_qwen7b --bench benchmark/mixedrule_qa_v4.jsonl"""
import argparse
import csv
import json
import os
from collections import defaultdict

from .run_experiments import correctness


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--bench", default="benchmark/mixedrule_qa_v4.jsonl")
    a = ap.parse_args()
    items = {json.loads(l)["id"]: json.loads(l) for l in open(a.bench, encoding="utf-8")}
    for run in a.runs:
        rows, summary = [], {}
        for fn in sorted(os.listdir(run)):
            if not (fn.startswith("predictions_") and fn.endswith(".jsonl")):
                continue
            mode = fn[len("predictions_"):-len(".jsonl")]
            preds = [json.loads(l) for l in open(os.path.join(run, fn), encoding="utf-8")]
            agg, changed = defaultdict(list), 0
            for r in preds:
                m = r["metrics"]; it = items[m["id"]]
                new = correctness(r, it)
                changed += (new != m.get("correct")); m["correct"] = new
                rows.append(m)
                for k, v in m.items():
                    if k not in ("id", "mode", "evidence", "decision_type", "error") and v is not None:
                        agg[k].append(v)
            with open(os.path.join(run, fn), "w", encoding="utf-8") as f:
                for r in preds:
                    f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
            summary[mode] = {k: sum(v) / len(v) for k, v in agg.items() if v}
            print(f"{run} {mode}: {len(preds)} items, {changed} scores changed, correct={summary[mode].get('correct', 0):.3f}")
        if rows:
            fields = list(dict.fromkeys(k for r in rows for k in r.keys()))
            with open(os.path.join(run, "per_question.csv"), "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore"); w.writeheader(); w.writerows(rows)
            sp = os.path.join(run, "summary.json")
            old = json.load(open(sp, encoding="utf-8")) if os.path.exists(sp) else {}
            old["summary"] = {m: dict(old.get("summary", {}).get(m, {}), **s) for m, s in summary.items()}
            json.dump(old, open(sp, "w", encoding="utf-8"), indent=2)


if __name__ == "__main__":
    main()
