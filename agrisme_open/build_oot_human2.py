"""Out-of-template items from the second independent rule set (docs_human2/human_policy_2.md, round 16).

Four of the author's questions ask for something the Rule IR does not express and are evaluated as out-of-template
items (the correct behaviour is to say that the rule, or part of it, could not be evaluated; scored with the FLAG
criterion of run_experiments, family "oot"):
  R12 (all three questions): a condition over three consecutive months, each month on its own, with a calendar
      exception for January and February;
  R7  question 1: a three-valued verdict (yellow / red / none) over two thresholds;
  R11 question 3: a three-valued verdict (high-cost / low-cost / neither) over two thresholds;
  R10 question 2: a contract price compared with the planned price (a quantity the database does not hold).

  python -m agrisme_open.build_oot_human2 --db data/agriprice_eval.db --out benchmark/oot_human2.jsonl
"""
import argparse
import json
import os
import random
import sqlite3

QUESTIONS = [
    ("r12_consecutive_exception", "vi", "Hợp đồng mua {c} tại {m} hiện có đang bị đình chỉ theo quy tắc 3 tháng liên tiếp không?"),
    ("r12_consecutive_exception", "vi", "Trong 3 tháng gần nhất, có bao nhiêu tháng giá bán buôn {c} tại {m} cao hơn mức trung bình toàn quốc?"),
    ("r12_consecutive_exception", "vi", "Tháng này có thuộc diện ngoại lệ Tết Nguyên đán đối với {m} và {c} không, hay quy tắc đình chỉ vẫn được áp dụng?"),
    ("r7_three_valued", "vi", "Tháng này {c} có đang ở mức cảnh báo nào (vàng, đỏ, hay không cảnh báo)?"),
    ("r11_three_valued", "en", "Which group (high-cost, low-cost, or neither) does {m} fall into for {c} under the coefficient rule?"),
    ("r10_contract_vs_plan", "vi", "Nếu ký hợp đồng mua {c} tại {m} theo giá bán buôn tháng này của chợ thì có vượt giá mua kế hoạch và cần ý kiến Cục trưởng không?"),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/agriprice_eval.db")
    ap.add_argument("--out", default="benchmark/oot_human2.jsonl")
    ap.add_argument("--per_question", type=int, default=3)
    ap.add_argument("--seed", type=int, default=16)
    a = ap.parse_args()
    conn = sqlite3.connect(a.db)
    comm = [r[0] for r in conn.execute("SELECT commodity FROM commodities")]
    mk = [r[0] for r in conn.execute("SELECT market FROM markets")]
    rng = random.Random(a.seed)
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    n = 0
    with open(a.out, "w", encoding="utf-8") as f:
        for kind, lang, tmpl in QUESTIONS:
            for _ in range(a.per_question):
                c, m = rng.choice(comm), rng.choice(mk)
                n += 1
                f.write(json.dumps({"id": f"OOTH2{n:03d}", "domain": "vnm", "question": tmpl.format(c=c, m=m), "lang": lang,
                                    "rule_id": None, "gold_doc": "human_policy_2.md", "slots": {"commodity": c, "market": m},
                                    "evidence": "mixed", "decision_type": "compliance", "family": "oot", "oot_kind": kind,
                                    "perturbation": None, "passage": None, "gold_ir": None, "gold_sql": None,
                                    "gold_quantities": None, "gold_value": None, "gold_text": None, "gold_holds": None,
                                    "expected": "flag"}, ensure_ascii=False) + "\n")
    print(f"wrote {n} items to {a.out}")


if __name__ == "__main__":
    main()
