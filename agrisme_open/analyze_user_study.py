"""Analysis of the small user study (paper 2, item 4). Reads the filled participant sheets and the keys written by
make_user_study.py and reports, per system (LLM answer vs rule-module verdict with trace):
  verifiable rate, detection accuracy (the participant's correct?/yes-no agrees with the key; "unsure" counts as a
  miss), mean confidence, median seconds, and paired per-participant differences with an exact sign test (and a
  Wilcoxon signed-rank test when scipy is installed). Optional post_study.csv: participant, trust_llm, trust_trace,
  prefer (llm/trace/none), comment.

  python -m agrisme_open.analyze_user_study --dir user_study --out results/user_study_summary.json
Every number printed comes from the sheets; nothing is imputed. Blank cells are reported as missing.
"""
import argparse
import csv
import glob
import json
import os
import re
import statistics
from math import comb


def yes(v):
    v = (v or "").strip().lower()
    return 1 if v in ("yes", "y", "có", "co", "1", "true") else 0 if v in ("no", "n", "không", "khong", "0", "false") else None


def num(v):
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return None


def sign_test(diffs):
    d = [x for x in diffs if x != 0]
    if not d:
        return 1.0
    k = sum(1 for x in d if x > 0); n = len(d)
    tail = sum(comb(n, i) for i in range(min(k, n - k) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="user_study")
    ap.add_argument("--out", default="results/user_study_summary.json")
    a = ap.parse_args()
    per = {"llm": [], "trace": []}
    per_participant = {}
    missing = 0
    for kf in sorted(glob.glob(os.path.join(a.dir, "key_P*.csv"))):
        pid = re.search(r"key_(P\d+)", kf).group(1)
        sf = os.path.join(a.dir, f"participant_{pid}.csv")
        if not os.path.exists(sf):
            continue
        key = {r["item"]: r for r in csv.DictReader(open(kf, encoding="utf-8"))}
        sheet = {r["item"]: r for r in csv.DictReader(open(sf, encoding="utf-8-sig"))}
        pp = per_participant.setdefault(pid, {"llm": {"verif": [], "detect": [], "conf": [], "sec": []}, "trace": {"verif": [], "detect": [], "conf": [], "sec": []}})
        for item, k in key.items():
            s = sheet.get(item)
            if not s:
                missing += 1; continue
            for side in ("A", "B"):
                system = k[side]; truth = int(k[f"{side}_correct"])
                v = yes(s.get(f"{side}: verifiable? (yes/no)"))
                j = yes(s.get(f"{side}: correct? (yes/no/unsure)"))
                c = num(s.get(f"{side}: confidence 1-5")); t = num(s.get(f"{side}: seconds"))
                if v is None and j is None and c is None:
                    missing += 1; continue
                rec = {"participant": pid, "item": item, "system": system, "truth": truth, "verifiable": v,
                       "detect": None if j is None and (s.get(f"{side}: correct? (yes/no/unsure)") or "").strip() == "" else int(j == truth) if j is not None else 0,
                       "confidence": c, "seconds": t}
                per[system].append(rec)
                d = pp[system]
                if v is not None: d["verif"].append(v)
                if rec["detect"] is not None: d["detect"].append(rec["detect"])
                if c is not None: d["conf"].append(c)
                if t is not None: d["sec"].append(t)

    def agg(recs, field):
        xs = [r[field] for r in recs if r[field] is not None]
        return {"n": len(xs), "mean": round(statistics.mean(xs), 3) if xs else None, "median": statistics.median(xs) if xs else None}
    summary = {"n_participants": len(per_participant), "n_judgements": {k: len(v) for k, v in per.items()}, "missing_cells": missing,
               "by_system": {sys: {f: agg(recs, f) for f in ("verifiable", "detect", "confidence", "seconds")} for sys, recs in per.items()},
               "detection_by_truth": {sys: {str(t): agg([r for r in recs if r["truth"] == t], "detect") for t in (0, 1)} for sys, recs in per.items()}}
    paired = {}
    for f in ("verif", "detect", "conf", "sec"):
        diffs = []
        for pid, d in per_participant.items():
            if d["trace"][f] and d["llm"][f]:
                diffs.append(statistics.mean(d["trace"][f]) - statistics.mean(d["llm"][f]))
        res = {"n_participants": len(diffs), "mean_diff_trace_minus_llm": round(statistics.mean(diffs), 3) if diffs else None,
               "sign_test_p": round(sign_test(diffs), 4) if diffs else None}
        try:
            from scipy.stats import wilcoxon
            if len(diffs) >= 5 and any(diffs):
                res["wilcoxon_p"] = round(float(wilcoxon(diffs).pvalue), 4)
        except Exception:  # noqa: BLE001
            pass
        paired[f] = res
    summary["paired_per_participant"] = paired
    post = os.path.join(a.dir, "post_study.csv")
    if os.path.exists(post):
        rows = list(csv.DictReader(open(post, encoding="utf-8-sig")))
        tl = [num(r.get("trust_llm")) for r in rows]; tt = [num(r.get("trust_trace")) for r in rows]
        summary["post_study"] = {"n": len(rows), "trust_llm_mean": round(statistics.mean([x for x in tl if x is not None]), 2) if any(x is not None for x in tl) else None,
                                 "trust_trace_mean": round(statistics.mean([x for x in tt if x is not None]), 2) if any(x is not None for x in tt) else None,
                                 "prefer": {p: sum(1 for r in rows if (r.get("prefer") or "").strip().lower() == p) for p in ("llm", "trace", "none")},
                                 "comments": [r.get("comment") for r in rows if (r.get("comment") or "").strip()]}
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    json.dump(summary, open(a.out, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
