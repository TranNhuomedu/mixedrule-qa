"""Structural audit of generated answers against the module's trace (paper 2, revision 2; no judge model).

For every item answered by Hybrid + rules, the trace holds the computed values (subject, reference, deviation, inputs,
result). The audit checks, independently of the outcome score, whether the numbers the generator wrote are numbers of
the trace, whether the verdict it wrote matches the computed verdict, and whether a CAVEAT present in the evidence
survives in the answer. Output: counts of answers that are (a) outcome-correct, (b) numerically consistent (every
number of magnitude >= 10 in the answer matches a trace value within 1%), (c) verdict-consistent, (d) caveat-preserving.

  python -m agrisme_open.answer_audit --pred results/mixedrule4_qwen7b/predictions_hybrid_rules.jsonl
"""
import argparse
import json
import re

NUM = re.compile(r"(?<![\w.])-?\d{1,3}(?:[ ,]\d{3})+(?:\.\d+)?|(?<![\w.])-?\d+(?:\.\d+)?")


def numbers(text):
    out = []
    for m in NUM.finditer(text or ""):
        s = m.group(0).replace(" ", "").replace(",", "")
        try:
            out.append(float(s))
        except ValueError:
            pass
    return out


def trace_values(rule_res):
    vals = []
    res = (rule_res or {}).get("result") or {}
    for k in ("subject_value", "reference_value", "deviation_percent", "result", "verdict", "reference", "change_percent",
              "current", "previous", "subject", "difference"):
        v = res.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            vals.append(float(v))
    for v in (res.get("inputs") or {}).values():
        if isinstance(v, (int, float)):
            vals.append(float(v))
    for d in (res.get("details") or {}).values():
        for v in (d or {}).values():
            if isinstance(v, (int, float)):
                vals.append(float(v))
    for q in (rule_res or {}).get("quantities") or []:
        v = q.get("value")
        if isinstance(v, (int, float)):
            vals.append(float(v))
    return vals


def close(a, vals):
    return any(abs(a - v) <= 0.01 * max(1.0, abs(v)) or abs(a - round(v)) < 0.5 for v in vals)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pred", required=True)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    preds = [json.loads(l) for l in open(a.pred, encoding="utf-8")]
    n = n_corr = n_num = n_num_ok = n_verd = n_verd_ok = n_cav = n_cav_ok = 0
    rows = []
    for p in preds:
        r = p.get("rule")
        if not r:
            continue
        n += 1
        corr = bool(p["metrics"].get("correct"))
        n_corr += corr
        ans = str(p.get("answer") or "")
        nums = [x for x in numbers(ans) if abs(x) >= 10 and not (1900 <= x <= 2100)]   # prices and counts, not years
        tv = trace_values(r)
        num_ok = None
        if nums:
            n_num += 1
            num_ok = all(close(x, tv) for x in nums)
            n_num_ok += num_ok
        res = (r.get("result") or {})
        verd_ok = None
        if res.get("holds") is not None:
            n_verd += 1
            al = ans.lower()
            neg = re.search(r"\b(no|not|không|does not|do not|isn't|is not)\b", al[:40])
            verd_ok = (not neg) == bool(res["holds"])
            n_verd_ok += verd_ok
        ev = " ".join(p.get("evidence") or [])
        if "CAVEAT" in ev:
            n_cav += 1
            cav_ok = bool(re.search(r"cannot|could not|not (?:been )?evaluated|insufficient|partial|unsupported|không thể|chưa được", ans, re.I))
            n_cav_ok += cav_ok
        rows.append({"question": p["question"], "correct": corr, "numbers_in_answer": nums, "numbers_consistent": num_ok,
                     "verdict_consistent": verd_ok})
    summary = {"n_items_with_trace": n, "outcome_correct": n_corr, "answers_with_numbers": n_num, "numbers_consistent": n_num_ok,
               "answers_with_verdict": n_verd, "verdict_consistent": n_verd_ok, "evidence_with_caveat": n_cav, "caveat_preserved": n_cav_ok,
               "correct_but_number_inconsistent": sum(1 for x in rows if x["correct"] and x["numbers_consistent"] is False)}
    print(json.dumps(summary, indent=1))
    if a.out:
        json.dump({"summary": summary, "rows": rows}, open(a.out, "w", encoding="utf-8"), indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main()
