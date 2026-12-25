"""Convert exports from FAO GIEWS FPMA and FAOSTAT into the long format accepted by prepare_data --extra.

FPMA Tool (https://fpma.fao.org): open Viet Nam, pick a series, use the export button, and save each file as
    data/raw/fpma/<Commodity>__<Market>__<Retail|Wholesale|Export>.csv      e.g. Rice__Ha Noi__Retail.csv
The script reads the first date-like column and the first numeric price column of each file, and takes
commodity / market / price type from the file name (double underscore separated).

FAOSTAT (https://www.fao.org/faostat): domain "Prices > Producer Prices", Area = Viet Nam, Element = Producer
Price (LCU/tonne), monthly or annual; download CSV to data/raw/faostat_vnm.csv. Monthly rows are used when
present; annual rows are placed on July 15. Prices per tonne are converted to per kg.

Usage:
  python -m agrisme_open.convert_sources --fpma_dir data/raw/fpma --out data/raw/fpma_vnm.csv
  python -m agrisme_open.convert_sources --faostat data/raw/faostat_vnm.csv --out data/raw/faostat_vnm_long.csv
Then:
  python -m agrisme_open.prepare_data --csv data/raw/wfp_food_prices_vnm.csv --extra data/raw/fpma_vnm.csv data/raw/faostat_vnm_long.csv
"""
import argparse
import glob
import os

import pandas as pd

MONTHS = {m: i for i, m in enumerate(["January", "February", "March", "April", "May", "June", "July", "August",
                                      "September", "October", "November", "December"], 1)}


def read_fpma_file(path):
    name = os.path.splitext(os.path.basename(path))[0]
    parts = [p.strip() for p in name.split("__")]
    if len(parts) < 2:
        raise SystemExit(f"{path}: name must be <Commodity>__<Market>__<PriceType>.csv")
    commodity, market = parts[0], parts[1]
    pricetype = parts[2] if len(parts) > 2 else "Retail"
    # FPMA exports sometimes have metadata lines before the header; find the header row
    raw = open(path, encoding="utf-8-sig").read().splitlines()
    hdr = next((i for i, l in enumerate(raw) if "date" in l.lower() or "month" in l.lower()), 0)
    df = pd.read_csv(path, skiprows=hdr, encoding="utf-8-sig")
    df.columns = [str(c).strip() for c in df.columns]
    date_col = next((c for c in df.columns if "date" in c.lower() or "month" in c.lower() or "period" in c.lower()), df.columns[0])
    num_cols = [c for c in df.columns if c != date_col and pd.to_numeric(df[c], errors="coerce").notna().mean() > 0.5]
    if not num_cols:
        raise SystemExit(f"{path}: no numeric price column found; columns = {list(df.columns)}")
    price_col = next((c for c in num_cols if "vnd" in c.lower() or "local" in c.lower() or "price" in c.lower()), num_cols[0])
    out = pd.DataFrame({"date": pd.to_datetime(df[date_col], errors="coerce"), "price": pd.to_numeric(df[price_col], errors="coerce")})
    out = out.dropna()
    out["market"], out["commodity"], out["pricetype"] = market, commodity, pricetype
    out["unit"] = "KG"
    out["currency"] = "USD" if "usd" in price_col.lower() else "VND"
    usd = next((c for c in num_cols if "usd" in c.lower()), None)
    if usd and usd != price_col:
        out["usdprice"] = pd.to_numeric(df.loc[out.index, usd], errors="coerce")
    print(f"{os.path.basename(path)}: {len(out)} rows, {out.date.min().date()} .. {out.date.max().date()}, column '{price_col}'")
    return out


def convert_fpma(fpma_dir):
    files = sorted(glob.glob(os.path.join(fpma_dir, "*.csv")) + glob.glob(os.path.join(fpma_dir, "*.xlsx")))
    if not files:
        raise SystemExit(f"no files in {fpma_dir}")
    frames = []
    for f in files:
        if f.endswith(".xlsx"):
            tmp = f[:-5] + ".csv"
            pd.read_excel(f).to_csv(tmp, index=False)
            f = tmp
        frames.append(read_fpma_file(f))
    return pd.concat(frames, ignore_index=True)


def convert_faostat(path):
    df = pd.read_csv(path, low_memory=False)
    df.columns = [c.strip() for c in df.columns]
    df = df[df["Element"].str.contains("Producer Price", case=False, na=False)]
    lcu = df[df["Element"].str.contains("LCU", case=False, na=False)]
    if len(lcu):
        df = lcu
    if "Months" in df.columns:
        df["month"] = df["Months"].map(MONTHS)
        annual = df["month"].isna()
        df.loc[annual, "month"] = 7
    else:
        df["month"] = 7
    df["date"] = pd.to_datetime(dict(year=df["Year"].astype(int), month=df["month"].astype(int), day=15))
    per_tonne = df["Unit"].str.contains("tonne", case=False, na=False)
    price = pd.to_numeric(df["Value"], errors="coerce")
    price = price.where(~per_tonne, price / 1000.0)  # -> per kg
    out = pd.DataFrame({"date": df["date"], "market": "Viet Nam (farm gate)", "admin1": "National", "commodity": df["Item"],
                        "price": price, "pricetype": "Producer", "unit": "KG", "currency": "VND"}).dropna(subset=["price"])
    print(f"FAOSTAT: {len(out)} rows, {out.commodity.nunique()} items, {out.date.min().date()} .. {out.date.max().date()}")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fpma_dir")
    ap.add_argument("--faostat")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    if a.fpma_dir:
        out = convert_fpma(a.fpma_dir)
    elif a.faostat:
        out = convert_faostat(a.faostat)
    else:
        raise SystemExit("give --fpma_dir or --faostat")
    out.to_csv(a.out, index=False)
    print("wrote", a.out, len(out), "rows")


if __name__ == "__main__":
    main()
