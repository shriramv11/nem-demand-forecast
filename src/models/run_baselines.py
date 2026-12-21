"""Backtest the baselines + AEMO and print the results table.

Usage: python -m src.models.run_baselines
       python -m src.models.run_baselines --start 2024-02-01 --end 2026-11-30
"""
import argparse

import pandas as pd

from src.config import ROOT
from src.db import get_engine
from src.models.backtest import load_data, metrics, run_backtest, save_forecasts, score
from src.models.baselines import AemoPredispatch, SeasonalNaive7, WeekdayMean4


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2024-02-01")
    parser.add_argument("--end", default="2026-11-30")
    args = parser.parse_args()

    data = load_data()
    models = [SeasonalNaive7(), WeekdayMean4(), AemoPredispatch()]
    fc = pd.concat([run_backtest(m, data, args.start, args.end) for m in models], ignore_index=True)
    save_forecasts(fc, get_engine())

    scored = score(fc, data)
    overall = metrics(scored)
    naive_mae = overall.loc["naive_7d", "mae_mw"]
    overall["skill_vs_naive_pct"] = ((1 - overall["mae_mw"] / naive_mae) * 100).round(1)

    print("\n=== Overall (same days for every model) ===")
    print(overall.sort_values("mae_mw").to_string())
    print("\n=== MAE by season (MW) ===")
    print(metrics(scored, by=["model", "season"])["mae_mw"].unstack("season").to_string())

    out = ROOT / "reports"
    out.mkdir(exist_ok=True)
    overall.to_csv(out / "baseline_results.csv")
    print(f"\nSaved {out / 'baseline_results.csv'}")


if __name__ == "__main__":
    main()