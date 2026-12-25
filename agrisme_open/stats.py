"""Statistics over several runs of MixedRule-QA (paper 2, revision): mean +/- SD over seeds, bootstrap confidence
intervals over items, and paired McNemar tests against a reference configuration.

  python -m agrisme_open.stats --bench benchmark/mixedrule_qa_v4.jsonl \
      --runs results/mixedrule4_seed1 results/mixedrule4_seed2 results/mixedrule4_seed3 \
      --greedy results/mixedrule4_qwen7b results/mixedrule4_baselines \
      --ref hybrid_rules --out results/mixedrule4_stats

A configuration is (run directory name with the trailing seed suffix removed, mode); directories that differ only by the
seed suffix (_seed1, _seed2, ... or _s1, _s2, ...) are treated as repetitions of the same configuration.
--greedy runs are single (greedy decoding) runs: they get a bootstrap CI and a McNemar test but no SD.
Outputs: stats.json, table.txt, table.tex
"""
import argparse
import csv
import json
import math
import os
import random
import re
from collections import defaultdict

FAMS = ["subject_compare", "count", "pct_change", "formula"]
FNAME = {"subject_compare": "Compare", "count": "Count", "pct_change": "Change", "formula": "Formula"}
NAMES = {"llm_only": "LLM-only", "hybrid": "Hybrid RAG", "hybrid_rules": "Hybrid + rules", "hybrid_passage": "Hybrid RAG + passage",
         "react": "ReAct agent", "pot": "Program-of-Thought", "t2sql_decomp": "Decomposed text-to-SQL"}


def strip_seed(name):
    return re.sub(r"(?:^|[_-])(?:seed|s)\d+$", "", name)


def load_run(run):
    """-> {mode: {item_id: correct}} for one run directory."""
    out = defaultdict(dict)
    pq = os.path.join(run, "per_question.csv")
    if not os.path.exists(pq):
        print("skipped (no per_question.csv):", run)
        return out
    for r in csv.DictReader(open(pq, encoding="utf-8")):
        if r.get("correct", "") != "":
            out[r["mode"]][r["id"]] = float(r["correct"])
    return out


def mean(xs):
    return sum(xs) / len(xs) if xs else float("nan")


def sd(xs):
    return math.sqrt(sum((x - mean(xs)) ** 2 for x in xs) / (len(xs) - 1)) if len(xs) > 1 else float("nan")


def bootstrap_ci(per_item, n=2000, seed=0):
    """95 % percentile bootstrap CI of the mean accuracy, resampling items (per_item: list of per-item accuracies)."""
    rng = random.Random(seed)
    k = len(per_item)
    ms = sorted(mean([per_item[rng.randrange(k)] for _ in range(k)]) for _ in range(n))
    return ms[int(0.025 * n)], ms[int(0.975 * n)]


