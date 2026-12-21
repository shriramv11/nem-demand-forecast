import numpy as np
import pandas as pd

from src.models.backtest import Forecaster, issue_time, run_backtest, target_intervals
from src.models.baselines import SeasonalNaive7


def fake_data():
    idx = pd.date_range("2024-01-01 00:30", "2024-04-01 00:00", freq="30min")
    return pd.DataFrame({"demand_mw": np.arange(len(idx), dtype=float)}, index=idx)


class Spy(Forecaster):
    """Records the latest timestamp it was ever shown."""
    name = "spy"

    def __init__(self):
        self.seen = []

    def predict(self, history, target_date):
        self.seen.append((history.index.max(), issue_time(target_date)))
        return np.zeros(48)


def test_forecaster_never_sees_past_issue_time():
    spy = Spy()
    run_backtest(spy, fake_data(), "2024-02-01", "2024-02-29")
    assert len(spy.seen) == 29
    assert all(latest <= issued for latest, issued in spy.seen)


def test_issue_time_is_1pm_the_day_before():
    assert issue_time(pd.Timestamp("2024-06-15").date()) == pd.Timestamp("2024-06-14 13:00")


def test_day_has_48_intervals_ending_at_midnight():
    idx = target_intervals(pd.Timestamp("2024-06-15").date())
    assert len(idx) == 48
    assert idx[0] == pd.Timestamp("2024-06-15 00:30")
    assert idx[-1] == pd.Timestamp("2024-06-16 00:00")


def test_naive_7d_returns_last_weeks_values():
    data = fake_data()
    d = pd.Timestamp("2024-02-20").date()
    fc = SeasonalNaive7().predict(data.loc[:issue_time(d)], d)
    expected = data["demand_mw"].reindex(target_intervals(d) - pd.Timedelta(days=7)).to_numpy()
    assert np.array_equal(fc, expected)