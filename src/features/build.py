"""Feature pipeline: one row per (target day, half hour), using ONLY information
available at 13:00 market time on D-1.

The same build() is used for training (full history, many days) and for prediction
(history cut at the issue time, one day), so the two can never drift apart.
tests/test_features.py proves that corrupting all data after the issue time
leaves the features unchanged.

Optional AEMO inputs: AEMO's first full next-day pre-dispatch forecast is published
~12:32 on D-1 (verified on 100% of days), so it is available at the 13:00 issue time.
"""
import numpy as np
import pandas as pd
from sqlalchemy import text

from src.db import get_engine

COMFORT_C = 17.0        # Finding 2: lowest demand at ~17°C daily mean
LOCATION = "melbourne"
HALF_HOURS = pd.to_timedelta(np.arange(1, 49) * 30, unit="min")   # 00:30 ... 24:00


def _load_weather(eng, kind: str) -> pd.DataFrame:
    cols = "interval_end, temperature_2m, apparent_temperature, cloud_cover, shortwave_radiation"
    if kind == "asof":
        sql = f"SELECT {cols} FROM clean.weather_asof_30min WHERE location = :loc"
    elif kind == "actual":
        sql = f"SELECT {cols} FROM clean.weather_30min WHERE source = 'actual' AND location = :loc"
    else:
        raise ValueError("weather must be 'asof', 'actual' or 'hybrid'")
    return (pd.read_sql(text(sql), eng, params={"loc": LOCATION})
              .set_index("interval_end").astype(float))


def _load_aemo(eng) -> pd.Series:
    df = pd.read_sql(text("SELECT interval_end, forecast_mw FROM clean.aemo_forecast_d1"), eng)
    return df.set_index("interval_end")["forecast_mw"].astype(float)


