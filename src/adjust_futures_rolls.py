#!/usr/bin/env python3
"""Back-adjusts the raw spliced generic futures series in futures_universe.csv.

Bloomberg's generic front-month tickers (ES1 Index, CL1 Comdty, ...) return the
raw, unadjusted price of whichever contract is currently front-month: PX_LAST
jumps on every roll date because it switches from tracking contract A to
contract B, which rarely trade at the same price. Confirmed unadjusted for this
dataset: the original BDH pull used no roll-adjustment override (only the
equity-specific CshAdjNormal/CshAdjAbnormal/CapChg overrides, which do nothing
for futures).

Method (backward ratio adjustment, approximate roll windows):
  1. For each instrument, generate a theoretical roll-window calendar based on
     standard asset-class conventions:
       - quarterly IMM-cycle instruments: ~5 business days before the 3rd
         Friday of Mar/Jun/Sep/Dec
       - monthly-roll commodities: ~5 business days before month-end
     Grains/softs use the monthly approximation too, which is weaker since
     their delivery months follow irregular crop cycles -- flagged as a
     limitation.
  2. Within each +/-5 trading day window around the theoretical date, the
     single largest |return| day is taken as the empirical roll day (domain
     knowledge narrows the search window; the data pinpoints the exact day).
  3. Because a single spliced series can't separate "true price move of the
     new contract" from "the roll gap" on that one day, the standard
     (Panama-style) simplification is applied: the return on the identified
     roll day is treated as pure splice noise and set to zero. All other days
     keep their genuine observed return. This yields a continuous adjusted
     price level suitable for moving-average / trend signals, with the return
     series used for Sharpe/vol calculations unaffected on all non-roll days.

Outputs:
  - futures_universe_adjusted.csv : back-adjusted price levels, same tickers
  - roll_log.csv                  : identified roll dates per instrument, for
                                     transparency / thesis appendix
"""

from __future__ import annotations

import csv
from datetime import date, datetime, timedelta
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
INPUT_PATH = SCRIPT_DIR / '../data_cleaned/cleaning_datas/futures_universe.csv'
ADJUSTED_OUTPUT = SCRIPT_DIR / '../data_cleaned/cleaning_datas/futures_universe_adjusted.csv'
ROLL_LOG_OUTPUT = SCRIPT_DIR / '../data_cleaned/cleaning_datas/roll_log.csv'

QUARTERLY_IMM = {
    'SP500', 'Nasdaq100', 'EuroStoxx50', 'US10Y_Note', 'US5Y_Note',
    'Japan_Govt_Bond',
}
MONTHLY = {
    'HangSeng', 'WTI_Crude', 'Brent_Crude', 'Natural_Gas', 'Gold', 'Silver',
    'Copper', 'Corn', 'Wheat', 'Soybean', 'Sugar', 'Coffee',
}
WINDOW_HALF_WIDTH = 5  # trading days either side of the theoretical roll date
ROLL_LEAD_DAYS = 5     # business days before expiry/month-end that generics typically roll


def third_friday(year: int, month: int) -> date:
    d = date(year, month, 1)
    fridays = 0
    while True:
        if d.weekday() == 4:
            fridays += 1
            if fridays == 3:
                return d
        d += timedelta(days=1)


def subtract_business_days(d: date, n: int) -> date:
    while n > 0:
        d -= timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


def month_end(year: int, month: int) -> date:
    if month == 12:
        return date(year, 12, 31)
    return date(year, month + 1, 1) - timedelta(days=1)


def theoretical_roll_dates(name: str, start_year: int, end_year: int) -> list[date]:
    dates = []
    if name in QUARTERLY_IMM:
        for year in range(start_year, end_year + 1):
            for month in (3, 6, 9, 12):
                dates.append(subtract_business_days(third_friday(year, month), ROLL_LEAD_DAYS))
    else:
        for year in range(start_year, end_year + 1):
            for month in range(1, 13):
                dates.append(subtract_business_days(month_end(year, month), ROLL_LEAD_DAYS))
    return sorted(dates)


def load_data():
    with INPUT_PATH.open() as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    cols = [c for c in rows[0].keys() if c != 'Date']
    dates = [datetime.strptime(r['Date'], '%Y-%m-%d').date() for r in rows]
    series = {}
    for col in cols:
        idx_price = [(i, float(r[col])) for i, r in enumerate(rows) if r[col] != '']
        series[col] = idx_price
    return dates, series


