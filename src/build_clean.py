"""Rebuild the clean layer: runs sql/05..08 in order, in ONE transaction.

If any file fails, everything rolls back and the old clean tables are untouched.
Usage: python -m src.build_clean
"""
import psycopg

from src.config import DATABASE_URL, ROOT

FILES = [
    "05_clean_demand.sql",
    "06_clean_weather.sql",
    "07_clean_calendar.sql",
    "08_clean_eda_view.sql",
    "10_clean_aemo_forecast.sql",
    "13_clean_weather_asof.sql",
    "16_results_monitoring.sql",
]

with psycopg.connect(DATABASE_URL.replace("+psycopg", "")) as conn:
    for name in FILES:
        conn.execute((ROOT / "sql" / name).read_text())
        print(f"Ran {name}")
print("Clean layer rebuilt.")