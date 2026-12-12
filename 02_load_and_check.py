"""Step 2: load the downloaded files into DuckDB, build the quarterly panel and
run the data checks.

Usage (after 01_download_data.py):
    python 02_load_and_check.py
    python 02_load_and_check.py --fdic data/raw/fdic_financials.csv --fred-dir data/raw

Writes into results/:
    bank.duckdb            tables: fdic_raw, panel, panel_metrics, macro
    panel_quarterly.csv    one row per bank per quarter, with all derived ratios
    macro_quarterly.csv    quarterly averages of the FRED series
    data_checks.txt        PASS / FAIL / WARN for every check

Exit code is 1 if any check FAILs. Do not analyse the data until every FAIL is
understood.
"""
import argparse
import sys
from pathlib import Path

import duckdb
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bankpanel import (build_macro, build_panel, format_report, read_fdic,
                       read_fred, run_checks)
from config import FRED_SERIES


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fdic", nargs="+", default=["data/raw/fdic_financials.csv"],
                    help="one or more FDIC financials files (.csv or .json)")
    ap.add_argument("--fred-dir", default="data/raw")
    ap.add_argument("--out", default="results")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    raw = read_fdic(args.fdic)
    print(f"read {len(raw)} FDIC rows, {raw['cert'].nunique()} banks, "
          f"{raw['repdte'].min().date()} to {raw['repdte'].max().date()}")

    series = {}
    for sid in FRED_SERIES:
        f = Path(args.fred_dir) / f"fred_{sid}.csv"
        if not f.exists():
            print(f"missing FRED file {f}")
            sys.exit(2)
        name, df = read_fred(f)
        series[name] = df
        print(f"read {sid}: {len(df)} observations, "
              f"{df['date'].min().date()} to {df['date'].max().date()}")

    con = duckdb.connect(str(out / "bank.duckdb"))
    panel = build_panel(con, raw)
    macro = build_macro(series, raw["repdte"].max())
    con.register("macro_df", macro)
    con.execute("CREATE OR REPLACE TABLE macro AS SELECT * FROM macro_df")
    con.unregister("macro_df")

    results = run_checks(raw, panel, macro)
    report = format_report(results, "PNC vs Peers data checks")
    print("\n" + report)
    (out / "data_checks.txt").write_text(report + "\n", encoding="utf-8")
    panel.to_csv(out / "panel_quarterly.csv", index=False)
    macro.to_csv(out / "macro_quarterly.csv", index=False)
    con.close()
    sys.exit(1 if any(r["status"] == "FAIL" for r in results) else 0)


if __name__ == "__main__":
    main()