def mcnemar(a, b):
    """Exact McNemar test on paired binary outcomes a (config) and b (reference) over items: returns (n_a_only, n_b_only, p)."""
    x = sum(1 for i in a if a[i] >= 0.5 and b[i] < 0.5)   # config right, reference wrong
    y = sum(1 for i in a if a[i] < 0.5 and b[i] >= 0.5)   # reference right, config wrong
    n = x + y
    if n == 0:
        return x, y, 1.0
    k = min(x, y)
    p = 2 * sum(math.comb(n, j) for j in range(k + 1)) / 2 ** n
    return x, y, min(1.0, p)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bench", default="benchmark/mixedrule_qa_v4.jsonl")
    ap.add_argument("--runs", nargs="*", default=[], help="multi-seed run directories (same configuration = same name without seed suffix)")
    ap.add_argument("--greedy", nargs="*", default=[], help="single greedy-decoding run directories")
    ap.add_argument("--ref", default="hybrid_rules", help="reference mode for the McNemar tests (matched by mode name)")
    ap.add_argument("--out", default="results/mixedrule_stats")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    items = {json.loads(l)["id"]: json.loads(l) for l in open(a.bench, encoding="utf-8")}

    # configs[(group, mode)] = list of {item: correct} (one per seed)
    configs = defaultdict(list)
    for run in a.runs:
        g = strip_seed(os.path.basename(os.path.normpath(run)))
        for mode, d in load_run(run).items():
            configs[(g, mode)].append(d)
    greedy = {}
    for run in a.greedy:
        g = os.path.basename(os.path.normpath(run))
        for mode, d in load_run(run).items():
            greedy[(g, mode)] = d

    def summarise(reps, seeded):
        ids = sorted(set.intersection(*[set(r) for r in reps]))
        per_item = {i: mean([r[i] for r in reps]) for i in ids}          # seed-averaged accuracy per item
        accs = [mean([r[i] for i in ids]) for r in reps]
        lo, hi = bootstrap_ci([per_item[i] for i in ids])
        row = {"n_items": len(ids), "n_seeds": len(reps), "mean": mean(accs), "sd": sd(accs) if seeded else None, "ci95": [lo, hi],
               "by_family": {}, "per_item": per_item}
        for f in FAMS:
            fi = [i for i in ids if items.get(i, {}).get("family") == f]
            if fi:
                fa = [mean([r[i] for i in fi]) for r in reps]
                row["by_family"][f] = {"mean": mean(fa), "sd": sd(fa) if seeded else None}
        return row

    results = {}
    for (g, mode), reps in configs.items():
        results[f"{g}:{mode}"] = dict(summarise(reps, True), group=g, mode=mode, decoding="sampled")
    for (g, mode), d in greedy.items():
        results[f"{g}:{mode}"] = dict(summarise([d], False), group=g, mode=mode, decoding="greedy")

    # McNemar against the reference mode (same decoding family when available, else any run of the reference mode)
    for key, r in results.items():
        ref = next((v for k, v in results.items() if v["mode"] == a.ref and v["decoding"] == r["decoding"] and k != key), None) \
            or next((v for k, v in results.items() if v["mode"] == a.ref and k != key), None)
        if ref is None:
            continue
        ids = [i for i in r["per_item"] if i in ref["per_item"]]
        x, y, p = mcnemar({i: r["per_item"][i] for i in ids}, {i: ref["per_item"][i] for i in ids})
        r["mcnemar_vs_ref"] = {"ref": a.ref, "config_only": x, "ref_only": y, "p": p}

    # tables
    def fmt(m, s):
        return f"{100*m:.1f}" + (f" ± {100*s:.1f}" if s is not None and not math.isnan(s) else "")
    lines = ["configuration".ljust(44) + "seeds".rjust(6) + "".join(FNAME[f].rjust(14) for f in FAMS) + "All".rjust(14) + "95% CI".rjust(16) + "McNemar p".rjust(12)]
    L = [r"\begin{table}[t]", r"\caption{Accuracy (\%) on \textsc{MixedRule-QA}: mean $\pm$ SD over seeds (sampling, temperature 0.7) or a single greedy run; "
         r"95\% bootstrap CI over items; McNemar test against " + NAMES.get(a.ref, a.ref) + r".}\label{tab:stats}",
         r"\setlength{\tabcolsep}{3pt}", r"\footnotesize\begin{tabular}{@{}lc" + "c" * len(FAMS) + r"ccc@{}}", r"\toprule",
         "Configuration & Seeds & " + " & ".join(FNAME[f] for f in FAMS) + r" & All & 95\% CI & $p$ \\", r"\midrule"]
    for key, r in sorted(results.items(), key=lambda kv: (kv[1]["decoding"], -kv[1]["mean"])):
        name = NAMES.get(r["mode"], r["mode"]) + ("" if r["group"] in ("", None) else f" [{r['group']}]")
        fam = [fmt(r["by_family"][f]["mean"], r["by_family"][f]["sd"]) if f in r["by_family"] else "-" for f in FAMS]
        ci = f"[{100*r['ci95'][0]:.1f}, {100*r['ci95'][1]:.1f}]"
        p = r.get("mcnemar_vs_ref", {}).get("p")
        ps = "-" if p is None else "<0.001" if p < 0.001 else f"{p:.3f}"
        lines.append(name[:44].ljust(44) + str(r["n_seeds"]).rjust(6) + "".join(x.rjust(14) for x in fam) + fmt(r["mean"], r["sd"]).rjust(14) + ci.rjust(16) + ps.rjust(12))
        pm = lambda x: x.replace("±", r"$\pm$")
        L.append(name.replace("_", r"\_") + f" & {r['n_seeds']} & " + " & ".join(pm(x) for x in fam) + " & " + pm(fmt(r["mean"], r["sd"])) + f" & {ci} & {ps}" + r" \\")
    L += [r"\botrule", r"\end{tabular}", r"\end{table}"]
    print("\n".join(lines))
    open(os.path.join(a.out, "table.txt"), "w", encoding="utf-8").write("\n".join(lines))
    open(os.path.join(a.out, "table.tex"), "w", encoding="utf-8").write("\n".join(L))
    slim = {k: {kk: vv for kk, vv in v.items() if kk != "per_item"} for k, v in results.items()}
    json.dump(slim, open(os.path.join(a.out, "stats.json"), "w", encoding="utf-8"), indent=2)


if __name__ == "__main__":
    main()
