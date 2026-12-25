"""Execution-accuracy evaluation of a text-to-SQL model (base or fine-tuned) on dev / held-out families.

Usage:
  LLM_MODEL=qwen2.5-coder:7b python -m agrisme_open.eval_text2sql --split data/sft/dev.jsonl
  LLM_MODEL=t2sql-7b        python -m agrisme_open.eval_text2sql --split data/sft/heldout_families.jsonl --tag finetuned
Execution accuracy = predicted SQL executes and returns the same result set as the gold SQL (order-insensitive).
"""
import argparse
import json
import os
import re
import sqlite3
from collections import defaultdict

from .llm import get_llm
from .prompts import SQL_SYSTEM


def norm(rows):
    out = []
    for r in rows:
        out.append(tuple(round(v, 2) if isinstance(v, float) else v for v in r))
    return sorted(out, key=str)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/agriprice_eval.db")
    ap.add_argument("--split", default="data/sft/dev.jsonl")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--tag", default="base")
    ap.add_argument("--out", default="results")
    a = ap.parse_args()
    llm = get_llm()
    conn = sqlite3.connect(a.db)
    data = [json.loads(l) for l in open(a.split, encoding="utf-8")]
    if a.limit:
        data = data[: a.limit]
    per_family, rows = defaultdict(list), []
    for ex in data:
        q, gold = ex["messages"][1]["content"], ex["messages"][2]["content"]
        pred = llm.chat(SQL_SYSTEM, q, max_tokens=400)
        pred = re.sub(r"```(?:sql)?", "", pred).strip().rstrip(";")
        ok, err = 0, None
        try:
            ok = int(norm(conn.execute(pred).fetchall()) == norm(conn.execute(gold).fetchall()))
        except sqlite3.Error as e:
            err = str(e)
        per_family[ex.get("family", "?")].append(ok)
        rows.append({"question": q, "gold": gold, "pred": pred, "exec_match": ok, "error": err})
    os.makedirs(a.out, exist_ok=True)
    name = os.path.splitext(os.path.basename(a.split))[0]
    json.dump(rows, open(f"{a.out}/t2sql_{a.tag}_{name}.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    summary = {f: sum(v) / len(v) for f, v in per_family.items()}
    summary["overall"] = sum(r["exec_match"] for r in rows) / len(rows)
    summary["n"] = len(rows)
    json.dump(summary, open(f"{a.out}/t2sql_{a.tag}_{name}_summary.json", "w", encoding="utf-8"), indent=2)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
