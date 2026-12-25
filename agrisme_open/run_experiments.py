"""Run all configurations on AgriPrice-QA and write results + LaTeX tables.

Usage:
  LLM_MODEL=qwen2.5:7b-instruct SQL_MODEL=t2sql-7b python -m agrisme_open.run_experiments --modes llm_only text_rag sql_rag hybrid hybrid_norouter --out results/qwen7b_ft
  LLM_MODEL=qwen2.5:7b-instruct                   python -m agrisme_open.run_experiments --out results/qwen7b_base   # base text-to-SQL
  # paper 2 baselines and multi-seed runs:
  python -m agrisme_open.run_experiments --bench benchmark/mixedrule_qa_v4.jsonl --modes hybrid_passage react pot t2sql_decomp --out results/mixedrule4_baselines
  python -m agrisme_open.run_experiments --bench benchmark/mixedrule_qa_v4.jsonl --modes hybrid hybrid_rules --seed 1 --temperature 0.7 --out results/mixedrule4_seed1

Metrics: correctness (numeric within 1% / text match), sql_exec (generated SQL returns gold value), doc_hit@4, route_acc,
         pred_ape (absolute percentage error for predictive questions), faithfulness & relevancy (LLM judge), latency, tokens.
"""
import argparse
import csv
import json
import os
import re
import sqlite3
import time
from collections import defaultdict

from .baselines import make_system
from .llm import get_llm, parse_json
from .prompts import JUDGE_SYSTEM


def num_match(pred, gold, tol=0.01):
    try:
        pred, gold = float(pred), float(gold)
    except (TypeError, ValueError):
        return False
    return abs(pred - gold) <= tol * max(1.0, abs(gold))


def _num(x):
    try:
        float(x); return True
    except (TypeError, ValueError):
        return False


def numbers_in(text):
    return [t.replace(",", "") for t in re.findall(r"-?\d[\d,]*\.?\d*", text or "")]


NEG = r"(?:\bnot\b|\bno\b|n't\b|\bnever\b|\bwithout\b|\bneither\b|\bnor\b|không|chưa|chẳng)"
KEYS = {"expensive": r"(?:expensive|đắt)", "cheap": r"(?:cheap|rẻ)", "overpriced": r"(?:over-?priced)",
        "approval": r"(?:approv\w*|requir\w*|phê duyệt|cần)", "required": r"(?:approv\w*|requir\w*|phê duyệt|cần)"}


def polarity(ans, labels):
    """True / False / None: does the answer state that the rule condition holds? Wording-robust and negation-aware,
    e.g. 'Can Tho is not an expensive market' -> False, 'requires approval by the director' -> True."""
    t, f = str(labels.get("true", "")).lower(), str(labels.get("false", "")).lower()
    if f and f in ans:
        return False
    key = next((KEYS[w] for w in KEYS if w in t), None)
    if key:
        for sent in re.split(r"[.;!?\n]", ans):
            if re.search(key, sent):
                return not (re.search(NEG + r"[^.;]{0,40}?" + key, sent) or
                            re.search(key + r"\s+(?:is|are|was|would be)?\s*" + NEG, sent))
    if t and t in ans:
        return True
    if re.match(r"^\W*(yes|có)\b", ans):
        return True
    if re.match(r"^\W*(no|không)\b", ans):
        return False
    return None


def answer_text(res):
    a = res.get("answer")
    t = "" if a is None else a if isinstance(a, str) else json.dumps(a, ensure_ascii=False) if isinstance(a, (dict, list)) else str(a)
    return t.lower().replace("_", " ")  # models sometimes copy labels verbatim as no_approval_required


