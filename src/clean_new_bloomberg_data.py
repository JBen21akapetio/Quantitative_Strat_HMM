#!/usr/bin/env python3
"""Cleans the second Bloomberg export (research_project_datas_new.csv) into two
files: candidate new tradable futures, and new regime/factor-input indicators.

Structural notes specific to this export (diagnosed by inspection before writing
this script, not assumed):
  - Same paired Date/Value column format as the original export, but ticker
    blocks are NOT uniformly 2 columns wide: the 4 equity-index P/E blocks
    (SPX/NDX/SX5E/HSI Index) are 3 columns wide (Date, P/E value, and a 3rd
    column that is #N/A N/A on literally every row -- confirmed by full-file
    scan, safe to drop). Column positions are therefore detected dynamically
    from the header (first non-blank cell starts a new ticker block) rather
    than assumed to alternate every 2 columns.
  - The file uses lone CR (\\r) line endings (classic Excel-for-Mac CSV export),
    not \\n -- read with newline='' so Python's csv module handles it via its
    universal-newline detection.
  - USGGBE10 Index, FDTR Index, NAPMPMI Index each appear twice (duplicate
    pulls) -- first occurrence kept, duplicate dropped.

Value corrections applied (each verified against the plausible real-world range
before deciding, same standard as the rest of this project):
  - BP1 Curncy (GBPUSD) and AD1 Curncy (AUDUSD): raw values are ~100x too large
    (BP1 up to 210, AD1 up to 109 -- real GBPUSD/AUDUSD trade between ~0.45 and
    ~2.1). Divided by 100.
  - NDX Index and SX5E Index P/E columns: contain extreme outliers (NDX up to
    1009, SX5E up to 100.9) from periods when aggregate earnings collapsed
    near zero after a crash (2001-02, 2008-09) -- P/E is mathematically
    unstable near a zero denominator, not a genuine valuation signal at that
    magnitude. Values above P/E_CAP are dropped as NA rather than kept or
    silently clipped, since a capped value would misrepresent the level.

Discarded entirely (checked, found not usable or not additive):
  - CTGBP2Y Govt: only 291 points, 2024-11 onward, values near 100 (looks like
    an on-the-run bond PRICE, not a yield) -- GUKG2 Index already covers UK 2Y
    yield with full history, this ticker adds nothing.
  - SPY/QQQ/FEZ US Equity: plain ETF price series, no new information beyond
    the ES1/NQ1/VG1 futures prices already in the universe.
  - USPESPPE Index: a second SP500 valuation series but truncated at 2007-10,
    redundant with SPX Index's own P/E field which has the full 2000-2025 run.
  - JPEIHYSW Index: JPM HY BB&B spread-to-worst, shorter history (2012-) and
    redundant with LF98OAS Index (2000-) for the same credit-stress signal.
"""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
INPUT_PATH = SCRIPT_DIR / 'research_project_datas_new.csv'
NEW_FUTURES_OUTPUT = SCRIPT_DIR / '../data_cleaned/cleaning_datas/new_futures_raw.csv'
NEW_INDICATORS_OUTPUT = SCRIPT_DIR / '../data_cleaned/cleaning_datas/new_regime_factor_inputs.csv'

DATE_FORMATS = ['%d/%m/%Y', '%m/%d/%Y', '%Y-%m-%d']

# New candidate tradable futures (roll-adjustment needed before use as a return
# series -- handled in a separate step, not this cleaning pass).
NEW_TRADABLE_FUTURES = {
    'EC1 Curncy': 'EURUSD',
    'BP1 Curncy': 'GBPUSD',
    'AD1 Curncy': 'AUDUSD',
    'US1 Comdty': 'US30Y_Bond',
    'NK1 Index': 'Nikkei225',
}

# New regime/factor-input series -- not directly tradable, used to build
# Carry/Value signals or extend the HMM feature set.
NEW_INDICATORS = {
    'USGG3M Index': 'US3M_Yield',
    'GUKG3M Index': 'UK3M_Yield',
    'GJGB3M Index': 'JP3M_Yield',
    'SFI1 Comdty': 'SONIA_Future',
    'GDBR2 Index': 'DE2Y_Yield',
    'GUKG2 Index': 'UK2Y_Yield',
    'GJGB2 Index': 'JP2Y_Yield',
    'USGGBE10 Index': 'US10Y_Breakeven',
    'LF98OAS Index': 'US_HY_OAS',
    'FDTR Index': 'Fed_Funds_Rate',
    'NAPMPMI Index': 'ISM_PMI',
}

# Equity index P/E ratios -- special-cased because their header blocks are 3
# columns wide (Date, P/E, always-NA 3rd column) instead of the usual 2.
EQUITY_PE_TICKERS = {
    'SPX Index': 'SP500_PE',
    'NDX Index': 'Nasdaq100_PE',
    'SX5E Index': 'EuroStoxx50_PE',
    'HSI Index': 'HangSeng_PE',
}
P_E_CAP = 60.0  # economically-motivated ceiling; see module docstring


