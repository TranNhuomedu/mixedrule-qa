"""Evaluate the dense rule detector (rule_detect.py) as a classifier: rule questions vs. questions that are not rule
questions, at every similarity threshold tau (paper 2, revision; replaces the keyword rule table).

  python -m agrisme_open.eval_rule_detect --bench benchmark/mixedrule_qa_v4.jsonl --agri benchmark/agriprice_qa.jsonl \
      --docs docs --db data/agriprice_eval.db --out results/rule_detect_vnm

Positives: the questions of the MixedRule-QA file (rewritten passages are passed to the detector as the benchmark does).
Negatives: the non-mixed questions of AgriPrice-QA (if given) plus template questions instantiated from the database:
structured (averages, rankings, changes), textual (payment terms, data dictionary) and DEFINITION questions about the
rules themselves ("how is a market classified as expensive?"), which are the hardest negatives because they are about
the governing passage without applying it. Reported: precision / recall / F1 over tau, the false-positive rate on
definition questions, the share of positives whose detected passage comes from the gold document, and the tau that
maximises F1 (to be fixed on one domain and applied unchanged to the other).
"""
import argparse
import json
import os
import random
import sqlite3

from .llm import get_llm
from .pipeline import DocRetriever
from .rule_detect import RuleIndex
from .rules import RuleTable

NEG_TEMPLATES = {
    "structured": ["What was the average {pt} price of {c} in {m} in {y}?",
                   "Which market had the highest {pt} price of {c} in {y}?",
                   "How did the {pt} price of {c} in {m} change between {y0} and {y}?",
                   "List the monthly {pt} prices of {c} in {m} for {y}.",
                   "What is the lowest {pt} price of {c} recorded in {m}?",
                   "Giá {pt_vi} trung bình của {c} tại {m} năm {y} là bao nhiêu?",
                   "Thị trường nào có giá {c} cao nhất năm {y}?"],
    "textual": ["What are the standard payment terms for our customers?",
                "What does the data dictionary say about the price flag?",
                "What is the forecast horizon used for planning?",
                "Which exchange rate is used for internal reporting?",
                "What does the storage procedure require on arrival of a lot?",
                "Điều khoản thanh toán tiêu chuẩn của chúng ta là gì?",
                "Tài liệu nói gì về tỷ giá dùng cho báo cáo nội bộ?"],
    "absent_rule": ["Under our reorder rule, does the current stock of {c} at the depot require a new purchase order?",
                    "According to our insurance policy, are deliveries of {c} from {m} covered this month?",
                    "Under the credit policy, is the supplier in {m} still within its credit limit for {c}?",
                    "Does the moisture rule in our documents allow us to accept the {c} lot from {m} today?",
                    "Under our discount policy, does the order from {m} qualify for a volume rebate on {c}?",
                    "According to the transport rule, must the {c} shipment from {m} go by refrigerated truck?"],
    "definition": ["How is a market classified as expensive under our procurement policy?",
                   "What does the policy mean by an overpriced market?",
                   "When does a forward contract require management approval according to our rules?",
                   "Explain the budgeting rule for next quarter's purchase price.",
                   "Which document states the threshold for an expensive market?",
                   "What is the definition of an expensive market in our documents?",
                   "Theo chính sách mua hàng, thị trường được xếp loại đắt khi nào?",
                   "Quy tắc lập ngân sách quý được định nghĩa như thế nào?"],
}


def negatives(conn, agri_path, n_struct=20, seed=0):
    rng = random.Random(seed)
    PT = conn.execute("SELECT pricetype FROM prices GROUP BY 1 ORDER BY COUNT(*) DESC").fetchone()[0]
    comm = [r[0] for r in conn.execute("SELECT commodity FROM commodities")]
    mk = [r[0] for r in conn.execute("SELECT market FROM markets")]
    years = [r[0] for r in conn.execute("SELECT DISTINCT year FROM prices ORDER BY 1")]
    out = []
    for _ in range(n_struct):
        y = rng.choice(years)
        q = rng.choice(NEG_TEMPLATES["structured"]).format(pt=PT.lower(), pt_vi="bán buôn" if PT == "Wholesale" else "bán lẻ",
                                                            c=rng.choice(comm), m=rng.choice(mk), y=y, y0=y - 1)
        out.append({"question": q, "group": "structured"})
    out += [{"question": q, "group": g} for g in ("textual", "definition") for q in NEG_TEMPLATES[g]]
    out += [{"question": q.format(c=rng.choice(comm), m=rng.choice(mk)), "group": "absent_rule"} for q in NEG_TEMPLATES["absent_rule"]]
    if agri_path and os.path.exists(agri_path):
        for l in open(agri_path, encoding="utf-8"):
            it = json.loads(l)
            if it.get("evidence") != "mixed":
                out.append({"question": it["question"], "group": "agriprice_" + it.get("evidence", "other")})
    return out


