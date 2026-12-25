"""Re-score faithfulness/relevancy of existing prediction files with ONE fixed judge model.

The judge must not change with the generator, and should ideally not be the generator itself. Run all
experiments, then re-judge every results directory with the same judge, once per judge you want to report:

  set LLM_BACKEND=hf
  set LLM_MODEL=Qwen/Qwen2.5-7B-Instruct
  python -m agrisme_open.rejudge results/qwen3b results/qwen7b_ft_v2 results/qwen14b                  # tag "rejudged"
  set LLM_MODEL=ibm-granite/granite-3.1-8b-instruct
  python -m agrisme_open.rejudge results/qwen3b results/qwen7b_ft_v2 results/qwen14b --tag granite    # independent judge

Writes <dir>/summary_<tag>.json and <dir>/predictions_<mode>_<tag>.jsonl (per-question scores stored under
metrics.faithfulness_<tag> / metrics.relevancy_<tag>). Correctness, SQL, doc-hit, latency and token numbers are
copied unchanged from the original summary.json.
"""
import argparse
import json
import os
from collections import defaultdict

from .llm import get_llm, parse_json
from .prompts import JUDGE_SYSTEM

MODES = ("llm_only", "text_rag", "sql_rag", "hybrid", "hybrid_norouter")


def judge(llm, res):
    ev = "\n".join(res.get("evidence") or ["(none)"])
    raw = llm.chat(JUDGE_SYSTEM, f"QUESTION: {res['question']}\nEVIDENCE:\n{ev}\nANSWER: {res.get('answer')}", max_tokens=200)
    j = parse_json(raw)
    try:
        return min(max(float(j.get("faithfulness", 0)), 0.0), 1.0), min(max(float(j.get("relevancy", 0)), 0.0), 1.0), True
    except (TypeError, ValueError):
        return 0.0, 0.0, False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dirs", nargs="+")
    ap.add_argument("--tag", default="rejudged", help="name of this judge; used in output file names")
    ap.add_argument("--modes", nargs="*", default=list(MODES))
    a = ap.parse_args()
    llm = get_llm()
    for d in a.dirs:
        summ_path = os.path.join(d, "summary.json")
        if not os.path.exists(summ_path):
            print("skip", d, "(no summary.json)")
            continue
        summ = json.load(open(summ_path, encoding="utf-8"))
        for mode in a.modes:
            pf = os.path.join(d, f"predictions_{mode}.jsonl")
            if not os.path.exists(pf):
                continue
            agg, n_valid, out = defaultdict(list), 0, []
            for line in open(pf, encoding="utf-8"):
                res = json.loads(line)
                f, r, ok = judge(llm, res)
                n_valid += ok
                agg["faithfulness"].append(f)
                agg["relevancy"].append(r)
                res.setdefault("metrics", {})[f"faithfulness_{a.tag}"] = f
                res["metrics"][f"relevancy_{a.tag}"] = r
                res["metrics"][f"judge_valid_{a.tag}"] = ok
                out.append(res)
            with open(pf.replace(".jsonl", f"_{a.tag}.jsonl"), "w", encoding="utf-8") as fp:
                for res in out:
                    fp.write(json.dumps(res, ensure_ascii=False, default=str) + "\n")
            s = summ["summary"].setdefault(mode, {})
            s["faithfulness"] = sum(agg["faithfulness"]) / len(out)
            s["relevancy"] = sum(agg["relevancy"]) / len(out)
            s["judge_valid_json_rate"] = n_valid / len(out)
            print(f"{d} {mode:16s} faithfulness={s['faithfulness']:.3f} relevancy={s['relevancy']:.3f} valid_json={n_valid}/{len(out)}")
        summ["judge_model"] = llm.model
        json.dump(summ, open(os.path.join(d, f"summary_{a.tag}.json"), "w", encoding="utf-8"), indent=2)


if __name__ == "__main__":
    main()