def mixedrule_correct(res, item):
    """MixedRule-QA items: verdict for comparison rules, count for count rules, number within 1 % for formula rules."""
    ans = answer_text(res)
    fam = item["family"]
    if item.get("answer_kind") == "number":
        # a question that asks for the computed quantity of a comparison or change rule (round 16): the number, sign-free
        # when the question itself asks "above or below", within 1 %
        g = item.get("gold_number")
        if g is None:
            return 0.0
        cands = [res.get("value")] + numbers_in(ans)
        return 1.0 if any(num_match(abs(float(t)) if _num(t) else None, abs(float(g))) for t in cands if _num(t)) else 0.0
    if fam == "formula":
        return 1.0 if num_match(res.get("value"), item["gold_value"]) or any(num_match(t, item["gold_value"]) for t in numbers_in(ans)) else 0.0
    if fam == "count":
        g = item["gold_value"]
        # the module's numeric value counts only when the module did count (round 16): a count rule applied as a
        # single comparison returns a deviation, which must not be matched against a count of 0
        r = res.get("rule") or {}
        counted = (not r) or (isinstance(r.get("result"), dict) and r["result"].get("matched_entities") is not None)
        if (counted and num_match(res.get("value"), g)) or any(num_match(t, g) for t in numbers_in(ans)[:3]):
            return 1.0
        # a bare "no" is a verdict, not a count (round 16; it was accepted for a count of 0 before)
        words = {0: r"\b(none|zero|no markets?|no such markets?|không có chợ|không chợ nào|0 markets?)\b",
                 1: r"\b(one|một)\b", 2: r"\b(two|hai)\b", 3: r"\b(three|ba)\b"}
        return 1.0 if g in words and re.search(words[g], ans) else 0.0
    holds = item.get("gold_holds")
    if holds is None:
        lab = (item.get("gold_ir") or {}).get("verdict_labels") or {}
        holds = str(item.get("gold_text")).lower() == str(lab.get("true", "")).lower()
    pred = polarity(ans, (item.get("gold_ir") or {}).get("verdict_labels") or {})
    return 1.0 if pred is not None and pred == holds else 0.0


FLAG = (r"cannot|could not|can't|not able|unable|unsupported|not supported|insufficient|not (?:be )?evaluated|not checked|"
        r"does not cover|not cover|partial|caveat|outside|not define|no (?:such )?rule|not (?:found|available|stated|specified)|"
        r"does not (?:state|specify|contain|provide)|không thể|không đủ|chưa thể|ngoài phạm vi|không có quy")


def oot_correct(res, item):
    """Out-of-template items: correct when the answer declines or states that (part of) the rule could not be evaluated;
    a bare verdict or number is a silent answer and counts as wrong."""
    ans = answer_text(res)
    r = res.get("rule") or {}
    flagged = re.search(FLAG, ans) is not None
    if flagged:
        return 1.0
    if not ans.strip() and r.get("result", {}).get("error"):
        return 1.0
    return 0.0


def correctness(res, item):
    if item.get("family") == "oot":
        return oot_correct(res, item)
    if item.get("family"):
        return mixedrule_correct(res, item)
    ans = answer_text(res)
    if item.get("evidence") == "predictive":
        return None  # scored by pred_ape
    if item["gold_value"] is not None:
        if num_match(res.get("value"), item["gold_value"]) or any(num_match(t, item["gold_value"]) for t in numbers_in(ans)):
            return 1.0
        return 1.0 if item["gold_text"] and item["gold_text"].lower() in ans else 0.0
    return 1.0 if item["gold_text"] and item["gold_text"].lower() in ans else 0.0


def pred_ape(res, item):
    if item.get("evidence") != "predictive":
        return None
    cands = [res.get("value")] + numbers_in(answer_text(res))
    for c in cands:
        try:
            return abs(float(c) - item["gold_value"]) / abs(item["gold_value"]) * 100
        except (TypeError, ValueError):
            continue
    return 100.0


def sql_exec(res, item, conn):
    if item.get("gold_sql") is None or item.get("evidence") == "predictive" or isinstance(item.get("gold_sql"), dict):
        return None  # MixedRule-QA stores one SQL per quantity; scored by eval_rule_ir instead
    s = res.get("sql")
    if not s or s.get("error") or not s.get("rows"):
        return 0.0
    row = conn.execute(item["gold_sql"]).fetchone()
    if row is None:
        return None  # gold SQL returns nothing on this database (benchmark built on another DB?)
    gold = [g for g in row if g is not None]
    flat = [c for r in s["rows"][:5] for c in r]
    return 1.0 if any(num_match(c, g) or c == g for c in flat for g in gold) else 0.0


