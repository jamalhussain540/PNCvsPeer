# PNC vs Peers: findings

Data: FDIC call reports for 9 banks (PNC plus 8 peers), 2010Q1 to 2026Q3, and FRED rates and unemployment.
Bank-level, not holding-company level. The plan for the analysis is in ANALYSIS_SPEC.md and was written before
any bank result was looked at. Anything added later is labelled in that file's addendum.

Figures are in results/figures. The numbers behind them are in results/analysis (CSV files) and
results/analysis/analysis_summary.txt.

## The short version

1. PNC's margin was above its peers' average in 2010 to 2015, and has been below it in every period since.
   The gap is about 0.4 to 0.5 percentage points in the hiking and pandemic periods and has narrowed to
   about 0.26 in the latest period.
2. Most of that gap is on the earning side: PNC earns less on its assets than peers do. Funding cost is the smaller part.
3. PNC's deposit costs followed the Fed about as much as its peers' did. It was not unusual in either direction.
4. Unemployment did not improve forecasts of charge-offs once last quarter's charge-offs were known.
   This is a null result and it is reported as one.
5. The rate-shock table is history, not a forecast. One part of it (PNC when rates fall) failed the
   robustness rule I set in advance, so its point estimate is withdrawn.

## 1. Margin versus peers (Figure 1, Figure 2)

PNC minus the peer average, in percentage points of net interest margin:

| Period | PNC minus peers | Range if any one peer is left out | From assets | From funding |
|---|---|---|---|---|
| 2010Q1 to 2015Q3, near-zero rates | +0.29 | +0.22 to +0.34 | +0.18 | +0.11 |
| 2015Q4 to 2019Q2, hiking | -0.44 | -0.46 to -0.40 | -0.31 | -0.13 |
| 2019Q3 to 2021Q4, cuts and pandemic | -0.50 | -0.54 to -0.47 | -0.47 | -0.03 |
| 2022Q1 to 2024Q2, hiking | -0.42 | -0.53 to -0.34 | -0.30 | -0.12 |
| 2024Q3 to 2026Q3, cutting | -0.26 | -0.32 to -0.18 | -0.14 | -0.11 |

The last two columns add up to the first, exactly (margin = asset yield minus funding cost).
The sign of the gap does not change when any single peer is dropped.

In the two hiking periods about 70% of the shortfall is the asset side. In the latest period the asset shortfall
shrank from -0.30 to -0.14, and the gap narrowed because of that, not because funding got cheaper.

Latest quarter (2026Q3): PNC's margin is 3.21% against a peer average of 3.43%, 6th of 9.
Its net charge-off rate is the lowest of the nine (0.27% vs a peer average of 0.40%).
Caution: PNC's assets jumped 7.4% in 2026Q2 (flagged), so the last two quarters are on a changed balance sheet.

Over each full rate cycle, PNC's margin changed by about the same amount as the peer average
(Hike A +0.26 vs +0.33, pandemic cut -0.51 vs -0.50, Hike B +0.48 vs +0.42). The gap is a level difference that
persisted, not one that kept widening.

## 2. Rate betas (Figure 3)

A beta is the share of a Fed funds move that reached a number. For deposit cost, over each cycle:

| Cycle | PNC | Peers (low / average / high) | PNC rank of 9 (1 = highest) |
|---|---|---|---|
| Hike A, 2015Q4 to 2019Q2 | 0.38 | 0.27 / 0.35 / 0.44 | 3 |
| Pandemic cut, 2019Q2 to 2020Q3 | 0.43 | 0.26 / 0.36 / 0.45 | 2 |
| Hike B, 2022Q1 to 2024Q2 | 0.49 | 0.43 / 0.52 / 0.56 | 8 |
| Cut B, 2024Q2 to 2026Q2 | 0.32 (see below) | 0.36 / 0.44 / 0.56 | 9 |

PNC sits inside the peer range in every cycle with a clean end point. Its rank moved from near the top to near the
bottom, but the differences are small next to the spread across peers, so I would not read it as PNC pricing
deposits differently. Cut B for PNC rests on a flagged end quarter (2026Q2) and is shown with its range
(0.32 to 0.38 for deposits). Treat it as unreliable.