class FeatureBuilder:
    def __init__(self, weather: pd.DataFrame, calendar: pd.DataFrame, aemo: pd.Series = None):
        """weather:  indexed by interval_end - forecasts as of issue time (or actuals for training)
           calendar: indexed by date (is_public_holiday, is_school_term)
           aemo:     optional, AEMO's next-day forecast indexed by interval_end"""
        self.weather = weather.sort_index()
        self.calendar = calendar
        self.aemo = aemo
        wday = (self.weather.index - pd.Timedelta(minutes=30)).normalize()
        self.daily_tmax = self.weather["temperature_2m"].groupby(wday).max()

    @classmethod
    def from_db(cls, weather: str = "asof", with_aemo: bool = False):
        """weather='asof'   -> forecasts exactly as available at 13:00 on D-1 (the honest default)
           weather='actual' -> observed weather
           weather='hybrid' -> as-of forecasts where they exist (Jan 2024 on), actual before"""
        eng = get_engine()
        if weather == "hybrid":
            w = _load_weather(eng, "asof").combine_first(_load_weather(eng, "actual"))
        else:
            w = _load_weather(eng, weather)
        cal = pd.read_sql(text("SELECT cal_date, is_public_holiday, is_school_term "
                               "FROM clean.calendar_daily"), eng)
        cal["cal_date"] = pd.to_datetime(cal["cal_date"])
        return cls(w, cal.set_index("cal_date"), _load_aemo(eng) if with_aemo else None)

    def build(self, demand: pd.Series, days) -> pd.DataFrame:
        """Features for all 48 half hours of each day in `days`.
        `demand` = everything known (the backtest passes history cut at the issue time)."""
        days = pd.DatetimeIndex(pd.to_datetime(list(days))).normalize()
        idx = pd.DatetimeIndex(np.repeat(days.values, 48)) + np.tile(HALF_HOURS, len(days))
        start = idx - pd.Timedelta(minutes=30)          # interval START
        day = start.normalize()                         # the target (market) date of each row

        X = pd.DataFrame(index=idx)
        X.index.name = "interval_end"

        # --- calendar (Findings 1, 3, 4) ---
        X["tod"] = start.hour + start.minute / 60
        X["dow"] = start.day_of_week                    # 0 = Monday
        cal = self.calendar.reindex(day)
        X["is_holiday"] = cal["is_public_holiday"].to_numpy().astype(float)
        X["is_school_term"] = cal["is_school_term"].to_numpy().astype(float)
        X["is_workday"] = ((X["dow"] < 5) & (X["is_holiday"] == 0)).astype(float)
        md = start.month * 100 + start.day
        X["xmas_period"] = ((md >= 1222) | (md <= 105)).astype(float)
        X["doy_sin"] = np.sin(2 * np.pi * start.day_of_year / 365.25)
        X["doy_cos"] = np.cos(2 * np.pi * start.day_of_year / 365.25)
        X["trend_days"] = (day - pd.Timestamp("2019-01-01")).days

        # --- weather for the target day, as available at issue time (Findings 2, 5, 6) ---
        w = self.weather.reindex(idx)
        X["temp"] = w["temperature_2m"].to_numpy()
        X["apparent_temp"] = w["apparent_temperature"].to_numpy()
        X["cloud"] = w["cloud_cover"].to_numpy()
        X["radiation"] = w["shortwave_radiation"].to_numpy()
        X["hdd"] = np.maximum(COMFORT_C - X["temp"], 0)
        X["cdd"] = np.maximum(X["temp"] - COMFORT_C, 0)
        daily = X.groupby(day)["temp"].agg(["max", "mean"])
        X["tmax_day"] = daily["max"].reindex(day).to_numpy()
        X["tmean_day"] = daily["mean"].reindex(day).to_numpy()
        X["tmax_prev_day"] = self.daily_tmax.reindex(day - pd.Timedelta(days=1)).to_numpy()

        # --- past demand: only data complete by 13:00 on D-1 ---
        for k in (2, 7, 14):
            X[f"lag_{k}d"] = demand.reindex(idx - pd.Timedelta(days=k)).to_numpy()
        weeks = np.column_stack([demand.reindex(idx - pd.Timedelta(weeks=k)).to_numpy()
                                 for k in range(1, 5)])
        X["mean_4w"] = weeks.mean(axis=1)

        dday = (demand.index - pd.Timedelta(minutes=30)).normalize()
        day_mean = demand.groupby(dday).mean()
        is_morning = (demand.index - dday) <= pd.Timedelta(hours=13)     # 00:30 ... 13:00
        morning_mean = demand[is_morning].groupby(dday[is_morning]).mean()
        X["daymean_2d"] = day_mean.reindex(day - pd.Timedelta(days=2)).to_numpy()
        X["morning_1d"] = morning_mean.reindex(day - pd.Timedelta(days=1)).to_numpy()
        X["level_change"] = X["morning_1d"] - morning_mean.reindex(day - pd.Timedelta(days=8)).to_numpy()

        # --- optional: AEMO's own next-day forecast (published ~12:32 on D-1) ---
        if self.aemo is not None:
            X["aemo_fc"] = self.aemo.reindex(idx).to_numpy()
            X["aemo_vs_mean4w"] = X["aemo_fc"] - X["mean_4w"]
        return X


FEATURES = [
    "tod", "dow", "is_holiday", "is_school_term", "is_workday", "xmas_period",
    "doy_sin", "doy_cos", "trend_days",
    "temp", "apparent_temp", "cloud", "radiation", "hdd", "cdd",
    "tmax_day", "tmean_day", "tmax_prev_day",
    "lag_2d", "lag_7d", "lag_14d", "mean_4w", "daymean_2d", "morning_1d", "level_change",
]
AEMO_FEATURES = ["aemo_fc", "aemo_vs_mean4w"]


if __name__ == "__main__":
    # Quick inspection: python -m src.features.build
    from src.models.backtest import load_data

    data = load_data()
    fb = FeatureBuilder.from_db("asof")
    X = fb.build(data["demand_mw"], pd.date_range("2025-01-01", "2025-12-31").date)
    print("shape:", X.shape)
    print("\n% missing per feature:")
    print((X[FEATURES].isna().mean() * 100).round(1).to_string())
    print("\nExample row - 15 July 2025, 18:00-18:30:")
    print(X.loc["2025-07-15 18:30", FEATURES].round(2).to_string())