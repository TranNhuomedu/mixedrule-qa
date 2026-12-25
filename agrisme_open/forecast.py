"""Price forecasting tool used for predictive questions.

Trains one gradient-boosting model per (commodity, market) on lagged prices and calendar features,
evaluates on a chronological hold-out, and exposes forecast(commodity, market, horizon).

Usage:
  python -m agrisme_open.forecast --db data/agriprice.db --holdout 12 --out results/forecast_eval.csv
"""
import argparse
import json
import os
import sqlite3

import numpy as np
import pandas as pd

LAGS = (1, 2, 3, 6, 12)


def dominant_pricetype(conn):
    r = conn.execute("SELECT pricetype, COUNT(*) n FROM prices WHERE priceflag='actual' GROUP BY 1 ORDER BY n DESC").fetchone()
    return r[0] if r else "Retail"


def load_series(conn, commodity, market, pricetype=None):
    pricetype = pricetype or dominant_pricetype(conn)
    q = """SELECT p.date, AVG(p.price) AS price FROM prices p JOIN commodities c ON p.commodity_id=c.commodity_id
           JOIN markets m ON p.market_id=m.market_id WHERE c.commodity=? AND m.market=? AND p.pricetype=?
           AND p.priceflag='actual' GROUP BY p.date ORDER BY p.date"""
    s = pd.read_sql(q, conn, params=(commodity, market, pricetype), parse_dates=["date"]).set_index("date")["price"]
    return s.asfreq("MS", method=None) if len(s) and s.index.day.max() == 1 else s


def make_features(s: pd.Series) -> pd.DataFrame:
    df = pd.DataFrame({"y": s.values}, index=s.index)
    for l in LAGS:
        df[f"lag{l}"] = df["y"].shift(l)
    df["roll3"] = df["y"].shift(1).rolling(3).mean()
    df["roll12"] = df["y"].shift(1).rolling(12).mean()
    df["month"] = df.index.month
    df["t"] = np.arange(len(df))
    return df.dropna()


def fit(s: pd.Series):
    from sklearn.ensemble import GradientBoostingRegressor
    df = make_features(s)
    X, y = df.drop(columns="y"), df["y"]
    model = GradientBoostingRegressor(n_estimators=300, max_depth=3, learning_rate=0.05, subsample=0.8, random_state=0)
    model.fit(X, y)
    return model


def recursive_forecast(model, s: pd.Series, horizon: int):
    hist = s.copy()
    out = []
    for _ in range(horizon):
        nxt = hist.index[-1] + pd.DateOffset(months=1)
        hist.loc[nxt] = np.nan
        row = make_features(hist.ffill()).iloc[[-1]].drop(columns="y")
        yhat = float(model.predict(row)[0])
        hist.loc[nxt] = yhat
        out.append((nxt.strftime("%Y-%m"), round(yhat, 1)))
    return out


def seasonal_naive(s: pd.Series, horizon: int):
    return [float(s.iloc[-12 + i]) if len(s) >= 12 else float(s.iloc[-1]) for i in range(horizon)]


def mape(y, yhat):
    y, yhat = np.asarray(y, float), np.asarray(yhat, float)
    return float(np.mean(np.abs((y - yhat) / y)) * 100)


class Forecaster:
    def __init__(self, db_path):
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.cache = {}

    def forecast(self, commodity, market, horizon=3):
        key = (commodity, market)
        s = load_series(self.conn, commodity, market)
        if len(s) < 30:
            return {"error": f"not enough history for {commodity} in {market} ({len(s)} months)"}
        if key not in self.cache:
            self.cache[key] = fit(s)
        preds = recursive_forecast(self.cache[key], s, horizon)
        return {"commodity": commodity, "market": market, "last_observed": (s.index[-1].strftime("%Y-%m"), float(s.iloc[-1])),
                "forecast": preds, "model": "GradientBoosting(lags 1,2,3,6,12 + month)"}


def evaluate(db_path, holdout=12, horizon=3, out=None):
    conn = sqlite3.connect(db_path)
    pairs = conn.execute("""SELECT DISTINCT c.commodity, m.market FROM prices p JOIN commodities c ON p.commodity_id=c.commodity_id
                            JOIN markets m ON p.market_id=m.market_id WHERE p.pricetype=?""", (dominant_pricetype(conn),)).fetchall()
    rows = []
    for commodity, market in pairs:
        s = load_series(conn, commodity, market)
        if len(s) < 48:
            continue
        train, test = s.iloc[:-holdout], s.iloc[-holdout:]
        model = fit(train)
        # rolling-origin: forecast `horizon` steps at each origin in the hold-out window
        gb_err, sn_err = [], []
        for o in range(0, holdout - horizon + 1):
            hist = s.iloc[: len(train) + o]
            yhat = [v for _, v in recursive_forecast(model, hist, horizon)]
            ytrue = s.iloc[len(train) + o: len(train) + o + horizon].values
            gb_err.append(mape(ytrue, yhat))
            sn_err.append(mape(ytrue, seasonal_naive(hist, horizon)))
        rows.append(dict(commodity=commodity, market=market, n_months=len(s), gbm_mape=np.mean(gb_err), snaive_mape=np.mean(sn_err)))
        print(f"{commodity:18s} {market:18s} GBM MAPE={np.mean(gb_err):5.1f}%  seasonal-naive={np.mean(sn_err):5.1f}%")
    df = pd.DataFrame(rows)
    if out:
        os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
        df.to_csv(out, index=False)
        summ = {"n_series": len(df), "gbm_mape_mean": float(df.gbm_mape.mean()), "snaive_mape_mean": float(df.snaive_mape.mean())}
        json.dump(summ, open(out.replace(".csv", "_summary.json"), "w", encoding="utf-8"), indent=2)
        print(summ)
    return df


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/agriprice_eval.db")
    ap.add_argument("--holdout", type=int, default=12)
    ap.add_argument("--horizon", type=int, default=3)
    ap.add_argument("--out", default="results/forecast_eval.csv")
    a = ap.parse_args()
    evaluate(a.db, a.holdout, a.horizon, a.out)
