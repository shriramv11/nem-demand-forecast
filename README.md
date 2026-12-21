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

## Pre-registered expectations for the final holdout (Jun-Nov 2026)
Written before the holdout was evaluated. Based on the development period (Jan 2025-May 2026):
- Correction model vs AEMO, overall: **no clear difference** (dev: -3.0 MW, 95% CI [-9.1, +3.0])
- Correction model vs AEMO, winter: **correction model better** (dev: -14.9 MW, CI [-23.3, -4.5])
- Correction model bias: **close to 0** (dev: -1.8 MW vs AEMO -44.1 MW)
- Independent model: **~30% behind AEMO** (dev: +31%)