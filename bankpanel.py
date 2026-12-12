"""Loader, de-cumulation and quality checks for the PNC vs Peers bank panel.

Main ideas
----------
1. FDIC income fields are YEAR-TO-DATE running totals. Q1 holds 3 months, Q2
   holds 6 months, Q3 holds 9, Q4 holds 12, then it resets. A quarterly value is
   therefore: Q1 = the YTD value, Q2..Q4 = this YTD minus last quarter's YTD.
2. Balance fields (assets, deposits, loans) are end-of-quarter snapshots. Ratios
   use the average of this quarter-end and last quarter-end balance.
3. The field called NIM in the FDIC data is net interest income in dollars, not
   the margin. The margin is NIMY.
4. All dollar fields are in thousands of dollars.
"""
import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from config import BANKS, FRED_SERIES, REQUIRED_FIELDS, YTD_FIELDS

RAW_RENAME = {"NIM": "nii_ytd", "NIMY": "nimy_rep", "NTLNLSR": "ncor_rep"}


# --------------------------------------------------------------------------
# Reading files
# --------------------------------------------------------------------------
def _parse_repdte(s):
    s = s.astype(str).str.strip()
    out = pd.to_datetime(s, format="%Y%m%d", errors="coerce")
    slash = s.str.contains("/", regex=False)
    if slash.any():
        alt = pd.to_datetime(s[slash], format="%m/%d/%Y", errors="coerce")
        out = out.where(~slash, alt.reindex(out.index))
    return out


def read_fdic(paths):
    """Read one or more FDIC financials files (.csv from the download script,
    or .json saved from the browser). Returns one clean DataFrame."""
    if isinstance(paths, (str, Path)):
        paths = [paths]
    frames = []
    for p in paths:
        p = Path(p)
        if p.suffix.lower() in (".json", ".txt"):
            obj = json.loads(p.read_text(encoding="utf-8"))
            rows = obj["data"] if isinstance(obj, dict) else obj
            recs = [r["data"] if "data" in r else r for r in rows]
            df = pd.DataFrame(recs)
        else:
            df = pd.read_csv(p, dtype={"REPDTE": str})
        frames.append(df)
    df = pd.concat(frames, ignore_index=True)
    df.columns = [c.upper() for c in df.columns]
    if "ID" in df.columns:
        df = df.drop(columns=["ID"])
    df["repdte"] = _parse_repdte(df["REPDTE"])
    if df["repdte"].isna().any():
        raise ValueError("some REPDTE values could not be read as dates")
    df = df.drop(columns=["REPDTE"]).rename(columns=RAW_RENAME)
    df.columns = [c.lower() for c in df.columns]
    df["cert"] = df["cert"].astype(int)
    for c in df.columns:
        if c not in ("cert", "repdte"):
            df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.drop_duplicates(subset=["cert", "repdte"], keep="last")
    return df.sort_values(["cert", "repdte"]).reset_index(drop=True)


def read_fred(path):
    """Read one FRED CSV. Handles both header styles (DATE or observation_date)
    and the '.' FRED uses for a missing value. Returns (SERIES, DataFrame)."""
    df = pd.read_csv(path)
    date_col, val_col = df.columns[0], df.columns[1]
    out = pd.DataFrame({
        "date": pd.to_datetime(df[date_col]),
        "value": pd.to_numeric(df[val_col], errors="coerce"),
    })
    return val_col.upper(), out


def build_macro(series, last_qdate):
    """Quarterly averages of the FRED series, labelled by quarter-end date."""
    cols = {}
    for name, df in series.items():
        s = df.dropna(subset=["value"]).set_index("date")["value"]
        try:
            g = s.resample("QE").agg(["mean", "count"])
        except ValueError:          # pandas older than 2.2 spells it "Q"
            g = s.resample("Q").agg(["mean", "count"])
        cols[name.lower()] = g["mean"]
        cols[name.lower() + "_n"] = g["count"]
    m = pd.DataFrame(cols)
    m.index.name = "qdate"
    m = m[m.index <= pd.Timestamp(last_qdate)].reset_index()
    if "dgs10" in m.columns and "dgs2" in m.columns:
        m["term_spread"] = m["dgs10"] - m["dgs2"]
    return m


