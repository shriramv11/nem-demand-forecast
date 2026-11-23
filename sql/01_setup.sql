-- 01_setup.sql : schemas for the raw -> clean -> features pipeline
CREATE SCHEMA IF NOT EXISTS raw      AUTHORIZATION nem_app;  -- source data exactly as downloaded
CREATE SCHEMA IF NOT EXISTS clean    AUTHORIZATION nem_app;  -- aligned 30-min, deduplicated
CREATE SCHEMA IF NOT EXISTS features AUTHORIZATION nem_app;  -- model-ready tables
