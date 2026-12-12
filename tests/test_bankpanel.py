"""Tests for bankpanel.py. Run:  python3 -I tests/test_bankpanel.py

Two kinds of input:
  * REAL: tests/fixtures/pnc_real_api_4rows.json is the unedited live FDIC
    response for PNC (4 quarters), used to prove the loader reads the real
    format and de-cumulates real numbers correctly.
  * SYNTHETIC: made-up banks that obey the accounting identities. TEST ONLY.
    They exist to prove the checks catch broken data. Nothing synthetic is ever
    written to results/ or used in the analysis.
"""
import sys
import tempfile
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from bankpanel import (build_macro, build_panel, format_report, read_fdic,
                       read_fred, run_checks)
from config import BANKS, FRED_SERIES

PASSED, FAILED = [], []


def check(name, cond, detail=""):
    (PASSED if cond else FAILED).append(name)
    print(("ok    " if cond else "FAIL  ") + name + (f"  [{detail}]" if detail and not cond else ""))


# --------------------------------------------------------------------------
# Synthetic data (TEST ONLY)
# --------------------------------------------------------------------------
def synth_raw(seed=0):
    rng = np.random.default_rng(seed)
    quarters = [(y, q) for y in range(2009, 2027) for q in range(1, 5)
                if (y, q) <= (2026, 3)]
    rows = []
    for cert in BANKS:
        asset = rng.uniform(1.5e8, 6e8)
        ytd = {}
        recs = []
        for (y, q) in quarters:
            asset *= 1 + rng.normal(0.01, 0.01)
            ern = asset * 0.90
            loans = asset * 0.60
            allow = loans * 0.012
            dep = asset * 0.78
            depdom = dep * 0.97
            depnid = depdom * 0.25
            depid = depdom - depnid
            inc_q = ern * rng.uniform(0.035, 0.05) / 4
            exp_q = inc_q * rng.uniform(0.15, 0.45)
            dep_q = exp_q * 0.7
            nco_q = loans * rng.uniform(0.001, 0.004) / 4
            ni_q = (inc_q - exp_q) * 0.3
            if q == 1:
                ytd = {"i": 0, "e": 0, "d": 0, "n": 0, "ni": 0}
            ytd["i"] += inc_q; ytd["e"] += exp_q; ytd["d"] += dep_q
            ytd["n"] += nco_q; ytd["ni"] += ni_q
            recs.append(dict(
                cert=cert, repdte=pd.Timestamp(y, q * 3, 1) + pd.offsets.MonthEnd(0),
                asset=asset, ernast=ern, lnlsnet=loans - allow, lnatres=allow,
                nclnls=loans * 0.008, dep=dep, depdom=depdom, depidom=depid,
                depnidom=depnid, intinc=ytd["i"], eintexp=ytd["e"], edep=ytd["d"],
                nii_ytd=ytd["i"] - ytd["e"], ntlnls=ytd["n"], netinc=ytd["ni"],
                eq=asset * 0.1, yr=y, qtr=q))
        # reported ratios from an independent loop (same definition as the check)
        for i, r in enumerate(recs):
            pts = [x for x in recs if x["yr"] * 4 + x["qtr"] >= r["yr"] * 4
                   and x["yr"] * 4 + x["qtr"] <= r["yr"] * 4 + r["qtr"]]
            if len(pts) == r["qtr"] + 1:
                ern = np.mean([p["ernast"] for p in pts])
                ln = np.mean([p["lnlsnet"] + p["lnatres"] for p in pts])
                r["nimy_rep"] = r["nii_ytd"] * (4 / r["qtr"]) / ern * 100
                r["ncor_rep"] = r["ntlnls"] * (4 / r["qtr"]) / ln * 100
            else:
                r["nimy_rep"] = np.nan
                r["ncor_rep"] = np.nan
        rows += recs
    df = pd.DataFrame(rows).drop(columns=["yr", "qtr"])
    df = df[df["repdte"] >= pd.Timestamp("2009-12-31")]
    return df.sort_values(["cert", "repdte"]).reset_index(drop=True)


def synth_macro(tmp):
    """Write FRED-style CSVs (both header styles, '.' for missing). TEST ONLY."""
    rng = np.random.default_rng(1)
    out = {}
    for i, (sid, freq) in enumerate(FRED_SERIES.items()):
        idx = (pd.date_range("2009-01-01", "2026-09-30", freq="MS") if freq == "monthly"
               else pd.bdate_range("2009-01-01", "2026-09-30"))
        vals = np.round(2 + np.cumsum(rng.normal(0, 0.02, len(idx))) % 5, 2).astype(str)
        if freq == "daily":
            vals[::37] = "."   # holidays; monthly series stay complete here
        first = "observation_date" if i % 2 == 0 else "DATE"
        p = Path(tmp) / f"fred_{sid}.csv"
        pd.DataFrame({first: idx.strftime("%Y-%m-%d"), sid: vals}).to_csv(p, index=False)
        out[sid] = p
    return out


