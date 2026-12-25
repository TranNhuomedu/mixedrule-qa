"""Per-family accuracy table for MixedRule-QA runs, with the majority-class baseline, as text and LaTeX.
  python -m agrisme_open.summarize_mixedrule results/mixedrule3_qwen7b results/mixedrule3_qwen7b_llmrule \
         results/mixedrule3_qwen7b_rawevidence --out results/mixedrule3_table"""
import argparse
import csv
import json
import os
from collections import Counter, defaultdict

FAMS = ["subject_compare", "count", "pct_change", "formula"]
FNAME = {"subject_compare": "Compare", "count": "Count", "pct_change": "Change", "formula": "Formula"}


def majority(items):
    out = {}
    for f in FAMS:
        its = [i for i in items if i["family"] == f]
        if not its:
            continue
        if f == "formula":
            out[f] = 0.0
        elif f == "count":
            out[f] = Counter(i["gold_value"] for i in its).most_common(1)[0][1] / len(its)
        else:
            out[f] = Counter(i["gold_holds"] for i in its).most_common(1)[0][1] / len(its)
    n = len(items)
    out["all"] = sum(out[f] * sum(1 for i in items if i["family"] == f) for f in out) / n
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--bench", default="benchmark/mixedrule_qa.jsonl")
    ap.add_argument("--out", default="results/mixedrule_table")
    a = ap.parse_args()
    items = {json.loads(l)["id"]: json.loads(l) for l in open(a.bench, encoding="utf-8")}
    rows = [("Majority class", majority(list(items.values())), None)]
    for run in a.runs:
        by = defaultdict(lambda: defaultdict(lambda: [0, 0]))
        pq = os.path.join(run, "per_question.csv")
        if not os.path.exists(pq):
            print("skipped (no per_question.csv):", run)
            continue
        for r in csv.DictReader(open(pq, encoding="utf-8")):
            it = items.get(r["id"])
            if not it or r["correct"] == "":
                continue
            c = float(r["correct"])
            for g in (it["family"], "all", "orig" if not it["perturbation"] else "pert"):
                by[r["mode"]][g][0] += c; by[r["mode"]][g][1] += 1
        for mode, d in by.items():
            name = os.path.basename(os.path.normpath(run))
            rows.append((f"{name}:{mode}", {g: v[0] / v[1] for g, v in d.items()}, d["all"][1]))
    os.makedirs(a.out, exist_ok=True)
    cols = FAMS + ["orig", "pert", "all"]
    lines = ["config".ljust(48) + "".join(c[:8].rjust(9) for c in cols)]
    for name, d, _ in rows:
        lines.append(name.ljust(48) + "".join((f"{100*d[c]:.1f}" if c in d else "-").rjust(9) for c in cols))
    print("\n".join(lines))
    open(os.path.join(a.out, "table.txt"), "w", encoding="utf-8").write("\n".join(lines))
    L = [r"\begin{table}[htbp]", r"\tbl{Accuracy (\%) on MixedRule-QA by rule family; Orig./Pert. = rule as in the corpus / rewritten rule.}",
         r"{\resizebox{\textwidth}{!}{\begin{tabular}{@{}l" + "c" * len(cols) + r"@{}}", r"\toprule",
         "Configuration & " + " & ".join([FNAME[f] for f in FAMS] + ["Orig.", "Pert.", "All"]) + r" \\", r"\midrule"]
    for name, d, _ in rows:
        L.append(name.replace("_", r"\_") + " & " + " & ".join(f"{100*d[c]:.1f}" if c in d else "--" for c in cols) + r" \\")
    L += [r"\bottomrule", r"\end{tabular}}}", r"\label{tab:mixedrule}", r"\end{table}"]
    open(os.path.join(a.out, "table.tex"), "w", encoding="utf-8").write("\n".join(L))


if __name__ == "__main__":
    main()
