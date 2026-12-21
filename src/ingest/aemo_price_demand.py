"""Download AEMO aggregated price & demand for VIC1 and upsert into raw.aemo_price_demand.

Usage:
    python -m src.ingest.aemo_price_demand --start 2024-11 --end 2024-11   # one month (test)
    python -m src.ingest.aemo_price_demand --start 2019-01                # full backfill
"""
import argparse
import io
import time
from datetime import date

import pandas as pd
import requests
from sqlalchemy import MetaData, Table, func
from sqlalchemy.dialects.postgresql import insert as pg_insert

from src.config import DATA_RAW, REGION
from src.db import get_engine

URL = "https://www.aemo.com.au/aemo/data/nem/priceanddemand/PRICE_AND_DEMAND_{ym}_{region}.csv"
HEADERS = {"User-Agent": "Mozilla/5.0 (nem-demand-forecast portfolio project)"}
CACHE_DIR = DATA_RAW / "aemo_price_demand"
EXPECTED = ["REGION", "SETTLEMENTDATE", "TOTALDEMAND", "RRP", "PERIODTYPE"]


def is_recent(period: pd.Period) -> bool:
    """Current and previous month can still change (prices are finalised early next month)."""
    this_month = pd.Period(date.today(), freq="M")
    return period >= this_month - 1


def download(period: pd.Period) -> bytes:
    """Return the month's CSV, from the local cache unless it's recent enough to have changed."""
    ym = period.strftime("%Y%m")
    path = CACHE_DIR / f"PRICE_AND_DEMAND_{ym}_{REGION}.csv"
    if path.exists() and not is_recent(period):
        return path.read_bytes()

    url = URL.format(ym=ym, region=REGION)
    status = None
    for attempt in range(3):
        resp = requests.get(url, headers=HEADERS, timeout=60)
        status = resp.status_code
        if status == 200 and b"REGION" in resp.content[:50]:
            path.write_bytes(resp.content)
            time.sleep(1)  # be polite to AEMO's server
            return resp.content
        time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"Failed to download {url} (last status {status})")


def parse(content: bytes, source_file: str) -> pd.DataFrame:
    """Validate and tidy one monthly file."""
    df = pd.read_csv(io.BytesIO(content), encoding="utf-8-sig")
    missing = set(EXPECTED) - set(df.columns)
    if missing:
        raise ValueError(f"{source_file}: missing columns {missing}")

    df = df[EXPECTED].rename(columns={
        "REGION": "region",
        "SETTLEMENTDATE": "settlement_date",
        "TOTALDEMAND": "total_demand",
        "RRP": "rrp",
        "PERIODTYPE": "period_type",
    })
    df["settlement_date"] = pd.to_datetime(df["settlement_date"], format="%Y/%m/%d %H:%M:%S")
    df["source_file"] = source_file

    if not (df["region"] == REGION).all():
        raise ValueError(f"{source_file}: unexpected region values")
    if df[["settlement_date", "total_demand", "rrp"]].isna().any().any():
        raise ValueError(f"{source_file}: nulls in key fields")

    return df.drop_duplicates(subset=["region", "settlement_date"], keep="last")


def upsert(df: pd.DataFrame, engine, chunk: int = 5000) -> int:
    """Insert new rows; overwrite existing ones (AEMO revises recent prices)."""
    table = Table("aemo_price_demand", MetaData(schema="raw"), autoload_with=engine)
    stmt = pg_insert(table)
    stmt = stmt.on_conflict_do_update(
        index_elements=["region", "settlement_date"],
        set_={
            "total_demand": stmt.excluded.total_demand,
            "rrp": stmt.excluded.rrp,
            "period_type": stmt.excluded.period_type,
            "source_file": stmt.excluded.source_file,
            "loaded_at": func.now(),
        },
    )
    records = df.to_dict("records")
    with engine.begin() as conn:
        for i in range(0, len(records), chunk):
            conn.execute(stmt, records[i:i + chunk])
    return len(records)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2019-01", help="first month, YYYY-MM")
    parser.add_argument("--end", default=date.today().strftime("%Y-%m"), help="last month, YYYY-MM")
    args = parser.parse_args()

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    engine = get_engine()
    total = 0

    for period in pd.period_range(args.start, args.end, freq="M"):
        name = f"PRICE_AND_DEMAND_{period.strftime('%Y%m')}_{REGION}.csv"
        df = parse(download(period), name)
        n = upsert(df, engine)
        total += n
        print(f"{period}: {n:>6} rows  ({df.settlement_date.min()} -> {df.settlement_date.max()})")

    print(f"Done. {total:,} rows upserted.")


if __name__ == "__main__":
    main()
    