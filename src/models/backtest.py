"""Rolling-origin backtest for day-ahead demand forecasts.

Fixed forecasting setup for the whole project:
  - target day D = one market date, 48 half hours (interval_end 00:30 ... 24:00)
  - forecast issued at 13:00 market time on D-1 (just after AEMO's first full next-day run)
  - a forecaster only ever receives rows with interval_end <= issue time (no leakage, by construction)
  - fit() is called at the start of each test month with data up to 2 days before it
  - models are scored only on days that EVERY model forecast (fair comparison)
"""
from datetime import datetime, time, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import text

from src.db import get_engine

ISSUE_TIME = time(13, 0)
SEASONS = {12: "summer", 1: "summer", 2: "summer", 3: "autumn", 4: "autumn", 5: "autumn",
           6: "winter", 7: "winter", 8: "winter", 9: "spring", 10: "spring", 11: "spring"}


def issue_time(target_date) -> pd.Timestamp:
    """When the forecast for target_date is made: 13:00 market time the day before."""
    return pd.Timestamp(datetime.combine(target_date - timedelta(days=1), ISSUE_TIME))


def target_intervals(target_date) -> pd.DatetimeIndex:
    """The 48 interval_end timestamps of a market day: 00:30 ... 24:00."""
    return pd.date_range(pd.Timestamp(target_date) + pd.Timedelta(minutes=30), periods=48, freq="30min")


def load_data() -> pd.DataFrame:
    """Half-hourly actuals, indexed by interval_end (sorted). Phase 4 adds weather columns here."""
    df = pd.read_sql(text("SELECT interval_end, demand_mw FROM clean.demand_30min ORDER BY interval_end"),
                     get_engine())
    df["demand_mw"] = df["demand_mw"].astype(float)
    return df.set_index("interval_end")


class Forecaster:
    """Every model (baseline, AEMO, ML) implements this interface."""
    name = "base"

    def fit(self, history: pd.DataFrame) -> None:
        """Called once per test month with data up to 2 days before the month starts."""

    def predict(self, history: pd.DataFrame, target_date) -> np.ndarray:
        """Return 48 forecasts (MW) for target_date, using only `history`."""
        raise NotImplementedError


def run_backtest(forecaster: Forecaster, data: pd.DataFrame, start, end) -> pd.DataFrame:
    rows, skipped = [], []
    end = pd.Timestamp(end)
    for month_start in pd.date_range(start, end, freq="MS"):
        forecaster.fit(data.loc[:month_start - pd.Timedelta(days=2)])
        month_end = min(month_start + pd.offsets.MonthEnd(0), end)

        for day in pd.date_range(month_start, month_end, freq="D"):
            d = day.date()
            issued = issue_time(d)
            history = data.loc[:issued]
            assert history.index.max() <= issued, "leakage: history runs past the issue time"

            fc = np.asarray(forecaster.predict(history, d), dtype=float)
            if fc.shape != (48,) or np.isnan(fc).any():
                skipped.append(d)
                continue
            rows.append(pd.DataFrame({
                "model": forecaster.name, "target_date": d,
                "interval_end": target_intervals(d), "forecast_mw": fc, "issued_at": issued,
            }))

    print(f"{forecaster.name:18} forecast {len(rows)} days, skipped {len(skipped)}"
          + (f" (first skipped: {skipped[0]})" if skipped else ""))
    return pd.concat(rows, ignore_index=True)


def save_forecasts(fc: pd.DataFrame, engine) -> None:
    """Replace each model's stored forecasts with this run's (safe to rerun)."""
    with engine.begin() as conn:
        for model in fc["model"].unique():
            conn.execute(text("DELETE FROM results.backtest_forecasts WHERE model = :m"), {"m": model})
        fc.to_sql("backtest_forecasts", conn, schema="results", if_exists="append",
                  index=False, chunksize=10_000)


def score(fc: pd.DataFrame, data: pd.DataFrame) -> pd.DataFrame:
    """Join forecasts to actuals, keeping only days that every model forecast."""
    common = set.intersection(*fc.groupby("model")["target_date"].apply(set))
    df = fc[fc["target_date"].isin(common)].merge(
        data["demand_mw"].rename("actual_mw"), left_on="interval_end", right_index=True)
    df["err"] = df["forecast_mw"] - df["actual_mw"]
    df["season"] = pd.to_datetime(df["target_date"]).dt.month.map(SEASONS)
    return df


def metrics(df: pd.DataFrame, by=("model",)) -> pd.DataFrame:
    by = list(by)
    df = df.assign(abs_err=df["err"].abs(), sq_err=df["err"] ** 2,
                   ape=df["err"].abs() / df["actual_mw"] * 100)
    out = df.groupby(by).agg(days=("target_date", "nunique"), mae_mw=("abs_err", "mean"),
                             rmse_mw=("sq_err", "mean"), mape_pct=("ape", "mean"),
                             bias_mw=("err", "mean"))
    out["rmse_mw"] = np.sqrt(out["rmse_mw"])

    # Peak error: how far off was the forecast of each day's maximum demand?
    daily = df.groupby(by + ["target_date"]).agg(fc_peak=("forecast_mw", "max"),
                                                  act_peak=("actual_mw", "max"))
    out["peak_mae_mw"] = (daily["fc_peak"] - daily["act_peak"]).abs().groupby(level=by).mean()
    return out.round(1)