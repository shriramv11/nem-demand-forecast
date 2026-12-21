-- 06_clean_weather.sql : hourly UTC weather -> half-hourly market time (UTC+10 all year)
-- Both sources in one table, distinguished by `source` ('actual' / 'forecast_d1').
-- Instant variables (temperature etc.): on-the-hour values as-is; :30 values are the
--   mean of the two surrounding hours (linear interpolation).
-- shortwave_radiation is Open-Meteo's mean over the PRECEDING hour, so both half hours
--   inside that hour get that hour's value.
DROP TABLE IF EXISTS clean.weather_30min CASCADE;

CREATE TABLE clean.weather_30min AS
WITH unioned AS (
    SELECT 'actual' AS source, location, time_utc, temperature_2m, apparent_temperature,
           relative_humidity_2m, cloud_cover, shortwave_radiation, wind_speed_10m
    FROM raw.weather_actual
    UNION ALL
    SELECT 'forecast_d1', location, time_utc, temperature_2m, apparent_temperature,
           relative_humidity_2m, cloud_cover, shortwave_radiation, wind_speed_10m
    FROM raw.weather_forecast_d1
    WHERE temperature_2m IS NOT NULL            -- forecast archive starts 2024-01-19
),
hourly AS (
    SELECT source, location, time_utc,
           (time_utc AT TIME ZONE 'UTC') + interval '10 hours' AS ts,   -- market time
           temperature_2m, apparent_temperature, relative_humidity_2m,
           cloud_cover, shortwave_radiation, wind_speed_10m,
           lead(time_utc)             OVER w AS next_time,
           lead(temperature_2m)       OVER w AS next_temp,
           lead(apparent_temperature) OVER w AS next_app,
           lead(relative_humidity_2m) OVER w AS next_rh,
           lead(cloud_cover)          OVER w AS next_cloud,
           lead(wind_speed_10m)       OVER w AS next_wind,
           lead(shortwave_radiation)  OVER w AS next_rad
    FROM unioned
    WINDOW w AS (PARTITION BY source, location ORDER BY time_utc)
)
-- on-the-hour rows
SELECT source, location, ts AS interval_end,
       temperature_2m, apparent_temperature, relative_humidity_2m,
       cloud_cover, wind_speed_10m, shortwave_radiation
FROM hourly
UNION ALL
-- half-past rows (only between two consecutive hours, never across a gap)
SELECT source, location, ts + interval '30 minutes',
       round((temperature_2m       + next_temp)  / 2, 2),
       round((apparent_temperature + next_app)   / 2, 2),
       round((relative_humidity_2m + next_rh)    / 2, 2),
       round((cloud_cover          + next_cloud) / 2, 2),
       round((wind_speed_10m       + next_wind)  / 2, 2),
       next_rad
FROM hourly
WHERE next_time = time_utc + interval '1 hour';

ALTER TABLE clean.weather_30min ADD PRIMARY KEY (source, location, interval_end);