def parse_date(text: str) -> datetime | None:
    text = text.strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def find_blocks(header: list[str]) -> list[tuple[str, int, int]]:
    """Detect ticker column blocks dynamically: each non-blank header cell
    starts a new block, which extends until the next non-blank cell."""
    blocks = []
    i, n = 0, len(header)
    while i < n:
        name = header[i].strip()
        if name and name.lower() != 'date':
            j = i + 1
            while j < n and header[j].strip() == '':
                j += 1
            blocks.append((name, i, j - i))
            i = j
        else:
            i += 1
    return blocks


def extract_series(rows: list[list[str]], start: int) -> dict[str, float]:
    """Extract a {date_str: value} dict from the (date, value) pair at
    columns [start, start+1], skipping blanks/NA and unparseable rows."""
    out: dict[str, float] = {}
    for r in rows:
        if start + 1 >= len(r):
            continue
        d, v = r[start], r[start + 1]
        if not d.strip() or not v.strip() or 'N/A' in v:
            continue
        dt = parse_date(d)
        if dt is None:
            continue
        try:
            fv = float(v.replace(',', ''))
        except ValueError:
            continue
        out[dt.strftime('%Y-%m-%d')] = fv
    return out


def write_series_csv(path: Path, series_by_name: dict[str, dict[str, float]]) -> None:
    all_dates = sorted(set().union(*[s.keys() for s in series_by_name.values()]))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='') as out:
        writer = csv.writer(out)
        cols = list(series_by_name.keys())
        writer.writerow(['Date'] + cols)
        for d in all_dates:
            dt = datetime.strptime(d, '%Y-%m-%d')
            if dt.weekday() >= 5:
                continue
            row = [d]
            for name in cols:
                v = series_by_name[name].get(d, '')
                row.append(f'{v:.6f}' if v != '' else '')
            writer.writerow(row)


def main() -> None:
    with INPUT_PATH.open(newline='', encoding='utf-8', errors='replace') as f:
        reader = csv.reader(f)
        all_rows = list(reader)
    header, data = all_rows[0], all_rows[1:]
    blocks = find_blocks(header)

    seen_names: set[str] = set()
    futures_series: dict[str, dict[str, float]] = {}
    indicator_series: dict[str, dict[str, float]] = {}

    for name, start, width in blocks:
        if name in seen_names:
            print(f'  skip duplicate block: {name}')
            continue
        seen_names.add(name)

        if name == 'CTGBP2Y Govt':
            print(f'  skip {name}: on-the-run bond price, too short a history, '
                  f'superseded by GUKG2 Index')
            continue
        if name in {'SPY US Equity', 'QQQ US Equity', 'FEZ US Equity'}:
            print(f'  skip {name}: plain ETF price, redundant with existing futures')
            continue
        if name == 'USPESPPE Index':
            print(f'  skip {name}: truncated at 2007-10, redundant with SPX Index P/E')
            continue
        if name == 'JPEIHYSW Index':
            print(f'  skip {name}: shorter history than LF98OAS Index for the same signal')
            continue

        if name in EQUITY_PE_TICKERS:
            clean_name = EQUITY_PE_TICKERS[name]
            series = extract_series(data, start)
            n_before = len(series)
            series = {d: v for d, v in series.items() if v <= P_E_CAP}
            n_dropped = n_before - len(series)
            if n_dropped:
                print(f'  {name} -> {clean_name}: dropped {n_dropped} points with '
                      f'P/E > {P_E_CAP} (earnings-trough artifact)')
            indicator_series[clean_name] = series
            continue

        if name in NEW_TRADABLE_FUTURES:
            clean_name = NEW_TRADABLE_FUTURES[name]
            series = extract_series(data, start)
            if name in {'BP1 Curncy', 'AD1 Curncy'}:
                series = {d: v / 100 for d, v in series.items()}
                print(f'  {name} -> {clean_name}: applied /100 scale correction '
                      f'({len(series)} points)')
            else:
                print(f'  {name} -> {clean_name}: {len(series)} points')
            futures_series[clean_name] = series
            continue

        if name in NEW_INDICATORS:
            clean_name = NEW_INDICATORS[name]
            series = extract_series(data, start)
            print(f'  {name} -> {clean_name}: {len(series)} points')
            indicator_series[clean_name] = series
            continue

        print(f'  ATTENTION: unrecognized ticker in header, not mapped: {name!r}')

    write_series_csv(NEW_FUTURES_OUTPUT, futures_series)
    write_series_csv(NEW_INDICATORS_OUTPUT, indicator_series)
    print(f'\nNew tradable futures -> {NEW_FUTURES_OUTPUT} ({len(futures_series)} series)')
    print(f'New regime/factor indicators -> {NEW_INDICATORS_OUTPUT} ({len(indicator_series)} series)')


if __name__ == '__main__':
    main()
