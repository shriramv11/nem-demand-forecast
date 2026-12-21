"""Is model A really better than model B? Paired block bootstrap on daily MAE differences.

Neighbouring days are correlated, so we resample whole 7-day blocks, not single days -
this gives honest (wider) confidence intervals.

Usage: python -m src.models.compare lgbm_v5b_dev aemo_predispatch
"""
import sys

import numpy as np
import pandas as pd
from sqlalchemy import text

from src.db import get_engine
from src.models.backtest import SEASONS, load_data


def daily_mae(model: str, actual: pd.Series) -> pd.Series:
    df = pd.read_sql(text("SELECT target_date, interval_end, forecast_mw "
                          "FROM results.backtest_forecasts WHERE model = :m"),
                     get_engine(), params={"m": model})
    df["abs_err"] = (df["forecast_mw"].astype(float)
                     - actual.reindex(df["interval_end"]).to_numpy()).abs()
    return df.groupby("target_date")["abs_err"].mean()


def block_bootstrap(diff: np.ndarray, block: int = 7, n: int = 10_000, seed: int = 0):
    rng = np.random.default_rng(seed)
    k = int(np.ceil(len(diff) / block))
    starts = rng.integers(0, len(diff) - block + 1, size=(n, k))
    idx = (starts[:, :, None] + np.arange(block)).reshape(n, -1)[:, :len(diff)]
    means = diff[idx].mean(axis=1)
    return diff.mean(), np.percentile(means, [2.5, 97.5]), (means < 0).mean()


def main():
    a, b = sys.argv[1], sys.argv[2]
    actual = load_data()["demand_mw"]
    da, db = daily_mae(a, actual), daily_mae(b, actual)
    common = da.index.intersection(db.index).sort_values()
    diff = (da[common] - db[common]).to_numpy()            # negative = A better
    season = pd.to_datetime(pd.Series(common)).dt.month.map(SEASONS).to_numpy()

    print(f"Daily MAE of {a} minus {b} (MW). Negative = {a} better.\n")
    groups = [("all", np.ones(len(diff), bool))] + [(s, season == s)
                                                    for s in ["summer", "autumn", "winter", "spring"]]
    for label, mask in groups:
        if mask.sum() == 0:
            continue
        mean, (lo, hi), p = block_bootstrap(diff[mask])
        verdict = "A better" if hi < 0 else ("B better" if lo > 0 else "no clear difference")
        print(f"{label:7} days={mask.sum():4}  mean={mean:7.1f}  "
              f"95% CI [{lo:7.1f}, {hi:7.1f}]  P(A better)={p:.3f}  -> {verdict}")


if __name__ == "__main__":
    main()