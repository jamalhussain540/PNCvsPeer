# Analysis plan (written 2026-12-11, BEFORE any analysis was run)

Why this file exists: if you choose the time windows and models after seeing which ones give nice
results, the results mean nothing. Everything below was fixed first. The only data looked at before
writing it was the Fed funds rate and the unemployment rate (to pick the rate-cycle windows), never
the banks' margins, deposit costs or charge-offs. Anything I add later is labelled as added later.

## Questions

1. Where does PNC's net interest margin sit against 8 peers, and is the gap coming from what PNC
   earns on assets or from what it pays for funding?
2. How much of a Fed rate move reaches each bank's deposit cost and asset yield (the "beta")?
   Does a model built on the past predict deposit costs in a period it never saw?
3. Does unemployment help predict net charge-offs once last quarter's charge-offs are known?
4. What does a rough, history-based rate shock do to PNC's net interest income?

## Data and cleaning rules (fixed in advance)

- Panel: 9 banks, 2010Q1 to 2026Q3, from results/panel_quarterly.csv. Macro from macro_quarterly.csv.
- A bank-quarter is FLAGGED if its assets moved more than 6% from last quarter (mergers, deposit surge)
  or its funding cost is below 0% or above 8% (data oddity). Flagged rows stay in level charts.
  They are left out of every average, regression and test below.
- A row is also dropped from a model if the row it depends on (last quarter) is flagged.
- Peer group = the 8 banks other than PNC. "Peer average" = simple mean of the peers' clean rows,
  and it needs at least 5 clean peers in that quarter, otherwise it is left blank.

## 1. Margin decomposition

- net interest margin = asset yield minus funding cost (exact identity; checked in the tests).
- gap to peers: PNC minus peer average, for margin, asset yield and funding cost. Because the peer
  average is a simple mean, gap_margin = gap_yield - gap_cost holds exactly.
- Regimes (from the Fed funds path): 2010Q1-2015Q3 near-zero rates, 2015Q4-2019Q2 hiking,
  2019Q3-2021Q4 cuts and pandemic, 2022Q1-2024Q2 hiking, 2024Q3-2026Q3 cutting.
  Report the average gap in each regime.
- Latest-quarter snapshot (2026Q3): rank of PNC among the 9 banks on margin, asset yield,
  funding cost, deposit cost, charge-off rate, non-interest-bearing deposit share, equity ratio.

## 2. Rate betas

Cycle windows (taken from the Fed funds path only; end quarter is the last quarter at the peak or trough):

| Cycle | Start | End | Fed funds change |
|---|---|---|---|
| Hike A | 2015Q4 | 2019Q2 | +2.24 pp |
| Cut A (pandemic) | 2019Q2 | 2020Q3 | -2.31 pp |
| Hike B | 2022Q1 | 2024Q2 | +5.21 pp |
| Cut B | 2024Q2 | 2026Q2 | -1.70 pp |

