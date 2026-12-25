"""Prepare the structured store from the WFP Food Prices dataset for Viet Nam (open data).

Sources (all free):
  HDX:    https://data.humdata.org/dataset/wfp-food-prices-for-viet-nam   (file: wfp_food_prices_vnm.csv)
  Kaggle: search "Global Food Prices Database (WFP)" and filter countryiso3 == 'VNM'
  Global: https://data.humdata.org/dataset/global-wfp-food-prices

Usage:
  python -m agrisme_open.prepare_data --csv data/raw/wfp_food_prices_vnm.csv --db data/agriprice.db
  python -m agrisme_open.prepare_data --synthetic --db data/agriprice.db      # offline fallback, same schema
  # second domain (paper 2): Kenya extract from https://data.humdata.org/dataset/wfp-food-prices-for-kenya
  python -m agrisme_open.prepare_data --csv data/raw/wfp_food_prices_ken.csv --country ken --one-unit \
        --db data/agriprice_ken.db --eval_db data/agriprice_ken_eval.db

The HDX file has an HXL tag row as its second line (#date, #adm1+name, ...), which is skipped.
Columns: date, admin1, admin2, market, latitude, longitude, category, commodity, unit,
         priceflag, pricetype, currency, price, usdprice
"""
import argparse
import math
import os
import random
import sqlite3
from datetime import date

import pandas as pd

SCHEMA = """
CREATE TABLE markets (market_id INTEGER PRIMARY KEY, market TEXT, admin1 TEXT, admin2 TEXT,
    latitude REAL, longitude REAL, region TEXT);
CREATE TABLE commodities (commodity_id INTEGER PRIMARY KEY, commodity TEXT, category TEXT, unit TEXT);
CREATE TABLE prices (price_id INTEGER PRIMARY KEY, date DATE, year INTEGER, month INTEGER,
    market_id INTEGER, commodity_id INTEGER, pricetype TEXT, priceflag TEXT,
    currency TEXT, price REAL, usdprice REAL,
    FOREIGN KEY(market_id) REFERENCES markets(market_id),
    FOREIGN KEY(commodity_id) REFERENCES commodities(commodity_id));
CREATE INDEX idx_prices_cm ON prices(commodity_id, market_id, date);
"""

# Mekong Delta provinces (GSO classification) used to derive the `region` column
MEKONG = {"An Giang", "Bac Lieu", "Ben Tre", "Ca Mau", "Can Tho", "Dong Thap", "Hau Giang", "Kien Giang",
          "Long An", "Soc Trang", "Tien Giang", "Tra Vinh", "Vinh Long"}


def region_of(admin1, country: str = "vnm") -> str:
    if admin1 is None or not isinstance(admin1, str):  # NaN / missing first-level area in some WFP extracts
        admin1 = ""
    a = admin1.replace("Tỉnh ", "").replace("Thành phố ", "").strip()
    if country != "vnm":  # other WFP extracts: the first-level administrative area is the region
        return a or "Other"
    if a in MEKONG:
        return "Mekong Delta"
    if a in {"Ha Noi", "Hanoi", "Hai Phong", "Da Nang", "Ho Chi Minh City", "Ho Chi Minh"}:
        return "Major city"
    return "Other"


