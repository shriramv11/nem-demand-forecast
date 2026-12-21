"""LightGBM day-ahead forecaster, plugged into the backtest framework.

Options (each Phase 4D experiment changes exactly one):
  target         'level' (v1) | 'deviation' -> predict demand minus mean_4w (v2, didn't help)
  half_life_days None (v1)    | e.g. 365    -> recency weighting (v3, hurt peaks)
  train_weather  'actual' (v1)| 'hybrid'    -> train on as-of forecasts where they exist (v4, kept)
  aemo           'none'       | 'feature'   -> AEMO's next-day forecast as an input (v5a)
                              | 'residual'  -> predict AEMO's error; forecast = AEMO + correction (v5b)
Prediction ALWAYS uses as-of forecast weather.

Models can be saved (LightGBM text file + meta.json) and loaded for prediction.
"""
import json
from pathlib import Path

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
                 aemo="none", train_start="2019-02-01", params=None, train_fb=None, predict_fb=None):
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
        self.train_start = pd.Timestamp(train_start)
        self.params = {**DEFAULT_PARAMS, **(params or {})}
        self.features = FEATURES + (AEMO_FEATURES if aemo != "none" else [])
        self._train_fb, self._predict_fb = train_fb, predict_fb   # injected in tests, else loaded lazily
        self.model = None
        self.trained_through = None
        self.meta = None

    # Feature builders are created only when first needed (prediction never loads training weather)
    @property
    def train_fb(self):
        if self._train_fb is None:
            self._train_fb = FeatureBuilder.from_db(self.train_weather, with_aemo=self.aemo != "none")
        return self._train_fb

    @property
    def predict_fb(self):
        if self._predict_fb is None:
            self._predict_fb = FeatureBuilder.from_db("asof", with_aemo=self.aemo != "none")
        return self._predict_fb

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
        self.trained_through = last_full_day

    def predict_from_features(self, X):
        return self.model.predict(X[self.features]) + self._base(X)

    def predict(self, history, target_date):
        return self.predict_from_features(self.predict_fb.build(history["demand_mw"], [target_date]))

    def importance(self) -> pd.Series:
        """Share of total gain per feature."""
        booster = getattr(self.model, "booster_", self.model)
        gain = pd.Series(booster.feature_importance("gain"), index=self.features)
        return (gain / gain.sum() * 100).sort_values(ascending=False)

    def save(self, path):
        if self.model is None:
            raise ValueError("Nothing to save - fit the model first")
        path = Path(path)
        path.mkdir(parents=True, exist_ok=True)
        getattr(self.model, "booster_", self.model).save_model(str(path / "model.txt"))
        meta = {
            "name": self.name, "target": self.target, "half_life_days": self.half_life_days,
            "train_weather": self.train_weather, "aemo": self.aemo,
            "train_start": str(self.train_start.date()), "params": self.params,
            "features": self.features, "trained_through": str(self.trained_through.date()),
            "saved_at": pd.Timestamp.now().isoformat(timespec="seconds"),
            "lightgbm_version": lgb.__version__,
        }
        (path / "meta.json").write_text(json.dumps(meta, indent=2))

    @classmethod
    def load(cls, path, predict_fb=None):
        path = Path(path)
        meta = json.loads((path / "meta.json").read_text())
        obj = cls(name=meta["name"], target=meta["target"], half_life_days=meta["half_life_days"],
                  train_weather=meta["train_weather"], aemo=meta["aemo"],
                  train_start=meta["train_start"], params=meta["params"], predict_fb=predict_fb)
        if obj.features != meta["features"]:
            raise ValueError("The feature list changed since this model was trained - retrain it")
        obj.model = lgb.Booster(model_file=str(path / "model.txt"))
        obj.trained_through = pd.Timestamp(meta["trained_through"])
        obj.meta = meta
        return obj