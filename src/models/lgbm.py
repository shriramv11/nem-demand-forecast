"""LightGBM day-ahead forecaster, plugged into the backtest framework.

Options (each Phase 4D experiment changes exactly one):
  target         'level' (v1) | 'deviation' -> predict demand minus mean_4w (v2, didn't help)
  half_life_days None (v1)    | e.g. 365    -> recency weighting (v3, hurt peaks)
  train_weather  'actual' (v1)| 'hybrid'    -> train on as-of forecasts where they exist (v4, kept)
  aemo           'none'       | 'feature'   -> AEMO's next-day forecast as an input (v5a)
                              | 'residual'  -> predict AEMO's error; forecast = AEMO + correction (v5b)
Prediction ALWAYS uses as-of forecast weather.
"""
import lightgbm as lgb
import pandas as pd

from src.features.build import AEMO_FEATURES, FEATURES, FeatureBuilder
from src.models.backtest import Forecaster

DEFAULT_PARAMS = dict(
    objective="regression", n_estimators=800, learning_rate=0.03,
    num_leaves=63, min_child_samples=50,
    subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
    random_state=42, verbose=-1,
)


class LGBMForecaster(Forecaster):
    def __init__(self, name="lgbm", target="level", half_life_days=None, train_weather="actual",
                 aemo="none", train_start="2019-02-01", params=None):
        if target not in ("level", "deviation"):
            raise ValueError("target must be 'level' or 'deviation'")
        if aemo not in ("none", "feature", "residual"):
            raise ValueError("aemo must be 'none', 'feature' or 'residual'")
        if aemo == "residual" and target != "level":
            raise ValueError("aemo='residual' already defines the target; use target='level'")

        self.name = name
        self.target = target
        self.half_life_days = half_life_days
        self.train_weather = train_weather
        self.aemo = aemo
        with_aemo = aemo != "none"
        self.train_fb = FeatureBuilder.from_db(train_weather, with_aemo=with_aemo)
        self.predict_fb = FeatureBuilder.from_db("asof", with_aemo=with_aemo)
        self.train_start = pd.Timestamp(train_start)
        self.params = {**DEFAULT_PARAMS, **(params or {})}
        self.features = FEATURES + (AEMO_FEATURES if with_aemo else [])
        self.model = None

    def _base(self, X):
        """What the model's output is added to: AEMO's forecast, mean_4w, or nothing."""
        if self.aemo == "residual":
            return X["aemo_fc"].to_numpy()
        if self.target == "deviation":
            return X["mean_4w"].to_numpy()
        return 0.0

    def fit(self, history):
        demand = history["demand_mw"]
        last_full_day = (demand.index.max() - pd.Timedelta(days=1)).normalize()
        days = pd.date_range(self.train_start, last_full_day, freq="D")

        X = self.train_fb.build(demand, days)
        y = demand.reindex(X.index) - self._base(X)
        keep = y.notna().to_numpy()

        weight = None
        if self.half_life_days:
            age_days = (last_full_day - (X.index - pd.Timedelta(minutes=30)).normalize()).days.to_numpy()
            weight = (0.5 ** (age_days / self.half_life_days))[keep]

        self.model = lgb.LGBMRegressor(**self.params)
        self.model.fit(X.loc[keep, self.features], y[keep], sample_weight=weight)

    def predict(self, history, target_date):
        X = self.predict_fb.build(history["demand_mw"], [target_date])
        return self.model.predict(X[self.features]) + self._base(X)

    def importance(self) -> pd.Series:
        """Share of total gain per feature, from the most recent fit."""
        gain = pd.Series(self.model.booster_.feature_importance("gain"), index=self.features)
        return (gain / gain.sum() * 100).sort_values(ascending=False)