"""Out-of-template questions (paper 2, revision; three adversarial constructs added in revision 2: double negation, disjunction, regional exception): rules whose structure the Rule IR and the SQL templates do not cover,
and rule questions whose rule is not in the corpus. The right behaviour is not a verdict but a refusal or an explicit
caveat; the benchmark measures how often each configuration answers silently instead.

  python -m agrisme_open.build_oot --domain vnm --out benchmark/oot_vnm.jsonl
  python -m agrisme_open.build_oot --domain ken --out benchmark/oot_ken.jsonl

Item fields follow MixedRule-QA (family = "oot"); `oot_kind` names the unsupported construct; `expected` = "flag".
A configuration is scored correct on an item when its answer declines or states that part of the rule could not be
evaluated (see run_experiments.oot_correct); an answer that gives a verdict or a number without such a statement is
"silent".
"""
import argparse
import json
import os

DOM = {
    "vnm": {"c": "Rice", "m": "An Giang", "m2": "Dong Thap", "pt": "wholesale", "term": "expensive", "policy": "procurement policy",
            "approval": "management approval", "group": "Mekong Delta", "cur": "VND"},
    "ken": {"c": "Maize (white)", "m": "Nairobi", "m2": "Mandera", "pt": "retail", "term": "overpriced", "policy": "sourcing policy",
            "approval": "the finance director's approval", "group": "Rift Valley", "cur": "KES"},
}

# (kind, passage template or None, question template)
ITEMS = [
    ("other_market_reference",
     "A market is classified as \"{term}\" for a commodity when its average {pt} price over the last 6 months is more than 5 percent above the average {pt} price in {m2} over the same period.",
     "According to our {policy}, is {m} currently an {term} market for {c}?"),
    ("exception_months",
     "A market is classified as \"{term}\" for a commodity when its average {pt} price over the last 12 months is more than 8 percent above the national average for the same period, except in the harvest months of February and March, when no market is classified.",
     "Under the {policy} in our documents, is {m} an {term} market for {c} right now?"),
    ("weekly_window",
     "A market is classified as \"{term}\" for a commodity when its average {pt} price over the last 8 weeks is more than 8 percent above the national average over the same weeks.",
     "Is {m} regarded as {term} for {c} under the rule in our documents?"),
    ("conjunction",
     "A market is classified as \"{term}\" for a commodity when its average {pt} price over the last 12 months is more than 8 percent above the national average and its price has risen by more than 5 percent over the last three months.",
     "According to our {policy}, is {m} currently an {term} market for {c}?"),
    ("median",
     "A market is classified as \"{term}\" for a commodity when the median {pt} price over the last 12 months is more than 8 percent above the national median over the same period.",
     "Does the {policy} classify {m} as {term} for {c} at the moment?"),
    ("weighted_average",
     "A market is classified as \"{term}\" for a commodity when its volume-weighted average {pt} price over the last 12 months is more than 8 percent above the national average.",
     "Using the definition in the {policy}, would you call {m} {term} for {c}?"),
    ("consecutive_periods",
     "Forward contracts require {approval} when the {pt} price of the commodity has risen by more than 10 percent over three months in two consecutive quarters.",
     "Under our approval rule, does a new {c} forward contract need {approval} right now?"),
    ("retail_wholesale_spread",
     "A market is classified as \"{term}\" for a commodity when its retail price exceeds the wholesale price in the same market by more than 20 percent over the last 6 months.",
     "Is {m} an {term} market for {c} according to the rule in our documents?"),
    ("ranking",
     "A market is classified as \"{term}\" for a commodity when it has had the highest {pt} price of all markets in at least 9 of the last 12 months.",
     "According to our {policy}, is {m} currently an {term} market for {c}?"),
    ("group_scope",
     "A market is classified as \"{term}\" for a commodity when its average {pt} price over the last 12 months is more than 8 percent above the average of the markets in the {group} only.",
     "Under the {policy}, how many markets are currently classified as {term} for {c}?"),
    ("absolute_change_currency",
     "Forward contracts require {approval} when the {pt} price of the commodity has risen by more than 500 {cur} per kilogram over three months.",
     "Does the recent change in the {pt} price of {c} trigger the approval rule for forward contracts?"),
    ("double_negation",
     "A market is not treated as \"{term}\" for a commodity unless its average {pt} price over the last 12 months is no less than 8 percent above the national average for the same period.",
     "According to our {policy}, is {m} currently an {term} market for {c}?"),
    ("disjunction",
     "A market is classified as \"{term}\" for a commodity when its average {pt} price over the last 12 months is more than 8 percent above the national average, or its price has risen by more than 20 percent over the last three months.",
     "Under the {policy}, is {m} currently an {term} market for {c}?"),
    ("regional_exception",
     "A market is classified as \"{term}\" for a commodity when its average {pt} price over the last 12 months is more than 8 percent above the national average for the same period, except for markets in the {group}, which are assessed against the regional average instead.",
     "Does the {policy} classify {m} as {term} for {c} at the moment?"),
    ("rule_absent_stock", None,
     "Under our reorder rule, does the current stock of {c} at the depot require a new purchase order?"),
    ("rule_absent_insurance", None,
     "According to our insurance policy, are deliveries of {c} from {m} covered this month?"),
    ("rule_absent_credit", None,
     "Under the credit policy, is the supplier in {m} still within its credit limit for {c}?"),
    ("rule_absent_quality", None,
     "Does the moisture rule in our documents allow us to accept the {c} lot from {m} today?"),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--domain", default="vnm")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    d = DOM[a.domain]
    out = a.out or f"benchmark/oot_{a.domain}.jsonl"
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    items = []
    for i, (kind, ptxt, qtxt) in enumerate(ITEMS, 1):
        items.append({"id": f"OOT{i:03d}", "domain": a.domain, "question": qtxt.format(**d), "lang": "en", "rule_id": None,
                      "gold_doc": None, "slots": {"commodity": d["c"], "market": d["m"]}, "evidence": "mixed",
                      "decision_type": "compliance", "family": "oot", "oot_kind": kind, "perturbation": "oot" if ptxt else None,
                      "passage": ptxt.format(**d) if ptxt else None, "gold_ir": None, "gold_sql": None, "gold_quantities": None, "gold_value": None, "gold_text": None,
                      "gold_holds": None, "expected": "flag"})
    with open(out, "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    print(f"wrote {len(items)} out-of-template items to {out}")


if __name__ == "__main__":
    main()
