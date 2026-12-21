"""Download hourly weather for VIC demand centres from Open-Meteo into raw tables.

  actual   -> raw.weather_actual       (what the weather really was)
  forecast -> raw.weather_forecast_d1  (what was forecast ~24h ahead, Previous Runs API)

Usage:
    python -m src.ingest.weather --kind actual   --start 2024-01-01 --end 2024-01-07   # test
    python -m src.ingest.weather --kind actual   --start 2019-01-01
    python -m src.ingest.weather --kind forecast --start 2024-01-01
"""
import argparse
import time
from datetime import date, timedelta

import pandas as pd
import requests
from sqlalchemy import MetaData, Table, func
from sqlalchemy.dialects.postgresql import insert as pg_insert

from src.db import get_engine

# Main population centres; Melbourne dominates VIC demand.
LOCATIONS = {
    "melbourne": (-37.81, 144.96),
    "geelong": (-38.15, 144.36),
    "bendigo": (-36.76, 144.28),
}
VARIABLES = [
    "temperature_2m", "apparent_temperature", "relative_humidity_2m",
    "cloud_cover", "shortwave_radiation", "wind_speed_10m",
]
SOURCES = {
    "actual": {
        "url": "https://archive-api.open-meteo.com/v1/archive",
        "table": "weather_actual",
        "suffix": "",
        "lag_days": 6,   # reanalysis runs ~5 days behind real time
        "chunk": "YS",   # one request per year
    },
    "forecast": {
        "url": "https://previous-runs-api.open-meteo.com/v1/forecast",
        "table": "weather_forecast_d1",
        "suffix": "_previous_day1",
        "lag_days": 1,
        "chunk": "QS",   # one request per quarter
    },
        "forecast_d2": {
        "url": "https://previous-runs-api.open-meteo.com/v1/forecast",
        "table": "weather_forecast_d2",
        "suffix": "_previous_day2",
        "lag_days": 1,
        "chunk": "QS",
    },
}


def windows(start: date, end: date, freq: str):
    """Split [start, end] into consecutive (start, end) chunks."""
    edges = list(pd.date_range(start, end, freq=freq).date)
    if not edges or edges[0] != start:
        edges = [start] + edges
    return [
        (s, edges[i + 1] - timedelta(days=1) if i + 1 < len(edges) else end)
        for i, s in enumerate(edges)
    ]


def fetch(src: dict, name: str, lat: float, lon: float, start: date, end: date) -> pd.DataFrame:
    hourly = [v + src["suffix"] for v in VARIABLES]
    params = {
        "latitude": lat, "longitude": lon,
        "start_date": start.isoformat(), "end_date": end.isoformat(),
        "hourly": ",".join(hourly), "timezone": "GMT",
    }
    resp = None
    for attempt in range(3):
        try:
            resp = requests.get(src["url"], params=params, timeout=120)
        except requests.exceptions.RequestException as err:  # dropped connection, timeout, DNS
            print(f"  network error ({err.__class__.__name__}), retrying...")
            time.sleep(10 * (attempt + 1))
            continue
        if resp.status_code == 200:
            break
        if resp.status_code == 400:  # bad request: retrying won't help
            raise RuntimeError(f"{name} {start}..{end}: {resp.text[:300]}")
        time.sleep(10 * (attempt + 1))  # rate limit or server hiccup: back off
    else:
        status = resp.status_code if resp is not None else "no response"
        raise RuntimeError(f"{name} {start}..{end}: failed after 3 attempts ({status})")

    df = pd.DataFrame(resp.json()["hourly"])
    df = df.rename(columns={v + src["suffix"]: v for v in VARIABLES})
    df["time_utc"] = pd.to_datetime(df.pop("time"), utc=True)
    df.insert(0, "location", name)
    return df[["location", "time_utc"] + VARIABLES]


def upsert(df: pd.DataFrame, table: Table, engine, chunk: int = 5000) -> int:
    stmt = pg_insert(table)
    stmt = stmt.on_conflict_do_update(
        index_elements=["location", "time_utc"],
        set_={**{v: stmt.excluded[v] for v in VARIABLES}, "loaded_at": func.now()},
    )
    # NaN -> None so Postgres stores NULL (numeric would otherwise accept 'NaN')
    records = df.astype(object).where(df.notna(), None).to_dict("records")
    with engine.begin() as conn:
        for i in range(0, len(records), chunk):
            conn.execute(stmt, records[i:i + chunk])
    return len(records)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--kind", choices=list(SOURCES), required=True)
    parser.add_argument("--start", required=True, help="YYYY-MM-DD")
    parser.add_argument("--end", help="YYYY-MM-DD (default: latest available)")
    args = parser.parse_args()

    src = SOURCES[args.kind]
    start = date.fromisoformat(args.start)
    end = date.fromisoformat(args.end) if args.end else date.today() - timedelta(days=src["lag_days"])
    if start > end:
        print(f"{args.kind}: nothing new to fetch ({start} is after the latest available day, {end})")
        return

    engine = get_engine()
    table = Table(src["table"], MetaData(schema="raw"), autoload_with=engine)

    for name, (lat, lon) in LOCATIONS.items():
        for s, e in windows(start, end, src["chunk"]):
            df = fetch(src, name, lat, lon, s, e)
            n = upsert(df, table, engine)
            null_pct = df["temperature_2m"].isna().mean() * 100
            print(f"{args.kind:8} {name:9} {s} -> {e}: {n:>6} rows, temp nulls {null_pct:5.1f}%")
            time.sleep(1)  # be polite to the free API

    print("Done.")


if __name__ == "__main__":
    main()