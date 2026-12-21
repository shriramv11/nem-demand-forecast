"""Today's 5-minute VIC demand and price from AEMO's live dispatch reports (provisional).

AEMO's monthly aggregated file (src.ingest.aemo_price_demand) only updates at the end of each day,
but a 13:00 forecast needs this morning's demand. This fills the gap from the 5-minute DispatchIS
reports (one small zip per interval; NEMweb keeps ~2 days). Rows go into raw.aemo_price_demand
marked source_file='LIVE:<file>' and are OVERWRITTEN by the official monthly file once published.

Usage: python -m src.ingest.aemo_dispatch_live            # all intervals after the latest official row
       python -m src.ingest.aemo_dispatch_live --check    # compare live vs official on overlapping hour
"""
import argparse
import re

import pandas as pd
from sqlalchemy import text

from src.config import REGION
from src.db import get_engine
from src.ingest.aemo_files import NEMWEB, get, list_files, read_tables
from src.ingest.aemo_price_demand import upsert

FOLDER = "DispatchIS_Reports"
PATTERN = r"PUBLIC_DISPATCHIS_\d{12}_\d+\.zip"
FMT = "%Y/%m/%d %H:%M:%S"


def interval_of(name: str) -> pd.Timestamp:
    return pd.to_datetime(re.search(r"_(\d{12})_", name).group(1), format="%Y%m%d%H%M")


def parse(name: str, content: bytes) -> pd.DataFrame:
    tables = read_tables(content)
    rs, pr = tables[("DISPATCH", "REGIONSUM")], tables[("DISPATCH", "PRICE")]
    rs = rs[(rs["REGIONID"] == REGION) & (rs["INTERVENTION"] == "0")]
    pr = pr[(pr["REGIONID"] == REGION) & (pr["INTERVENTION"] == "0")]
    df = rs[["SETTLEMENTDATE", "TOTALDEMAND"]].merge(pr[["SETTLEMENTDATE", "RRP"]], on="SETTLEMENTDATE")
    return pd.DataFrame({
        "region": REGION,
        "settlement_date": pd.to_datetime(df["SETTLEMENTDATE"], format=FMT),
        "total_demand": df["TOTALDEMAND"].astype(float),
        "rrp": df["RRP"].astype(float),
        "period_type": "LIVE",
        "source_file": f"LIVE:{name}",
    })


def latest_official(engine) -> pd.Timestamp:
    with engine.connect() as conn:
        return conn.execute(text(
            "SELECT max(settlement_date) FROM raw.aemo_price_demand "
            "WHERE region = :r AND left(source_file, 5) <> 'LIVE:'"), {"r": REGION}).scalar()


def fetch(names) -> pd.DataFrame:
    frames = [parse(n, get(f"{NEMWEB}/Reports/Current/{FOLDER}/{n}").content) for n in names]
    return pd.concat(frames).drop_duplicates(["region", "settlement_date"], keep="last")


def check(engine, since) -> None:
    """Prove live data matches the official definition: compare the last official hour."""
    names = [n for n in list_files(FOLDER, PATTERN)
             if since - pd.Timedelta(hours=1) < interval_of(n) <= since]
    if not names:
        print("check: no overlapping files in the live folder")
        return
    live = fetch(names)
    official = pd.read_sql(text("SELECT settlement_date, total_demand FROM raw.aemo_price_demand "
                                "WHERE region = :r AND settlement_date > :a AND settlement_date <= :b"),
                           engine, params={"r": REGION, "a": since - pd.Timedelta(hours=1), "b": since})
    m = live.merge(official, on="settlement_date", suffixes=("_live", "_official"))
    diff = (m["total_demand_live"] - m["total_demand_official"].astype(float)).abs()
    print(f"check: {len(m)} intervals compared, max |live - official| = {diff.max():.3f} MW")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    engine = get_engine()
    since = latest_official(engine)
    if args.check:
        check(engine, since)
        return

    names = [n for n in list_files(FOLDER, PATTERN) if interval_of(n) > since]
    if not names:
        print(f"live dispatch: nothing newer than {since}")
        return
    df = fetch(names)
    n = upsert(df, engine)
    print(f"live dispatch: {n} intervals after {since} "
          f"({df['settlement_date'].min()} -> {df['settlement_date'].max()})")


if __name__ == "__main__":
    main()