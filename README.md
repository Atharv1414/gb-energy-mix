# GB Electricity Generation Mix: a validated data pipeline

A small, transparent Python pipeline that builds a clean half-hourly and monthly
dataset of Great Britain's electricity generation mix from the public
[NESO Carbon Intensity API](https://carbonintensity.org.uk/), validates it, and
charts the trend.

The aim is a dataset someone else could trust: every step is documented, every
known data issue is either handled or reported, and nothing is charted if the
data fails validation.

![Monthly GB generation mix](outputs/gb_generation_mix_monthly.png)

## Run it

```bash
pip install -r requirements.txt
python run.py --start 2024-01-01 --end 2025-01-01
pytest -q
```

Outputs:

| File | Contents |
|---|---|
| `data/gb_generation_mix_halfhourly.csv` | One row per half-hour, share (%) per fuel |
| `outputs/gb_generation_mix_monthly.csv` | Monthly averages, renewable / low-carbon / fossil groups, data coverage |
| `outputs/gb_generation_mix_monthly.png` | Chart of the monthly mix |
| `outputs/validation_report.txt` | Results of every data-quality check |

## Pipeline

```
fetch  ->  transform  ->  validate  ->  analyse
```

1. **Fetch** (`src/gbmix/fetch.py`): splits the date range into 7-day requests,
   retries failures with exponential back-off (1, 2, 4, 8 s), and caches each raw
   response in `data/raw/` so runs are reproducible and the API is not hit twice.
   Requests never cross 1 January (see below), and a short final request
   captures the last half-hour of the range.
2. **Transform** (`src/gbmix/transform.py`): flattens the JSON into one row per
   half-hour, indexed by the **end** of the period, and adds renewable
   (wind + solar + hydro), low-carbon (renewable + nuclear) and fossil
   (gas + coal) groups.
3. **Validate** (`src/gbmix/validate.py`): runs the checks below and writes a
   report. Impossible values stop the pipeline.
4. **Analyse** (`src/gbmix/analyse.py`): monthly averages with a data-coverage
   percentage per month; months below 95 % coverage are flagged and shaded on the
   chart rather than silently included.

## Data-quality checks

| Check | Why it matters | Action |
|---|---|---|
| Duplicate half-hours | Chunked requests overlap at their boundaries (see below) | Dropped and counted |
| Missing half-hours, including at the start and end of the window | Gaps bias monthly averages | Counted, largest gaps listed, coverage reported per month |
| Missing fuel values | A fuel absent from a record understates the total | Counted |
| Shares outside 0–100 % | Physically impossible | **Blocks the pipeline** |
| Shares not summing to 100 ± 1 % | Shares are rounded to 0.1 %, so small drift is expected; larger drift signals a problem | Counted |

## Things I found in the data

- **Period boundaries.** A request starting at `2025-01-01T00:00Z` returns the
  half-hour *ending* at 00:00 (i.e. 23:30–00:00 on 31 December) as its first
  record. Stitching consecutive requests together therefore duplicates the
  boundary half-hour. The pipeline indexes by period end, so these become exact
  duplicates that are dropped and counted. It also assigns each half-hour to a
  month by its **start** time, so 23:30–00:00 on the 31st counts towards that
  month, not the next.
- **Requests are cut off at the end of the calendar year.** A request that
  starts in 2024 never returns a half-hour ending in 2025, however late its end
  date. The first full-year run reported one missing period at midnight on
  31 December; tracing it showed that the period ending 00:00 on 1 January is
  only returned as the first record of a request starting on 1 January. In a
  multi-year run, a weekly request spanning New Year would have silently lost
  up to a week of data. The pipeline now never lets a request cross 1 January,
  and makes one short final request starting at the end time to capture the
  last half-hour.
- **A real outage.** The validation report shows 22 consecutive half-hours
  missing between 23:00 on 11 June and 10:30 on 12 June 2024 (about 11 hours).
  June still has 98.5 % coverage, so it is kept in the monthly figures and the
  gap is reported rather than filled.
- **Shares, not energy.** This endpoint publishes percentages, not MWh. Monthly
  figures here are time-weighted averages of half-hourly shares. An
  energy-weighted share would give more weight to high-demand periods, so the
  two can differ. This is stated on the chart.

## 2024 validation results

| Check | Result |
|---|---|
| Expected half-hours (366 days × 48, leap year) | 17,568 |
| Rows after cleaning + missing periods | 17,546 + 22 = 17,568 (reconciles exactly) |
| Duplicate boundary rows dropped | 52 (one per boundary between 53 weekly requests) |
| Missing half-hours | 22, all in one outage on 11–12 June (the first run also missed 1 at the year end; fixed, see above) |
| Values outside 0–100 % / bad totals / missing fuel values | 0 / 0 / 0 |

## Limitations

- **Scope of "generation".** Shares are as published by NESO. How embedded
  (distribution-connected) solar and wind are estimated, and how imports are
  treated, follows NESO's methodology and should be checked before comparing
  these figures with official statistics such as DESNZ Energy Trends or DUKES,
  which use different coverage and definitions.
- **Biomass** is reported separately and not counted as renewable here, because
  its treatment varies between publications.
- **Revisions.** Cached raw files are not refreshed automatically; use
  `--refresh` to re-download if NESO revises historical data.

## Tests

`pytest -q` runs 12 tests. The fixture in `tests/fixtures/` is a real excerpt of
the API response for 1 January 2025. Tests cover the boundary-duplicate
behaviour, gap detection (including edge gaps), month assignment at midnight,
requests never crossing New Year, blocking on impossible values, flagging of
incomplete records and group calculations.

## Use of AI tools

This project was built with AI coding assistance (Claude Code). I treated
AI-generated code as a draft and checked it by:

- testing it against **real API output** rather than invented examples, which
  is how the period-boundary behaviour was found and fixed;
- writing tests for the edge cases that matter for correctness (duplicates,
  gaps at the window edges, midnight month assignment, requests crossing New
  Year, impossible values);
- checking that the monthly figures in the CSV match a manual calculation
  for a sample month;
- documenting the method and limitations so the output can be checked by
  someone else.
