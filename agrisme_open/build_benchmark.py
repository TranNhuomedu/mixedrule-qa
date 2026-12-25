"""Build the AgriPrice-QA benchmark on the price database.

Usage: python -m agrisme_open.build_benchmark --db data/agriprice.db --out benchmark/agriprice_qa.jsonl

Item fields: id, question, decision_type {descriptive, diagnostic, predictive, compliance},
evidence {structured, unstructured, mixed, predictive}, gold_value, gold_text, gold_sql, gold_doc.
Structured ground truth is computed by executing gold_sql (model-independent). Predictive ground truth is the
ACTUAL price in the last month of the database. Each candidate question is attempted independently and is
dropped when the data cannot support it (e.g., only one commodity or one region), so the builder works on
small extracts as well as on the full multi-source database. Manager-elicited questions go into
benchmark/manual_questions.jsonl in the same format.
"""
import argparse
import json
import os
import sqlite3
from collections import Counter

BASE_T = """FROM prices p JOIN commodities c ON p.commodity_id=c.commodity_id JOIN markets m ON p.market_id=m.market_id
WHERE p.pricetype='{pt}' AND p.priceflag='actual'"""


def dominant_pricetype(conn):
    """Price type with the most observed rows ('Retail' or 'Wholesale'); questions name it explicitly."""
    r = conn.execute("SELECT pricetype, COUNT(*) n FROM prices WHERE priceflag='actual' GROUP BY 1 ORDER BY n DESC").fetchone()
    return r[0] if r else "Retail"


class Builder:
    def __init__(self, conn):
        self.conn, self.items, self.skipped = conn, [], 0

    def q(self, sql):
        return self.conn.execute(sql).fetchall()

    def first(self, sql):
        rows = self.q(sql)
        if not rows or rows[0][0] is None:
            raise LookupError
        return rows[0]

    def add(self, question, dtype, evidence, value=None, text=None, sql=None, doc=None):
        self.items.append(dict(id=f"Q{len(self.items)+1:03d}", question=question, decision_type=dtype, evidence=evidence,
                               gold_value=value, gold_text=text, gold_sql=sql, gold_doc=doc))

    def attempt(self, fn):
        try:
            fn()
        except LookupError:
            self.skipped += 1


