-- 12_raw_weather_d2.sql : forecasts made ~48h ahead (Open-Meteo _previous_day2)
CREATE TABLE IF NOT EXISTS raw.weather_forecast_d2 (LIKE raw.weather_forecast_d1 INCLUDING ALL);