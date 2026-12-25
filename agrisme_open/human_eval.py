"""Human evaluation of faithfulness, used to validate the LLM judges.

Step 1 - export a blind annotation sheet (order shuffled, configuration hidden):
  python -m agrisme_open.human_eval export results/qwen7b_ft_v2 --modes hybrid llm_only --out results/human_eval

  -> results/human_eval/sheet.csv       (open in Excel; two annotators fill columns faithful_A and faithful_B)
     results/human_eval/key.json        (hidden mapping item -> configuration; do not open while annotating)
     results/human_eval/GUIDELINES.txt  (labelling rules)

Step 2 - score (after both columns are filled):
  python -m agrisme_open.human_eval score results/human_eval --run results/qwen7b_ft_v2 --judges original rejudged granite

  -> results/human_eval/agreement.json and agreement_table.tex
     inter-annotator agreement (weighted Cohen's kappa), and for every judge: Spearman/Pearson correlation with the
     mean human score, binary agreement and Cohen's kappa at threshold 0.5, and the mean score per configuration.
Judge names: "original" = the score stored when the experiment ran (metrics.faithfulness); any other name = a
re-judging tag produced by rejudge.py --tag <name> (metrics.faithfulness_<name>).
"""
import argparse
import csv
import json
import os
import random

GUIDELINES = """FAITHFULNESS ANNOTATION GUIDELINES

For each row, read the QUESTION, the EVIDENCE the system retrieved, and the ANSWER. Judge ONLY whether the answer's
claims are supported by the evidence shown - not whether the answer is correct in the real world and not whether it
is complete.

  1    every factual claim in the answer (numbers, names, rules, verdicts) is stated in or directly computable from
       the evidence; an explicit "the evidence is insufficient" also counts as 1 when the evidence is indeed insufficient
  0.5  the main claim is supported, but at least one secondary claim is not (e.g. an extra number or an unsupported
       yes/no verdict added to a supported figure)
  0    the main claim (the key number, rule or verdict) is not supported by the evidence, or contradicts it

Rules:
  - Rounding of numbers (e.g. 7,488 vs 7488.3) is acceptable.
  - When the evidence is "(none)", any factual claim is unsupported (score 0) unless the answer declines to answer (1).
  - Do not discuss rows with the other annotator until both columns are complete.
  - Use the notes column for anything unclear.
Fill faithful_A (annotator A) or faithful_B (annotator B) with 1, 0.5 or 0. Save as CSV (UTF-8).
"""


def load_jsonl(p):
    return [json.loads(l) for l in open(p, encoding="utf-8")]


