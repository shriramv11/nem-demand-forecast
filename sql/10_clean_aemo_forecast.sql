-- 10_clean_aemo_forecast.sql : AEMO benchmark = first full next-day pre-dispatch run per day
DROP TABLE IF EXISTS clean.aemo_forecast_d1 CASCADE;

CREATE TABLE clean.aemo_forecast_d1 AS
WITH runs AS (
    SELECT predispatch_seq_no, run_no,
           min(published_at)                                  AS published_at,
           (min(interval_end) - interval '30 minutes')::date  AS target_date,
           count(*)                                           AS n_intervals
    FROM raw.aemo_predispatch_vic
    GROUP BY 1, 2
),
first_full AS (
    SELECT DISTINCT ON (target_date) predispatch_seq_no, run_no, target_date, published_at
    FROM runs
    WHERE n_intervals = 48
    ORDER BY target_date, published_at
)
SELECT f.target_date, p.interval_end, p.total_demand AS forecast_mw, f.published_at
FROM first_full f
JOIN raw.aemo_predispatch_vic p USING (predispatch_seq_no, run_no);

ALTER TABLE clean.aemo_forecast_d1 ADD PRIMARY KEY (interval_end);