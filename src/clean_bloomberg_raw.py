#!/usr/bin/env python3
"""Clean bloomberg data raw CSV export to two separate CSV files: tradable futures and regime indicators.

This file contains pairs of columns per asset: asset name in
odd column and price in even column. This script :
  1. extracts prices by ticker,
  2. removes duplicate tickers (USGG10YR/USGG2YR appear twice in the export),
  3. suppress tickers with too many missing values (ex:
    SFRA Comdty, USA Comdty, NKA Index, NQA Index),
  4. filter the calendar grid (the raw export contains ALL days,
     weekends included, with the Friday price copied to Saturday/Sunday --
     confirmed at 100% for ES1 Index) to keep only business days,
  5. separate the universe into two files: tradable futures vs regime
     indicators (VIX, MOVE, yields, DXY, BCOMTR, CESIUSD) which are not
     portfolio assets but inputs for regime detection.
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime
from pathlib import Path
from typing import Any

DATE_FORMATS = ["%d/%m/%Y", "%d/%m/%y", "%m/%d/%Y", "%Y-%m-%d"]

# tickers to exclude: history too short, too many missing values, or probably erroneous.
# probably erroneous: SFRA Comdty (76% NA, history since 2019 only), USA Comdty (99.9% NA, almost no data)
BROKEN_TICKERS = {
    "NKA  Index",   # 58% NA, historique reel depuis 2015 seulement
    "NQA Index",    # 97% NA, historique reel depuis 03/2025 seulement
    "SFRA Comdty",  # 76% NA, historique reel depuis 2019 seulement
    "USA Comdty",  # 99.9% NA, quasi aucune donnee
    "AD1 Comdty",  # non manquant mais fige: 4729 jours consecutifs identiques
                   # (16/11/2007 -> 31/12/2025), 10 valeurs distinctes sur 4908 points
    "EC1 Comdty",  # pas une donnee EURUSD valide: identique a CL1 Comdty (WTI) sur
                   # 87.9% des dates (correlation exacte 1.000, n=8595) -- erreur de
                   # reference dans le fichier Bloomberg source, pas un vrai taux de change
    "BP1 Comdty",  # pas une donnee GBPUSD valide: plage de valeurs (2100-6100) et
                   # ordre de grandeur incompatibles avec un taux de change reel;
                   # correle a 0.87 avec S 1 Comdty (Soja) sans etre un taux de change
}

#univers of futures tradables: tickers to keep in the futures universe, with their clean names.
TRADABLE_FUTURES = {
    "ES1 Index": "SP500",
    "NQ1 Index": "Nasdaq100",
    "VG1 Index": "EuroStoxx50",
    "HI1 Index": "HangSeng",
    "TY1 Comdty": "US10Y_Note",
    "FV1 Comdty": "US5Y_Note",
    "JB1 Comdty": "Japan_Govt_Bond",
    "CL1 Comdty": "WTI_Crude",
    "CO1 Comdty": "Brent_Crude",
    "NG1 Comdty": "Natural_Gas",
    "GC1 Comdty": "Gold",
    "SI1 Comdty": "Silver",
    "HG1 Comdty": "Copper",
    "C 1 Comdty": "Corn",
    "W 1 Comdty": "Wheat",
    "S 1 Comdty": "Soybean",
    "SB1 Comdty": "Sugar",
    "KC1 Comdty": "Coffee",
}

# macro regime indicators: tickers to keep in the regime indicators universe, with their clean names.
REGIME_INDICATORS = {
    "VIX Index": "VIX",
    "MOVE Index": "MOVE",
    "USGG10YR Index": "US10Y_Yield",
    "USGG2YR Index": "US2Y_Yield",
    "CESIUSD Index": "CESI_USD",
    "DXY Index": "DXY",
    "BCOMTR Index": "BCOM_TR",
}


def parse_date(text: str) -> datetime:
    text = text.strip()
    if not text:
        raise ValueError('Date vide')
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    raise ValueError(f"date format not recognized: {text}")


def parse_price(text: str) -> Any:
    text = text.strip()
    if text == '' or text.startswith('#N/A') or text.upper() in {'N/A', 'NA', 'NONE'}:
        return ''
    return text.replace(',', '')


# Known bad data points in the raw Bloomberg export, confirmed by inspection
# (not something a generic NA/frozen-value check catches, since the cell has
# a plausible-looking numeric value -- just the wrong one).
#
# EC1 Comdty (EURUSD) on 2020-04-20 reads -37.63, identical to CL1 Comdty
# (WTI Crude)'s value the same day -- the day WTI's front-month contract
# genuinely settled negative. A currency pair can never be negative, so this
# is a copy/reference error in the source spreadsheet, not a real EURUSD
# price. Corrected to NA here; the return series will show one NaN return
# that day rather than a fabricated number.
KNOWN_BAD_CELLS: dict[tuple[str, str], None] = {
    ('EC1 Comdty', '2020-04-20'): None,
}


def build_asset_map(header: list[str]) -> dict[str, int]:
    """associates asset names to their column index in the CSV file (1-based, first column is date)."""
    assets: dict[str, int] = {}
    for i in range(1, len(header), 2):
        name = header[i].strip()
        if not name or name in assets:
            continue
        assets[name] = i + 1
    return assets


def clean_file(input_path: Path, futures_out: Path, regime_out: Path) -> None:
    with input_path.open('r', encoding='utf-8', errors='replace', newline='') as f:
        reader = csv.reader(f)
        header = next(reader)
        asset_positions = build_asset_map(header)
        raw_rows = [row for row in reader if row]

    unknown = set(asset_positions) - set(TRADABLE_FUTURES) - set(REGIME_INDICATORS) - BROKEN_TICKERS
    if unknown:
        print(f"Attention tickers with unknown names: {sorted(unknown)}")

    for out_path, mapping, label in (
        (futures_out, TRADABLE_FUTURES, "futures tradables"),
        (regime_out, REGIME_INDICATORS, "indicateurs de regime"),
    ):
        out_path.parent.mkdir(parents=True, exist_ok=True)
        cols = [(raw_name, clean_name, asset_positions[raw_name])
                for raw_name, clean_name in mapping.items() if raw_name in asset_positions]
        missing = set(mapping) - set(asset_positions)
        if missing:
            print(f"ATTENTION [{label}]: expected tickers missing: {sorted(missing)}")

        n_written = 0
        n_weekend_skipped = 0
        n_corrected = 0
        with out_path.open('w', encoding='utf-8', newline='') as out:
            writer = csv.writer(out)
            writer.writerow(['Date'] + [clean_name for _, clean_name, _ in cols])
            for row in raw_rows:
                try:
                    date = parse_date(row[0])
                except ValueError:
                    continue
                if date.weekday() >= 5:  # saturday or sunday
                    n_weekend_skipped += 1
                    continue
                date_str = date.strftime('%Y-%m-%d')
                values = []
                for raw_name, _, pos in cols:
                    if (raw_name, date_str) in KNOWN_BAD_CELLS:
                        values.append('')
                        n_corrected += 1
                    else:
                        values.append(parse_price(row[pos]) if pos < len(row) else '')
                writer.writerow([date_str] + values)
                n_written += 1

        print(f"[{label}] -> {out_path}")
        print(f"   {len(cols)} tickers, {n_written} lines written, "
              f"{n_weekend_skipped} weekend lines skipped, "
              f"{n_corrected} known-bad cells corrected to NA")


SCRIPT_DIR = Path(__file__).resolve().parent


def main() -> None:
    parser = argparse.ArgumentParser(description="clean Bloomberg raw CSV export into two separate CSV files: tradable futures and regime indicators")
    parser.add_argument('--input', default=str(SCRIPT_DIR / 'blooomberg_datas.csv'), help='input CSV: raw Bloomberg data')
    parser.add_argument('--futures-output', default=str(SCRIPT_DIR / '../data_cleaned/cleaning_datas/futures_universe.csv'),
                         help='output CSV: tradable futures universe')
    parser.add_argument('--regime-output', default=str(SCRIPT_DIR / '../data_cleaned/cleaning_datas/regime_indicators.csv'),
                         help='output CSV: regime indicators (VIX, MOVE, yields, DXY, BCOMTR, CESIUSD)')
    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        raise FileNotFoundError(f"file not found: {input_path}")
    clean_file(input_path, Path(args.futures_output), Path(args.regime_output))


if __name__ == '__main__':
    main()
