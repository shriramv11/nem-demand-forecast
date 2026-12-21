-- 05_clean_demand.sql : AEMO 5-min / 30-min rows -> one half-hourly series, market time
-- interval_end follows AEMO: 00:30 = the half hour 00:00-00:30.
-- 5-min rows ending 00:05 ... 00:30 roll up into the half hour ending 00:30.
-- Demand is a rate (MW), so the half-hour value is the MEAN of its 5-min values.
DROP TABLE IF EXISTS clean.demand_30min CASCADE;

CREATE TABLE clean.demand_30min AS
WITH binned AS (
    SELECT
        date_bin('30 minutes', settlement_date - interval '5 minutes', timestamp '2000-01-01')
            + interval '30 minutes'           AS interval_end,
        round(avg(total_demand), 2)           AS demand_mw,
        round(avg(rrp), 2)                    AS price_mwh,
        count(*)                              AS n_source_rows
    FROM raw.aemo_price_demand
    WHERE region = 'VIC1'
    GROUP BY 1
)
SELECT *,
       n_source_rows = CASE WHEN interval_end <= timestamp '2021-10-01 00:00' THEN 1 ELSE 6 END
           AS is_complete   -- 1 source row per half hour before 5-min settlement, 6 after
FROM binned;

ALTER TABLE clean.demand_30min ADD PRIMARY KEY (interval_end);