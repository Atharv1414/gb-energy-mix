"""Turn raw API records into a tidy half-hourly table.

Each row is one settlement half-hour, indexed by the END of the period
(`to`), with one column per fuel holding its share of generation in %.

Why index by `to`: a request for start=T returns the half-hour that ENDS at
T as its first record. When consecutive chunks are stitched together, the
boundary half-hour therefore appears twice. Indexing by period end makes
those repeats exact duplicates, which are then dropped (and counted, so the
validation report can show it happened).
"""
from __future__ import annotations

import pandas as pd

FUELS = ["biomass", "coal", "gas", "hydro", "imports", "nuclear", "other", "solar", "wind"]
RENEWABLE = ["wind", "solar", "hydro"]          # biomass reported separately
LOW_CARBON = RENEWABLE + ["nuclear"]
FOSSIL = ["gas", "coal"]


def to_frame(records: list[dict]) -> tuple[pd.DataFrame, int]:
    """Flatten records; return (half-hourly frame, number of duplicates dropped)."""
    rows = []
    for rec in records:
        row = {"period_end": rec["to"]}
        for item in rec.get("generationmix", []):
            row[item["fuel"]] = item["perc"]
        rows.append(row)
    df = pd.DataFrame(rows)
    if df.empty:
        return pd.DataFrame(columns=FUELS), 0
    df["period_end"] = pd.to_datetime(df["period_end"], utc=True)
    df = df.sort_values("period_end")

    before = len(df)
    df = df.drop_duplicates(subset="period_end", keep="last")
    dropped = before - len(df)

    df = df.set_index("period_end")
    for fuel in FUELS:              # a fuel missing from a record -> NaN, flagged later
        if fuel not in df.columns:
            df[fuel] = float("nan")
    return df[FUELS], dropped


def add_groups(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["renewable"] = out[RENEWABLE].sum(axis=1, min_count=1)
    out["low_carbon"] = out[LOW_CARBON].sum(axis=1, min_count=1)
    out["fossil"] = out[FOSSIL].sum(axis=1, min_count=1)
    return out