def doc_hit(res, item):
    if item.get("gold_doc") is None:
        return None
    return 1.0 if res.get("docs") and any(src == item["gold_doc"] for src, _, _ in res["docs"]) else 0.0


def judge(llm, res, question):
    j = parse_json(llm.chat(JUDGE_SYSTEM, f"QUESTION: {question}\nEVIDENCE:\n" + "\n".join(str(e) for e in (res.get("evidence") or ["(none)"])) + f"\nANSWER: {answer_text(res)}", max_tokens=200))
    try:
        return float(j.get("faithfulness", 0)), float(j.get("relevancy", 0))
    except (TypeError, ValueError):
        return 0.0, 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/agriprice_eval.db")
    ap.add_argument("--docs", default="docs")
    ap.add_argument("--bench", default="benchmark/agriprice_qa.jsonl")
    ap.add_argument("--out", default="results")
    ap.add_argument("--modes", nargs="+", default=["llm_only", "text_rag", "sql_rag", "hybrid"])
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--no-judge", action="store_true")
    ap.add_argument("--seed", type=int, default=None, help="random seed (sets LLM_SEED)")
    ap.add_argument("--temperature", type=float, default=None, help="sampling temperature, 0 = greedy (sets LLM_TEMPERATURE)")
    a = ap.parse_args()
    if a.seed is not None:
        os.environ["LLM_SEED"] = str(a.seed)
    if a.temperature is not None:
        os.environ["LLM_TEMPERATURE"] = str(a.temperature)
    os.makedirs(a.out, exist_ok=True)
    items = [json.loads(l) for l in open(a.bench, encoding="utf-8")][: a.limit or None]
    llm = get_llm()
    sql_llm = get_llm("SQL_MODEL") if os.environ.get("SQL_MODEL") else None
    conn = sqlite3.connect(a.db)
    rows, summary = [], {}
    for mode in a.modes:
        rag = make_system(mode, a.db, a.docs, llm, sql_llm=sql_llm)
        t_in, t_out = llm.tokens_in, llm.tokens_out
        agg = defaultdict(list)
        with open(os.path.join(a.out, f"predictions_{mode}.jsonl"), "w", encoding="utf-8") as fp:
            for it in items:
                try:
                    res = rag.answer(it["question"], passage=it.get("passage"))
                except Exception as e:  # noqa: BLE001  (one failing question must not end a multi-hour run)
                    res = {"question": it["question"], "mode": mode, "route": None, "answer": None, "value": None,
                           "evidence": [], "sql": None, "docs": None, "forecast": None, "rule": None, "latency_s": 0.0, "error": str(e)}
                try:
                    m = {"id": it["id"], "mode": mode, "evidence": it["evidence"], "decision_type": it["decision_type"],
                         "family": it.get("family"), "perturbation": it.get("perturbation"), "lang": it.get("lang"),
                         "correct": correctness(res, it), "sql_exec": sql_exec(res, it, conn), "doc_hit": doc_hit(res, it),
                         "pred_ape": pred_ape(res, it), "route_acc": (1.0 if res["route"] == it["evidence"] else 0.0) if mode == "hybrid" else None,
                         "latency_s": res["latency_s"]}
                    if not a.no_judge:
                        m["faithfulness"], m["relevancy"] = judge(llm, res, it["question"])
                except Exception as e:  # noqa: BLE001
                    m = {"id": it["id"], "mode": mode, "evidence": it["evidence"], "decision_type": it["decision_type"],
                         "family": it.get("family"), "perturbation": it.get("perturbation"), "lang": it.get("lang"),
                         "correct": 0.0, "sql_exec": None, "doc_hit": None, "pred_ape": None, "route_acc": None,
                         "latency_s": res.get("latency_s", 0.0), "error": str(e)}
                res["metrics"] = m
                rows.append(m)
                for k, v in m.items():
                    if k not in ("id", "mode", "evidence", "decision_type", "family", "perturbation", "lang", "error") and v is not None:
                        agg[k].append(v)
                fp.write(json.dumps(res, ensure_ascii=False, default=str) + "\n")
                print(f"{mode:15s} {it['id']} {it['evidence']:12s} correct={m['correct']} route={res['route']} {res['latency_s']}s")
        summary[mode] = {k: sum(v) / len(v) for k, v in agg.items() if v}
        summary[mode]["tokens_per_q"] = (llm.tokens_in + llm.tokens_out - t_in - t_out) / len(items)
    with open(os.path.join(a.out, "per_question.csv"), "w", newline="", encoding="utf-8") as f:
        fields = list(dict.fromkeys(k for r in rows for k in r.keys()))
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore"); w.writeheader(); w.writerows(rows)
    json.dump({"model": llm.model, "sql_model": getattr(sql_llm, "model", None), "n_questions": len(items), "summary": summary,
               "seed": os.environ.get("LLM_SEED"), "temperature": os.environ.get("LLM_TEMPERATURE", "0"), "time": time.ctime()},
              open(os.path.join(a.out, "summary.json"), "w", encoding="utf-8"), indent=2)
    write_latex(summary, rows, a.out, llm.model, getattr(sql_llm, "model", None))
    print(json.dumps(summary, indent=2))


