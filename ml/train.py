"""Gunluk EV sarj talebi tahmini: DB'den oku -> model egit -> sonuclari DB'ye yaz.

En iyi model (en dusuk MAE) tum veriyle yeniden egitilir ve verinin bittigi
gunden sonraki 7 gun tahmin edilip next_forecasts tablosuna yazilir.

Calistirma (Proje klasorunde, Docker DB acikken):
    pip install -r ml/requirements.txt
    python ml/train.py
Baglanti bilgileri .env dosyasindan okunur (POSTGRES_DB / USER / PASSWORD).
"""
import os
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg2
from sklearn.base import clone
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error

warnings.filterwarnings("ignore", message="pandas only supports SQLAlchemy")

TEST_START = "2026-10-01"      # bundan oncesi egitim, bundan sonrasi test
LAST_FULL_DAY = "2026-11-27"   # 28 Kasim eksik gun, disarida


def load_env():
    env = Path(__file__).resolve().parent.parent / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def connect():
    load_env()
    return psycopg2.connect(
        host=os.getenv("PGHOST", "localhost"),
        port=os.getenv("PGPORT", "5432"),
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
    )


def read_daily(conn):
    # Veri SQL ile DB'den okunur (elle CSV yok).
    df = pd.read_sql(
        "SELECT day, sessions, total_kwh FROM daily_demand WHERE day <= %s ORDER BY day",
        conn, params=(LAST_FULL_DAY,), parse_dates=["day"],
    ).set_index("day")
    full = pd.date_range(df.index.min(), df.index.max(), freq="D")
    missing = full.difference(df.index)
    if len(missing):
        print(f"Uyari: {len(missing)} gun temiz oturum icermiyor, 0 kabul edildi: "
              f"{[d.date().isoformat() for d in missing]}")
    df = df.reindex(full).fillna(0.0)
    df["total_kwh"] = df["total_kwh"].astype(float)
    return df


def make_features(df):
    s = df["total_kwh"]
    X = pd.DataFrame(index=df.index)
    X["dow"] = df.index.day_of_week
    X["is_weekend"] = (X["dow"] >= 5).astype(int)
    X["month"] = df.index.month
    X["lag_1"] = s.shift(1)               # dunku talep
    X["lag_7"] = s.shift(7)               # gecen haftanin ayni gunu
    X["lag_14"] = s.shift(14)
    X["roll7"] = s.shift(1).rolling(7).mean()
    X["roll28"] = s.shift(1).rolling(28).mean()
    return X.dropna(), s


def metrics(y, p):
    y, p = np.asarray(y, float), np.asarray(p, float)
    mae = mean_absolute_error(y, p)
    rmse = float(np.sqrt(mean_squared_error(y, p)))
    mape = float(np.mean(np.abs((y - p) / np.where(y == 0, np.nan, y))) * 100)
    return mae, rmse, mape


HORIZON = 7                    # days forecast ahead (ileriye tahmin edilen gun sayisi)

NEXT_FORECASTS_DDL = """
CREATE TABLE IF NOT EXISTS next_forecasts (
    id               serial PRIMARY KEY,
    run_id           integer NOT NULL REFERENCES model_runs(run_id),
    target_date      date NOT NULL,
    predicted_demand numeric NOT NULL,
    created_at       timestamp NOT NULL DEFAULT now()
)"""


def forecast_future(df, mdl, feats, days=HORIZON):
    """Recursive forecast of the days after the data ends: each prediction feeds the
    next day's lag/rolling features. (Ozyinelemeli tahmin: her tahmin bir sonraki
    gunun lag/rolling ozelliklerine girdi olur.)"""
    s = df["total_kwh"].copy()
    out = []
    for _ in range(days):
        d = s.index[-1] + pd.Timedelta(days=1)
        s.loc[d] = np.nan
        X, _ = make_features(pd.DataFrame({"total_kwh": s}))
        if mdl is None:   # naive baseline: same day last week (gecen haftanin ayni gunu)
            p = float(s.loc[d - pd.Timedelta(days=7)])
        else:
            p = float(mdl.predict(X.loc[[d], feats])[0])
        s.loc[d] = p
        out.append((d, p))
    return out


def save_next(conn, run_id, future):
    with conn.cursor() as cur:
        cur.execute(NEXT_FORECASTS_DDL)  # existing volumes skip init scripts (mevcut volume'da init calismaz)
        cur.executemany(
            "INSERT INTO next_forecasts (run_id, target_date, predicted_demand) VALUES (%s,%s,%s)",
            [(run_id, d.date(), float(round(p, 3))) for d, p in future],
        )
    conn.commit()


def save_run(conn, name, notes, tr, te, m, preds):
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO model_runs (model_name, train_start, train_end, test_start, test_end,
                                       mae, rmse, mape, notes)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING run_id""",
            (name, tr.index.min().date(), tr.index.max().date(),
             te.index.min().date(), te.index.max().date(),
             round(m[0], 3), round(m[1], 3), round(m[2], 3), notes),
        )
        run_id = cur.fetchone()[0]
        cur.executemany(
            "INSERT INTO forecasts (run_id, target_date, predicted_demand, actual_demand) "
            "VALUES (%s,%s,%s,%s)",
            [(run_id, d.date(), float(round(p, 3)), float(a))
             for d, p, a in zip(te.index, preds, te["y"])],
        )
    conn.commit()
    return run_id


def main():
    conn = connect()
    df = read_daily(conn)
    X, y = make_features(df)
    data = X.assign(y=y.loc[X.index])
    train, test = data[data.index < TEST_START], data[data.index >= TEST_START]
    feats = [c for c in X.columns]
    print(f"Gun sayisi: {len(df)} | egitim: {len(train)} | test: {len(test)}")

    models = {
        "Naive (lag_7)": None,
        "LinearRegression": LinearRegression(),
        "RandomForest": RandomForestRegressor(n_estimators=300, random_state=42, n_jobs=-1),
    }
    rows = []
    for name, mdl in models.items():
        if mdl is None:
            preds = test["lag_7"].values
            notes = "Baz cizgi: tahmin = gecen haftanin ayni gunu"
        else:
            mdl.fit(train[feats], train["y"])
            preds = mdl.predict(test[feats])
            notes = f"Ozellikler: {', '.join(feats)}"
        m = metrics(test["y"], preds)
        run_id = save_run(conn, name, notes, train, test, m, preds)
        rows.append((run_id, name, *m, mdl))

    print(f"\n{'run':>3}  {'model':<18} {'MAE':>8} {'RMSE':>8} {'MAPE%':>7}")
    for r in rows:
        print(f"{r[0]:>3}  {r[1]:<18} {r[2]:>8.1f} {r[3]:>8.1f} {r[4]:>7.1f}")

    # best model refit on all days, then the next 7 days (en iyi model tum veriyle, sonraki 7 gun)
    best = min(rows, key=lambda r: r[2])
    final = None if best[5] is None else clone(best[5]).fit(data[feats], data["y"])
    future = forecast_future(df, final, feats)
    save_next(conn, best[0], future)
    print(f"\nSonraki {HORIZON} gun ({best[1]}, run {best[0]}):")
    for d, p in future:
        print(f"  {d.date().isoformat()} {d.day_name()[:3]}  {p:>8,.0f} kWh")
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
