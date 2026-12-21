-- 04_raw_calendar.sql : Victorian public holidays and school terms (reference data)
CREATE TABLE IF NOT EXISTS raw.public_holidays (
    holiday_date date        PRIMARY KEY,
    name         text        NOT NULL,
    loaded_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS raw.school_terms (
    year       int         NOT NULL,
    term       int         NOT NULL,
    start_date date        NOT NULL,
    end_date   date        NOT NULL,
    loaded_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (year, term),
    CHECK (end_date > start_date)
);