def load_wfp_csv(path: str) -> pd.DataFrame:
    df = pd.read_csv(path, low_memory=False)
    if str(df.iloc[0, 0]).startswith("#"):  # HXL tag row
        df = df.iloc[1:].reset_index(drop=True)
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    for c in ("price", "usdprice", "latitude", "longitude"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna(subset=["date", "price", "commodity", "market"])
    for c in ("admin1", "admin2", "category", "unit", "priceflag", "pricetype", "currency"):
        if c in df.columns:
            df[c] = df[c].where(df[c].notna(), None).astype(object)
    if "admin1" in df.columns:
        df["admin1"] = df["admin1"].where(df["admin1"].notna(), df["market"])  # missing area -> the market's own name
    if "priceflag" in df.columns:
        df["priceflag"] = df["priceflag"].fillna("actual")
    if "pricetype" in df.columns:
        df["pricetype"] = df["pricetype"].fillna("Retail")
    # Newer HDX files already carry WFP's own market_id / commodity_id columns; they are
    # rebuilt below from (market) and (commodity, unit), so drop them to avoid merge suffixes.
    df = df.drop(columns=[c for c in ("market_id", "commodity_id") if c in df.columns])
    for c in ("admin1", "admin2", "category", "unit", "priceflag", "pricetype", "currency"):
        if c not in df.columns:
            df[c] = None
    return df


def synthetic_wfp(seed=42, start=2008, end=2024) -> pd.DataFrame:
    """Synthetic table in the exact WFP layout, for offline smoke tests only."""
    rng = random.Random(seed)
    markets = [("Ha Noi", "Ha Noi", 21.03, 105.85), ("Ho Chi Minh City", "Ho Chi Minh City", 10.78, 106.70),
               ("Can Tho", "Can Tho", 10.03, 105.78), ("Cao Lanh", "Dong Thap", 10.46, 105.63),
               ("Long Xuyen", "An Giang", 10.39, 105.44), ("Da Nang", "Da Nang", 16.05, 108.20),
               ("My Tho", "Tien Giang", 10.36, 106.36), ("Hai Phong", "Hai Phong", 20.86, 106.68)]
    commodities = [("Rice", "cereals and tubers", "KG", 9000, 0.06), ("Maize", "cereals and tubers", "KG", 6000, 0.04),
                   ("Fish (fresh)", "meat, fish and eggs", "KG", 45000, 0.05), ("Sugar", "miscellaneous food", "KG", 14000, 0.02),
                   ("Oil (vegetable)", "oil and fats", "L", 28000, 0.03), ("Meat (pork)", "meat, fish and eggs", "KG", 70000, 0.08),
                   ("Eggs", "meat, fish and eggs", "10 pcs", 20000, 0.03)]
    rows = []
    for m, adm1, lat, lon in markets:
        mk_bias = rng.uniform(0.92, 1.08)
        for cname, cat, unit, base, seas in commodities:
            level = base * mk_bias
            for y in range(start, end + 1):
                for mo in range(1, 13):
                    t = (y - start) * 12 + mo
                    trend = (1 + 0.035) ** ((y - start) + mo / 12)
                    season = 1 + seas * math.sin(2 * math.pi * (mo - 2) / 12)
                    shock = 1.25 if (cname == "Meat (pork)" and y == 2019 and mo >= 6) else 1.0
                    noise = rng.gauss(1, 0.03)
                    p = round(level * trend * season * shock * noise, -1)
                    rows.append(dict(date=date(y, mo, 15).isoformat(), admin1=adm1, admin2=adm1, market=m,
                                     latitude=lat, longitude=lon, category=cat, commodity=cname, unit=unit,
                                     priceflag="actual", pricetype="Retail", currency="VND", price=p,
                                     usdprice=round(p / (16000 + 550 * (y - start)), 4)))
    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["date"])
    return df


def load_extra_csv(path: str, source: str = "extra") -> pd.DataFrame:
    """Load an additional 'long' price table and map it onto the WFP layout.

    Required columns: date, market, commodity, price. Optional: admin1, admin2, unit, pricetype,
    priceflag, currency, usdprice, category, latitude, longitude. Use this for FAO GIEWS FPMA exports,
    GSO/provincial bulletins, or Kaggle tables after renaming their columns.
    """
    df = pd.read_csv(path, low_memory=False)
    df.columns = [c.strip().lower() for c in df.columns]
    for need in ("date", "market", "commodity", "price"):
        if need not in df.columns:
            raise SystemExit(f"{path}: missing column '{need}'")
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["price"] = pd.to_numeric(df["price"], errors="coerce")
    df = df.dropna(subset=["date", "price"])
    df["date"] = df["date"].dt.to_period("M").dt.to_timestamp() + pd.Timedelta(days=14)  # align to the 15th like WFP
    defaults = dict(admin1=None, admin2=None, unit="KG", pricetype="Retail", priceflag="actual", currency="VND",
                    usdprice=None, category=None, latitude=None, longitude=None)
    for k, v in defaults.items():
        if k not in df.columns:
            df[k] = v
    df["admin1"] = df["admin1"].fillna(df["market"])
    df["source"] = source
    return df[["date", "admin1", "admin2", "market", "latitude", "longitude", "category", "commodity", "unit",
               "priceflag", "pricetype", "currency", "price", "usdprice", "source"]]


def keep_one_unit(df: pd.DataFrame) -> pd.DataFrame:
    """Keep, for each commodity name, only the unit with the most rows, so that a commodity name identifies one
    series (WFP extracts such as Kenya quote maize per KG and per 90 KG bag under the same name)."""
    counts = df.groupby(["commodity", "unit"]).size().reset_index(name="n")
    best = counts.sort_values("n", ascending=False).drop_duplicates("commodity")
    out = df.merge(best[["commodity", "unit"]], on=["commodity", "unit"])
    print(f"one unit per commodity: kept {len(out)} of {len(df)} rows, {out.commodity.nunique()} commodities")
    return out


