"""Step 3: run the analysis described in ANALYSIS_SPEC.md on the real panel.

Usage (after 02_load_and_check.py):
    python 03_run_analysis.py
    python 03_run_analysis.py --results results --out results/analysis

Reads  results/panel_quarterly.csv and results/macro_quarterly.csv
Writes results/analysis/*.csv  (ready for Tableau) and results/analysis/analysis_summary.txt
Stops with an error if any built-in cross-check fails.
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analysis as A
from config import BANKS


HERE = Path(__file__).resolve().parent


def short(cert):
    return BANKS[int(cert)][0]


def add_bank(df):
    df = df.copy()
    if "cert" in df.columns:
        df.insert(1, "bank", df["cert"].map(short))
    return df


# ------------------------------------------------------------------ cross-checks
def verify(p, m, gap, regimes, cb, per, verbose=True):
    """Second-method checks. Raises AssertionError on any mismatch."""
    msgs = []
    # 1 margin identity on the real gap table
    ok = gap.dropna(subset=["gap_nim_q"])
    ident = (ok["gap_nim_q"] - (ok["gap_asset_yield"] - ok["gap_fund_cost"])).abs().max()
    assert ident < 1e-9, f"gap identity broken: {ident}"
    msgs.append(f"gap_nim = gap_asset_yield - gap_fund_cost on {len(ok)} quarters (max error {ident:.1e})")

    # 2 margin identity per bank-quarter: nim = yield - cost
    e = (p["nim_q"] - (p["asset_yield"] - p["fund_cost"])).abs().max()
    assert e < 1e-9, f"nim != yield - cost: {e}"
    msgs.append(f"nim_q = asset_yield - fund_cost on all {len(p)} bank-quarters (max error {e:.1e})")

    # 3 cycle betas recomputed with plain dictionaries
    ff = {pd.Timestamp(a): b for a, b in zip(m["qdate"], m["fedfunds"])}
    look = {(int(r.cert), r.repdte): r for r in p.itertuples()}
    worst = 0.0
    for r in cb.itertuples():
        s, e_ = map(pd.Timestamp, A.CYCLES[r.cycle])
        a, b = look[(int(r.cert), s)], look[(int(r.cert), e_)]
        want = (getattr(b, r.metric) - getattr(a, r.metric)) / (ff[e_] - ff[s])
        worst = max(worst, abs(want - r.beta))
    assert worst < 1e-12, f"cycle beta mismatch {worst}"
    msgs.append(f"{len(cb)} cycle betas identical to a plain recomputation (max diff {worst:.1e})")

    # 4 regime averages recomputed by hand for PNC
    for name, s, e_ in A.REGIMES[:2]:
        vals = []
        for q in pd.date_range(s, e_, freq="QE"):
            f = look.get((A.FOCAL, q))
            if f is None or f.flag:
                continue
            peers = [look[(c, q)] for c in BANKS if c != A.FOCAL and (c, q) in look
                     and not look[(c, q)].flag and not np.isnan(look[(c, q)].nim_q)]
            if len(peers) < A.MIN_PEERS:
                continue
            vals.append(f.nim_q - np.mean([x.nim_q for x in peers]))
        want = float(np.mean(vals))
        got = float(regimes.set_index("regime").loc[name, "gap_nim"])
        assert abs(want - got) < 1e-9, f"regime gap mismatch {name}: {want} vs {got}"
    msgs.append("average margin gap for the first two regimes identical to a hand loop")

    # 5 lag regression coefficients: normal equations vs the least-squares solver used
    from analysis import FIRST_QUARTER
    ffd = m.sort_values("qdate").set_index("qdate")["fedfunds"].diff()
    g = p[p["cert"] == A.FOCAL].set_index("repdte").sort_index()
    idx = pd.date_range(g.index.min(), g.index.max(), freq="QE")
    g = g.reindex(idx)
    y = g["dep_cost"]
    fl = g["flag"].fillna(True).astype(bool)
    dy = y.diff()
    X = pd.DataFrame({"c": 1.0, "l0": ffd.reindex(idx), "l1": ffd.reindex(idx).shift(1), "l2": ffd.reindex(idx).shift(2)})
    ok_row = (~fl) & (~fl.shift(1, fill_value=True)) & dy.notna() & X.notna().all(axis=1) \
        & (idx >= FIRST_QUARTER) & (idx <= pd.Timestamp("2021-12-31"))
    Xa, ya = X[ok_row].to_numpy(float), dy[ok_row].to_numpy(float)
    coef = np.linalg.solve(Xa.T @ Xa, Xa.T @ ya)
    got = per[(per.cert == A.FOCAL)]["cum_beta"].iloc[0]
    assert abs(coef[1:].sum() - got) < 1e-9, "PNC deposit-beta regression differs between solvers"
    msgs.append(f"PNC deposit-beta regression: normal equations and least squares agree ({got:.4f})")
    if verbose:
        for s in msgs:
            print("  verified:", s)
    return msgs


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default=str(HERE / "results"))
    ap.add_argument("--out", default=str(HERE / "results" / "analysis"))
    args = ap.parse_args()
    res, out = Path(args.results), Path(args.out)
    for name in ("panel_quarterly.csv", "macro_quarterly.csv"):
        if not (res / name).exists():
            sys.exit(f"Cannot find {res / name}\nRun step 02 first:  python 02_load_and_check.py  (from the project folder).")
    out.mkdir(parents=True, exist_ok=True)

    panel = pd.read_csv(res / "panel_quarterly.csv", parse_dates=["repdte"])
    macro = pd.read_csv(res / "macro_quarterly.csv", parse_dates=["qdate"])
    p, m = A.prepare(panel, macro)
    latest = p["repdte"].max()
    print(f"panel: {len(p)} bank-quarters, {p['cert'].nunique()} banks, "
          f"{p['repdte'].min().date()} to {latest.date()}; flagged rows: {int(p['flag'].sum())}")

    gap = A.margin_gap(p)
    regimes = A.regime_table(gap)
    loo = A.regime_gap_leave_one_out(p)
    snap = A.snapshot(p, latest)
    cb = A.cycle_betas(p, m)

    per_all, pooled_all = [], []
    for met in A.BETA_METRICS:
        per, pooled = A.lag_regression(p, m, met)
        per_all.append(per)
        pooled_all.append(pooled)
    per = pd.concat(per_all, ignore_index=True)
    pooled = pd.DataFrame(pooled_all)
    credit = A.credit_oos(p, m)
    sens = A.rate_sensitivity(p, cb, latest)
    sens_alt = A.rate_sensitivity(p, cb, latest, up_cycle="Hike A", down_cycle="Cut B")
    sens_alt = sens_alt[sens_alt["shock_pp"] > 0]
    sens_rng = A.sensitivity_endpoint_range(p, m, latest)
    fsplit = A.funding_split_regimes(p)
    cmc = A.cycle_margin_change(cb)

    print("running cross-checks ...")
    per_dep = per[per["metric"] == "dep_cost"]
    verify(p, m, gap, regimes, cb, per_dep)

    # ---- write ----
    p_out = add_bank(p)
    p_out.insert(2, "is_pnc", p_out["cert"] == A.FOCAL)
    keep = ["cert", "bank", "is_pnc", "repdte", "flag", "flag_jump", "flag_cost", "asset", "ernast", "nim_q",
            "asset_yield", "fund_cost", "dep_cost", "nco_rate", "nib_share", "equity_ratio",
            "nii_q", "asset_qoq", "fedfunds", "unrate"]
    p_out[keep].to_csv(out / "dashboard_panel.csv", index=False)
    gap.to_csv(out / "margin_gap_quarterly.csv", index=False)
    regimes.to_csv(out / "regime_table.csv", index=False)
    loo.to_csv(out / "regime_gap_leave_one_peer_out.csv", index=False)
    snap.to_csv(out / f"snapshot_{latest.year}Q{(latest.month - 1) // 3 + 1}.csv", index=False)
    add_bank(cb).to_csv(out / "cycle_betas.csv", index=False)
    add_bank(per).to_csv(out / "beta_lag_regression_by_bank.csv", index=False)
    pooled.to_csv(out / "beta_out_of_sample_pooled.csv", index=False)
    credit.to_csv(out / "credit_out_of_sample.csv", index=False)
    add_bank(sens).to_csv(out / "rate_sensitivity.csv", index=False)
    add_bank(sens_alt).to_csv(out / "rate_sensitivity_hikeA_robustness.csv", index=False)
    add_bank(sens_rng).to_csv(out / "rate_sensitivity_endpoint_range.csv", index=False)
    fsplit.to_csv(out / "funding_split_regimes_EXPLORATORY.csv", index=False)
    add_bank(cmc).to_csv(out / "cycle_margin_change.csv", index=False)

    # ---- summary text ----
    L = []
    pd.set_option("display.width", 220)
    pd.set_option("display.max_columns", 30)
    L.append(f"PNC vs Peers analysis summary (data through {latest.date()})\n")
    L.append("1. MARGIN vs PEER AVERAGE BY REGIME (percentage points, PNC minus peers)")
    L.append(regimes.round(3).to_string(index=False))
    L.append("\n   Leave-one-peer-out range of the margin gap (min / all / max):")
    L.append(loo[["regime", "gap_nim_min_drop_one", "gap_nim_all_peers", "gap_nim_max_drop_one"]].round(3).to_string(index=False))
    L.append(f"\n   Snapshot {latest.date()}:")
    L.append(snap.round(3).to_string(index=False))
    L.append("\n2. RATE BETAS (cycle betas; PNC and peer average)")
    cbp = cb.copy()
    cbp["is_pnc"] = cbp["cert"] == A.FOCAL
    for cyc in A.CYCLES:
        for met in A.BETA_METRICS:
            sub = cbp[(cbp.cycle == cyc) & (cbp.metric == met)]
            if sub.empty:
                continue
            pn = sub[sub.is_pnc].iloc[0]
            pe = sub[~sub.is_pnc]["beta"]
            L.append(f"   {cyc:17s} {met:12s} PNC {pn.beta:6.3f} (range {pn.range_low:6.3f} to {pn.range_high:6.3f})"
                     f"  peers: mean {pe.mean():6.3f}, min {pe.min():6.3f}, max {pe.max():6.3f}"
                     f"{'  [PNC endpoint flagged]' if pn.endpoint_flagged else ''}")
    L.append("\n   Out-of-sample (fit 2010Q1-2021Q4, tested 2022Q1-2026Q3):")
    L.append(pooled.round(3).to_string(index=False))
    L.append(add_bank(per)[["bank", "metric", "cum_beta", "oos_r2", "path_rmse_model", "path_rmse_naive", "path_skill"]].round(3).to_string(index=False))
    L.append("\n3. CHARGE-OFFS vs UNEMPLOYMENT (skill > 0 means the model beats last-quarter persistence)")
    L.append(credit.round(4).to_string(index=False))
    L.append("\n4. RATE SHOCK (history-based, NOT a forecast). Change in annual net interest income, % of annualized NII.")
    L.append("   Value shown is the base case; brackets are the lowest and highest result when each cycle's end quarter")
    L.append("   is moved one quarter earlier and later. UNSTABLE = the three versions disagree on whether NII rises or falls.")
    r = add_bank(sens_rng)
    for shock in (1, -1):
        sub = r[r["shock_pp"] == shock].sort_values("bank")
        L.append(f"   shock {shock:+d} pp (betas from {sub['cycle_betas_from'].iloc[0]}):")
        for _, row in sub.iterrows():
            L.append(f"     {row['bank']:5s} {row['pct_of_annualized_nii']:7.2f}%  [{row['pct_low']:7.2f}, {row['pct_high']:7.2f}]"
                     f"  ${row['delta_nii_musd']:9.0f}M{'   UNSTABLE' if row['sign_unstable'] else ''}")
    L.append("   Hike A robustness for +1 pp (% of NII): " + ", ".join(
        f"{b} {v:.2f}" for b, v in add_bank(sens_alt)[lambda d: d.shock_pp == 1].set_index("bank")["pct_of_annualized_nii"].sort_index().items()))
    L.append("\n5. REALIZED MARGIN CHANGE OVER EACH CYCLE (percentage points), PNC and peer mean")
    for cyc in A.CYCLES:
        sub = cmc[cmc["cycle"] == cyc]
        pn = sub[sub["cert"] == A.FOCAL].iloc[0]
        pe = sub[sub["cert"] != A.FOCAL]
        L.append(f"   {cyc:17s} FF {pn.d_fedfunds:+5.2f}  PNC margin {pn.d_margin:+6.3f} (yield {pn.d_asset_yield:+6.3f}, cost {pn.d_funding_cost:+6.3f})"
                 f"  peers {pe['d_margin'].mean():+6.3f} (min {pe['d_margin'].min():+6.3f}, max {pe['d_margin'].max():+6.3f})"
                 f"{'  [PNC endpoint flagged]' if pn.endpoint_flagged else ''}")
    L.append("\n6. EXPLORATORY (added after the first results were seen; see ANALYSIS_SPEC.md addendum)")
    L.append("   PNC minus peers, funding cost split into deposit interest and other interest (pp of earning assets)")
    L.append(fsplit.round(3).to_string(index=False))
    L.append("\n7. RESULTS THAT DEPEND ON A FLAGGED QUARTER (spec: such a result counts as failing, so it is listed, not hidden)")
    fl = add_bank(cb)[cb["endpoint_flagged"].to_numpy()]
    for _, row in fl.iterrows():
        L.append(f"   {row['cycle']:17s} {row['bank']:5s} {row['metric']:12s} beta {row['beta']:6.3f}  range {row['range_low']:6.3f} to {row['range_high']:6.3f}"
                 f"  (width {row['range_high'] - row['range_low']:.3f})")
    L.append("   Judgement (mine, not pre-specified): PNC Cut B asset yield (width 0.31) changes the answer; the others move by 0.02-0.17.")
    (out / "analysis_summary.txt").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))
    print(f"\nWrote {len(list(out.glob('*.csv')))} CSV files and analysis_summary.txt to {out}")


if __name__ == "__main__":
    main()
