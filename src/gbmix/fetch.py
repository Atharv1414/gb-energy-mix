"""Fetch GB generation-mix data from the NESO Carbon Intensity API.

The API serves half-hourly fuel shares (%) for Great Britain. Long date
ranges are split into short chunks, each raw response is cached to disk so
runs are reproducible, and failed requests are retried with exponential
back-off.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

BASE_URL = "https://api.carbonintensity.org.uk/generation/{start}/{end}"
CHUNK_DAYS = 7          # keep each request small
MAX_RETRIES = 5
TIMEOUT_S = 30


def _fmt(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%MZ")


def date_chunks(start: datetime, end: datetime, days: int = CHUNK_DAYS):
    """Yield (chunk_start, chunk_end) pairs covering [start, end).

    Chunks never cross 1 January: the API truncates any request at the end of
    the calendar year its start falls in, so a chunk spanning New Year would
    silently lose everything after midnight.
    """
    if end <= start:
        raise ValueError("end must be after start")
    cur = start
    while cur < end:
        next_new_year = datetime(cur.year + 1, 1, 1, tzinfo=cur.tzinfo)
        nxt = min(cur + timedelta(days=days), end, next_new_year)
        yield cur, nxt
        cur = nxt


def fetch_chunk(start: datetime, end: datetime, session: requests.Session | None = None) -> dict:
    """Fetch one chunk, retrying on network errors, 429s and 5xx responses."""
    session = session or requests.Session()
    url = BASE_URL.format(start=_fmt(start), end=_fmt(end))
    for attempt in range(MAX_RETRIES):
        try:
            resp = session.get(url, timeout=TIMEOUT_S, headers={"Accept": "application/json"})
            if resp.status_code == 429 or resp.status_code >= 500:
                raise requests.HTTPError(f"HTTP {resp.status_code}")
            resp.raise_for_status()
            payload = resp.json()
            if "data" not in payload:
                raise ValueError(f"Unexpected response shape from {url}")
            return payload
        except (requests.RequestException, ValueError):
            if attempt == MAX_RETRIES - 1:
                raise
            time.sleep(2 ** attempt)  # 1, 2, 4, 8 s
    raise RuntimeError("unreachable")


def fetch_range(start: datetime, end: datetime, raw_dir: Path, refresh: bool = False) -> list[dict]:
    """Fetch [start, end) chunk by chunk, caching raw JSON in raw_dir."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    records: list[dict] = []
    session = requests.Session()
    requests_to_make = list(date_chunks(start, end))
    # A request starting at T returns the half-hour ENDING at T as its first
    # record, and each chunk's own last period is supplied by the next chunk.
    # The final half-hour (ending at `end`) is only returned by a request that
    # starts at `end`, so add one short tail request for it.
    requests_to_make.append((end, end + timedelta(minutes=30)))
    for c_start, c_end in requests_to_make:
        cache = raw_dir / f"generation_{c_start:%Y%m%d%H%M}_{c_end:%Y%m%d%H%M}.json"
        if cache.exists() and not refresh:
            payload = json.loads(cache.read_text())
        else:
            payload = fetch_chunk(c_start, c_end, session)
            cache.write_text(json.dumps(payload))
            time.sleep(0.5)  # be polite to a free public API
        records.extend(payload["data"])
    return records


def parse_date(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=timezone.utc)