def make_eval_db(db_path: str, eval_path: str):
    """Copy of the database with its last month removed (the predictive target month); all experiments run on it."""
    import shutil
    shutil.copyfile(db_path, eval_path)
    ev = sqlite3.connect(eval_path)
    last = ev.execute("SELECT MAX(date) FROM prices").fetchone()[0]
    n = ev.execute("DELETE FROM prices WHERE date=?", (last,)).rowcount
    ev.commit(); ev.execute("VACUUM"); ev.close()
    print(f"evaluation DB {eval_path}: removed {n} rows of {last}")


def build_db(df: pd.DataFrame, db_path: str, country: str = "vnm"):
    if os.path.exists(db_path):
        os.remove(db_path)
    conn = sqlite3.connect(db_path)
    conn.executescript(SCHEMA)
    mk = df[["market", "admin1", "admin2", "latitude", "longitude"]].drop_duplicates("market").reset_index(drop=True)
    mk["market_id"] = mk.index + 1
    mk["region"] = mk["admin1"].map(lambda a: region_of(a, country))
    cm = df[["commodity", "category", "unit"]].drop_duplicates(["commodity", "unit"]).reset_index(drop=True)
    cm["commodity_id"] = cm.index + 1
    mk[["market_id", "market", "admin1", "admin2", "latitude", "longitude", "region"]].to_sql("markets", conn, if_exists="append", index=False)
    cm[["commodity_id", "commodity", "category", "unit"]].to_sql("commodities", conn, if_exists="append", index=False)
    p = df.merge(mk[["market", "market_id"]], on="market").merge(cm[["commodity", "unit", "commodity_id"]], on=["commodity", "unit"])
    p["year"], p["month"] = p["date"].dt.year, p["date"].dt.month
    p["date"] = p["date"].dt.strftime("%Y-%m-%d")
    p[["date", "year", "month", "market_id", "commodity_id", "pricetype", "priceflag", "currency", "price", "usdprice"]].to_sql(
        "prices", conn, if_exists="append", index=False)
    conn.commit()
    for t in ("markets", "commodities", "prices"):
        print(t, conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
    print("date range", conn.execute("SELECT MIN(date), MAX(date) FROM prices").fetchone())
    conn.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default="data/raw/wfp_food_prices_vnm.csv")
    ap.add_argument("--db", default="data/agriprice.db")
    ap.add_argument("--synthetic", action="store_true", help="generate synthetic data in WFP layout (offline test)")
    ap.add_argument("--extra", nargs="*", default=[], help="additional long-format CSVs (date,market,commodity,price,...) to merge")
    ap.add_argument("--country", default="vnm", help="vnm (default) or another ISO3 code; sets the region column")
    ap.add_argument("--one-unit", action="store_true", help="keep one unit per commodity name (the one with most rows)")
    ap.add_argument("--eval_db", default=None, help="also write a copy with the last month removed")
    a = ap.parse_args()
    os.makedirs(os.path.dirname(a.db) or ".", exist_ok=True)
    if a.synthetic:
        print("WARNING: building SYNTHETIC data; download the real WFP file for the paper.")
        df = synthetic_wfp()
    else:
        if not os.path.exists(a.csv):
            raise SystemExit(f"{a.csv} not found. Download from HDX (see docstring) or run with --synthetic.")
        df = load_wfp_csv(a.csv)
        df["source"] = "WFP"
    for path in a.extra:
        ex = load_extra_csv(path, source=os.path.splitext(os.path.basename(path))[0])
        print(f"extra source {path}: {len(ex)} rows, {ex.commodity.nunique()} commodities, {ex.market.nunique()} markets")
        df = pd.concat([df, ex], ignore_index=True)
    df = df.drop_duplicates(subset=["date", "market", "commodity", "unit", "pricetype"], keep="first")
    if a.one_unit:
        df = keep_one_unit(df)
    print("commodities:", sorted(df.commodity.unique())[:15], "| markets:", sorted(df.market.unique())[:15])
    build_db(df, a.db, a.country)
    if a.eval_db:
        make_eval_db(a.db, a.eval_db)


if __name__ == "__main__":
    main()
