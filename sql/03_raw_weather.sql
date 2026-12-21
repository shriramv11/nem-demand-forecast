-- 03_raw_weather.sql : hourly weather from Open-Meteo, UTC timestamps
-- weather_actual      = what the weather was (reanalysis)
-- weather_forecast_d1 = what was forecast ~24h earlier (Previous Runs API, _previous_day1)
-- Temperature etc. are instant values at time_utc. Radiation is the mean of the PRECEDING hour.

CREATE TABLE IF NOT EXISTS raw.weather_actual (
    location             text        NOT NULL,
    time_utc             timestamptz NOT NULL,
    temperature_2m       numeric,   -- deg C
    apparent_temperature numeric,   -- deg C, "feels like"
    relative_humidity_2m numeric,   -- percent
    cloud_cover          numeric,   -- percent
    shortwave_radiation  numeric,   -- W/m2, drives rooftop solar output
    wind_speed_10m       numeric,   -- km/h
    loaded_at            timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (location, time_utc)
);

CREATE TABLE IF NOT EXISTS raw.weather_forecast_d1 (
    location             text        NOT NULL,
    time_utc             timestamptz NOT NULL,
    temperature_2m       numeric,
    apparent_temperature numeric,
    relative_humidity_2m numeric,
    cloud_cover          numeric,
    shortwave_radiation  numeric,
    wind_speed_10m       numeric,
    loaded_at            timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (location, time_utc)
);