"""Compare two (or more) LLM judges on the same answers, without human labels.

After re-judging with rejudge.py (e.g. --tag rejudged for Qwen2.5-7B, --tag granite for Granite-3.1-8B):
  python -m agrisme_open.judge_compare results/qwen7b_ft_v2 results/qwen3b results/qwen14b --judges rejudged granite --out results/judge_compare

-> judge_compare.json and judge_table.tex: mean faithfulness per run/configuration under each judge, the difference
   between judges, and per-answer agreement (Spearman correlation, agreement at threshold 0.5, Cohen's kappa).
"""
import argparse
import json
import os

MODES = ("llm_only", "text_rag", "sql_rag", "hybrid", "hybrid_norouter")
NAMES = {"llm_only": "LLM-only", "text_rag": "Text-only RAG", "sql_rag": "SQL-only RAG", "hybrid": "Hybrid (router)",
         "hybrid_norouter": "Hybrid w/o router"}


def scores(run, mode, tag):
    p = os.path.join(run, f"predictions_{mode}_{tag}.jsonl")
    if not os.path.exists(p):
        return None
    return [json.loads(l).get("metrics", {}).get(f"faithfulness_{tag}") for l in open(p, encoding="utf-8")]


def main():
    from scipy.stats import spearmanr
    from sklearn.metrics import cohen_kappa_score

    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--judges", nargs=2, default=["rejudged", "granite"], help="reference judge first, independent judge second")
    ap.add_argument("--labels", nargs=2, default=["Qwen2.5-7B", "Granite-3.1-8B"])
    ap.add_argument("--out", default="results/judge_compare")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    j1, j2 = a.judges
    rows, all1, all2 = [], [], []
    for run in a.runs:
        gen = json.load(open(os.path.join(run, "summary.json"), encoding="utf-8")).get("model", run)
        gen = os.path.basename(str(gen).rstrip("/\\")).replace("Qwen2.5-", "").replace("-Instruct", "")
        for mode in MODES:
            s1, s2 = scores(run, mode, j1), scores(run, mode, j2)
            if not s1 or not s2:
                continue
            pairs = [(x, y) for x, y in zip(s1, s2) if x is not None and y is not None]
            x, y = [p[0] for p in pairs], [p[1] for p in pairs]
            all1 += x; all2 += y
            rows.append({"run": run, "generator": gen, "mode": mode, "n": len(pairs),
                         "mean_" + j1: sum(x) / len(x), "mean_" + j2: sum(y) / len(y),
                         "diff": sum(x) / len(x) - sum(y) / len(y)})
            print(f"{gen:12s} {mode:16s} {j1}={rows[-1]['mean_' + j1]:.3f} {j2}={rows[-1]['mean_' + j2]:.3f} diff={rows[-1]['diff']:+.3f}")
    b1, b2 = [int(v >= 0.5) for v in all1], [int(v >= 0.5) for v in all2]
    overall = {"n_answers": len(all1),
               "spearman": float(spearmanr(all1, all2).statistic),
               "binary_agreement": sum(p == q for p, q in zip(b1, b2)) / len(b1),
               "cohen_kappa_binary": float(cohen_kappa_score(b1, b2)),
               "mean_" + j1: sum(all1) / len(all1), "mean_" + j2: sum(all2) / len(all2)}
    # self-judging bias check: difference on the rows whose generator IS the reference judge vs the other rows
    same = [r["diff"] for r in rows if a.labels[0].replace("Qwen2.5-", "") in r["generator"]]
    other = [r["diff"] for r in rows if a.labels[0].replace("Qwen2.5-", "") not in r["generator"]]
    overall["mean_diff_when_generator_is_judge"] = sum(same) / len(same) if same else None
    overall["mean_diff_other_generators"] = sum(other) / len(other) if other else None
    json.dump({"judges": {j1: a.labels[0], j2: a.labels[1]}, "rows": rows, "overall": overall},
              open(os.path.join(a.out, "judge_compare.json"), "w", encoding="utf-8"), indent=2)
    print(json.dumps(overall, indent=2))

    L = [r"\begin{table}[htbp]",
         r"\tbl{Faithfulness (\%) of the same answers scored by the reference judge (" + a.labels[0] + r", the same model as the 7B generator) and by an independent judge (" + a.labels[1] + r"). Overall agreement over " + str(len(all1)) +
         r" answers: Spearman $\rho$ = " + f"{overall['spearman']:.2f}" + r", agreement at 0.5 = " + f"{100*overall['binary_agreement']:.1f}" + r"\%, Cohen's $\kappa$ = " + f"{overall['cohen_kappa_binary']:.2f}" + r".}",
         r"{\resizebox{\textwidth}{!}{\begin{tabular}{@{}llccc@{}}", r"\toprule",
         r"Generator & Configuration & " + a.labels[0] + r" & " + a.labels[1] + r" & Difference \\", r"\midrule"]
    for r in rows:
        L.append(f"{r['generator']} & {NAMES[r['mode']]} & {100*r['mean_' + j1]:.1f} & {100*r['mean_' + j2]:.1f} & {100*r['diff']:+.1f} \\\\")
    L += [r"\bottomrule", r"\end{tabular}}}", r"\label{tab:judge}", r"\end{table}"]
    open(os.path.join(a.out, "judge_table.tex"), "w", encoding="utf-8").write("\n".join(L))
    print("wrote", os.path.join(a.out, "judge_table.tex"))


if __name__ == "__main__":
    main()