def run_on(raw, macro=None):
    con = duckdb.connect()
    panel = build_panel(con, raw)
    res = run_checks(raw, panel, macro)
    con.close()
    return panel, res


def status(res, name_part):
    return [r["status"] for r in res if name_part in r["name"]]


# --------------------------------------------------------------------------
# Tests
# --------------------------------------------------------------------------
def test_real_fixture():
    raw = read_fdic(HERE / "fixtures" / "pnc_real_api_4rows.json")
    check("real fixture: 4 rows read", len(raw) == 4)
    check("real fixture: columns renamed", {"nii_ytd", "nimy_rep", "ncor_rep"} <= set(raw.columns))
    check("real fixture: dates parsed",
          list(raw["repdte"].dt.strftime("%Y%m%d")) == ["20251231", "20260331", "20260630", "20260930"])
    con = duckdb.connect()
    p = build_panel(con, raw).set_index("repdte")
    q = lambda d, c: p.loc[pd.Timestamp(d), c]
    # Q1 = YTD itself
    check("real: Q1 2026 interest income = YTD", q("2026-03-31", "intinc_q") == 6078527)
    check("real: Q2 2026 interest income = 13,064,483 - 6,078,527",
          q("2026-06-30", "intinc_q") == 13064483 - 6078527)
    check("real: Q3 2026 interest income = 20,027,000 - 13,064,483",
          q("2026-09-30", "intinc_q") == 20027000 - 13064483)
    check("real: Q2 2026 net interest income = 8,453,844 - 3,920,540",
          q("2026-06-30", "nii_q") == 8453844 - 3920540)
    check("real: Q3 2026 net interest income = 12,856,000 - 8,453,844",
          q("2026-09-30", "nii_q") == 12856000 - 8453844)
    check("real: Q3 2026 net charge-offs = 691,000 - 433,908",
          q("2026-09-30", "ntlnls_q") == 691000 - 433908)
    check("real: Q4 2025 flows are missing (no Q3 2025 row), not wrong",
          pd.isna(q("2025-12-31", "intinc_q")) and pd.isna(q("2025-12-31", "nii_q")))
    check("real: Q1 2026 average earning assets uses Q4 2025",
          abs(q("2026-03-31", "avg_ern") - (507669766 + 507601311) / 2) < 1e-6)
    check("real: nii_gap is zero on all rows with flows",
          p["nii_gap"].dropna().abs().max() < 1)
    check("real: Q3 2026 quarterly margin about 3.2%",
          3.1 < q("2026-09-30", "nim_q") < 3.3, str(q("2026-09-30", "nim_q")))
    check("real: Q3 2026 annualized net charge-off rate about 0.24%",
          0.20 < q("2026-09-30", "nco_rate") < 0.30, str(q("2026-09-30", "nco_rate")))
    check("real: PNC asset jump Q1->Q2 2026 is about +7.4%",
          abs(q("2026-06-30", "asset_qoq") - (609771726 / 567948516 - 1)) < 1e-12)
    con.close()


def test_clean_synthetic():
    raw = synth_raw()
    with tempfile.TemporaryDirectory() as tmp:
        files = synth_macro(tmp)
        series = dict(read_fred(f) for f in files.values())
        check("fred: both header styles read", set(series) == set(FRED_SERIES))
        check("fred: '.' becomes missing", series["DGS10"]["value"].isna().any())
        macro = build_macro(series, raw["repdte"].max())
        panel, res = run_on(raw, macro)
    check("synthetic panel has 9 banks x 68 quarters", len(panel) == 9 * 68, str(len(panel)))
    fails = [r for r in res if r["status"] == "FAIL"]
    check("clean synthetic data: no FAIL", not fails, str(fails))
    warns = [r["name"] for r in res if r["status"] == "WARN"]
    check("clean synthetic data: no WARN", not warns, str(warns))


