-- 07_clean_calendar.sql : one row per date with day-type flags
DROP TABLE IF EXISTS clean.calendar_daily CASCADE;

CREATE TABLE clean.calendar_daily AS
SELECT d::date                                      AS cal_date,
       extract(isodow FROM d)::int                  AS iso_dow,          -- 1 = Mon ... 7 = Sun
       extract(isodow FROM d) >= 6                  AS is_weekend,
       ph.holiday_date IS NOT NULL                  AS is_public_holiday,
       ph.name                                      AS holiday_name,
       st.term IS NOT NULL                          AS is_school_term,
       CASE WHEN ph.holiday_date IS NOT NULL THEN 'holiday'
            WHEN extract(isodow FROM d) >= 6  THEN 'weekend'
            ELSE 'workday' END                      AS day_type
FROM generate_series(date '2019-01-01', date '2027-12-31', interval '1 day') AS d
LEFT JOIN raw.public_holidays ph ON ph.holiday_date = d::date
LEFT JOIN raw.school_terms   st ON d::date BETWEEN st.start_date AND st.end_date;

ALTER TABLE clean.calendar_daily ADD PRIMARY KEY (cal_date);