- Cycle beta = (change in the bank's metric between start and end) / (change in Fed funds).
  Metrics: deposit cost, asset yield, funding cost (the last two are measured on average earning assets).
- Robustness range: also compute it with the end quarter moved one quarter earlier and later.
  Report the range next to the beta. If a bank-quarter at either end is flagged, the beta is marked.
- Lag regression (one per bank): change in metric = a + b0*dFF(t) + b1*dFF(t-1) + b2*dFF(t-2).
  Cumulative beta = b0 + b1 + b2.
- Out-of-sample test: fit on 2010Q1-2021Q4, predict 2022Q1-2026Q3 using the ACTUAL Fed funds changes.
  Primary score: out-of-sample R-squared = 1 - SSE(model) / SSE(baseline), where the baseline predicts
  the training-sample average change. Secondary: RMSE of the predicted level path vs the actual level.
  Positive means the model helps; zero or negative means it does not.

## 3. Charge-offs vs unemployment

- Dependent variable: annualized quarterly net charge-off rate (%), pooled across the 9 banks with
  bank fixed effects (each bank's own average removed).
- M0: charge-offs(t) from charge-offs(t-1) only.
- M1: M0 plus the unemployment rate at t-1 (level).
- M2: M0 plus the 4-quarter change in unemployment, measured at t-1.
- Fit on 2010Q1-2019Q4. Test A: 2020Q1-2021Q4 (pandemic). Test B: 2022Q1-2026Q3.
- Score: 1 - SSE(M1 or M2) / SSE(M0) on each test period. Positive = unemployment adds information
  beyond last quarter's charge-offs. No significance stars: out-of-sample error is the judge.

## 4. Rate-shock table for PNC (a rough, history-based estimate, not PNC's own disclosure)

- Annual change in net interest income = earning assets (2026Q3) x (asset beta - funding beta) x shock.
- Up shocks (+1, +2, +3 pp) use Hike B betas. Down shocks (-1, -2, -3 pp) use Cut B betas.
  Robustness: same table using Hike A betas for up shocks.
- Assumes: parallel and sustained shock, balance sheet frozen, betas as in the last cycle, linear.
- Same calculation for the 8 peers so PNC's number can be read against theirs (as % of annualized NII).

## What would count as the analysis failing

- Identity or independent recomputation checks fail in the tests.
- Planted-answer tests do not recover the planted values.
- A result that depends on one flagged quarter (checked by rerunning without it).

## Limits stated up front

- Nine banks, 67 quarters: small samples. Results are descriptions of history, not forecasts of PNC.
- Betas are not stable across cycles; that is one of the things the held-out test measures.
- Bank-level (the bank subsidiary), not the holding company. FDIC data only.
- 2026Q3 PNC numbers include the mid-2026 balance sheet jump (flagged 2026Q2).


---

# Addendum (written 2026-12-11 AFTER the first results were seen)

Everything above is unchanged. What follows was added or decided after seeing results, and is labelled as such.

**Added after seeing results (lower standing than the plan above)**
- Funding split (`funding_split_regimes`): PNC's funding-cost gap was positive in four of five regimes, so I split it into
  interest on deposits and interest on everything else. EXPLORATORY. A lead to check, not a finding.
- Leave-one-peer-out ranges for the regime margin gaps (`regime_gap_leave_one_out`). Robustness only.
- Realized margin change per cycle (`cycle_margin_change`). A description (change in yield minus change in cost).
- Endpoint-range version of the rate-shock table (`sensitivity_endpoint_range`). It applies the spec's own
  robustness rule (move each cycle's end quarter by one quarter) to the shock table.

**The failure rule triggered once**
- "A result that depends on one flagged quarter" failed for PNC's Cut B numbers. The end quarter, 2026Q2, is flagged
  (assets jumped 7.4% in the quarter). Moving the end by one quarter changes PNC's asset-yield beta from -0.04 to +0.28,
  and the -1 pp shock result from +12.2% of NII to +5.5%. The point estimate is withdrawn; only the range (5.5% to 12.2%)
  is reported. All three versions are positive.
- Separately, for 8 of 9 banks the -1 pp column shows NII *rising* when rates fall. In the cutting cycle asset yields
  fell less than funding costs (peers: -0.35 pp vs -0.61 pp on average; PNC's yield rose 0.06 pp while its funding cost fell
  0.60 pp). A plausible reason is older fixed-rate assets repricing upward, but that was not tested here. The down-shock
  column therefore describes what happened last cycle. It is not a forecast of what a cut would do.

**Judgement calls made after seeing results (mine, not pre-specified)**
- Which flagged-endpoint results to call material: only PNC Cut B asset yield, whose range is 0.31 wide. The other flagged
  endpoints move by 0.02 to 0.17 and are shown with their ranges.
- Out-of-sample baselines in section 2 are weak in a period when rates rose 5 pp, and the model is given the actual Fed
  path rather than a forecast of it. Beating them shows deposit costs follow Fed funds. It does not show forecasting skill.