Out-of-sample test: a model fit on 2010 to 2021 (deposit cost change from today's and the last two quarters'
Fed funds changes) predicted 2022 to 2026 with out-of-sample R-squared 0.78 across all nine banks (PNC 0.83).
Read this carefully. The baseline it beats ("deposit costs change by their old average") is weak in a period when
the Fed raised rates 5 points, and the model was handed the actual Fed path. It shows deposit costs follow Fed funds.
It does not show the model can forecast.

## 3. Charge-offs and unemployment (Figure 4)

Models were fit on 2010 to 2019 and tested on periods they had not seen. Skill below zero means worse than
simply predicting "same as last quarter".

| Test period | + unemployment level | + 4-quarter change in unemployment |
|---|---|---|
| Pandemic, 2020Q1 to 2021Q4 | -0.095 | -2.42 |
| 2022Q1 to 2026Q3 | -0.086 | -0.027 |

Nothing is above zero. Last quarter's charge-off rate carries nearly all the information (coefficient 0.82).
Unemployment adds noise. I have not tested why. Ideas to check later: bank charge-offs lag the economy, and the
2020 to 2021 period had unusual support for borrowers. Those are guesses.

## 4. Rate-shock table (Figure 5)

Annual change in net interest income = earning assets x (asset beta minus funding beta) x shock. History-based,
parallel and sustained shock, balance sheet frozen, linear. It is not PNC's own disclosure and not a forecast.

Rates up 1 point (betas from Hike B): PNC +2.9% of net interest income, about +$509 million a year
(range +2.7% to +3.7% if the end quarter moves by one). Peers run from -1.1% (KeyCorp) to +5.4% (M&T), so PNC is
middle of the pack. Using Hike A betas instead gives +3.6%. The table is linear, so +2 points is twice this and
+3 points is three times, which is an assumption, not a result.

Rates down 1 point (betas from Cut B): the figure for PNC is withdrawn. It rests on a flagged quarter: the result
is +12.2% with the flagged end quarter and +5.5% with it moved. Only the range is reported.
More important, eight of nine banks show net interest income rising when rates fall. In the last cutting cycle
asset yields fell less than funding costs (peers -0.35 vs -0.61 points on average, PNC's yield even rose 0.06).
My guess is older fixed-rate assets repricing upward, but I did not test it. So this column says what happened
last cycle. It does not say a rate cut helps banks.

## 5. Exploratory lead (Figure 6): where PNC's funding gap sits

Added after the main results were seen, so it carries less weight. Splitting funding cost into interest on deposits and
interest on everything else, both per dollar of earning assets, PNC minus peers:

| Period | Deposit interest | Other interest |
|---|---|---|
| 2022Q1 to 2024Q2 | -0.06 | +0.18 |
| 2024Q3 to 2026Q3 | -0.11 | +0.23 |

PNC pays less on deposits than peers but more on everything else, and the "everything else" gap has grown.
This mixes price and amount (a higher rate versus more borrowing), so it cannot say which. It is a lead for the
Claude API step or a closer look at borrowings, not a conclusion.

## What I would not claim

- That PNC "should" earn more or that its lower margin is a weakness. A lower margin can come with lower charge-offs.
  Both are in the data and they are consistent with a more conservative loan book, but I did not test that.
- Anything about causes of the 2026Q2 jump. I flagged it from the data. I did not look up what happened.
- That betas are stable. Deposit betas moved a lot between cycles for several banks.
- Any result for a single bank-quarter. Thirty rows were flagged (asset jumps over 6%, or odd funding cost) and
  left out of averages and models. The list is in results/analysis/dashboard_panel.csv (column flag).

## How the numbers were checked

- 15 data checks on the downloaded files: 0 fail, 4 warn (listed in results/data_checks.txt).
- The analysis stops with an error unless five second-method checks pass. They passed: margin identity on all 603
  bank-quarters, 108 cycle betas recomputed with plain Python, regime averages recomputed with a loop, and one
  regression solved two ways.
- 87 automated tests. The 37 analysis tests each plant a known answer in fake data and check the code finds it.
- Rendering the figures caught one bug of mine (two panels shared an axis and the bank labels were wrong). It was fixed
  before anything was reported from them.

Not yet done: the Claude API step (reading management guidance from earnings text) and a Tableau dashboard.
