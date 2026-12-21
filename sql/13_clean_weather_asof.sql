-- 13_clean_weather_asof.sql : forecast weather exactly as it was available at each issue time
-- Target day D is forecast at 13:00 on D-1, so for D:
--   hours up to 13:00 on D -> _previous_day1 (made 24h earlier, i.e. by 13:00 on D-1)
--   hours after 13:00 on D -> _previous_day2 (made 48h earlier, always available)
-- The midnight hour belongs to two target days with different rules, so values are
-- built PER TARGET DAY, then interpolated to half hours exactly like 06_clean_weather.sql.
DROP TABLE IF EXISTS clean.weather_asof_30min CASCADE;

CREATE TABLE clean.weather_asof_30min AS
WITH d1 AS (
    SELECT location, (time_utc AT TIME ZONE 'UTC') + interval '10 hours' AS ts,
           temperature_2m, apparent_temperature, cloud_cover, shortwave_radiation
    FROM raw.weather_forecast_d1
),
d2 AS (
    SELECT location, (time_utc AT TIME ZONE 'UTC') + interval '10 hours' AS ts,
           temperature_2m, apparent_temperature, cloud_cover, shortwave_radiation
    FROM raw.weather_forecast_d2
),
both_runs AS (
    SELECT d2.location, d2.ts,
           d1.temperature_2m AS t1, d2.temperature_2m AS t2,
           d1.apparent_temperature AS a1, d2.apparent_temperature AS a2,
           d1.cloud_cover AS c1, d2.cloud_cover AS c2,
           d1.shortwave_radiation AS r1, d2.shortwave_radiation AS r2
    FROM d2 LEFT JOIN d1 USING (location, ts)
),
days AS (
    SELECT DISTINCT ts::date AS target_date FROM d2
),
hourly AS (   -- 25 hourly points per target day: 00:00 on D ... 24:00 on D
    SELECT dy.target_date, b.location, b.ts,
           CASE WHEN b.ts <= dy.target_date + time '13:00' THEN coalesce(b.t1, b.t2) ELSE b.t2 END AS temperature_2m,
           CASE WHEN b.ts <= dy.target_date + time '13:00' THEN coalesce(b.a1, b.a2) ELSE b.a2 END AS apparent_temperature,
           CASE WHEN b.ts <= dy.target_date + time '13:00' THEN coalesce(b.c1, b.c2) ELSE b.c2 END AS cloud_cover,
           CASE WHEN b.ts <= dy.target_date + time '13:00' THEN coalesce(b.r1, b.r2) ELSE b.r2 END AS shortwave_radiation
    FROM days dy
    JOIN both_runs b
      ON b.ts BETWEEN dy.target_date::timestamp AND dy.target_date + interval '1 day'
),
interp AS (
    SELECT *,
           lead(ts)                   OVER w AS next_ts,
           lead(temperature_2m)       OVER w AS next_temp,
           lead(apparent_temperature) OVER w AS next_app,
           lead(cloud_cover)          OVER w AS next_cloud,
           lead(shortwave_radiation)  OVER w AS next_rad
    FROM hourly
    WINDOW w AS (PARTITION BY target_date, location ORDER BY ts)
)
-- on-the-hour rows: 01:00 ... 24:00 (00:00 is the previous day's last interval)
SELECT target_date, location, ts AS interval_end,
       temperature_2m, apparent_temperature, cloud_cover, shortwave_radiation
FROM interp
WHERE ts > target_date::timestamp
UNION ALL
-- half-past rows: 00:30 ... 23:30
SELECT target_date, location, ts + interval '30 minutes',
       round((temperature_2m       + next_temp)  / 2, 2),
       round((apparent_temperature + next_app)   / 2, 2),
       round((cloud_cover          + next_cloud) / 2, 2),
       next_rad
FROM interp
WHERE next_ts = ts + interval '1 hour';

ALTER TABLE clean.weather_asof_30min ADD PRIMARY KEY (location, interval_end);