# --------------------------------------------------------------------------
# De-cumulation and ratios (SQL, so the logic is easy to read and rerun)
# --------------------------------------------------------------------------
PANEL_SQL = """
CREATE OR REPLACE TABLE panel AS
WITH b AS (
  SELECT *, year(repdte) AS yr, month(repdte) // 3 AS qtr,
         year(repdte) * 4 + month(repdte) // 3 AS qidx
  FROM fdic_raw
), l AS (
  SELECT b.*,
    lag(qidx)             OVER w AS p_qidx,
    lag(asset)            OVER w AS p_asset,
    lag(ernast)           OVER w AS p_ernast,
    lag(lnlsnet + lnatres) OVER w AS p_loans,
    lag(depidom)          OVER w AS p_depidom,
    lag(intinc)           OVER w AS p_intinc,
    lag(eintexp)          OVER w AS p_eintexp,
    lag(edep)             OVER w AS p_edep,
    lag(nii_ytd)          OVER w AS p_nii,
    lag(ntlnls)           OVER w AS p_ntlnls,
    lag(netinc)           OVER w AS p_netinc
  FROM b
  WINDOW w AS (PARTITION BY cert ORDER BY qidx)
)
SELECT cert, repdte, yr, qtr, qidx,
  asset, ernast, lnlsnet, lnatres, nclnls, dep, depdom, depidom, depnidom, eq,
  intinc AS intinc_ytd, eintexp AS eintexp_ytd, edep AS edep_ytd,
  nii_ytd, ntlnls AS ntlnls_ytd, netinc AS netinc_ytd,
  nimy_rep, ncor_rep,
  (p_qidx = qidx - 1) AS has_prior,
  CASE WHEN qtr = 1 THEN intinc    WHEN p_qidx = qidx - 1 THEN intinc    - p_intinc   END AS intinc_q,
  CASE WHEN qtr = 1 THEN eintexp   WHEN p_qidx = qidx - 1 THEN eintexp   - p_eintexp  END AS eintexp_q,
  CASE WHEN qtr = 1 THEN edep      WHEN p_qidx = qidx - 1 THEN edep      - p_edep     END AS edep_q,
  CASE WHEN qtr = 1 THEN nii_ytd   WHEN p_qidx = qidx - 1 THEN nii_ytd   - p_nii      END AS nii_q,
  CASE WHEN qtr = 1 THEN ntlnls    WHEN p_qidx = qidx - 1 THEN ntlnls    - p_ntlnls   END AS ntlnls_q,
  CASE WHEN qtr = 1 THEN netinc    WHEN p_qidx = qidx - 1 THEN netinc    - p_netinc   END AS netinc_q,
  CASE WHEN p_qidx = qidx - 1 THEN (ernast + p_ernast) / 2.0 END AS avg_ern,
  CASE WHEN p_qidx = qidx - 1 THEN (lnlsnet + lnatres + p_loans) / 2.0 END AS avg_loans,
  CASE WHEN p_qidx = qidx - 1 THEN (depidom + p_depidom) / 2.0 END AS avg_depidom,
  CASE WHEN p_qidx = qidx - 1 THEN asset * 1.0 / p_asset - 1 END AS asset_qoq
FROM l
"""

METRICS_SQL = """
CREATE OR REPLACE TABLE panel_metrics AS
SELECT p.*,
  intinc_q  * 4 / avg_ern     * 100 AS asset_yield,   -- percent, annualized
  eintexp_q * 4 / avg_ern     * 100 AS fund_cost,     -- percent of earning assets
  nii_q     * 4 / avg_ern     * 100 AS nim_q,         -- quarterly margin, annualized
  edep_q    * 4 / avg_depidom * 100 AS dep_cost,      -- percent of interest-bearing deposits
  ntlnls_q  * 4 / avg_loans   * 100 AS nco_rate,      -- percent of loans, annualized
  depnidom * 100.0 / depdom         AS nib_share,     -- noninterest-bearing share of deposits
  eq * 100.0 / asset                AS equity_ratio,
  nii_q - (intinc_q - eintexp_q)    AS nii_gap        -- should be about 0
FROM panel p
"""


def build_panel(con, raw):
    """Register the raw frame in DuckDB and create tables panel, panel_metrics.
    Returns the metrics table as a DataFrame."""
    cols = ["cert", "repdte", "asset", "ernast", "lnlsnet", "lnatres", "nclnls",
            "dep", "depdom", "depidom", "depnidom", "intinc", "eintexp", "edep",
            "nii_ytd", "ntlnls", "netinc", "eq", "nimy_rep", "ncor_rep"]
    r = raw.copy()
    for c in cols:
        if c not in r.columns:
            r[c] = np.nan
    con.register("raw_df", r[cols])
    con.execute("CREATE OR REPLACE TABLE fdic_raw AS SELECT * FROM raw_df")
    con.unregister("raw_df")
    con.execute(PANEL_SQL)
    con.execute(METRICS_SQL)
    return con.execute(
        "SELECT * FROM panel_metrics ORDER BY cert, repdte").df()


