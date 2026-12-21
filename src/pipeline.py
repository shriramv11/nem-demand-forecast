"""Operational pipeline behind the `forecast` CLI and the daily job."""
import subprocess
import sys
from datetime import date, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import text

from src.config import ALERT_MAE_MW, FINAL_MODELS, MODELS_DIR, ROOT
from src.db import get_engine
from src.ingest.aemo_files import market_now
from src.models.backtest import issue_time, load_data
from src.models.lgbm import LGBMForecaster

# Inputs a forecast must never be made without
REQUIRED_INPUTS = ["temp", "radiation", "lag_2d", "lag_7d", "mean_4w", "aemo_fc"]


def _run(module: str, *args: str) -> None:
    print(f"\n>>> python -m {module} {' '.join(args)}", flush=True)
    subprocess.run([sys.executable, "-m", module, *args], check=True, cwd=ROOT)


def ingest(days_back: int = 35) -> None:
    """Historical refresh of every source over a recent window (idempotent, overlaps are safe)."""
    today = date.today()
    since = today - timedelta(days=days_back)
    _run("src.ingest.aemo_price_demand", "--start", since.strftime("%Y-%m"))
    for kind in ("actual", "forecast", "forecast_d2"):
        _run("src.ingest.weather", "--kind", kind, "--start", since.isoformat())
    _run("src.ingest.calendar")
    _run("src.ingest.aemo_predispatch", "--start", (pd.Period(today, "M") - 3).strftime("%Y-%m"))


def ingest_live(target_date: date) -> None:
    """Everything a 13:00 forecast for target_date needs, including today's live data."""
    today = target_date - timedelta(days=1)
    _run("src.ingest.aemo_price_demand", "--start", (today - timedelta(days=3)).strftime("%Y-%m"))
    _run("src.ingest.aemo_dispatch_live")
    _run("src.ingest.weather", "--kind", "actual", "--start", (today - timedelta(days=10)).isoformat())
    for kind in ("forecast", "forecast_d2"):
        _run("src.ingest.weather", "--kind", kind, "--start", (today - timedelta(days=3)).isoformat(),
             "--end", target_date.isoformat())
    _run("src.ingest.aemo_predispatch_live", "--days", "2")


def build() -> None:
    _run("src.build_clean")


def train(key: str = "correction", through: date = None) -> None:
    """Fit a final model on all data (or data through `through`) and save it to models/<key>/."""
    data = load_data()
    if through:
        data = data.loc[:pd.Timestamp(through) + pd.Timedelta(days=1)]   # up to 24:00 on `through`
    model = LGBMForecaster(name=key, **FINAL_MODELS[key])
    model.fit(data)
    model.save(MODELS_DIR / key)
    print(f"Trained '{key}' on data through {model.trained_through.date()} -> {MODELS_DIR / key}")


def run(target_date: date = None, key: str = "correction", retrain: bool = False) -> pd.Series:
    """The daily job: live ingest -> rebuild clean layer -> (optionally retrain) -> forecast tomorrow."""
    now = market_now()
    target = target_date or (now.normalize() + pd.Timedelta(days=1)).date()
    issued = issue_time(target)
    print(f"Market time now {now:%Y-%m-%d %H:%M}. Forecasting {target}, issue time {issued:%Y-%m-%d %H:%M}.")
    if now < issued:
        print("NOTE: running before the 13:00 issue time - AEMO's next-day forecast may not exist yet.")
    ingest_live(target)
    build()
    if retrain:
        train(key, through=target - timedelta(days=2))   # never train past what's complete at issue time
    return predict(target, key)


def predict(target_date: date, key: str = "correction") -> pd.Series:
    path = MODELS_DIR / key
    if not (path / "meta.json").exists():
        raise SystemExit(f"No trained '{key}' model. Run: forecast train --model {key}")
    model = LGBMForecaster.load(path)

    issued = issue_time(target_date)
    data = load_data()
    X = model.predict_fb.build(data.loc[:issued, "demand_mw"], [target_date])

    missing = [c for c in REQUIRED_INPUTS if c in model.features and X[c].isna().any()]
    if missing:
        raise SystemExit(f"Cannot forecast {target_date}: missing inputs {missing}. "
                         "Run `forecast run` (live data) or `forecast ingest` + `forecast build`.")
    if target_date <= model.trained_through.date():
        print(f"WARNING: the model was trained through {model.trained_through.date()} and has already seen "
              f"{target_date}'s actual demand. This is an in-sample check, not a forecast.")

    fc = pd.Series(model.predict_from_features(X), index=X.index)
    version = f"{key}-{model.trained_through.date()}"
    _save(key, version, target_date, fc, issued)
    _save_inputs(key, version, target_date, issued, X[model.features])
    _report(target_date, fc, data, issued)
    return fc


