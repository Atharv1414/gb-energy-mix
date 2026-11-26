"""Monthly summaries and a chart of the GB generation mix."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from .transform import add_groups

# Months with less than this share of expected half-hours are flagged, not hidden.
MIN_COVERAGE = 0.95


def monthly_summary(df: pd.DataFrame) -> pd.DataFrame:
    """Average half-hourly shares by calendar month (UTC).

    Note: this is a time-weighted average of percentage shares. It is NOT
    weighted by MWh, because this endpoint publishes shares only. Months with
    higher demand would count for more in an energy-weighted figure.
    """
    g = add_groups(df)
    # Group by period START so the half-hour ending 00:00 on the 1st counts
    # towards the previous month.
    g.index = g.index - pd.Timedelta(minutes=30)
    monthly = g.resample("MS").mean()
    counts = g["wind"].resample("MS").count()
    expected = monthly.index.days_in_month * 48
    monthly["coverage_pct"] = (100 * counts / expected).round(1)
    monthly["low_coverage_flag"] = monthly["coverage_pct"] < MIN_COVERAGE * 100
    monthly.index.name = "month"
    return monthly.round(2)


def plot_monthly(monthly: pd.DataFrame, out_png: Path) -> None:
    fig, ax = plt.subplots(figsize=(10, 5.5))
    x = monthly.index
    series = [
        ("wind", "Wind", "#2a9d8f"),
        ("gas", "Gas", "#e76f51"),
        ("nuclear", "Nuclear", "#6a4c93"),
        ("imports", "Imports", "#8d99ae"),
        ("biomass", "Biomass", "#a98467"),
        ("solar", "Solar", "#e9c46a"),
    ]
    for col, label, colour in series:
        ax.plot(x, monthly[col], label=label, color=colour, linewidth=2.2)
    flagged = monthly[monthly["low_coverage_flag"]]
    for ts in flagged.index:
        ax.axvspan(ts, ts + pd.offsets.MonthEnd(0), color="#cccccc", alpha=0.4, lw=0)
    ax.set_ylim(bottom=0)
    ax.set_ylabel("Share of GB generation (%)")
    ax.set_title("Great Britain electricity generation mix, monthly average")
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", alpha=0.3)
    ax.legend(ncol=3, frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.1))
    note = "Source: NESO Carbon Intensity API. Time-weighted mean of half-hourly shares."
    if len(flagged):
        note += " Grey = month with <95% data coverage."
    fig.text(0.01, 0.01, note, fontsize=8, color="#555555")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, dpi=150)
    plt.close(fig)
