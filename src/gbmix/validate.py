"""Data-quality checks run before any analysis is produced.

Each check returns a count of problems. The pipeline writes all results to a
report and stops if a blocking check fails, so bad data never reaches a chart.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .transform import FUELS

SUM_TOLERANCE = 1.0   # shares are rounded to 0.1 %, so allow small drift from 100 %
HALF_HOUR = pd.Timedelta(minutes=30)


@dataclass
class Report:
    rows: int = 0
    duplicates_dropped: int = 0
    missing_periods: int = 0
    missing_values: int = 0
    out_of_range_values: int = 0
    bad_sum_periods: int = 0
    gaps: list = field(default_factory=list)

    @property
    def blocking(self) -> bool:
        # Missing coverage is reported but not blocking; impossible values are.
        return self.out_of_range_values > 0 or self.rows == 0

    def as_text(self) -> str:
        lines = [
            "Validation report",
            "=================",
            f"Half-hourly rows:                {self.rows}",
            f"Duplicate boundary rows dropped: {self.duplicates_dropped}",
            f"Missing half-hour periods:       {self.missing_periods}",
            f"Missing fuel values:             {self.missing_values}",
            f"Values outside 0-100 %:          {self.out_of_range_values}",
            f"Periods not summing to 100 +/- {SUM_TOLERANCE} %: {self.bad_sum_periods}",
        ]
        if self.gaps:
            lines.append("Largest gaps (start, end, missing periods):")
            for g in self.gaps[:10]:
                lines.append(f"  {g[0]} -> {g[1]}  ({g[2]})")
        lines.append(f"Status: {'FAIL' if self.blocking else 'PASS'}")
        return "\n".join(lines)


def find_gaps(index: pd.DatetimeIndex) -> list[tuple]:
    """Return (after, before, n_missing) for every break in the 30-minute sequence."""
    if len(index) < 2:
        return []
    steps = index.to_series().diff().iloc[1:]
    gaps = []
    for ts, step in steps[steps > HALF_HOUR].items():
        n_missing = int(step / HALF_HOUR) - 1
        gaps.append((ts - step, ts, n_missing))
    return sorted(gaps, key=lambda g: g[2], reverse=True)


def validate(df: pd.DataFrame, duplicates_dropped: int = 0,
             window: tuple | None = None) -> Report:
    """Run all checks. `window` = (start, end): expected period ends are
    (start, end], so missing half-hours at either edge are counted too."""
    rep = Report(rows=len(df), duplicates_dropped=duplicates_dropped)
    if df.empty:
        return rep
    shares = df[FUELS]
    rep.missing_values = int(shares.isna().sum().sum())
    rep.out_of_range_values = int(((shares < 0) | (shares > 100)).sum().sum())
    totals = shares.sum(axis=1)
    rep.bad_sum_periods = int(((totals - 100).abs() > SUM_TOLERANCE).sum())
    rep.gaps = find_gaps(df.index)
    if window is not None:
        start, end = (pd.Timestamp(t) for t in window)
        head = int((df.index[0] - start) / HALF_HOUR) - 1   # periods before first row
        tail = int((end - df.index[-1]) / HALF_HOUR)         # periods after last row
        if head > 0:
            rep.gaps.append((start, df.index[0], head))
        if tail > 0:
            rep.gaps.append((df.index[-1], end, tail))
        rep.gaps.sort(key=lambda g: g[2], reverse=True)
    rep.missing_periods = sum(g[2] for g in rep.gaps)
    return rep
