-- 14_results_forecasts.sql : operational forecasts from `forecast predict` (kept apart from backtests)
CREATE TABLE IF NOT EXISTS results.forecasts (
    model         text        NOT NULL,
    model_version text        NOT NULL,   -- e.g. correction-2026-11-28 (trained-through date)
    target_date   date        NOT NULL,
    interval_end  timestamp   NOT NULL,
    forecast_mw   numeric     NOT NULL,
    issued_at     timestamp   NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (model, interval_end)
);