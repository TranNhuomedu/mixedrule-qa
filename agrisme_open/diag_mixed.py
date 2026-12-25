"""Print, for every mixed question of a run, the gold answer, the rule module's computed result and the generated
answer, to see whether an error comes from the rule computation, the generator's wording or the scorer.
  python -m agrisme_open.diag_mixed results/rules_v1 --mode hybrid_rules --out results/rules_v1/mixed_diag.txt"""
import argparse
import json
import os


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--mode", default="hybrid_rules")
    ap.add_argument("--bench", default="benchmark/agriprice_qa.jsonl")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    items = {json.loads(l)["id"]: json.loads(l) for l in open(a.bench, encoding="utf-8")}
    lines = []
    for l in open(os.path.join(a.run, f"predictions_{a.mode}.jsonl"), encoding="utf-8"):
        r = json.loads(l)
        m = r.get("metrics", {})
        it = items.get(m.get("id"), {})
        if it.get("evidence") != "mixed":
            continue
        rule = r.get("rule") or {}
        res = rule.get("result") or {}
        lines += [f"=== {m.get('id')} correct={m.get('correct')} route={r.get('route')}",
                  f"Q: {r.get('question')}",
                  f"gold: value={it.get('gold_value')} text={it.get('gold_text')}",
                  f"rule: id={rule.get('rule_id')} verdict={res.get('verdict')} result={res.get('result')} "
                  f"holds={res.get('holds')} deviation={res.get('deviation_percent')} error={res.get('error')}",
                  "quantities: " + "; ".join(f"{q.get('name')}={q.get('value')}" for q in rule.get("quantities", [])),
                  f"answer: {r.get('answer')}", f"value: {r.get('value')}", ""]
    text = "\n".join(lines)
    print(text)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(text)


if __name__ == "__main__":
    main()
