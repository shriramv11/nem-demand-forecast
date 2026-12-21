import numpy as np
import pandas as pd

from src.features.build import COMFORT_C, FeatureBuilder
from src.models.backtest import issue_time


def make_builder():
    idx = pd.date_range("2024-01-01 00:30", "2024-03-01 00:00", freq="30min")
    weather = pd.DataFrame({
        "temperature_2m": 15 + 10 * np.sin(np.arange(len(idx)) / 48 * 2 * np.pi),
        "apparent_temperature": 15.0, "cloud_cover": 50.0, "shortwave_radiation": 100.0,
    }, index=idx)
    calendar = pd.DataFrame({"is_public_holiday": False, "is_school_term": True},
                            index=pd.date_range("2023-12-01", "2024-03-31"))
    demand = pd.Series(np.random.default_rng(0).normal(5000, 500, len(idx)), index=idx)
    return FeatureBuilder(weather, calendar), demand


def test_corrupting_the_future_changes_nothing():
    """THE leakage test: wreck every demand value after 13:00 on D-1 -> features must be identical."""
    fb, demand = make_builder()
    d = pd.Timestamp("2024-02-15").date()
    clean = fb.build(demand, [d])
    corrupted = demand.copy()
    corrupted[corrupted.index > issue_time(d)] = -999.0
    assert clean.equals(fb.build(corrupted, [d]))


def test_history_cut_matches_full_data():
    """Training (full data) and backtest prediction (history cut at issue time) agree exactly."""
    fb, demand = make_builder()
    d = pd.Timestamp("2024-02-15").date()
    assert fb.build(demand, [d]).equals(fb.build(demand.loc[:issue_time(d)], [d]))


def test_one_row_per_half_hour_and_correct_lag():
    fb, demand = make_builder()
    d = pd.Timestamp("2024-02-15").date()
    X = fb.build(demand, [d])
    assert len(X) == 48
    expected = demand.reindex(X.index - pd.Timedelta(days=7)).to_numpy()
    assert np.array_equal(X["lag_7d"].to_numpy(), expected)


def test_heating_and_cooling_degrees():
    fb, demand = make_builder()
    X = fb.build(demand, [pd.Timestamp("2024-02-15").date()])
    assert (X["hdd"] >= 0).all() and (X["cdd"] >= 0).all()
    assert np.allclose(X["cdd"] - X["hdd"], X["temp"] - COMFORT_C)