#!/usr/bin/env python3
"""Roll-adjusts the 5 new tradable futures found in new_futures_raw.csv
(EURUSD, GBPUSD, AUDUSD, US30Y_Bond, Nikkei225) using the exact same backward
ratio adjustment methodology as adjust_futures_rolls.py, then merges the
result into the existing futures_universe.csv / futures_universe_adjusted.csv
/ roll_log.csv files (18 -> 23 instruments).

All 5 new instruments are treated as QUARTERLY_IMM (standard futures roll
convention for FX and bond/index futures on a Mar/Jun/Sep/Dec cycle) --
verified in the diagnostic step before this script was written that none of
the 5 has a WTI-style sign-crossing anomaly, so no special-case handling is
needed here.

Existing 18-instrument data is untouched: this script only appends new
columns, aligned on Date (outer join), never rewrites already-validated
adjusted series.
"""

from __future__ import annotations

import csv
from pathlib import Path

import adjust_futures_rolls as afr
from datetime import datetime

SCRIPT_DIR = Path(__file__).resolve().parent
NEW_RAW_INPUT = SCRIPT_DIR / '../data_cleaned/cleaning_datas/new_futures_raw.csv'
UNIVERSE_RAW = SCRIPT_DIR / '../data_cleaned/cleaning_datas/futures_universe.csv'
UNIVERSE_ADJUSTED = SCRIPT_DIR / '../data_cleaned/cleaning_datas/futures_universe_adjusted.csv'
ROLL_LOG = SCRIPT_DIR / '../data_cleaned/cleaning_datas/roll_log.csv'

NEW_QUARTERLY_IMM = {'EURUSD', 'GBPUSD', 'AUDUSD', 'US30Y_Bond', 'Nikkei225'}


def load_new_raw():
    with NEW_RAW_INPUT.open() as f:
        rows = list(csv.DictReader(f))
    cols = [c for c in rows[0].keys() if c != 'Date']
    dates = [datetime.strptime(r['Date'], '%Y-%m-%d').date() for r in rows]
    series = {}
    for col in cols:
        series[col] = [(i, float(r[col])) for i, r in enumerate(rows) if r[col] != '']
    return dates, series


def merge_csv(existing_path: Path, new_data_by_date: dict[str, dict[str, float]], new_cols: list[str]) -> None:
    with existing_path.open() as f:
        rows = list(csv.DictReader(f))
    existing_cols = [c for c in rows[0].keys() if c != 'Date']
    all_dates = sorted(set(r['Date'] for r in rows) | set(new_data_by_date.keys()))
    existing_by_date = {r['Date']: r for r in rows}

    with existing_path.open('w', newline='') as out:
        writer = csv.writer(out)
        writer.writerow(['Date'] + existing_cols + new_cols)
        for d in all_dates:
            old_row = existing_by_date.get(d, {})
            old_vals = [old_row.get(c, '') for c in existing_cols]
            new_vals_dict = new_data_by_date.get(d, {})
            new_vals = [f"{new_vals_dict[c]:.6f}" if c in new_vals_dict else '' for c in new_cols]
            writer.writerow([d] + old_vals + new_vals)


def main() -> None:
    # Extend the imported module's category set (not overwrite the file) so
    # theoretical_roll_dates() treats the 5 new instruments as quarterly-IMM
    # futures, same convention as the existing equity index / bond futures.
    afr.QUARTERLY_IMM = afr.QUARTERLY_IMM | NEW_QUARTERLY_IMM

    dates, series = load_new_raw()
    start_year, end_year = dates[0].year, dates[-1].year

    raw_by_date: dict[str, dict[str, float]] = {}
    adjusted_by_date: dict[str, dict[str, float]] = {}
    roll_log_new_rows = []

    for name, idx_price in series.items():
        for i, p in idx_price:
            raw_by_date.setdefault(dates[i].isoformat(), {})[name] = p

        theo_dates = afr.theoretical_roll_dates(name, start_year, end_year)
        roll_idx = afr.find_roll_days(dates, idx_price, theo_dates)
        adjusted = afr.build_adjusted_series(idx_price, set(roll_idx))
        for i, v in adjusted.items():
            adjusted_by_date.setdefault(dates[i].isoformat(), {})[name] = v
        for i in roll_idx:
            roll_log_new_rows.append((name, dates[i].isoformat()))
        print(f"{name:12s}: {len(roll_idx):4d} roll dates identified "
              f"(theoretical count: {len(theo_dates)})")

    new_cols = list(series.keys())
    merge_csv(UNIVERSE_RAW, raw_by_date, new_cols)
    merge_csv(UNIVERSE_ADJUSTED, adjusted_by_date, new_cols)
    print(f"\nMerged {len(new_cols)} new instruments into {UNIVERSE_RAW.name} and {UNIVERSE_ADJUSTED.name}")

    with ROLL_LOG.open() as f:
        existing_roll_rows = list(csv.reader(f))
    header, existing_data = existing_roll_rows[0], existing_roll_rows[1:]
    all_roll_rows = sorted(set(tuple(r) for r in existing_data) | set(roll_log_new_rows))
    with ROLL_LOG.open('w', newline='') as out:
        writer = csv.writer(out)
        writer.writerow(header)
        for row in all_roll_rows:
            writer.writerow(row)
    print(f"Updated {ROLL_LOG.name} with {len(roll_log_new_rows)} new roll dates")


if __name__ == '__main__':
    main()
