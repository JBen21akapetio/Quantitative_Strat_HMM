# Regime-Conditional Signal Combination in Systematic Macro

A Hidden Markov Model approach to dynamic weighting of Trend, Carry, and Value signals across global futures markets — MSc Finance research project, Imperial College Business School.

## What this project does

Three canonical systematic-macro signals — time-series momentum, carry, and value — are built from scratch on a cleaned, roll-adjusted futures universe (equity indices, government bonds, commodities, currencies) and validated against their respective foundational papers (Moskowitz, Ooi & Pedersen 2012; Asness, Moskowitz & Pedersen 2013; Koijen, Moskowitz, Pedersen & Vrugt 2018). A Hidden Markov Model, fitted causally on independent volatility and macroeconomic indicators (VIX, MOVE, yield curve slope, economic surprise index), detects market regimes and dynamically tilts the three signals' weights via a pre-specified, economically-motivated formula.

The empirical work is built as a single, sequential Jupyter notebook, with every methodological choice — data cleaning decisions, roll-adjustment, signal construction, regime detection, portfolio construction refinements — tested against the data and either adopted or explicitly rejected, rather than presented as a single unexplained final result. This includes a Deflated Sharpe Ratio correction for the number of specifications tested, realistic transaction costs, and purged out-of-fold robustness testing.

## Repository structure

```
notebooks/
  data_examination.ipynb   Main analysis notebook (data cleaning through final backtest)
src/
  clean_bloomberg_raw.py            Raw Bloomberg export -> cleaned tradable universe + regime indicators
  adjust_futures_rolls.py           Backward-ratio roll-adjustment of futures price series
  clean_new_bloomberg_data.py       Cleaning for a second, targeted data extraction
  adjust_and_merge_new_futures.py   Roll-adjustment and merge of the extended universe
```

## Data

Raw price data is sourced from a Bloomberg Terminal and is **not included** in this repository, since Bloomberg data is proprietary and subject to licensing restrictions. The notebook expects cleaned CSV outputs from the `src/` scripts in a `data/` directory structure (see the `CLEANED_DIR` path setup in the notebook's first cells) and is included here primarily as a record of the analysis and methodology rather than a one-click-reproducible pipeline. Anyone with access to equivalent Bloomberg (or similarly-structured) futures and macro data could adapt the cleaning scripts to their own export format.

## Methodology summary

- **Trend**: 12-month time-series momentum, vol-scaled, validated via Fama-MacBeth regression, a lookback x holding-period sensitivity grid, a crisis-alpha test, and a Monte Carlo permutation test against randomized signal timing.
- **Value**: five-year price-reversal proxy; found to have a robust, extensively-investigated sign reversal relative to the literature on this dataset, tested against regime-dependence and lookback-sensitivity hypotheses, and against genuine valuation measures (P/E ratios, real yields) with an asymmetric result across asset classes.
- **Carry**: term-spread and interest-rate-differential proxies; honestly limited by data availability (4 of 23 instruments), with the limitation traced to a specific, disclosed cause rather than treated as a modeling failure.
- **Regime detection**: a 2-state Gaussian HMM, extended to 3 states and re-estimated on a genuinely walk-forward, point-in-time basis, using *filtered* (not smoothed) probabilities throughout to avoid look-ahead bias.
- **Evaluation**: gross and net-of-cost performance, a purged and embargoed 6-fold robustness check, and a Deflated Sharpe Ratio correcting for the number of distinct specifications tested over the course of the research.

## Key finding

Progressively more rigorous regime detection (more instruments, a finer-grained and genuinely walk-forward-fit HMM) moves the dynamic strategy's outperformance against a static benchmark from p = 0.39 to p = 0.073, without any adjustment to the pre-specified weighting formula. Once corrected for realistic transaction costs and for the number of specifications tested, the strategy's *absolute* edge is not established at conventional confidence levels — both results are reported, since a project reporting only the first would materially overstate what the evidence supports.

## Requirements

See `requirements.txt`. Python 3.10+.

## Author

Benjamin Reau, MSc Finance, Imperial College Business School (2025/26).