# --------------------------------------------------------------------------
# Independent recomputation (pure Python, no SQL) used by the checks
# --------------------------------------------------------------------------
def independent_decumulate(raw):
    """Recompute quarterly flows without SQL. Returns {(cert, qidx): {...}}."""
    r = raw.copy()
    r["qidx"] = r["repdte"].dt.year * 4 + r["repdte"].dt.month // 3
    r["qtr"] = r["repdte"].dt.month // 3
    lookup = {(int(x.cert), int(x.qidx)): x for x in r.itertuples()}
    flows = {"intinc": "intinc", "eintexp": "eintexp", "edep": "edep",
             "nii": "nii_ytd", "ntlnls": "ntlnls", "netinc": "netinc"}
    out = {}
    for (cert, qidx), row in lookup.items():
        rec = {}
        for name, col in flows.items():
            cur = getattr(row, col)
            if row.qtr == 1:
                rec[name] = cur
            else:
                prev = lookup.get((cert, qidx - 1))
                rec[name] = (cur - getattr(prev, col)) if prev is not None else np.nan
        out[(cert, qidx)] = rec
    return out


def ytd_crosscheck(raw):
    """Recompute the margin and the charge-off rate from YTD fields and compare
    with the ratios FDIC reports (NIMY, NTLNLSR). FDIC averages balances in its
    own way, so small differences are expected; large ones are a red flag."""
    r = raw.copy()
    r["yr"] = r["repdte"].dt.year
    r["qtr"] = r["repdte"].dt.month // 3
    r["qidx"] = r["yr"] * 4 + r["qtr"]
    rows = []
    by = {(int(x.cert), int(x.qidx)): x for x in r.itertuples()}
    for (cert, qidx), x in by.items():
        pts = [by.get((cert, q)) for q in range(x.yr * 4, qidx + 1)]
        if any(p is None for p in pts):
            continue
        ern = np.mean([p.ernast for p in pts])
        loans = np.mean([p.lnlsnet + p.lnatres for p in pts])
        rows.append({
            "cert": cert, "repdte": x.repdte,
            "nimy_calc": x.nii_ytd * (4 / x.qtr) / ern * 100,
            "ncor_calc": x.ntlnls * (4 / x.qtr) / loans * 100,
            "nimy_rep": x.nimy_rep, "ncor_rep": x.ncor_rep,
        })
    d = pd.DataFrame(rows)
    d["nimy_diff"] = (d["nimy_calc"] - d["nimy_rep"]).abs()
    d["ncor_diff"] = (d["ncor_calc"] - d["ncor_rep"]).abs()
    return d


# --------------------------------------------------------------------------
# Quality checks
# --------------------------------------------------------------------------
def _res(name, status, detail):
    return {"name": name, "status": status, "detail": detail}


