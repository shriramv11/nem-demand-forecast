"""Helpers for AEMO's NEMweb 'Current' report folders: list, download, parse multi-table CSVs."""
import csv
import io
import re
import time
import zipfile

import pandas as pd
import requests

NEMWEB = "https://nemweb.com.au"
HEADERS = {"User-Agent": "Mozilla/5.0 (nem-demand-forecast portfolio project)"}


def market_now() -> pd.Timestamp:
    """Current NEM market time (AEST = UTC+10 all year, no daylight saving), as a naive timestamp."""
    return pd.Timestamp.now(tz="UTC").tz_localize(None) + pd.Timedelta(hours=10)


def get(url: str, timeout: int = 60, tries: int = 3) -> requests.Response:
    """GET with retries on network errors and non-200 responses."""
    err = None
    for attempt in range(tries):
        try:
            resp = requests.get(url, headers=HEADERS, timeout=timeout)
            if resp.status_code == 200:
                return resp
            err = f"HTTP {resp.status_code}"
        except requests.exceptions.RequestException as e:
            err = e.__class__.__name__
        if attempt < tries - 1:
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"Failed to download {url} ({err})")


def list_files(folder: str, pattern: str) -> list:
    """File names in a NEMweb 'Current' folder matching `pattern` (a regex), sorted."""
    html = get(f"{NEMWEB}/Reports/Current/{folder}/").text
    return sorted(set(re.findall(pattern, html)))


def read_tables(content: bytes) -> dict:
    """Parse the AEMO CSV inside a zip -> {(group, table): DataFrame of strings}.

    AEMO files hold several tables: an 'I' row gives a table's column names,
    the 'D' rows that follow are its data, keyed by (group, table) e.g. ('DISPATCH', 'REGIONSUM').
    """
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        text = zf.read(zf.namelist()[0]).decode("utf-8", errors="replace")
    headers, rows = {}, {}
    for rec in csv.reader(io.StringIO(text)):
        if not rec:
            continue
        key = tuple(rec[1:3])
        if rec[0] == "I":
            headers[key] = rec[4:]
            rows.setdefault(key, [])
        elif rec[0] == "D" and key in headers:
            n = len(headers[key])
            vals = rec[4:]
            rows[key].append((vals + [""] * n)[:n])        # tolerate ragged rows
    return {k: pd.DataFrame(v, columns=headers[k]) for k, v in rows.items()}