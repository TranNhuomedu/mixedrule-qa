"""Generate question/SQL pairs for supervised fine-tuning of the text-to-SQL model.

Usage: python -m agrisme_open.make_sft_data --db data/agriprice.db --out data/sft --n 3000

Pairs are produced from templates instantiated with real commodities, markets, regions and years from the
database, each with several English and Vietnamese paraphrases. Every SQL is executed and pairs whose SQL
fails or returns NULL are discarded. Output: train.jsonl / dev.jsonl in chat format
({"messages":[{"role":"system",...},{"role":"user",...},{"role":"assistant",...}]}).
Optionally append a Spider subset (--spider path/to/spider/train_spider.json) for schema generality.
Held-out template families (--holdout_family) let you measure generalisation to unseen question types.
"""
import argparse
import json
import os
import random
import sqlite3

from .prompts import SQL_SYSTEM

BASE = ("FROM prices p JOIN commodities c ON p.commodity_id=c.commodity_id JOIN markets m ON p.market_id=m.market_id "
        "WHERE p.pricetype='{pt}' AND p.priceflag='actual'")  # {pt} filled per example

# family -> list of (paraphrases, sql_template). Placeholders: {c} commodity, {m} market, {r} region, {y} year, {y2} year2, {mo} month
TEMPLATES = {
    "avg_year": ([
        "What was the average {ptw} price of {c} in {y}?",
        "Average price of {c} across all markets in {y}?",
        "Giá {ptv} trung bình của {c} năm {y} là bao nhiêu?",
        "Cho tôi giá trung bình mặt hàng {c} trong năm {y}."],
        f"SELECT AVG(p.price) {BASE} AND c.commodity='{{c}}' AND p.year={{y}}"),
    "avg_year_market": ([
        "What was the average {ptw} price of {c} in {m} in {y}?",
        "How much did {c} cost on average in {m} during {y}?",
        "Giá trung bình của {c} tại {m} năm {y}?",
        "Ở {m}, {c} có giá bao nhiêu trung bình trong năm {y}?"],
        f"SELECT AVG(p.price) {BASE} AND c.commodity='{{c}}' AND m.market='{{m}}' AND p.year={{y}}"),
    "max_market": ([
        "Which market had the highest average price of {c} in {y}?",
        "Where was {c} most expensive in {y}?",
        "Thị trường nào có giá {c} cao nhất năm {y}?"],
        f"SELECT m.market, AVG(p.price) AS avg_price {BASE} AND c.commodity='{{c}}' AND p.year={{y}} GROUP BY m.market ORDER BY avg_price DESC LIMIT 1"),
    "min_market": ([
        "Which market had the lowest average price of {c} in {y}?",
        "Where was {c} cheapest in {y}?",
        "{c} rẻ nhất ở thị trường nào trong năm {y}?"],
        f"SELECT m.market, AVG(p.price) AS avg_price {BASE} AND c.commodity='{{c}}' AND p.year={{y}} GROUP BY m.market ORDER BY avg_price ASC LIMIT 1"),
    "yoy_change": ([
        "By what percentage did the average price of {c} change from {y2} to {y}?",
        "Percentage change in {c} price between {y2} and {y}?",
        "Giá {c} thay đổi bao nhiêu phần trăm từ {y2} sang {y}?"],
        f"SELECT 100.0*(a.p-b.p)/b.p FROM (SELECT AVG(p.price) p {BASE} AND c.commodity='{{c}}' AND p.year={{y}}) a, "
        f"(SELECT AVG(p.price) p {BASE} AND c.commodity='{{c}}' AND p.year={{y2}}) b"),
    "monthly_series": ([
        "Show the monthly average price of {c} in {m} for {y}.",
        "Monthly {c} prices in {m} during {y}?",
        "Liệt kê giá {c} theo tháng tại {m} năm {y}."],
        f"SELECT p.month, AVG(p.price) AS avg_price {BASE} AND c.commodity='{{c}}' AND m.market='{{m}}' AND p.year={{y}} GROUP BY p.month ORDER BY p.month"),
    "region_avg": ([
        "What was the average price of {c} in the {r} in {y}?",
        "Average {c} price for {r} markets in {y}?",
        "Giá trung bình {c} ở khu vực {r} năm {y}?"],
        f"SELECT AVG(p.price) {BASE} AND c.commodity='{{c}}' AND m.region='{{r}}' AND p.year={{y}}"),
    "peak_month": ([
        "In which month is {c} usually most expensive?",
        "Which calendar month has the highest average {c} price?",
        "{c} thường đắt nhất vào tháng mấy?"],
        f"SELECT p.month, AVG(p.price) AS avg_price {BASE} AND c.commodity='{{c}}' GROUP BY p.month ORDER BY avg_price DESC LIMIT 1"),
    "count_markets_commodity": ([
        "How many markets reported a price for {c} in {y}?",
        "Number of markets with {c} prices in {y}?",
        "Có bao nhiêu thị trường ghi nhận giá {c} năm {y}?"],
        f"SELECT COUNT(DISTINCT m.market) {BASE} AND c.commodity='{{c}}' AND p.year={{y}}"),
    "latest_price": ([
        "What is the latest {ptw} price of {c} in {m}?",
        "Most recent price of {c} at {m}?",
        "Giá {c} mới nhất tại {m} là bao nhiêu?"],
        f"SELECT p.date, p.price {BASE} AND c.commodity='{{c}}' AND m.market='{{m}}' ORDER BY p.date DESC LIMIT 1"),
    "top_commodity_increase": ([
        "Which commodity increased the most in price from {y2} to {y}?",
        "Largest year-on-year price increase between {y2} and {y}: which commodity?",
        "Mặt hàng nào tăng giá mạnh nhất từ {y2} đến {y}?"],
        f"SELECT c.commodity, 100.0*(AVG(CASE WHEN p.year={{y}} THEN p.price END)-AVG(CASE WHEN p.year={{y2}} THEN p.price END))"
        f"/AVG(CASE WHEN p.year={{y2}} THEN p.price END) AS chg {BASE} AND p.year IN ({{y}},{{y2}}) GROUP BY c.commodity ORDER BY chg DESC LIMIT 1"),
    "volatility": ([
        "How volatile was the price of {c} in {m} in {y}? Give min and max.",
        "Minimum and maximum {c} price in {m} during {y}?",
        "Giá {c} tại {m} năm {y} dao động từ bao nhiêu đến bao nhiêu?"],
        f"SELECT MIN(p.price), MAX(p.price) {BASE} AND c.commodity='{{c}}' AND m.market='{{m}}' AND p.year={{y}}"),
    "compare_markets": ([
        "Compare the average price of {c} in {m} and {m2} in {y}.",
        "{c}: {m} versus {m2} in {y}, average price?",
        "So sánh giá {c} giữa {m} và {m2} năm {y}."],
        f"SELECT m.market, AVG(p.price) {BASE} AND c.commodity='{{c}}' AND m.market IN ('{{m}}','{{m2}}') AND p.year={{y}} GROUP BY m.market"),
    "usd_avg": ([
        "What was the average price of {c} in USD in {y}?",
        "Average {c} price in US dollars for {y}?",
        "Giá trung bình {c} năm {y} tính bằng USD?"],
        f"SELECT AVG(p.usdprice) {BASE} AND c.commodity='{{c}}' AND p.year={{y}}"),
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/agriprice_eval.db")
    ap.add_argument("--out", default="data/sft")
    ap.add_argument("--n", type=int, default=3000)
    ap.add_argument("--dev_frac", type=float, default=0.1)
    ap.add_argument("--holdout_family", nargs="*", default=["compare_markets", "volatility"], help="families kept out of train for generalisation test")
    ap.add_argument("--spider", default=None, help="optional path to Spider train_spider.json to mix in")
    ap.add_argument("--leak", type=int, default=0, help="move this many examples of EACH held-out family into train (learning-curve experiment)")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    conn = sqlite3.connect(a.db)
    commodities = [r[0] for r in conn.execute("SELECT commodity FROM commodities")]
    markets = [r[0] for r in conn.execute("SELECT market FROM markets")]
    regions = [r[0] for r in conn.execute("SELECT DISTINCT region FROM markets")]
    years = [r[0] for r in conn.execute("SELECT DISTINCT year FROM prices ORDER BY year")]
    pts = [r[0] for r in conn.execute("SELECT pricetype FROM prices WHERE priceflag='actual' GROUP BY 1 ORDER BY COUNT(*) DESC")]
    PTV = {"Retail": "bán lẻ", "Wholesale": "bán buôn", "Producer": "tại cổng trại"}
    os.makedirs(a.out, exist_ok=True)

    seen, train, dev, heldout = set(), [], [], []
    fams = list(TEMPLATES)
    tries = 0
    while len(train) + len(dev) + len(heldout) < a.n and tries < a.n * 20:
        tries += 1
        fam = rng.choice(fams)
        paras, tmpl = TEMPLATES[fam]
        y = rng.choice(years[1:])
        PT = pts[0] if rng.random() < 0.8 or len(pts) == 1 else rng.choice(pts)
        slots = dict(c=rng.choice(commodities), m=rng.choice(markets), m2=rng.choice(markets), r=rng.choice(regions),
                     y=y, y2=y - rng.choice([1, 2, 3]), mo=rng.randint(1, 12), pt=PT, ptw=PT.lower(), ptv=PTV.get(PT, PT.lower()))
        if slots["m2"] == slots["m"]:
            continue
        question = rng.choice(paras).format(**slots)
        sql = tmpl.format(**slots)
        if question in seen:
            continue
        try:
            rows = conn.execute(sql).fetchall()
        except sqlite3.Error:
            continue
        if not rows or all(v is None for v in rows[0]):
            continue
        seen.add(question)
        ex = {"messages": [{"role": "system", "content": SQL_SYSTEM}, {"role": "user", "content": question},
                           {"role": "assistant", "content": sql}], "family": fam}
        if fam in a.holdout_family:
            heldout.append(ex)
        elif rng.random() < a.dev_frac:
            dev.append(ex)
        else:
            train.append(ex)

    if a.leak:
        moved = []
        for fam in a.holdout_family:
            fam_ex = [e for e in heldout if e["family"] == fam][: a.leak]
            moved += fam_ex
        heldout = [e for e in heldout if e not in moved]
        train += moved
        rng.shuffle(train)
        print(f"leak: moved {len(moved)} held-out examples into train")
    if a.spider and os.path.exists(a.spider):
        sp = json.load(open(a.spider))
        rng.shuffle(sp)
        for s in sp[: len(train) // 2]:  # keep the domain data dominant
            train.append({"messages": [{"role": "system", "content": f"You write SQLite SQL. Database: {s['db_id']}. Return only the SQL."},
                                       {"role": "user", "content": s["question"]}, {"role": "assistant", "content": s["query"]}], "family": "spider"})
        rng.shuffle(train)
    for name, data in (("train", train), ("dev", dev), ("heldout_families", heldout)):
        with open(os.path.join(a.out, f"{name}.jsonl"), "w", encoding="utf-8") as f:
            for ex in data:
                f.write(json.dumps(ex, ensure_ascii=False) + "\n")
        print(name, len(data))


if __name__ == "__main__":
    main()