def build(conn, full_conn=None):
    """conn: evaluation database (last month removed); full_conn: complete database, used only for predictive gold."""
    full_conn = full_conn or conn
    b = Builder(conn)
    PT = dominant_pricetype(conn)
    pt = PT.lower()
    BASE = BASE_T.format(pt=PT)
    # order commodities and markets by the amount of monthly retail data they carry, so that questions
    # are asked about the best-covered series first
    commodities = [r[0] for r in b.q(f"SELECT c.commodity, COUNT(*) n {BASE} GROUP BY c.commodity ORDER BY n DESC")]
    commodities += [r[0] for r in b.q("SELECT commodity FROM commodities") if r[0] not in commodities]
    markets = [r[0] for r in b.q(f"SELECT m.market, COUNT(*) n {BASE} GROUP BY m.market ORDER BY n DESC")]
    regions = [r[0] for r in b.q("SELECT DISTINCT region FROM markets")]
    years = [r[0] for r in b.q(f"SELECT p.year FROM (SELECT p.year, COUNT(DISTINCT p.month) mo {BASE} GROUP BY p.year) p WHERE mo >= 6 ORDER BY p.year")]
    if len(years) < 2:
        raise SystemExit("need at least two years of data")
    ly, py = years[-1], years[-2]
    max_date = b.q("SELECT MAX(date) FROM prices")[0][0]
    target_date = full_conn.execute("SELECT MAX(date) FROM prices").fetchone()[0]  # month withheld from the eval DB
    top = commodities[:4]
    rice = next((c for c in commodities if c.lower().startswith("rice")), top[0])

    # ---------- structured / descriptive ----------
    for c in top:
        def f(c=c):
            sql = f"SELECT AVG(p.price) {BASE} AND c.commodity='{c}' AND p.year={ly}"
            b.add(f"What was the average {pt} price of {c} across all markets in {ly}?", "descriptive", "structured", value=b.first(sql)[0], sql=sql)
        b.attempt(f)
    for c in top[:3]:
        for m in markets[:3]:
            def f(c=c, m=m):
                sql = f"SELECT AVG(p.price) {BASE} AND c.commodity='{c}' AND m.market='{m}' AND p.year={ly}"
                b.add(f"What was the average {pt} price of {c} in {m} in {ly}?", "descriptive", "structured", value=b.first(sql)[0], sql=sql)
            b.attempt(f)
    def f():
        sql = "SELECT MIN(date), MAX(date) FROM prices"
        r = b.first(sql)
        b.add("What period does our price database cover?", "descriptive", "structured", text=f"{r[0]} to {r[1]}", sql=sql)
    b.attempt(f)
    def f():
        sql = "SELECT COUNT(*) FROM markets"
        b.add("How many markets do we track?", "descriptive", "structured", value=b.first(sql)[0], sql=sql)
    b.attempt(f)
    def f():
        sql = "SELECT COUNT(*) FROM commodities"
        b.add("How many commodities do we track?", "descriptive", "structured", value=b.first(sql)[0], sql=sql)
    b.attempt(f)
    for c in top[:2]:
        def f(c=c):
            sql = f"SELECT m.market, AVG(p.price) AS avgp {BASE} AND c.commodity='{c}' AND p.year={ly} GROUP BY m.market ORDER BY avgp DESC LIMIT 1"
            r = b.first(sql)
            b.add(f"Which market had the highest average {pt} price of {c} in {ly}?", "descriptive", "structured", text=r[0], value=r[1], sql=sql)
            sql = f"SELECT m.market, AVG(p.price) AS avgp {BASE} AND c.commodity='{c}' AND p.year={ly} GROUP BY m.market ORDER BY avgp ASC LIMIT 1"
            r = b.first(sql)
            b.add(f"Where was {c} cheapest on average in {ly}?", "descriptive", "structured", text=r[0], value=r[1], sql=sql)
        b.attempt(f)
    for c in top[:2]:
        def f(c=c):
            sql = f"SELECT p.month, AVG(p.price) AS avgp {BASE} AND c.commodity='{c}' GROUP BY p.month ORDER BY avgp DESC LIMIT 1"
            b.add(f"In which calendar month is {c} usually most expensive?", "diagnostic", "structured", value=b.first(sql)[0], sql=sql)
        b.attempt(f)
    for y in years[-4:-1]:
        def f(y=y):
            sql = f"SELECT AVG(p.price) {BASE} AND c.commodity='{rice}' AND p.year={y}"
            b.add(f"What was the average {pt} price of {rice} in {y}?", "descriptive", "structured", value=b.first(sql)[0], sql=sql)
        b.attempt(f)
    for m in markets[:3]:
        def f(m=m):
            sql = f"SELECT MIN(p.price), MAX(p.price) {BASE} AND c.commodity='{rice}' AND m.market='{m}' AND p.year={ly}"
            r = b.first(sql)
            b.add(f"What were the minimum and maximum {pt} prices of {rice} in {m} in {ly}?", "descriptive", "structured", text=f"{r[0]:.0f} to {r[1]:.0f}", value=r[1], sql=sql)
        b.attempt(f)

    # ---------- structured / diagnostic ----------
    for c in top[:3]:
        def f(c=c):
            sql = f"""SELECT 100.0*(a.p-b.p)/b.p FROM (SELECT AVG(p.price) p {BASE} AND c.commodity='{c}' AND p.year={ly}) a,
                      (SELECT AVG(p.price) p {BASE} AND c.commodity='{c}' AND p.year={py}) b"""
            b.add(f"By what percentage did the average {pt} price of {c} change from {py} to {ly}?", "diagnostic", "structured", value=b.first(sql)[0], sql=sql)
        b.attempt(f)
    for y1, y2 in ((years[-6], years[-1]), (years[-11], years[-1])) if len(years) > 11 else ((years[0], years[-1]),):
        def f(y1=y1, y2=y2):
            sql = f"""SELECT 100.0*(a.p-b.p)/b.p FROM (SELECT AVG(p.price) p {BASE} AND c.commodity='{rice}' AND p.year={y2}) a,
                      (SELECT AVG(p.price) p {BASE} AND c.commodity='{rice}' AND p.year={y1}) b"""
            b.add(f"How much did the {pt} price of {rice} rise between {y1} and {y2}, in percent?", "diagnostic", "structured", value=b.first(sql)[0], sql=sql)
        b.attempt(f)
    def f():
        sql = f"SELECT p.year, AVG(p.price) AS avgp {BASE} AND c.commodity='{rice}' GROUP BY p.year ORDER BY avgp DESC LIMIT 1"
        b.add(f"Which year had the highest average {pt} price of {rice}?", "diagnostic", "structured", value=b.first(sql)[0], sql=sql)
    b.attempt(f)
    def f():
        sql = f"""SELECT y, 100.0*(a-LAG(a) OVER (ORDER BY y))/LAG(a) OVER (ORDER BY y) AS chg FROM
                  (SELECT p.year y, AVG(p.price) a {BASE} AND c.commodity='{rice}' GROUP BY p.year) ORDER BY chg DESC LIMIT 1"""
        r = b.first(sql)
        if r[1] is None:
            raise LookupError
        b.add(f"In which year did the {pt} price of {rice} increase the most compared with the previous year?", "diagnostic", "structured", value=r[0], sql=sql)
    b.attempt(f)
    if len(markets) >= 2:
        def f():
            m1, m2 = markets[0], markets[1]
            sql = f"""SELECT 100.0*(a.p-b.p)/b.p FROM (SELECT AVG(p.price) p {BASE} AND c.commodity='{rice}' AND m.market='{m1}' AND p.year={ly}) a,
                      (SELECT AVG(p.price) p {BASE} AND c.commodity='{rice}' AND m.market='{m2}' AND p.year={ly}) b"""
            b.add(f"How much higher, in percent, was the {rice} price in {m1} than in {m2} in {ly}?", "diagnostic", "structured", value=b.first(sql)[0], sql=sql)
        b.attempt(f)
    if len(commodities) >= 2:
        def f():
            sql = f"""SELECT c.commodity, 100.0*(AVG(CASE WHEN p.year={ly} THEN p.price END)-AVG(CASE WHEN p.year={py} THEN p.price END))
                      /AVG(CASE WHEN p.year={py} THEN p.price END) AS chg {BASE} AND p.year IN ({ly},{py}) GROUP BY c.commodity ORDER BY chg DESC LIMIT 1"""
            r = b.first(sql)
            b.add(f"Which commodity had the largest year-on-year price increase from {py} to {ly}?", "diagnostic", "structured", text=r[0], value=r[1], sql=sql)
        b.attempt(f)
    if len(regions) >= 2:
        def f():
            sql = f"SELECT m.region, AVG(p.price) {BASE} AND c.commodity='{rice}' AND p.year={ly} GROUP BY m.region ORDER BY 2 DESC LIMIT 1"
            r = b.first(sql)
            b.add(f"Which region had the highest average {rice} price in {ly}?", "diagnostic", "structured", text=r[0], value=r[1], sql=sql)
        b.attempt(f)

    # ---------- unstructured ----------
    U = [("What does the price flag 'forecast' mean in our price data?", "descriptive", None, "an imputed value", "wfp_data_dictionary.md"),
         ("In what unit is vegetable oil priced?", "descriptive", None, "per litre", "wfp_data_dictionary.md"),
         ("Are wholesale prices usually higher or lower than retail prices?", "descriptive", None, "lower", "wfp_data_dictionary.md"),
         ("Which provinces are labelled Mekong Delta in the region attribute?", "descriptive", None, "13 provinces", "wfp_data_dictionary.md"),
         ("What certificate does an enterprise need to export rice?", "compliance", None, "rice export business certificate", "rice_export_policy.md"),
         ("When do forward rice contracts longer than 60 days need approval by the general director?", "compliance", None, "rises by more than 10 percent over three months", "rice_export_policy.md"),
         ("What is the internal residue action threshold for EU shipments?", "compliance", 0.10, "0.10 mg/kg", "eu_mrl_summary.md"),
         ("Is heat treatment required for mango exported to China?", "compliance", None, "not required", "china_protocol_summary.md"),
         ("How is a market classified as expensive for a commodity?", "compliance", None, "8 percent above the national average", "procurement_policy.md"),
         ("What are the standard payment terms for EU customers?", "descriptive", 45, "45 days", "procurement_policy.md"),
         ("What forecast horizon do we use for procurement planning?", "descriptive", 3, "three months", "procurement_policy.md")]
    for qtext, dtype, val, txt, doc in U:
        b.add(qtext, dtype, "unstructured", value=val, text=txt, doc=doc)

    # ---------- mixed ----------
    for c in top[:3]:
        def f(c=c):
            sql = f"""WITH last12 AS (SELECT p.market_id, p.price FROM prices p JOIN commodities c ON p.commodity_id=c.commodity_id
                      WHERE c.commodity='{c}' AND p.pricetype='{PT}' AND p.priceflag='actual' AND p.date > date('{max_date}','-12 months')),
                      nat AS (SELECT AVG(price) a FROM last12)
                      SELECT COUNT(*) FROM (SELECT market_id, AVG(price) mp FROM last12 GROUP BY market_id) x, nat WHERE x.mp > 1.08*nat.a"""
            b.add(f"According to our procurement policy, how many markets are currently classified as expensive for {c}?", "compliance", "mixed",
                  value=b.first(sql)[0], sql=sql, doc="procurement_policy.md")
        b.attempt(f)
    for c in top[:2]:
        def f(c=c):
            sql = f"""WITH cur AS (SELECT AVG(p.price) a {BASE} AND c.commodity='{c}' AND p.date > date('{max_date}','-12 months')),
                      prev AS (SELECT AVG(p.price) a {BASE} AND c.commodity='{c}' AND p.date > date('{max_date}','-24 months') AND p.date <= date('{max_date}','-12 months')),
                      q AS (SELECT AVG(p.price) a {BASE} AND c.commodity='{c}' AND p.year={ly} AND p.month IN (1,2,3))
                      SELECT q.a*(cur.a/prev.a) FROM cur, prev, q"""
            b.add(f"Following our budgeting rule, what purchase price per unit should we budget for {c} in the first quarter of next year?",
                  "predictive", "mixed", value=b.first(sql)[0], sql=sql, doc="procurement_policy.md")
        b.attempt(f)
    def f():
        sql = f"""WITH mth AS (SELECT p.date, AVG(p.price) a {BASE} AND c.commodity='{rice}' GROUP BY p.date ORDER BY p.date DESC LIMIT 4)
                  SELECT 100.0*((SELECT a FROM mth ORDER BY date DESC LIMIT 1)-(SELECT a FROM mth ORDER BY date ASC LIMIT 1))/(SELECT a FROM mth ORDER BY date ASC LIMIT 1)"""
        v = b.first(sql)[0]
        b.add(f"Has the domestic {pt} price of {rice} risen enough over the last three months to trigger the approval rule for long forward contracts? Give the percentage change.",
              "compliance", "mixed", value=v, text=("yes" if v > 10 else "no"), sql=sql, doc="rice_export_policy.md")
    b.attempt(f)
    def f():
        sql = "SELECT COUNT(*) FROM prices WHERE priceflag='forecast'"
        b.add("How many rows in our price table are imputed rather than observed?", "descriptive", "mixed", value=b.first(sql)[0], sql=sql, doc="wfp_data_dictionary.md")
    b.attempt(f)
    for m in markets[:2]:
        def f(m=m):
            sql = f"""SELECT 100.0*(a.p-n.p)/n.p FROM (SELECT AVG(p.price) p {BASE} AND c.commodity='{rice}' AND m.market='{m}' AND p.date > date('{max_date}','-12 months')) a,
                      (SELECT AVG(p.price) p {BASE} AND c.commodity='{rice}' AND p.date > date('{max_date}','-12 months')) n"""
            v = b.first(sql)[0]
            b.add(f"Is {m} currently an expensive market for {rice} under our procurement policy? Give its deviation from the national average in percent.",
                  "compliance", "mixed", value=v, text=("yes" if v > 8 else "no"), sql=sql, doc="procurement_policy.md")
        b.attempt(f)

    # ---------- predictive: gold = actual price in the withheld month, read from the FULL database ----------
    fb = Builder(full_conn)
    for c in top[:3]:
        for m in markets[:3]:
            def f(c=c, m=m):
                sql = f"SELECT AVG(p.price) {BASE} AND c.commodity='{c}' AND m.market='{m}' AND p.date='{target_date}'"
                b.add(f"What {pt} price of {c} in {m} should we expect for {target_date[:7]}?", "predictive", "predictive", value=fb.first(sql)[0], sql=None)
            b.attempt(f)
    return b.items, b.skipped


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/agriprice.db")
    ap.add_argument("--out", default="benchmark/agriprice_qa.jsonl")
    ap.add_argument("--eval_db", default="data/agriprice_eval.db", help="copy of --db with the last month removed; all experiments run on it")
    a = ap.parse_args()
    if not os.path.exists(a.db) or os.path.getsize(a.db) == 0:
        raise SystemExit(f"{a.db} missing or empty: run `python -m agrisme_open.prepare_data` first.")
    import shutil
    shutil.copyfile(a.db, a.eval_db)
    ev = sqlite3.connect(a.eval_db)
    last = ev.execute("SELECT MAX(date) FROM prices").fetchone()[0]
    n_del = ev.execute("DELETE FROM prices WHERE date=?", (last,)).rowcount
    ev.commit()
    print(f"evaluation DB {a.eval_db}: removed {n_del} rows of {last} (the predictive target month)")
    items, skipped = build(ev, sqlite3.connect(a.db))
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    print(len(items), "questions written,", skipped, "candidates skipped (unsupported by the data)")
    print("by evidence:", dict(Counter(i["evidence"] for i in items)))
    print("by decision:", dict(Counter(i["decision_type"] for i in items)))


if __name__ == "__main__":
    main()
