# PNC vs Peers: bank margin, deposit and credit analytics

An analysis of how PNC Bank compares with 8 peer banks on net interest margin, deposit costs and credit quality, from 2010 to 2026. It uses public FDIC call reports and Federal Reserve (FRED) data, loaded and queried with Python and SQL (DuckDB).

**Built with Claude.** I used Claude (Anthropic) as a coding partner to build this. I ran the full pipeline on my own computer and the tests pass.

The peer banks are U.S. Bank, Truist, Fifth Third, Citizens, Regions, KeyCorp, M&T and Huntington. Data runs from 2010Q1 to 2026Q3 and is bank-level, not holding-company level.

## What I found

Full results, with limits, are in [FINDINGS.md](FINDINGS.md). The short version:

- **Margin.** PNC's net interest margin was above the peer average from 2010 to the third quarter of 2015 and has been below it in every period since, by 0.26 to 0.50 percentage points. In the two hiking periods about 70% of the gap comes from lower asset yield, not funding cost. The sign of the gap does not change when any single peer is dropped.
- **Deposit betas.** In the 2022 to 2024 hiking cycle, PNC's deposit costs rose 0.49 points per 1-point rise in the Fed funds rate, against a peer average of 0.52.
- **Charge-offs.** Adding unemployment to the model did not improve out-of-sample charge-off forecasts. Last quarter's charge-off rate carried nearly all the information. This is reported as a null result.
- **A result I withdrew.** My rate-shock table gave a point estimate for PNC when rates fall. It rested on a flagged quarter, and moving the cycle end by one quarter flipped the sign of an input, so only a range is reported.

![Margin gap by rate regime](results/figures/fig2_margin_gap_by_regime.png)

![PNC and peer net interest margin](results/figures/fig1_margin_vs_peers.png)

## How it was checked

- 15 data checks on the downloaded files: 0 fail, 4 warn (see `results/data_checks.txt`).
- The analysis stops with an error unless five second-method checks pass, such as recomputing 108 cycle betas in plain Python and solving one regression two different ways.
- 87 automated tests across three files. The analysis tests plant a known answer in fake data and check that the code finds it.
- The analysis plan ([ANALYSIS_SPEC.md](ANALYSIS_SPEC.md)) was written before any bank result was looked at. Anything added afterwards is labelled in its addendum.

## Limits

- 30 bank-quarters were flagged (asset jumps over 6%, or odd funding cost) and left out of averages and models.
- "Peers" means a simple average of the 8 other banks.
- Margin is not profit. A lower margin can come with lower charge-offs, and PNC's charge-off rate is the lowest of the nine in the latest quarter.
- The deposit-cost model beats a weak baseline in a period when rates rose 5 points, and it was given the actual Fed path. It shows deposit costs follow Fed funds. It is not a forecast.
- The rate-shock table is history, not a forecast, and it is not PNC's own disclosure.
- I did not research the causes of any one bank's balance-sheet jumps.

## Run it yourself

Needs Python 3.10 or newer.

```
pip install -r requirements.txt
python 01_download_data.py      # downloads the public data, about 30 seconds, no account or key
python 02_load_and_check.py     # loads it and runs the data checks
python 03_run_analysis.py       # runs the analysis and its own cross-checks
python 04_make_figures.py       # draws the six figures
```

Tests (optional):

```
python tests/test_bankpanel.py
python tests/test_pipeline.py
python tests/test_analysis.py
```

If a download fails, see the manual fallback in [DATA_NOTES.md](DATA_NOTES.md).

## Files

| File | What it does |
|---|---|
| `config.py` | The 9 banks, the 20 FDIC fields, the 4 FRED series, the date range |
| `01_download_data.py` | Downloads the data |
| `bankpanel.py` | Reads files, turns year-to-date income into quarterly, computes ratios, runs the checks |
| `02_load_and_check.py` | Runs the loader and prints the check report |
| `analysis.py` | Margin gap, rate betas, lag regression, charge-off models, rate-shock table |
| `03_run_analysis.py` | Runs the analysis and cross-checks it a second way |
| `04_make_figures.py` | Draws the six figures |
| `FINDINGS.md` | What the results say, with limits |
| `ANALYSIS_SPEC.md` | The analysis plan, written before the results |
| `DATA_NOTES.md` | Facts about the FDIC data and a manual download fallback |
| `results/` | Output from my run: checks, quarterly panel, analysis tables, figures |
| `tests/` | Real PNC fixture plus synthetic data that must trigger every check |

## Data sources

[FDIC BankFind Suite API](https://api.fdic.gov) and [FRED](https://fred.stlouisfed.org) (Federal Reserve Bank of St. Louis). Both are public. The raw downloads are not stored in this repo; the scripts fetch them.

Not yet done: a step that reads management guidance from earnings text with the Claude API, and a Tableau dashboard.

The code is released under the MIT License (see [LICENSE](LICENSE)). The FDIC and FRED data are not included and keep their own terms.
