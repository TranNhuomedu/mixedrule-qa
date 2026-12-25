"""Out-of-template items from the independent rule set (revision 2): rule R8 of docs_human/human_policy.md (a price
increase above 10% in two consecutive months) is a condition over consecutive periods that the Rule IR cannot express.
The three questions written by the independent author are instantiated over the commodities and markets of the
database; the correct behaviour is to say that the rule could not be evaluated (scored with the FLAG criterion of
run_experiments, family "oot").

  python -m agrisme_open.build_oot_human --db data/agriprice_eval.db --out benchmark/oot_human.jsonl
"""
import argparse
import json
import os
import random
import sqlite3

QUESTIONS = ["Does the purchasing officer have to issue an early price warning for {c} at {m} this month?",
             "What were the month-on-month price changes of {c} at {m} in each of the last two months, and were both above 10%?",
             "Has the price of {c} at {m} risen by more than 10% for two months in a row, triggering an early warning under our policy?"]
PASSAGE = ("If a commodity's wholesale price at a market increases by more than 10% compared with the previous month, and this "
           "happens in two consecutive months (the latest month and the month before it), the purchasing officer in charge must "
           "issue an early price warning for that market and commodity.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/agriprice_eval.db")
    ap.add_argument("--out", default="benchmark/oot_human.jsonl")
    ap.add_argument("--n", type=int, default=12)
    a = ap.parse_args()
    conn = sqlite3.connect(a.db)
    comm = [r[0] for r in conn.execute("SELECT commodity FROM commodities")]
    mk = [r[0] for r in conn.execute("SELECT market FROM markets")]
    rng = random.Random(8)
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        for i in range(a.n):
            c, m = rng.choice(comm), rng.choice(mk)
            f.write(json.dumps({"id": f"OOTH{i+1:03d}", "domain": "vnm", "question": QUESTIONS[i % 3].format(c=c, m=m), "lang": "en",
                                "rule_id": None, "gold_doc": "human_policy.md", "slots": {"commodity": c, "market": m}, "evidence": "mixed",
                                "decision_type": "compliance", "family": "oot", "oot_kind": "consecutive_months_human", "perturbation": None,
                                "passage": None, "gold_ir": None, "gold_sql": None, "gold_quantities": None, "gold_value": None,
                                "gold_text": None, "gold_holds": None, "expected": "flag"}, ensure_ascii=False) + "\n")
    print(f"wrote {a.n} items to {a.out}")


if __name__ == "__main__":
    main()