def prf(scores_pos, scores_neg, tau):
    tp = sum(1 for s in scores_pos if s >= tau); fn = len(scores_pos) - tp
    fp = sum(1 for s in scores_neg if s >= tau)
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f, fp


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bench", default="benchmark/mixedrule_qa_v4.jsonl")
    ap.add_argument("--agri", default="benchmark/agriprice_qa.jsonl")
    ap.add_argument("--docs", default="docs")
    ap.add_argument("--db", default="data/agriprice_eval.db")
    ap.add_argument("--out", default="results/rule_detect")
    ap.add_argument("--cache", default=None, help="rule index cache (default results/rule_index/<docs>_<model>.json)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    llm = get_llm()
    docs = DocRetriever(a.docs)
    import re
    tag = re.sub(r"[^A-Za-z0-9]+", "_", f"{os.path.basename(os.path.normpath(a.docs))}_{getattr(llm, 'model', 'llm')}")
    cache = a.cache or os.path.join("results", "rule_index", tag + "_v3.json")
    conn = sqlite3.connect(a.db)
    entities = [r[0] for r in conn.execute("SELECT commodity FROM commodities")] + [r[0] for r in conn.execute("SELECT market FROM markets")]
    index = RuleIndex(docs, llm, cache_path=cache, ref_rules=RuleTable(os.path.join(a.docs, "rules.json")).rules, tau=0.0, entities=entities)
    print(f"discovered {len(index.entries)} rule passages in {a.docs}:")
    for e in index.entries:
        print("  -", e["source"], "|", e["passage"][:90], "| ref:", e["ref_rule_id"])

    pos = [json.loads(l) for l in open(a.bench, encoding="utf-8")]
    neg = negatives(conn, a.agri)
    rows = []
    for it in pos:
        d = index.detect(it["question"], it.get("passage"))
        rows.append({"question": it["question"], "label": 1, "group": it.get("family"), "score": d["score"] if d else 0.0,
                     "source": d["source"] if d else None, "gold_doc": it.get("gold_doc"), "ref_rule_id": d["ref_rule_id"] if d else None, "rule_id": it.get("rule_id")})
    for it in neg:
        d = index.detect(it["question"])
        rows.append({"question": it["question"], "label": 0, "group": it["group"], "score": d["score"] if d else 0.0,
                     "source": d["source"] if d else None})
    sp = [r["score"] for r in rows if r["label"] == 1]
    sn = [r["score"] for r in rows if r["label"] == 0]
    sdef = [r["score"] for r in rows if r["label"] == 0 and r["group"] == "definition"]
    taus = [round(0.30 + 0.025 * i, 3) for i in range(25)]
    table = []
    for tau in taus:
        p, r, f, fp = prf(sp, sn, tau)
        fp_def = sum(1 for s in sdef if s >= tau) / len(sdef) if sdef else 0.0
        table.append({"tau": tau, "precision": p, "recall": r, "f1": f, "false_positives": fp, "definition_fpr": fp_def})
    best = max(table, key=lambda x: (x["f1"], -x["definition_fpr"]))
    doc_ok = sum(1 for r in rows if r["label"] == 1 and r["source"] == r["gold_doc"]) / len(sp)
    same = lambda a, b: (a or "").replace("count_", "").rstrip("s") == (b or "").replace("count_", "").rstrip("s")  # count variant shares its passage
    rule_ok = sum(1 for r in rows if r["label"] == 1 and same(r["ref_rule_id"], r["rule_id"])) / len(sp)
    sabs = [r["score"] for r in rows if r["label"] == 0 and r["group"] == "absent_rule"]
    summary = {"n_pos": len(sp), "n_neg": len(sn), "n_definition": len(sdef), "n_rules_discovered": len(index.entries),
               "best_tau": best["tau"], "best": best, "gold_doc_rate": doc_ok, "gold_rule_rate": rule_ok, "table": table,
               "absent_rule_fpr_at_best": sum(1 for s in sabs if s >= best["tau"]) / len(sabs) if sabs else None,
               "mean_score_pos": sum(sp) / len(sp), "mean_score_neg": sum(sn) / len(sn) if sn else None}
    ap_tau = os.environ.get("RULE_TAU")
    if ap_tau:  # a threshold fixed on another domain: report its operating point too
        p_, r_, f_, fp_ = prf(sp, sn, float(ap_tau))
        summary["at_fixed_tau"] = {"tau": float(ap_tau), "precision": p_, "recall": r_, "f1": f_, "false_positives": fp_,
                                   "definition_fpr": sum(1 for s in sdef if s >= float(ap_tau)) / len(sdef) if sdef else 0.0}
    json.dump(summary, open(os.path.join(a.out, "summary.json"), "w", encoding="utf-8"), indent=2)
    open(os.path.join(a.out, "tau.txt"), "w").write(str(best["tau"]))
    with open(os.path.join(a.out, "scores.jsonl"), "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"positives {len(sp)} (mean score {summary['mean_score_pos']:.3f}), negatives {len(sn)} (mean {summary['mean_score_neg']:.3f}), "
          f"definition questions {len(sdef)}; detected passage from gold document on {100*doc_ok:.1f}% of positives, "
          f"gold rule on {100*rule_ok:.1f}%")
    print("tau    P      R      F1     FP  def-FPR")
    for x in table:
        print(f"{x['tau']:.3f} {100*x['precision']:6.1f} {100*x['recall']:6.1f} {100*x['f1']:6.1f} {x['false_positives']:3d} {100*x['definition_fpr']:6.1f}")
    print("best tau by F1:", best["tau"], best)


if __name__ == "__main__":
    main()
