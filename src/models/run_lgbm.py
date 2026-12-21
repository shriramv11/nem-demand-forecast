"""Backtest a LightGBM variant, compare with EVERY saved model on identical days, log to MLflow.

Development period: 2024-02-01 .. 2026-05-31  -> all model selection happens here.
Final holdout:      2026-06-01 .. 2026-11-30  -> touched ONCE, by the final model, at the very end.

Usage:
    python -m src.models.run_lgbm --name lgbm_v2_dev --target deviation
    python -m src.models.run_lgbm --name lgbm_v3_dev --half-life 365
    python -m src.models.run_lgbm --name lgbm_v4_dev --train-weather hybrid
"""
import argparse
import time

import mlflow
import pandas as pd
from sqlalchemy import text

from src.config import ROOT
from src.db import get_engine
from src.models.backtest import load_data, metrics, run_backtest, save_forecasts, score
from src.models.lgbm import LGBMForecaster

DEV_START, DEV_END = "2024-02-01", "2026-05-31"


def load_saved(exclude: str, include=None) -> pd.DataFrame:
    """Other models' saved forecasts. `include` limits which ones (scoring keeps only shared days)."""
    sql = ("SELECT model, target_date, interval_end, forecast_mw "
           "FROM results.backtest_forecasts WHERE model <> :x")
    params = {"x": exclude}
    if include:
        sql += " AND model = ANY(:inc)"
        params["inc"] = list(include)
    df = pd.read_sql(text(sql), get_engine(), params=params)
    df["forecast_mw"] = df["forecast_mw"].astype(float)
    df["target_date"] = pd.to_datetime(df["target_date"]).dt.date
    return df


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", required=True)
    parser.add_argument("--target", default="level", choices=["level", "deviation"])
    parser.add_argument("--half-life", type=float, default=None, help="recency half-life in days")
    parser.add_argument("--train-weather", default="actual", choices=["actual", "hybrid"])
    parser.add_argument("--aemo", default="none", choices=["none", "feature", "residual"])
    parser.add_argument("--train-start", default="2019-02-01")
    parser.add_argument("--compare", nargs="*", default=None,
                        help="models to compare against (default: all saved)")
    parser.add_argument("--start", default=DEV_START)
    parser.add_argument("--end", default=DEV_END)
    args = parser.parse_args()

    mlflow.set_tracking_uri(f"sqlite:///{(ROOT / 'mlflow.db').as_posix()}")
    mlflow.set_experiment("vic-demand-day-ahead")

    data = load_data()
    model = LGBMForecaster(name=args.name, target=args.target, half_life_days=args.half_life,
                           train_weather=args.train_weather, aemo=args.aemo,
                           train_start=args.train_start)

    with mlflow.start_run(run_name=args.name):
        mlflow.log_params({**model.params, "target": model.target,
                           "half_life_days": model.half_life_days,
                           "train_weather": model.train_weather,
                           "train_start": str(model.train_start.date()),
                           "n_features": len(model.features),
                           "aemo": model.aemo,
                           "test_start": args.start, "test_end": args.end})

        t0 = time.time()
        fc = run_backtest(model, data, args.start, args.end)
        runtime = time.time() - t0
        save_forecasts(fc, get_engine())

        fc["target_date"] = pd.to_datetime(fc["target_date"]).dt.date
        cols = ["model", "target_date", "interval_end", "forecast_mw"]
        scored = score(pd.concat([fc[cols], load_saved(args.name, args.compare)], ignore_index=True), data)

        overall = metrics(scored)
        overall["skill_vs_naive_pct"] = ((1 - overall["mae_mw"] / overall.loc["naive_7d", "mae_mw"]) * 100).round(1)
        overall["vs_aemo_pct"] = ((overall["mae_mw"] / overall.loc["aemo_predispatch", "mae_mw"] - 1) * 100).round(1)
        by_season = metrics(scored, by=["model", "season"])["mae_mw"].unstack("season")
        imp = model.importance()

        row = overall.loc[args.name]
        mlflow.log_metrics({k: float(row[k]) for k in
                            ["mae_mw", "rmse_mw", "mape_pct", "bias_mw", "peak_mae_mw", "vs_aemo_pct"]})
        mlflow.log_metrics({f"mae_{s}_mw": float(v) for s, v in by_season.loc[args.name].items()})
        mlflow.log_metric("runtime_s", runtime)

        out = ROOT / "reports"
        out.mkdir(exist_ok=True)
        overall.to_csv(out / f"{args.name}_results.csv")
        imp.round(2).to_csv(out / f"{args.name}_importance.csv")
        mlflow.log_artifact(str(out / f"{args.name}_results.csv"))
        mlflow.log_artifact(str(out / f"{args.name}_importance.csv"))

    print(f"\n=== Overall: {scored['target_date'].nunique()} days shared by every model ===")
    print(overall.sort_values("mae_mw").to_string())
    print("\n=== MAE by season (MW) ===")
    print(by_season.round(1).to_string())
    print(f"\n=== Top 10 features: {args.name} (% of total gain, last fit) ===")
    print(imp.head(10).round(1).to_string())
    print(f"\nRuntime: {runtime / 60:.1f} min")


if __name__ == "__main__":
    main()