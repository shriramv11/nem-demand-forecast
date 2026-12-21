"""Download AEMO's historical 30-min pre-dispatch demand forecasts for VIC1.

Source: MMSDM monthly archive, PREDISP_ALL_DATA (every run, every region).
Kept: VIC1, pricing run (INTERVENTION=0), runs published 12:00-15:59 market time,
and only intervals on the NEXT calendar day. That is enough to find
"the first AEMO forecast covering all of tomorrow" for the benchmark.

Usage:
    python -m src.ingest.aemo_predispatch --start 2024-06 --end 2024-06   # test
    python -m src.ingest.aemo_predispatch --start 2024-01
"""
import argparse
import time

import pandas as pd
import requests
from sqlalchemy import MetaData, Table, func
from sqlalchemy.dialects.postgresql import insert as pg_insert

from src.config import DATA_RAW, REGION
from src.db import get_engine

BASE = ("https://nemweb.com.au/Data_Archive/Wholesale_Electricity/MMSDM/{y}/MMSDM_{y}_{m}/"
        "MMSDM_Historical_Data_SQLLoader/PREDISP_ALL_DATA/")
# AEMO renamed archive files in 2024. '#' must be URL-encoded as %23.
NEW_NAME = "PUBLIC_ARCHIVE%23PREDISPATCHREGIONSUM%23ALL%23FILE{n:02d}%23{y}{m}010000.zip"
OLD_NAME = "PUBLIC_DVD_PREDISPATCHREGIONSUM_{y}{m}010000.zip"

HEADERS = {"User-Agent": "Mozilla/5.0 (nem-demand-forecast portfolio project)"}
CACHE_DIR = DATA_RAW / "aemo_predispatch"
COLS = ["I", "PREDISPATCHSEQNO", "RUNNO", "REGIONID", "INTERVENTION",
        "TOTALDEMAND", "DATETIME", "LASTCHANGED"]
FMT = "%Y/%m/%d %H:%M:%S"


def get(url: str):
    """GET with retries. Returns the response, or None if the file doesn't exist (404)."""
    for attempt in range(3):
        try:
            resp = requests.get(url, headers=HEADERS, timeout=300)
        except requests.exceptions.RequestException as err:
            print(f"  network error ({err.__class__.__name__}), retrying...")
            time.sleep(10 * (attempt + 1))
            continue
        if resp.status_code == 404:
            return None
        if resp.status_code == 200:
            return resp
        time.sleep(10 * (attempt + 1))
    raise RuntimeError(f"Failed to download {url}")


def save(resp, path):
    """Write via a temp file, so a crash mid-download never leaves a broken 'cached' zip."""
    tmp = path.with_suffix(".part")
    tmp.write_bytes(resp.content)
    tmp.replace(path)


def download_month(period: pd.Period) -> list:
    y, m = period.strftime("%Y"), period.strftime("%m")
    cached = sorted(CACHE_DIR.glob(f"{y}{m}_file*.zip"))
    if cached:
        return cached

    base = BASE.format(y=y, m=m)
    paths = []
    n = 1
    while True:                                   # new naming: FILE01, FILE02, ... until 404
        resp = get(base + NEW_NAME.format(n=n, y=y, m=m))
        if resp is None:
            break
        path = CACHE_DIR / f"{y}{m}_file{n:02d}.zip"
        save(resp, path)
        paths.append(path)
        n += 1
    if not paths:                                 # fall back to the old naming
        resp = get(base + OLD_NAME.format(y=y, m=m))
        if resp is not None:
            path = CACHE_DIR / f"{y}{m}_file01.zip"
            save(resp, path)
            paths.append(path)
    return paths


def parse(path) -> pd.DataFrame:
    """Stream the big CSV in chunks and keep only the rows the benchmark needs."""
    keep = []
    reader = pd.read_csv(path, compression="zip", skiprows=1, usecols=COLS,
                         dtype=str, chunksize=250_000)
    for chunk in reader:
        chunk = chunk[(chunk["I"] == "D")                      # data rows only
                      & (chunk["REGIONID"] == REGION)
                      & (chunk["INTERVENTION"] == "0")]
        if chunk.empty:
            continue
        published = pd.to_datetime(chunk["LASTCHANGED"], format=FMT)
        interval_end = pd.to_datetime(chunk["DATETIME"], format=FMT)
        tomorrow = published.dt.normalize() + pd.Timedelta(days=1)
        mask = (published.dt.hour.between(12, 15)
                & (interval_end > tomorrow)                          # from 00:30 tomorrow
                & (interval_end <= tomorrow + pd.Timedelta(days=1)))  # to 24:00 tomorrow
        if mask.any():
            keep.append(pd.DataFrame({
                "predispatch_seq_no": chunk.loc[mask, "PREDISPATCHSEQNO"],
                "run_no": chunk.loc[mask, "RUNNO"].astype(float).astype(int),
                "published_at": published[mask],
                "interval_end": interval_end[mask],
                "total_demand": chunk.loc[mask, "TOTALDEMAND"].astype(float),
                "source_file": path.name,
            }))
    if not keep:
        return pd.DataFrame()
    df = pd.concat(keep)
    return df.drop_duplicates(["predispatch_seq_no", "run_no", "interval_end"], keep="last")


def upsert(df: pd.DataFrame, table: Table, engine, chunk: int = 5000) -> int:
    stmt = pg_insert(table)
    stmt = stmt.on_conflict_do_update(
        index_elements=["predispatch_seq_no", "run_no", "interval_end"],
        set_={"published_at": stmt.excluded.published_at,
              "total_demand": stmt.excluded.total_demand,
              "source_file": stmt.excluded.source_file,
              "loaded_at": func.now()},
    )
    records = df.to_dict("records")
    with engine.begin() as conn:
        for i in range(0, len(records), chunk):
            conn.execute(stmt, records[i:i + chunk])
    return len(records)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", required=True, help="first month, YYYY-MM")
    parser.add_argument("--end", default=pd.Timestamp.today().strftime("%Y-%m"))
    args = parser.parse_args()

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    engine = get_engine()
    table = Table("aemo_predispatch_vic", MetaData(schema="raw"), autoload_with=engine)

    for period in pd.period_range(args.start, args.end, freq="M"):
        paths = download_month(period)
        if not paths:
            print(f"{period}: not in the archive yet (AEMO publishes months with a delay) - skipped")
            continue
        total = 0
        for path in paths:
            df = parse(path)
            if not df.empty:
                total += upsert(df, table, engine)
        print(f"{period}: {total:>6} rows from {len(paths)} file(s)")

    print("Done.")


if __name__ == "__main__":
    main()