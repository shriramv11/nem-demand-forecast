"""Simple reference forecasters. Every ML model must beat these to justify itself."""
import numpy as np
import pandas as pd
from sqlalchemy import text

from src.db import get_engine
from src.models.backtest import Forecaster, issue_time, target_intervals


class SeasonalNaive7(Forecaster):
    """Same half hour, same weekday, one week earlier."""
    name = "naive_7d"

    def predict(self, history, target_date):
        idx = target_intervals(target_date) - pd.Timedelta(days=7)
        return history["demand_mw"].reindex(idx).to_numpy()


class WeekdayMean4(Forecaster):
    """Average of the same half hour on the same weekday over the last 4 weeks."""
    name = "mean_4w"

    def predict(self, history, target_date):
        base = target_intervals(target_date)
        weeks = [history["demand_mw"].reindex(base - pd.Timedelta(weeks=k)).to_numpy()
                 for k in range(1, 5)]
        return np.mean(weeks, axis=0)


class AemoPredispatch(Forecaster):
    """AEMO's first full next-day pre-dispatch forecast (published ~12:32 on D-1)."""
    name = "aemo_predispatch"

    def __init__(self):
        df = pd.read_sql(text("SELECT interval_end, forecast_mw, published_at FROM clean.aemo_forecast_d1"),
                         get_engine())
        df["forecast_mw"] = df["forecast_mw"].astype(float)
        self.fc = df.set_index("interval_end")

    def predict(self, history, target_date):
        rows = self.fc.reindex(target_intervals(target_date))
        # Same rule as every other model: only usable if it existed by the issue time
        if rows["published_at"].isna().any() or (rows["published_at"] > issue_time(target_date)).any():
            return np.full(48, np.nan)
        return rows["forecast_mw"].to_numpy()