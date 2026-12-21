-- 09_raw_predispatch.sql : AEMO pre-dispatch demand forecasts for VIC1 (benchmark)
-- Kept: pricing run, runs published 12:00-16:00 market time, intervals on the NEXT day only.
CREATE TABLE IF NOT EXISTS raw.aemo_predispatch_vic (
    predispatch_seq_no text        NOT NULL,  -- AEMO run id (YYYYMMDDPP)
    run_no             int         NOT NULL,
    published_at       timestamp   NOT NULL,  -- LASTCHANGED, market time
    interval_end       timestamp   NOT NULL,  -- DATETIME, market time, interval END
    total_demand       numeric     NOT NULL,  -- forecast MW, same definition as our target
    source_file        text        NOT NULL,
    loaded_at          timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (predispatch_seq_no, run_no, interval_end)
);