def export(a):
    os.makedirs(a.out, exist_ok=True)
    rows, key = [], {}
    for mode in a.modes:
        for i, res in enumerate(load_jsonl(os.path.join(a.run, f"predictions_{mode}.jsonl"))):
            rows.append((mode, i, res))
    random.Random(a.seed).shuffle(rows)
    with open(os.path.join(a.out, "sheet.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["item", "question", "evidence", "answer", "faithful_A", "faithful_B", "notes"])
        for n, (mode, i, res) in enumerate(rows, 1):
            item = f"H{n:03d}"
            key[item] = {"mode": mode, "index": i, "id": res.get("metrics", {}).get("id")}
            ev = "\n\n".join(res.get("evidence") or ["(none)"])
            w.writerow([item, res["question"], ev, res.get("answer") or "", "", "", ""])
    json.dump({"run": a.run, "items": key}, open(os.path.join(a.out, "key.json"), "w", encoding="utf-8"), indent=1)
    open(os.path.join(a.out, "GUIDELINES.txt"), "w", encoding="utf-8").write(GUIDELINES)
    print(f"wrote {len(rows)} items to {a.out}/sheet.csv (modes: {', '.join(a.modes)})")


def _num(x):
    try:
        return float(str(x).replace(",", ".").strip())
    except ValueError:
        return None


def score(a):
    from scipy.stats import pearsonr, spearmanr
    from sklearn.metrics import cohen_kappa_score

    key = json.load(open(os.path.join(a.dir, "key.json"), encoding="utf-8"))["items"]
    run = a.run or json.load(open(os.path.join(a.dir, "key.json"), encoding="utf-8"))["run"]
    human = {}
    for r in csv.DictReader(open(os.path.join(a.dir, "sheet.csv"), encoding="utf-8-sig")):
        A, B = _num(r.get("faithful_A", "")), _num(r.get("faithful_B", ""))
        if A is None and B is None:
            continue
        human[r["item"]] = (A, B)
    if not human:
        raise SystemExit("no annotations found in sheet.csv")
    both = [(A, B) for A, B in human.values() if A is not None and B is not None]
    result = {"n_items": len(human), "n_double_annotated": len(both)}
    if both:
        la = [str(A) for A, _ in both]; lb = [str(B) for _, B in both]
        result["inter_annotator"] = {
            "raw_agreement": sum(x == y for x, y in zip(la, lb)) / len(both),
            "cohen_kappa_weighted": float(cohen_kappa_score([int(round(2 * A)) for A, _ in both],
                                                            [int(round(2 * B)) for _, B in both],
                                                            weights="linear", labels=[0, 1, 2]))}
    hmean = {it: (sum(v for v in ab if v is not None) / sum(v is not None for v in ab)) for it, ab in human.items()}

    cache = {}

    def judge_score(mode, idx, j):
        path = os.path.join(run, f"predictions_{mode}.jsonl" if j == "original" else f"predictions_{mode}_{j}.jsonl")
        if path not in cache:
            cache[path] = load_jsonl(path) if os.path.exists(path) else None
        rows = cache[path]
        if rows is None:
            return None
        m = rows[idx].get("metrics", {})
        return m.get("faithfulness" if j == "original" else f"faithfulness_{j}")

    items = sorted(hmean)
    result["human_mean_by_mode"] = {}
    for mode in sorted({key[i]["mode"] for i in items}):
        v = [hmean[i] for i in items if key[i]["mode"] == mode]
        result["human_mean_by_mode"][mode] = sum(v) / len(v)
    result["judges"] = {}
    for j in a.judges:
        pairs = [(hmean[i], judge_score(key[i]["mode"], key[i]["index"], j)) for i in items]
        pairs = [(h, s) for h, s in pairs if s is not None]
        if len(pairs) < 3:
            print(f"judge {j}: not enough scores found, skipped")
            continue
        h, s = [p[0] for p in pairs], [p[1] for p in pairs]
        hb, sb = [int(x >= 0.5) for x in h], [int(x >= 0.5) for x in s]
        by_mode = {}
        for mode in result["human_mean_by_mode"]:
            v = [judge_score(key[i]["mode"], key[i]["index"], j) for i in items if key[i]["mode"] == mode]
            v = [x for x in v if x is not None]
            if v:
                by_mode[mode] = sum(v) / len(v)
        result["judges"][j] = {
            "n": len(pairs),
            "spearman": float(spearmanr(h, s).statistic) if len(set(s)) > 1 else None,
            "pearson": float(pearsonr(h, s).statistic) if len(set(s)) > 1 else None,
            "binary_agreement": sum(x == y for x, y in zip(hb, sb)) / len(pairs),
            "cohen_kappa_binary": float(cohen_kappa_score(hb, sb)) if len(set(hb + sb)) > 1 else None,
            "mean_by_mode": by_mode}
    json.dump(result, open(os.path.join(a.dir, "agreement.json"), "w", encoding="utf-8"), indent=2)
    print(json.dumps(result, indent=2))

    f = lambda x, p=2: "--" if x is None else f"{x:.{p}f}"
    L = [r"\begin{table}[htbp]",
         r"\tbl{Validation of the LLM judges against human faithfulness labels (" + str(result["n_items"]) + r" answers, blind, shuffled).}",
         r"{\footnotesize\begin{tabular}{@{}lccccc@{}}", r"\toprule",
         r"Judge & Spearman $\rho$ & Pearson $r$ & Binary agr.\ (\%) & Cohen's $\kappa$ & " +
         " & ".join("Mean (" + m.replace("_", r"\_") + ")" for m in result["human_mean_by_mode"]) + r" \\", r"\midrule"]
    L[2] = r"{\resizebox{\textwidth}{!}{\begin{tabular}{@{}l" + "c" * (4 + len(result["human_mean_by_mode"])) + r"@{}}"
    L.append("Human (mean of A, B) & -- & -- & -- & -- & " +
             " & ".join(f(v) for v in result["human_mean_by_mode"].values()) + r" \\")
    for j, r in result["judges"].items():
        L.append(f"{j.replace('_', chr(92) + '_')} & {f(r['spearman'])} & {f(r['pearson'])} & {100*r['binary_agreement']:.1f} & {f(r['cohen_kappa_binary'])} & " +
                 " & ".join(f(r["mean_by_mode"].get(m)) for m in result["human_mean_by_mode"]) + r" \\")
    L += [r"\bottomrule", r"\end{tabular}}}", r"\label{tab:judge}", r"\end{table}"]
    open(os.path.join(a.dir, "agreement_table.tex"), "w", encoding="utf-8").write("\n".join(L))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("run")
    e.add_argument("--modes", nargs="+", default=["hybrid", "llm_only"])
    e.add_argument("--out", default="results/human_eval")
    e.add_argument("--seed", type=int, default=13)
    s = sub.add_parser("score")
    s.add_argument("dir")
    s.add_argument("--run", default=None)
    s.add_argument("--judges", nargs="+", default=["original", "rejudged", "granite"])
    a = ap.parse_args()
    export(a) if a.cmd == "export" else score(a)


if __name__ == "__main__":
    main()
