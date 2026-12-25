"""Cluster-level statistics for MixedRule-QA (paper 2, revision 2).

Items of the benchmark are not independent: they are instantiated from a handful of distinct rule passages. This script
treats the PASSAGE as the sampling unit. For every configuration it reports (i) the mean accuracy, (ii) a 95% cluster
bootstrap CI (passages resampled with replacement, 2000 draws, seed-averaged per-item accuracy), and (iii) a paired
comparison with a reference configuration at passage level: the number of passages on which the reference is more
accurate, less accurate, or equal, with the exact two-sided sign test.

  python -m agrisme_open.cluster_stats --bench benchmark/mixedrule_qa_v4.jsonl --runs results/mixedrule4_seed1 \
      results/mixedrule4_seed2 results/mixedrule4_seed3 --ref hybrid_rules --out results/cluster_stats_vnm
"""
import argparse
import collections
import csv
import json
import math
import os
import random


def cluster_key(item):
    """Rewritten items cluster by their rewritten passage; original-rule items by the rule's passage (the count
    variant of a rule shares the passage of the compare variant)."""
    if item.get("passage"):
        return item["passage"]
    rid = (item.get("rule_id") or "").replace("count_", "")
    return "ORIG:" + rid.rstrip("s")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bench", required=True)
    ap.add_argument("--runs", nargs="+", required=True, help="result folders (one per seed) with per_question.csv")
    ap.add_argument("--ref", default="hybrid_rules")
    ap.add_argument("--n_boot", type=int, default=2000)
    ap.add_argument("--out", default="results/cluster_stats")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    bench = {}
    for l in open(a.bench, encoding="utf-8"):
        it = json.loads(l); bench[it["id"]] = it
    acc = collections.defaultdict(dict)
    for k, run in enumerate(a.runs):
        for r in csv.DictReader(open(os.path.join(run, "per_question.csv"), encoding="utf-8")):
            acc[(r["mode"], k)][r["id"]] = float(r["correct"])
    modes = sorted({m for m, _ in acc}); nseed = len(a.runs)
    clusters = collections.defaultdict(list)
    for i, it in bench.items():
        clusters[cluster_key(it)].append(i)
    cl = list(clusters.values()); ids = sorted(bench)
    rng = random.Random(0)

    def mean_acc(mode, items):
        vals = [acc[(mode, s)].get(i) for s in range(nseed) for i in items]
        vals = [v for v in vals if v is not None]
        return sum(vals) / len(vals) if vals else float("nan")

    rows = []
    for m in modes:
        boots = []
        for _ in range(a.n_boot):
            samp = [cl[rng.randrange(len(cl))] for _ in cl]
            boots.append(mean_acc(m, [i for c in samp for i in c]))
        boots.sort(); lo, hi = boots[int(0.025 * a.n_boot)], boots[int(0.975 * a.n_boot)]
        w = l = t = 0
        for c in cl:
            x, y = mean_acc(a.ref, c), mean_acc(m, c)
            if x > y: w += 1
            elif y > x: l += 1
            else: t += 1
        n = w + l
        p = min(1.0, 2 * sum(math.comb(n, k) for k in range(0, min(w, l) + 1)) / 2 ** n) if n else 1.0
        rows.append({"mode": m, "mean": mean_acc(m, ids), "cluster_ci_lo": lo, "cluster_ci_hi": hi,
                     "passages_ref_better": w, "passages_cfg_better": l, "passages_tie": t, "sign_test_p": p})
    json.dump({"n_clusters": len(cl), "cluster_sizes": sorted((len(c) for c in cl), reverse=True), "ref": a.ref,
               "n_seeds": nseed, "rows": rows}, open(os.path.join(a.out, "cluster_stats.json"), "w"), indent=2)
    print(f"{len(cl)} clusters (passages); seeds {nseed}; reference {a.ref}")
    print(f"{'configuration':22s} {'mean':>6s} {'cluster 95% CI':>16s}  ref>cfg/cfg>ref/tie  sign-test p")
    for r in rows:
        print(f"{r['mode']:22s} {100*r['mean']:6.1f} [{100*r['cluster_ci_lo']:5.1f}, {100*r['cluster_ci_hi']:5.1f}]"
              f"   {r['passages_ref_better']:2d}/{r['passages_cfg_better']:2d}/{r['passages_tie']:2d}       {r['sign_test_p']:.1e}")


if __name__ == "__main__":
    main()
