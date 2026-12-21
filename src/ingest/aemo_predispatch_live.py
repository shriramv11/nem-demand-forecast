"""AEMO's recent pre-dispatch runs (incl. the ~12:30 next-day run) from NEMweb's live folder.

The monthly archive (src.ingest.aemo_predispatch) lags by weeks; the live folder keeps ~10 days.
Same filters and same table as the archive loader, so clean.aemo_forecast_d1 picks it up unchanged.

Usage: python -m src.ingest.aemo_predispatch_live --days 2
"""
import argparse
import re

import pandas as pd
from sqlalchemy import MetaData, Table

from src.config import REGION
from src.db import get_engine
from src.ingest.aemo_files import NEMWEB, get, list_files, market_now, read_tables
from src.ingest.aemo_predispatch import FMT, upsert

FOLDER = "PredispatchIS_Reports"
PATTERN = r"PUBLIC_PREDISPATCHIS_\d{12}_\d{14}\.zip"


def published_at(name: str) -> pd.Timestamp:
    """The second timestamp in the file name is when AEMO published it."""
    return pd.to_datetime(re.search(r"_(\d{14})\.zip", name).group(1), format="%Y%m%d%H%M%S")


def parse(name: str, content: bytes) -> pd.DataFrame:
    rs = read_tables(content)[("PREDISPATCH", "REGION_SOLUTION")]
    rs = rs[(rs["REGIONID"] == REGION) & (rs["INTERVENTION"] == "0")]
    published = pd.to_datetime(rs["LASTCHANGED"], format=FMT)
    interval_end = pd.to_datetime(rs["DATETIME"], format=FMT)
    tomorrow = published.dt.normalize() + pd.Timedelta(days=1)
    mask = (published.dt.hour.between(12, 15)
            & (interval_end > tomorrow) & (interval_end <= tomorrow + pd.Timedelta(days=1)))
    return pd.DataFrame({
        "predispatch_seq_no": rs.loc[mask, "PREDISPATCHSEQNO"],
        "run_no": rs.loc[mask, "RUNNO"].astype(float).astype(int),
        "published_at": published[mask],
        "interval_end": interval_end[mask],
        "total_demand": rs.loc[mask, "TOTALDEMAND"].astype(float),
        "source_file": name,
    })


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=2, help="publication days to fetch (1 = today only)")
    args = parser.parse_args()

    first_day = market_now().normalize() - pd.Timedelta(days=args.days - 1)
    names = [n for n in list_files(FOLDER, PATTERN)
             if published_at(n) >= first_day and 12 <= published_at(n).hour <= 15]

    engine = get_engine()
    table = Table("aemo_predispatch_vic", MetaData(schema="raw"), autoload_with=engine)
    total = 0
    for name in names:
        df = parse(name, get(f"{NEMWEB}/Reports/Current/{FOLDER}/{name}", timeout=120).content)
        if not df.empty:
            total += upsert(df, table, engine)
    print(f"live pre-dispatch: {len(names)} runs published 12:00-15:59 since {first_day.date()}, {total} rows")


if __name__ == "__main__":
    main()