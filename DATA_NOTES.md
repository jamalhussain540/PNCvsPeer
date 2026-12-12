# Data notes

## Banks (checked against the live FDIC institutions list on 2026-12-11)

| FDIC cert | Short name | Official name |
|---|---|---|
| 6384 | PNC | PNC Bank, National Association |
| 6548 | USB | U.S. Bank National Association |
| 9846 | TFC | Truist Bank |
| 6672 | FITB | Fifth Third Bank, National Association |
| 57957 | CFG | Citizens Bank, National Association |
| 12368 | RF | Regions Bank |
| 17534 | KEY | KeyBank National Association |
| 588 | MTB | Manufacturers and Traders Trust Company |
| 6560 | HBAN | The Huntington National Bank |

All nine are active. For the date range 2009Q4 to 2026Q3 the FDIC returned total = 612 rows, which equals
9 banks x 68 quarters. The checker confirms each bank separately once the real data is loaded.

## Facts about the FDIC financials data (seen in real API output for PNC and the 8 peers)

1. Dollar fields are in THOUSANDS of dollars. PNC total assets of 622,196,000 means $622.2 billion.
2. Income fields are YEAR-TO-DATE running totals. PNC interest income was 6,078,527 at 2026-03-31,
   13,064,483 at 2026-06-30 and 20,027,000 at 2026-09-30. The loader subtracts last quarter to get each quarter.
3. The field named NIM is NOT the margin. It is net interest income in dollars (year-to-date).
   Check: interest income 20,027,000 minus interest expense 7,171,000 = 12,856,000 = NIM for PNC at 2026-09-30.
   The same identity held for all 9 banks on their 2026-09-30 rows (for example U.S. Bank: 22,359,217 - 9,023,527 = 13,335,690).
   The margin in percent is the field NIMY (PNC 3.17 at 2026-09-30).
4. NTLNLSR (net charge-off rate) and NIMY are annualized percentages on a year-to-date basis.
   The loader recomputes both from the dollar fields and compares (check 11 in data_checks.txt).
5. PNC total assets jump from 567.9B (2026-03-31) to 609.8B (2026-06-30), about +7.4%. A third-party
   copy of the FDIC record shows a structure change for this certificate effective 2026-06-18.
   Treat the second half of 2026 as a possible break in PNC's history. The checker lists every
   bank-quarter with an asset jump over 6% so each one can be judged case by case.

## Manual fallback (if 01_download_data.py fails on your machine)

Open each address in Chrome and save the page (Ctrl+S, or Cmd+S on Mac) into data/raw/ with the file name shown.

- fdic_financials.json (this is one long line of text; that is normal):
  https://api.fdic.gov/banks/financials?filters=CERT%3A%286384%20OR%206548%20OR%209846%20OR%206672%20OR%2057957%20OR%2012368%20OR%2017534%20OR%20588%20OR%206560%29%20AND%20REPDTE%3A%5B20091231%20TO%2020261231%5D&fields=CERT%2CREPDTE%2CASSET%2CERNAST%2CLNLSNET%2CLNATRES%2CNCLNLS%2CDEP%2CDEPDOM%2CDEPIDOM%2CDEPNIDOM%2CINTINC%2CEINTEXP%2CEDEP%2CNIM%2CNIMY%2CNTLNLS%2CNTLNLSR%2CNETINC%2CEQ&limit=10000&offset=0&sort_by=REPDTE&sort_order=ASC
- fdic_institutions.json (optional, only names):
  https://api.fdic.gov/banks/institutions?filters=CERT%3A%286384%20OR%206548%20OR%209846%20OR%206672%20OR%2057957%20OR%2012368%20OR%2017534%20OR%20588%20OR%206560%29&fields=CERT%2CNAME%2CSTALP%2CACTIVE&limit=100&offset=0
- FRED files (these download as CSV; rename to fred_SERIES.csv):
- FEDFUNDS: https://fred.stlouisfed.org/graph/fredgraph.csv?id=FEDFUNDS&cosd=2009-01-01
- DGS2: https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS2&cosd=2009-01-01
- DGS10: https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10&cosd=2009-01-01
- UNRATE: https://fred.stlouisfed.org/graph/fredgraph.csv?id=UNRATE&cosd=2009-01-01

If you saved the financials as .json, run: python 02_load_and_check.py --fdic data/raw/fdic_financials.json

## Findings from the real run (2026-12-11, your downloaded files)

- 612 rows, 9 banks x 68 quarters (2009Q4 to 2026Q3), 0 missing values in the 16 required fields.
- Net interest income equals interest income minus interest expense on all 612 rows (largest gap 0).
- Our recomputed margin and net charge-off rate match FDIC's reported NIMY and NTLNLSR to within
  0.01 percentage points on 96.5% and 97.8% of bank-quarters. The rest sit in or just after quarters
  with large balance-sheet jumps (for example KeyBank 2016Q4: 0.71 pp, PNC 2021Q4: 0.35 pp,
  U.S. Bank 2023Q2 and Q3: 0.34 and 0.25 pp). FDIC's ratios are the better number in those quarters.
- 29 bank-quarters have an asset jump over 6%. They are mergers, acquisitions or the 2020 deposit surge.
  Rules for the analysis: keep them in level charts, but drop them from regressions on quarterly changes.
- Huntington (cert 6560) reported NEGATIVE total interest expense for the first three quarters of 2021
  (Q1 2021 = -118,334 thousand). It is in the FDIC data as reported and net interest income still adds up.
  Treat 2021Q1 as an outlier for funding-cost work. I have not looked up why.
- FRED has no unemployment reading for October 2025 (the value is blank in the file). Q4 2025 uses two
  months. FEDFUNDS runs to 2026-11, the Treasury yields to 2026-12-09. Bank data ends 2026Q3, so the
  incomplete Q4 2026 macro quarter is not used.
