"""Load Victorian public holidays and school terms into raw tables.

Public holidays: the `holidays` package (Australia, subdivision VIC).
School terms:    data/reference/vic_school_terms.csv, transcribed from the
                 Victorian Department of Education term-dates pages (vic.gov.au).

These are small reference tables, so each run replaces their contents
in a single transaction (all-or-nothing, safe to rerun).

Usage: python -m src.ingest.calendar
"""
import holidays
import pandas as pd
from sqlalchemy import text

from src.config import ROOT
from src.db import get_engine

YEARS = range(2019, 2028)
TERMS_CSV = ROOT / "data" / "reference" / "vic_school_terms.csv"


def public_holidays() -> pd.DataFrame:
    vic = holidays.Australia(subdiv="VIC", years=YEARS)
    return pd.DataFrame(sorted(vic.items()), columns=["holiday_date", "name"])


def school_terms() -> pd.DataFrame:
    df = pd.read_csv(TERMS_CSV, parse_dates=["start_date", "end_date"])
    if (df["end_date"] <= df["start_date"]).any():
        raise ValueError("A term ends before it starts - check the CSV")
    if df.duplicated(["year", "term"]).any():
        raise ValueError("Duplicate year/term in the CSV")
    if not df.groupby("year").size().eq(4).all():
        raise ValueError("Every year should have exactly 4 terms")
    if (df["start_date"].dt.year != df["year"]).any():
        raise ValueError("A start date's year doesn't match its 'year' column")
    df["start_date"] = df["start_date"].dt.date
    df["end_date"] = df["end_date"].dt.date
    return df


def main():
    hol = public_holidays()
    terms = school_terms()

    engine = get_engine()
    with engine.begin() as conn:  # one transaction: both tables replaced, or neither
        conn.execute(text("TRUNCATE raw.public_holidays, raw.school_terms"))
        hol.to_sql("public_holidays", conn, schema="raw", if_exists="append", index=False)
        terms.to_sql("school_terms", conn, schema="raw", if_exists="append", index=False)

    print(f"public holidays: {len(hol)} rows ({hol.holiday_date.min()} -> {hol.holiday_date.max()})")
    print(f"school terms:    {len(terms)} rows ({terms.year.min()} -> {terms.year.max()})")


if __name__ == "__main__":
    main()