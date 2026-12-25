"""Check that a benchmark file was built on the given database: every gold SQL must return a non-empty row.
  python -m agrisme_open.check_bench --bench benchmark/agriprice_qa.jsonl --db data/agriprice_eval.db
Exit code 1 when any question fails (then rebuild with: python -m agrisme_open.build_benchmark)."""
import argparse
import json
import sqlite3
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bench", default="benchmark/agriprice_qa.jsonl")
    ap.add_argument("--db", default="data/agriprice_eval.db")
    a = ap.parse_args()
    conn = sqlite3.connect(a.db)
    items = [json.loads(l) for l in open(a.bench, encoding="utf-8")]
    bad = []
    for it in items:
        sqls = it.get("gold_sql")
        if not sqls or it.get("evidence") == "predictive":
            continue
        for s in (sqls.values() if isinstance(sqls, dict) else [sqls]):
            try:
                row = conn.execute(s).fetchone()
            except sqlite3.Error as e:
                row = None
            if row is None or all(v is None for v in row):
                bad.append(it["id"]); break
    pts = conn.execute("SELECT pricetype, COUNT(*) FROM prices GROUP BY 1").fetchall()
    print(f"{a.bench}: {len(items)} questions; database price types {pts}; questions with empty gold SQL: {len(bad)} {bad[:8]}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
