"""Re-score every result folder with the current scorer (round 16: strict count rule), choosing the benchmark file from
the folder name. No model calls; per_question.csv and summary.json are rewritten in place, the prediction files are
not changed. Folders of out-of-template runs are left alone (their scorer did not change).

  python -m agrisme_open.rescore_all --results results
"""
import argparse
import os
import subprocess
import sys

PREFIX_TO_BENCH = [  # first match wins
    ("mixedrule4_test", "benchmark/mixedrule_qa_v4_test.jsonl"),
    ("mixedrule4", "benchmark/mixedrule_qa_v4.jsonl"),
    ("ken_test", "benchmark/mixedrule_qa_ken_v2_test.jsonl"),
    ("ken_", "benchmark/mixedrule_qa_ken_v2.jsonl"),
    ("ext_", "benchmark/mixedrule_ext_vnm.jsonl"),
    ("vi_", "benchmark/mixedrule_vi.jsonl"),
    ("human2_", "benchmark/balanced_human2.jsonl"),
    ("human_", "benchmark/mixedrule_human.jsonl"),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default="results")
    ap.add_argument("--collect", default="results/rescored_summaries.json", help="one JSON with every re-scored summary (folders keep their own files)")
    a = ap.parse_args()
    done, skipped, collected = [], [], {}
    for d in sorted(os.listdir(a.results)):
        run = os.path.join(a.results, d)
        if not os.path.isdir(run) or not any(f.startswith("predictions_") for f in os.listdir(run)):
            continue
        if d.startswith("oot") or "stats" in d or d.startswith("rule_ir") or d.startswith("oracle"):
            continue
        bench = next((b for p, b in PREFIX_TO_BENCH if d.startswith(p)), None)
        if bench is None or not os.path.exists(bench):
            skipped.append((d, bench)); continue
        r = subprocess.run([sys.executable, "-m", "agrisme_open.rescore", run, "--bench", bench], check=False, capture_output=True, text=True)
        print(r.stdout.strip()); sys.stdout.flush()
        done.append(d)
        sp = os.path.join(run, "summary.json")
        if os.path.exists(sp):
            import json
            collected[d] = {"bench": bench, "summary": json.load(open(sp, encoding="utf-8")).get("summary")}
    if a.collect:
        import json
        json.dump(collected, open(a.collect, "w", encoding="utf-8"), indent=1)
    print(f"re-scored {len(done)} folders; skipped {len(skipped)}: {skipped}; summaries in {a.collect}")


if __name__ == "__main__":
    main()
