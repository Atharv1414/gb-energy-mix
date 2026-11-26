import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from gbmix.analyse import monthly_summary  # noqa: E402
from gbmix.fetch import date_chunks  # noqa: E402
from gbmix.transform import FUELS, add_groups, to_frame  # noqa: E402
from gbmix.validate import validate  # noqa: E402

FIXTURE = Path(__file__).parent / "fixtures" / "sample_2025-01-01.json"


@pytest.fixture
def records():
    """Real records excerpted from the API response for 2025-01-01."""
    return json.loads(FIXTURE.read_text())["data"]


def test_real_sample_shares_sum_to_100(records):
    df, _ = to_frame(records)
    assert ((df[FUELS].sum(axis=1) - 100).abs() <= 1.0).all()


def test_first_record_is_period_ending_at_request_start(records):
    # A request starting 2025-01-01T00:00Z returns the half-hour ENDING then.
    df, _ = to_frame(records)
    assert df.index[0] == pd.Timestamp("2025-01-01T00:00Z")


def test_boundary_duplicates_are_dropped_and_counted(records):
    stitched = records + records[:2]      # simulate overlapping chunks
    df, dropped = to_frame(stitched)
    assert dropped == 2
    assert df.index.is_unique


def test_gaps_are_detected(records):
    df, _ = to_frame(records)
    rep = validate(df)
    # Fixture holds 5 of the 49 half-hours ending between 00:00 and 24:00.
    assert rep.missing_periods == 44
    assert not rep.blocking


def test_impossible_values_block_the_pipeline(records):
    records[1]["generationmix"][0]["perc"] = 140
    df, _ = to_frame(records)
    rep = validate(df)
    assert rep.out_of_range_values == 1
    assert rep.blocking


def test_bad_totals_are_flagged(records):
    records[2]["generationmix"] = records[2]["generationmix"][:-1]   # drop wind
    df, _ = to_frame(records)
    rep = validate(df)
    assert rep.missing_values == 1
    assert rep.bad_sum_periods == 1


def test_groups(records):
    g = add_groups(to_frame(records)[0])
    row = g.iloc[0]
    assert row["renewable"] == pytest.approx(68.2 + 0 + 0.3)
    assert row["low_carbon"] == pytest.approx(68.5 + 16.2)


def test_monthly_coverage_flag(records):
    monthly = monthly_summary(to_frame(records)[0])
    assert monthly["low_coverage_flag"].all()


def test_date_chunks_cover_range_without_overlap():
    s = datetime(2024, 1, 1, tzinfo=timezone.utc)
    e = datetime(2024, 1, 20, tzinfo=timezone.utc)
    chunks = list(date_chunks(s, e, days=7))
    assert chunks[0][0] == s and chunks[-1][1] == e
    assert all(a[1] == b[0] for a, b in zip(chunks, chunks[1:]))


def test_edge_gaps_counted_with_window(records):
    df, _ = to_frame(records)
    df = df[df.index > pd.Timestamp("2025-01-01T00:00Z")]       # 4 rows inside the day
    rep = validate(df, window=("2025-01-01T00:00Z", "2025-01-02T00:00Z"))
    assert rep.missing_periods == 48 - 4


def test_midnight_period_assigned_to_previous_month(records):
    df, _ = to_frame(records[:1])            # period ending 2025-01-01 00:00
    monthly = monthly_summary(df)
    assert monthly.index[0] == pd.Timestamp("2024-12-01", tz="UTC")


def test_date_chunks_never_cross_new_year():
    s = datetime(2023, 12, 28, tzinfo=timezone.utc)
    e = datetime(2024, 1, 10, tzinfo=timezone.utc)
    chunks = list(date_chunks(s, e, days=7))
    new_year = datetime(2024, 1, 1, tzinfo=timezone.utc)
    assert (s, new_year) in chunks
    assert all(not (a < new_year < b) for a, b in chunks)