def _save(key, version, target_date, fc, issued) -> None:
    rows = pd.DataFrame({"model": key, "model_version": version, "target_date": target_date,
                         "interval_end": fc.index, "forecast_mw": fc.round(1).to_numpy(),
                         "issued_at": issued})
    with get_engine().begin() as conn:
        conn.execute(text("DELETE FROM results.forecasts WHERE model = :m AND target_date = :d"),
                     {"m": key, "d": target_date})
        rows.to_sql("forecasts", conn, schema="results", if_exists="append", index=False)


def _save_inputs(key, version, target_date, issued, X) -> None:
    with get_engine().begin() as conn:
        conn.execute(text("DELETE FROM results.forecast_inputs WHERE model = :m AND target_date = :d"),
                     {"m": key, "d": target_date})
        conn.execute(text("INSERT INTO results.forecast_inputs "
                          "(model, target_date, model_version, issued_at, features) "
                          "VALUES (:m, :d, :v, :i, CAST(:f AS jsonb))"),
                     {"m": key, "d": target_date, "v": version, "i": issued.to_pydatetime(),
                      "f": X.to_json(orient="split", date_format="iso")})


def _report(target_date, fc, data, issued) -> None:
    print(f"\nForecast for {target_date}, issued {issued:%Y-%m-%d %H:%M} market time (MW, interval start):")
    cells = [f"{t - pd.Timedelta(minutes=30):%H:%M} {v:7,.0f}" for t, v in fc.items()]
    for i in range(12):
        print("   ".join(cells[i::12]))
    print(f"\nPeak {fc.max():,.0f} MW at {fc.idxmax() - pd.Timedelta(minutes=30):%H:%M} | "
          f"daily mean {fc.mean():,.0f} MW")

    actual = data["demand_mw"].reindex(fc.index)
    if actual.notna().all():
        line = f"Actuals available -> model MAE {np.abs(fc - actual).mean():.0f} MW"
        aemo = pd.read_sql(text("SELECT interval_end, forecast_mw FROM clean.aemo_forecast_d1 "
                                "WHERE target_date = :d"), get_engine(), params={"d": target_date})
        aemo = aemo.set_index("interval_end")["forecast_mw"].astype(float).reindex(fc.index)
        if aemo.notna().all():
            line += f" | AEMO MAE {np.abs(aemo - actual).mean():.0f} MW"
        print(line)

def monitor(key: str = "correction", days: int = 14) -> None:
    """Print recent live accuracy; exit non-zero (-> failed run -> email) if the 7-day MAE drifts too high."""
    df = pd.read_sql(text("SELECT * FROM results.v_live_accuracy WHERE model = :m "
                          "ORDER BY target_date DESC LIMIT :n"),
                     get_engine(), params={"m": key, "n": days})
    print(df.to_string(index=False) if len(df) else "No live forecasts yet.")

    complete = df[df["n_actual"] == 48].head(7)
    if len(complete) < 3:
        print(f"\nOnly {len(complete)} complete day(s) so far - need 3 before checking for drift.")
        return
    mae7 = complete["model_mae"].astype(float).mean()
    aemo7 = complete["aemo_mae"].astype(float).mean()
    print(f"\nLast {len(complete)} complete days: model MAE {mae7:.0f} MW | AEMO MAE {aemo7:.0f} MW "
          f"| alert threshold {ALERT_MAE_MW:.0f} MW")
    if mae7 > ALERT_MAE_MW:
        raise SystemExit(f"ALERT: 7-day MAE {mae7:.0f} MW exceeds {ALERT_MAE_MW:.0f} MW - investigate.")