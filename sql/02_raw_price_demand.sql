-- 02_raw_price_demand.sql : AEMO aggregated price and demand, stored as downloaded
CREATE TABLE IF NOT EXISTS raw.aemo_price_demand (
    region          text        NOT NULL,
    settlement_date timestamp   NOT NULL,  -- interval END, market time (AEST, no DST)
    total_demand    numeric     NOT NULL,  -- MW
    rrp             numeric     NOT NULL,  -- spot price in $/MWh, can be negative
    period_type     text,
    source_file     text        NOT NULL,  -- which CSV each row came from
    loaded_at       timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (region, settlement_date)
);