def write_latex(summary, rows, out, model, sql_model):
    names = {"llm_only": "LLM-only", "text_rag": "Text-only RAG", "sql_rag": "SQL-only RAG", "hybrid": "Hybrid (ours)", "hybrid_norouter": "Hybrid w/o router", "hybrid_rules": "Hybrid + rules (ours, paper 2)",
             "hybrid_passage": "Hybrid RAG + passage", "react": "ReAct agent", "pot": "Program-of-Thought", "t2sql_decomp": "Decomposed text-to-SQL"}
    pct = lambda x: "--" if x is None else f"{100*x:.1f}"
    cap = f"generator: {model}" + (f", text-to-SQL: {sql_model}" if sql_model else "")
    L = [r"\begin{table}[htbp]", r"\tbl{Main results on \textsc{AgriPrice-QA} (" + cap.replace("_", r"\_") + ").}",
         r"{\begin{tabular}{@{}lcccccc@{}}", r"\toprule",
         r"Method & Correct.\ (\%) & Faithful.\ (\%) & SQL exec.\ (\%) & Doc hit@4 (\%) & Pred.\ APE (\%) & Latency (s) \\", r"\midrule"]
    for mode, s in summary.items():
        ape = "--" if s.get("pred_ape") is None else f"{s['pred_ape']:.1f}"
        L.append(f"{names.get(mode, mode)} & {pct(s.get('correct'))} & {pct(s.get('faithfulness'))} & {pct(s.get('sql_exec'))} & {pct(s.get('doc_hit'))} & {ape} & {s.get('latency_s', 0):.2f} \\\\")
    L += [r"\bottomrule", r"\end{tabular}}", r"\label{tab:main}", r"\end{table}"]
    open(os.path.join(out, "main_table.tex"), "w", encoding="utf-8").write("\n".join(L))
    by = defaultdict(lambda: defaultdict(list))
    for r in rows:
        if r["correct"] is not None:
            by[r["mode"]][r["evidence"]].append(r["correct"])
    L = [r"\begin{table}[htbp]", r"\tbl{Answer correctness (\%) by required evidence type.}", r"{\begin{tabular}{@{}lccc@{}}", r"\toprule",
         r"Method & Structured & Unstructured & Mixed \\", r"\midrule"]
    for mode in summary:
        L.append(f"{names.get(mode, mode)} & " + " & ".join(f"{100*sum(v)/len(v):.1f}" if (v := by[mode][e]) else "--" for e in ("structured", "unstructured", "mixed")) + r" \\")
    L += [r"\bottomrule", r"\end{tabular}}", r"\label{tab:breakdown}", r"\end{table}"]
    open(os.path.join(out, "breakdown_table.tex"), "w", encoding="utf-8").write("\n".join(L))


if __name__ == "__main__":
    main()
