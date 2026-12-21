"""Run a .sql file against the project database as nem_app.

Usage: python -m src.run_sql sql/02_raw_price_demand.sql
"""
import sys
from pathlib import Path

import psycopg

from src.config import DATABASE_URL

path = Path(sys.argv[1])
with psycopg.connect(DATABASE_URL.replace("+psycopg", "")) as conn:
    conn.execute(path.read_text())
print(f"Ran {path}")