def run_checks(raw, panel, macro=None, banks=None):
    """Return a list of {name, status, detail}. status is PASS, FAIL, WARN or INFO.
    Any FAIL means the data should not be analysed until it is explained."""
    banks = list(banks if banks is not None else BANKS)
    out = []

    # 1. every bank present
    missing = sorted(set(banks) - set(raw["cert"]))
    extra = sorted(set(raw["cert"]) - set(banks))
    out.append(_res("all banks present",
                    "FAIL" if missing or extra else "PASS",
                    f"missing={missing} unexpected={extra}" if missing or extra
                    else f"{len(banks)} banks"))

    # 2. complete quarterly grid, same for every bank
    p = panel[["cert", "qidx"]].drop_duplicates()
    problems, spans = [], set()
    for cert, g in p.groupby("cert"):
        q = sorted(g["qidx"])
        gaps = [q[i] for i in range(1, len(q)) if q[i] != q[i - 1] + 1]
        spans.add((q[0], q[-1], len(q)))
        if gaps:
            problems.append(f"{cert}: gap before qidx {gaps[:3]}")
    if len(spans) > 1:
        problems.append(f"banks differ in coverage: {sorted(spans)}")
    n_q = max((s[2] for s in spans), default=0)
    out.append(_res("complete quarterly grid",
                    "FAIL" if problems else "PASS",
                    "; ".join(problems) if problems
                    else f"{n_q} quarters for each bank, no gaps"))

    # 3. required fields not null
    nulls = {c: int(raw[c].isna().sum()) for c in REQUIRED_FIELDS if c in raw.columns}
    absent = [c for c in REQUIRED_FIELDS if c not in raw.columns]
    nulls = {k: v for k, v in nulls.items() if v}
    out.append(_res("required fields filled",
                    "FAIL" if nulls or absent else "PASS",
                    f"nulls={nulls} absent_columns={absent}" if nulls or absent
                    else f"{len(REQUIRED_FIELDS)} fields, 0 nulls"))

    # 4. units: assets in thousands of dollars means 1e7 .. 3e9 for these banks
    lo, hi = raw["asset"].min(), raw["asset"].max()
    ok = (lo >= 1e7) and (hi <= 3e9)
    out.append(_res("dollar units look like thousands",
                    "PASS" if ok else "FAIL",
                    f"assets range {lo:,.0f} to {hi:,.0f} (thousands of dollars)"))

    # 5. NII identity: NIM field = interest income - interest expense
    gap = (raw["nii_ytd"] - (raw["intinc"] - raw["eintexp"])).abs() / raw["nii_ytd"].abs()
    bad = raw.loc[gap > 0.005, ["cert", "repdte"]]
    out.append(_res("NIM field equals interest income minus interest expense",
                    "FAIL" if len(bad) else "PASS",
                    f"{len(bad)} rows off by more than 0.5% "
                    f"(e.g. {bad.head(3).values.tolist()})" if len(bad)
                    else f"all {len(raw)} rows within 0.5% (max {gap.max():.2e})"))

    # 6. YTD fields never fall during a year
    viol = []
    r = raw.copy()
    r["yr"] = r["repdte"].dt.year
    for col in ("intinc", "eintexp", "edep"):
        d = r.sort_values(["cert", "repdte"]).groupby(["cert", "yr"])[col].diff()
        viol += [(col, int(c), str(t.date())) for c, t in
                 r.loc[d < 0, ["cert", "repdte"]].itertuples(index=False)]
    out.append(_res("year-to-date totals never fall within a year",
                    "FAIL" if viol else "PASS",
                    f"{len(viol)} violations, e.g. {viol[:3]}" if viol else "ok"))

    # 7. SQL de-cumulation equals independent pure-Python recomputation
    ind = independent_decumulate(raw)
    mism = 0
    for x in panel.itertuples():
        rec = ind[(int(x.cert), int(x.qidx))]
        for name, val in (("intinc", x.intinc_q), ("eintexp", x.eintexp_q),
                          ("edep", x.edep_q), ("nii", x.nii_q),
                          ("ntlnls", x.ntlnls_q), ("netinc", x.netinc_q)):
            a, b = rec[name], val
            if (pd.isna(a) != pd.isna(b)) or (not pd.isna(a) and abs(a - b) > 1e-6 * max(1, abs(a))):
                mism += 1
    out.append(_res("SQL quarterly flows match independent recomputation",
                    "FAIL" if mism else "PASS",
                    f"{mism} mismatches out of {len(panel) * 6} values" if mism
                    else f"{len(panel) * 6} values identical"))

    # 8. quarterly interest income must be positive. Negative interest EXPENSE does
    #    occur in real FDIC data (Huntington 2021Q1-Q3, hedging effects), so it is
    #    a WARN to review, not an error.
    full = panel[panel["has_prior"] | (panel["qtr"] == 1)]
    bad_inc = full[full["intinc_q"] <= 0]
    out.append(_res("quarterly interest income > 0",
                    "FAIL" if len(bad_inc) else "PASS",
                    f"{len(bad_inc)} rows violate" if len(bad_inc) else f"{len(full)} rows ok"))
    neg_exp = full[full["eintexp_q"] < 0]
    lst = [f"{BANKS.get(int(c), (str(c),))[0]} {pd.Timestamp(d).strftime('%Y-%m')} {v:,.0f}"
           for c, d, v in neg_exp[["cert", "repdte", "eintexp_q"]].itertuples(index=False)]
    out.append(_res("quarterly interest expense >= 0 (negative is real but rare, review)",
                    "WARN" if lst else "PASS",
                    f"{len(lst)} found: " + ", ".join(lst[:10]) if lst else "none"))

    # 9. deposit split adds up
    dgap = ((raw["depidom"] + raw["depnidom"] - raw["depdom"]).abs() / raw["depdom"])
    nbad = int((dgap > 0.01).sum())
    out.append(_res("interest-bearing + non-interest-bearing = domestic deposits",
                    "WARN" if nbad else "PASS",
                    f"{nbad} rows off by more than 1% (max {dgap.max():.2%})"))

    # 10. ratio ranges (warn only)
    m = panel
    ranges = {"asset_yield": (0.5, 12), "fund_cost": (0, 8), "dep_cost": (0, 6),
              "nco_rate": (-1, 6), "nim_q": (0, 8)}
    odd = []
    for col, (a, b) in ranges.items():
        if col in m.columns:
            v = m[col]
            n = int(((v < a) | (v > b)).sum())
            if n:
                odd.append(f"{col}: {n} rows outside [{a},{b}]")
    out.append(_res("derived ratios inside plausible ranges",
                    "WARN" if odd else "PASS",
                    "; ".join(odd) if odd else "all inside"))

    # 11. cross-check vs FDIC's own NIMY and NTLNLSR
    if raw["nimy_rep"].notna().any():
        x = ytd_crosscheck(raw)
        for tag, col, tol in (("margin (NIMY)", "nimy_diff", 0.25),
                              ("net charge-off rate (NTLNLSR)", "ncor_diff", 0.15)):
            med, mx = x[col].median(), x[col].max()
            out.append(_res(f"our {tag} vs FDIC reported",
                            "WARN" if med > tol else "PASS",
                            f"median abs diff {med:.3f} pp, max {mx:.3f} pp over {len(x)} rows"))

    # 12. structural breaks: large quarter-over-quarter asset jumps
    jumps = panel[panel["asset_qoq"].abs() > 0.06]
    lst = [f"{BANKS.get(int(c), (str(c),))[0]} {pd.Timestamp(d).strftime('%Y-%m')} "
           f"{q:+.1%}" for c, d, q in
           jumps[["cert", "repdte", "asset_qoq"]].itertuples(index=False)]
    out.append(_res("asset jumps over 6% in one quarter (possible mergers, review)",
                    "WARN" if lst else "PASS",
                    f"{len(lst)} found: " + ", ".join(lst[:25]) if lst else "none"))

    # 13. macro coverage
    if macro is not None:
        need = set(pd.to_datetime(panel["repdte"]).unique())
        have = set(pd.to_datetime(macro["qdate"]).unique())
        miss = sorted(need - have)
        hard, soft = [], []
        # (full count, minimum count) per quarter. A missing month or a few
        # missing days is a WARN (FRED does have such gaps); too few is a FAIL.
        limits = {"monthly": (3, 2), "daily": (55, 40)}
        for s, freq in FRED_SERIES.items():
            col, ncol = s.lower(), s.lower() + "_n"
            if col not in macro.columns:
                hard.append(f"{s} absent")
                continue
            full, minimum = limits[freq]
            inq = macro[macro["qdate"].isin(need)]
            h = inq[(inq[ncol] < minimum) | inq[col].isna()]
            w = inq[(inq[ncol] < full) & ~inq.index.isin(h.index)]
            if len(h):
                hard.append(f"{s}: {len(h)} quarters with too little data, e.g. "
                            f"{[str(d.date()) for d in h['qdate'].head(3)]}")
            if len(w):
                soft.append(f"{s}: {len(w)} quarters with a few missing readings, e.g. "
                            f"{[str(d.date()) for d in w['qdate'].head(3)]}")
        bad = bool(miss or hard)
        detail = ("; ".join(
            ([f"missing quarters={[str(pd.Timestamp(d).date()) for d in miss[:3]]}"] if miss else [])
            + hard + soft)
            or f"{len(need)} quarters, all series filled")
        out.append(_res("macro series cover every bank quarter",
                        "FAIL" if bad else ("WARN" if soft else "PASS"), detail))
    return out


def format_report(results, header=""):
    lines = [header] if header else []
    for r in results:
        lines.append(f"[{r['status']:4s}] {r['name']}: {r['detail']}")
    n_fail = sum(r["status"] == "FAIL" for r in results)
    n_warn = sum(r["status"] == "WARN" for r in results)
    lines.append(f"\nSummary: {len(results)} checks, {n_fail} FAIL, {n_warn} WARN")
    return "\n".join(lines)
