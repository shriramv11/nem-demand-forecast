-- 11_results.sql : every backtest forecast, kept for analysis and the Phase 7 dashboard
CREATE SCHEMA IF NOT EXISTS results;

CREATE TABLE IF NOT EXISTS results.backtest_forecasts (
    model        text        NOT NULL,
    target_date  date        NOT NULL,
    interval_end timestamp   NOT NULL,
    forecast_mw  numeric     NOT NULL,
    issued_at    timestamp   NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (model, interval_end)
);