def find_roll_days(dates: list[date], idx_price: list[tuple[int, float]], theo_dates: list[date]) -> list[int]:
    """Return the list of row-indices identified as empirical roll days."""
    idx_list = [i for i, _ in idx_price]
    price_by_idx = dict(idx_price)
    roll_idx = []
    used = set()
    for td in theo_dates:
        # locate nearest available data index to the theoretical date
        candidates = [i for i in idx_list if abs((dates[i] - td).days) <= WINDOW_HALF_WIDTH * 2]
        if len(candidates) < 2:
            continue
        # restrict to a +/- WINDOW_HALF_WIDTH trading-day window around the
        # closest candidate to td
        center = min(candidates, key=lambda i: abs((dates[i] - td).days))
        pos = idx_list.index(center)
        lo = max(0, pos - WINDOW_HALF_WIDTH)
        hi = min(len(idx_list) - 1, pos + WINDOW_HALF_WIDTH)
        window = idx_list[lo:hi + 1]

        best_i, best_ret = None, 0.0
        for k in range(1, len(window)):
            i_prev, i_cur = window[k - 1], window[k]
            if i_cur in used:
                continue
            p_prev, p_cur = price_by_idx[i_prev], price_by_idx[i_cur]
            if p_prev == 0:
                continue
            ret = abs(p_cur / p_prev - 1)
            if ret > best_ret:
                best_ret, best_i = ret, i_cur
        if best_i is not None:
            roll_idx.append(best_i)
            used.add(best_i)
    return sorted(roll_idx)


# Known genuine (not data-error) price anomaly where the raw series crosses
# zero: WTI Crude's front-month contract settled at -37.63 on 2020-04-20 (the
# COVID storage-glut event) -- a real market price, not a mistake. A
# ratio-based backward adjustment computes ret = raw_t/raw_{t-1}; a sign
# change in the raw price flips the sign of that ratio, and every adjusted
# price from that day onward inherits the flip (confirmed: WTI's adjusted
# series was negative for ~1487 consecutive days after 2020-04-20).
#
# Simply treating the day like a roll day (freezing the adjusted price that
# one day, i.e. adding it to roll_days) does NOT fix this: the transition
# INTO the next day still divides by the poisonous raw price as prev_raw, so
# the sign flip still happens on 2020-04-21 regardless. The only clean fix is
# to drop the day entirely from the series used to build the adjustment, so
# neither the transition into nor out of it ever uses -37.63 as a reference
# price. This loses one day of history for WTI_Crude specifically, in
# exchange for not corrupting the other ~1,486 days after it -- a trade
# clearly worth making, and explicitly documented rather than silent.
KNOWN_PRICE_ANOMALY_DAYS = {
    'WTI_Crude': {date(2020, 4, 20)},
}


def build_adjusted_series(idx_price: list[tuple[int, float]], roll_days: set[int]) -> dict[int, float]:
    """Backward ratio (multiplicative) adjustment: prev_adj * (1 + ret).

    Preserves the raw series' percentage returns exactly on every day except
    the ones in `roll_days`, where the observed jump is treated as pure
    splice noise and absorbed instead (adjusted price held flat).
    """
    adjusted = {}
    prev_idx, prev_raw, prev_adj = None, None, None
    for i, raw in idx_price:
        if prev_idx is None:
            adjusted[i] = raw
        elif i in roll_days:
            adjusted[i] = prev_adj  # zero-return on identified roll day
        else:
            ret = raw / prev_raw - 1
            adjusted[i] = prev_adj * (1 + ret)
        prev_idx, prev_raw, prev_adj = i, raw, adjusted[i]
    return adjusted


def main() -> None:
    dates, series = load_data()
    start_year, end_year = dates[0].year, dates[-1].year

    adjusted_by_col = {}
    roll_log_rows = []

    for name, idx_price in series.items():
        anomaly_dates = KNOWN_PRICE_ANOMALY_DAYS.get(name, set())
        if anomaly_dates:
            before = len(idx_price)
            idx_price = [(i, p) for i, p in idx_price if dates[i] not in anomaly_dates]
            removed = before - len(idx_price)
            if removed:
                print(f"{name:15s}: dropped {removed} day(s) with a known genuine "
                      f"price-sign anomaly ({sorted(anomaly_dates)}) before adjustment")

        theo_dates = theoretical_roll_dates(name, start_year, end_year)
        roll_idx = find_roll_days(dates, idx_price, theo_dates)
        adjusted_by_col[name] = build_adjusted_series(idx_price, set(roll_idx))
        for i in roll_idx:
            roll_log_rows.append((name, dates[i].isoformat()))
        print(f"{name:15s}: {len(roll_idx):4d} roll dates identified "
              f"(theoretical count: {len(theo_dates)})")

    with ADJUSTED_OUTPUT.open('w', newline='') as out:
        writer = csv.writer(out)
        cols = list(series.keys())
        writer.writerow(['Date'] + cols)
        for i, d in enumerate(dates):
            row = [d.isoformat()]
            for name in cols:
                val = adjusted_by_col[name].get(i, '')
                row.append(f"{val:.6f}" if val != '' else '')
            writer.writerow(row)

    with ROLL_LOG_OUTPUT.open('w', newline='') as out:
        writer = csv.writer(out)
        writer.writerow(['Instrument', 'RollDate'])
        for name, d in sorted(roll_log_rows):
            writer.writerow([name, d])

    print(f"\nAdjusted series -> {ADJUSTED_OUTPUT}")
    print(f"Roll log -> {ROLL_LOG_OUTPUT}")


if __name__ == '__main__':
    main()
