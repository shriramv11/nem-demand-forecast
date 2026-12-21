import numpy as np
import pandas as pd

from src.features.build import FeatureBuilder
from src.models.backtest import issue_time
from src.models.lgbm import LGBMForecaster


def make_builder():
    idx = pd.date_range("2024-01-01 00:30", "2024-03-01 00:00", freq="30min")
    weather = pd.DataFrame({
        "temperature_2m": 15 + 10 * np.sin(np.arange(len(idx)) / 48 * 2 * np.pi),
        "apparent_temperature": 15.0, "cloud_cover": 50.0, "shortwave_radiation": 100.0,
    }, index=idx)
    calendar = pd.DataFrame({"is_public_holiday": False, "is_school_term": True},
                            index=pd.date_range("2023-12-01", "2024-03-31"))
    demand = pd.Series(np.random.default_rng(0).normal(5000, 500, len(idx)), index=idx)
    return FeatureBuilder(weather, calendar), pd.DataFrame({"demand_mw": demand})


def test_saved_model_predicts_identically(tmp_path):
    fb, history = make_builder()
    model = LGBMForecaster(name="t", train_start="2024-01-29", train_fb=fb, predict_fb=fb,
                           params={"n_estimators": 20, "min_child_samples": 5})
    model.fit(history.loc[:pd.Timestamp("2024-02-25")])
    d = pd.Timestamp("2024-02-28").date()
    before = model.predict(history.loc[:issue_time(d)], d)

    model.save(tmp_path / "m")
    loaded = LGBMForecaster.load(tmp_path / "m", predict_fb=fb)
    after = loaded.predict(history.loc[:issue_time(d)], d)

    assert before.shape == (48,)
    assert np.allclose(before, after)
    assert loaded.meta["trained_through"] == "2024-02-24"