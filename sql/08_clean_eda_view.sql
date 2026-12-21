-- 08_clean_eda_view.sql : demand + Melbourne actual weather + calendar, for exploration
CREATE OR REPLACE VIEW clean.v_eda_30min AS
SELECT d.interval_end,
       (d.interval_end - interval '30 minutes')::date  AS market_date,   -- date the interval STARTS
       d.demand_mw, d.price_mwh, d.is_complete,
       w.temperature_2m       AS mel_temp,
       w.apparent_temperature AS mel_apparent_temp,
       w.shortwave_radiation  AS mel_radiation,
       w.cloud_cover          AS mel_cloud,
       c.iso_dow, c.day_type, c.is_public_holiday, c.holiday_name, c.is_school_term
FROM clean.demand_30min d
LEFT JOIN clean.weather_30min w
       ON w.interval_end = d.interval_end
      AND w.location = 'melbourne'
      AND w.source = 'actual'
LEFT JOIN clean.calendar_daily c
       ON c.cal_date = (d.interval_end - interval '30 minutes')::date;