def test_checks_catch_problems():
    base = synth_raw()
    # 1 drop one quarter for one bank
    d = base.drop(base[(base.cert == 6548) & (base.repdte == "2015-06-30")].index)
    _, res = run_on(d)
    check("catches a missing quarter", "FAIL" in status(res, "complete quarterly grid"))
    # 2 break the NII identity
    d = base.copy(); d.loc[d.index[100], "nii_ytd"] *= 1.5
    _, res = run_on(d)
    check("catches NIM != income - expense", "FAIL" in status(res, "NIM field equals"))
    # 3 wrong units (dollars instead of thousands)
    d = base.copy(); d["asset"] = d["asset"] * 1000
    _, res = run_on(d)
    check("catches wrong dollar units", "FAIL" in status(res, "dollar units"))
    # 4 a null in a required field
    d = base.copy(); d.loc[d.index[50], "edep"] = np.nan
    _, res = run_on(d)
    check("catches a null required field", "FAIL" in status(res, "required fields"))
    # 5 YTD that falls inside a year
    d = base.copy(); i = d[(d.cert == 6384) & (d.repdte == "2020-09-30")].index[0]
    d.loc[i, "intinc"] = d.loc[i, "intinc"] * 0.4
    _, res = run_on(d)
    check("catches YTD total that falls", "FAIL" in status(res, "never fall"))
    # 6 merger-sized jump is flagged as WARN, not hidden
    d = base.copy(); m = (d.cert == 6384) & (d.repdte >= "2018-06-30")
    d.loc[m, "asset"] = d.loc[m, "asset"] * 1.3
    _, res = run_on(d)
    check("flags a 30% asset jump as WARN", "WARN" in status(res, "asset jumps"))
    # 6b negative interest income is an error; negative interest EXPENSE is only a WARN
    d = base.copy(); i = d[(d.cert == 6560) & (d.repdte == "2012-03-31")].index[0]
    d.loc[i, "intinc"] = -1000; d.loc[i, "nii_ytd"] = d.loc[i, "intinc"] - d.loc[i, "eintexp"]
    _, res = run_on(d)
    check("negative quarterly interest income is a FAIL", "FAIL" in status(res, "interest income > 0"))
    d = base.copy(); i = d[(d.cert == 6560) & (d.repdte == "2012-03-31")].index[0]
    d.loc[i, "eintexp"] = -5000; d.loc[i, "nii_ytd"] = d.loc[i, "intinc"] + 5000
    _, res = run_on(d)
    check("negative quarterly interest expense is only a WARN",
          status(res, "interest expense >= 0") == ["WARN"] and "FAIL" not in status(res, "interest income > 0"),
          str((status(res, "interest expense >= 0"), status(res, "interest income > 0"))))
    # 7 reported margin disagrees with our calc
    d = base.copy(); d["nimy_rep"] = d["nimy_rep"] * 2
    _, res = run_on(d)
    check("warns when reported margin disagrees", "WARN" in status(res, "margin (NIMY)"))
    # 8 macro series with a gap
    with tempfile.TemporaryDirectory() as tmp:
        files = synth_macro(tmp)
        series = dict(read_fred(f) for f in files.values())
        series["UNRATE"] = series["UNRATE"][series["UNRATE"]["date"].dt.year != 2014]
        macro = build_macro(series, base["repdte"].max())
        _, res = run_on(base, macro)
    check("catches a macro gap", "FAIL" in status(res, "macro series"))
    # 9 one missing month in a quarter is a WARN; two missing months is a FAIL
    with tempfile.TemporaryDirectory() as tmp:
        files = synth_macro(tmp)
        series = dict(read_fred(f) for f in files.values())
        u = series["UNRATE"]
        one = u[u["date"] != pd.Timestamp("2014-05-01")]
        series["UNRATE"] = one
        _, res = run_on(base, build_macro(series, base["repdte"].max()))
        check("one missing month is only a WARN", status(res, "macro series") == ["WARN"],
              str(status(res, "macro series")))
        two = u[~u["date"].isin([pd.Timestamp("2014-05-01"), pd.Timestamp("2014-06-01")])]
        series["UNRATE"] = two
        _, res = run_on(base, build_macro(series, base["repdte"].max()))
        check("two missing months is a FAIL", status(res, "macro series") == ["FAIL"],
              str(status(res, "macro series")))


def test_report_format():
    raw = read_fdic(HERE / "fixtures" / "pnc_real_api_4rows.json")
    con = duckdb.connect(); panel = build_panel(con, raw)
    res = run_checks(raw, panel, banks=[6384])
    txt = format_report(res, "header")
    check("report text has summary line", "Summary:" in txt)
    st = {r["name"]: r["status"] for r in res}
    check("real fixture: NIM identity PASS", st["NIM field equals interest income minus interest expense"] == "PASS")
    check("real fixture: units PASS", st["dollar units look like thousands"] == "PASS")
    check("real fixture: SQL equals independent recomputation",
          st["SQL quarterly flows match independent recomputation"] == "PASS")
    check("real fixture: asset jump flagged (PNC mid-2026)",
          st["asset jumps over 6% in one quarter (possible mergers, review)"] == "WARN")
    con.close()


if __name__ == "__main__":
    test_real_fixture()
    test_clean_synthetic()
    test_checks_catch_problems()
    test_report_format()
    print(f"\n{len(PASSED)} passed, {len(FAILED)} failed")
    sys.exit(1 if FAILED else 0)
