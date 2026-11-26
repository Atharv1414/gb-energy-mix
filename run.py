"""Run the full pipeline: fetch -> transform -> validate -> analyse.

Usage:
    python run.py --start 2024-01-01 --end 2025-01-01
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from gbmix.analyse import monthly_summary, plot_monthly  # noqa: E402
from gbmix.fetch import fetch_range, parse_date  # noqa: E402
from gbmix.transform import to_frame  # noqa: E402
from gbmix.validate import validate  # noqa: E402

ROOT = Path(__file__).parent


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--start", required=True, help="YYYY-MM-DD (inclusive)")
    ap.add_argument("--end", required=True, help="YYYY-MM-DD (exclusive)")
    ap.add_argument("--refresh", action="store_true", help="ignore cached raw files")
    args = ap.parse_args()

    start, end = parse_date(args.start), parse_date(args.end)
    records = fetch_range(start, end, ROOT / "data" / "raw", refresh=args.refresh)
    df, dropped = to_frame(records)
    # Keep only half-hours that END inside the requested window.
    df = df[(df.index > start) & (df.index <= end)]

    report = validate(df, dropped, window=(start, end))
    out = ROOT / "outputs"
    out.mkdir(exist_ok=True)
    (out / "validation_report.txt").write_text(report.as_text())
    print(report.as_text())
    if report.blocking:
        print("Validation failed: no outputs produced.", file=sys.stderr)
        return 1

    df.to_csv(ROOT / "data" / "gb_generation_mix_halfhourly.csv")
    monthly = monthly_summary(df)
    monthly.to_csv(out / "gb_generation_mix_monthly.csv")
    plot_monthly(monthly, out / "gb_generation_mix_monthly.png")
    print(f"\nWrote {len(df)} half-hourly rows and {len(monthly)} monthly rows to {out}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
