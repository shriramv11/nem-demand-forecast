-- 16_results_monitoring.sql : live forecast accuracy vs actuals and AEMO, per forecast day
CREATE OR REPLACE VIEW results.v_live_accuracy AS
SELECT f.model,
       f.target_date,
       max(f.model_version)                                     AS model_version,
       count(d.demand_mw)                                       AS n_actual,   -- 48 = complete day
       round(avg(abs(f.forecast_mw - d.demand_mw)), 1)          AS model_mae,
       round(avg(abs(a.forecast_mw - d.demand_mw)), 1)          AS aemo_mae,
       round(avg(f.forecast_mw - d.demand_mw), 1)               AS model_bias,
       round(max(f.forecast_mw))                                AS forecast_peak,
       round(max(d.demand_mw))                                  AS actual_peak
FROM results.forecasts f
LEFT JOIN clean.demand_30min     d USING (interval_end)
LEFT JOIN clean.aemo_forecast_d1 a USING (interval_end)
GROUP BY f.model, f.target_date;