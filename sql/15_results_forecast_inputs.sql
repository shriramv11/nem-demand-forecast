-- 15_results_forecast_inputs.sql : the exact model inputs behind each operational forecast
CREATE TABLE IF NOT EXISTS results.forecast_inputs (
    model         text        NOT NULL,
    target_date   date        NOT NULL,
    model_version text        NOT NULL,
    issued_at     timestamp   NOT NULL,
    features      jsonb       NOT NULL,   -- 48 rows x features, for audit, reproduction and drift checks
    created_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (model, target_date)
);