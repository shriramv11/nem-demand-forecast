# Victorian Electricity Demand Forecasting (NEM)

Day-ahead, half-hourly demand forecasts for Victoria (VIC1), benchmarked
against AEMO's own predispatch forecast, deployed as an automated pipeline.

**Status:** Phase 0 - project setup

## Stack
Python, PostgreSQL, LightGBM, MLflow, FastAPI, Docker, GitHub Actions

## Setup
1. `python -m venv .venv` then `pip install -r requirements.txt`
2. Copy `.env.example` to `.env` and fill in credentials
3. Run `sql/01_setup.sql` against a database named `nem_forecast`
4. Verify with `python -m src.db` and `pytest`
