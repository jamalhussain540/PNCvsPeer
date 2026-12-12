"""Analysis functions for PNC vs Peers. Every choice here follows ANALYSIS_SPEC.md,
which was written before any analysis was run.

Inputs
------
panel : DataFrame from results/panel_quarterly.csv (one row per bank per quarter).
macro : DataFrame from results/macro_quarterly.csv (one row per quarter).
All rates are in percent. All functions are pure (no files read or written).
"""
import numpy as np
import pandas as pd

FOCAL = 6384          # PNC Bank, N.A.
JUMP = 0.06           # asset move above 6% in a quarter = flagged
MIN_PEERS = 5
FIRST_QUARTER = pd.Timestamp("2010-03-31")

REGIMES = [
    ("2010Q1-2015Q3 near-zero rates", "2010-03-31", "2015-09-30"),
    ("2015Q4-2019Q2 hiking", "2015-12-31", "2019-06-30"),
    ("2019Q3-2021Q4 cuts and pandemic", "2019-09-30", "2021-12-31"),
    ("2022Q1-2024Q2 hiking", "2022-03-31", "2024-06-30"),
    ("2024Q3-2026Q3 cutting", "2024-09-30", "2026-09-30"),
]

CYCLES = {
    "Hike A": ("2015-12-31", "2019-06-30"),
    "Cut A (pandemic)": ("2019-06-30", "2020-09-30"),
    "Hike B": ("2022-03-31", "2024-06-30"),
    "Cut B": ("2024-06-30", "2026-06-30"),
}
BETA_METRICS = ("dep_cost", "asset_yield", "fund_cost")


def qshift(ts, k):
    """Move a quarter-end date by k quarters."""
    return pd.Timestamp(ts) + pd.offsets.QuarterEnd(k)


# --------------------------------------------------------------------------
# Preparation
# --------------------------------------------------------------------------
def prepare(panel, macro):
    """Add flags and the macro columns. Keeps rows from 2010Q1 on."""
    p = panel.copy()
    p["repdte"] = pd.to_datetime(p["repdte"])
    p = p[p["repdte"] >= FIRST_QUARTER].copy()
    p["flag_jump"] = (p["asset_qoq"].abs() > JUMP).fillna(False)
    p["flag_cost"] = ((p["fund_cost"] < 0) | (p["fund_cost"] > 8)).fillna(False)
    p["flag"] = p["flag_jump"] | p["flag_cost"]
    m = macro.copy()
    m["qdate"] = pd.to_datetime(m["qdate"])
    m = m.sort_values("qdate")
    m["dff"] = m["fedfunds"].diff()
    p = p.merge(m[["qdate", "fedfunds", "dff", "unrate"]], left_on="repdte",
                right_on="qdate", how="left").drop(columns="qdate")
    return p.sort_values(["cert", "repdte"]).reset_index(drop=True), m


# --------------------------------------------------------------------------
# 1. Margin decomposition
# --------------------------------------------------------------------------
GAP_METRICS = ["nim_q", "asset_yield", "fund_cost", "dep_cost"]


def margin_gap(p, focal=FOCAL, min_peers=MIN_PEERS):
    """Per quarter: focal bank vs the simple mean of the clean peers.
    gap_nim_q = gap_asset_yield - gap_fund_cost holds exactly."""
    need = ["nim_q", "asset_yield", "fund_cost"]
    peers = p[(p["cert"] != focal) & (~p["flag"])].dropna(subset=need)
    g = peers.groupby("repdte")
    out = pd.DataFrame({"n_peers": g.size()})
    for m in GAP_METRICS:
        out["peer_" + m] = g[m].mean()
    out["peer_median_nim_q"] = g["nim_q"].median()
    f = p[p["cert"] == focal].set_index("repdte")
    out = out.join(f[GAP_METRICS + ["flag"]].add_prefix("focal_").rename(
        columns={"focal_flag": "focal_flagged"}), how="left")
    for m in GAP_METRICS:
        out["gap_" + m] = out["focal_" + m] - out["peer_" + m]
    thin = out["n_peers"] < min_peers
    for m in GAP_METRICS:
        out.loc[thin, "gap_" + m] = np.nan
    return out.reset_index()


def regime_table(gap):
    """Average gap by regime, using quarters where PNC is not flagged."""
    rows = []
    ok = gap[(~gap["focal_flagged"].astype(bool)) & gap["gap_nim_q"].notna()]
    for name, s, e in REGIMES:
        r = ok[(ok["repdte"] >= s) & (ok["repdte"] <= e)]
        rows.append({
            "regime": name, "quarters_used": len(r),
            "pnc_nim": r["focal_nim_q"].mean(), "peer_nim": r["peer_nim_q"].mean(),
            "gap_nim": r["gap_nim_q"].mean(),
            "gap_asset_yield": r["gap_asset_yield"].mean(),
            "gap_fund_cost": r["gap_fund_cost"].mean(),
            "gap_dep_cost": r["gap_dep_cost"].mean(),
        })
    return pd.DataFrame(rows)


def regime_gap_leave_one_out(p, focal=FOCAL):
    """Recompute the regime gaps dropping each peer in turn. Returns, per regime, the full-peer-group
    gap and the lowest and highest gap seen when one peer is removed."""
    full = regime_table(margin_gap(p, focal)).set_index("regime")
    peers = sorted(c for c in p["cert"].unique() if c != focal)
    parts = []
    for drop in peers:
        rt = regime_table(margin_gap(p[p["cert"] != drop], focal))
        rt["dropped_peer"] = drop
        parts.append(rt)
    allr = pd.concat(parts)
    out = []
    for name, g in allr.groupby("regime", sort=False):
        row = {"regime": name}
        for col in ("gap_nim", "gap_asset_yield", "gap_fund_cost"):
            row[col + "_all_peers"] = full.loc[name, col]
            row[col + "_min_drop_one"] = g[col].min()
            row[col + "_max_drop_one"] = g[col].max()
        out.append(row)
    return pd.DataFrame(out)


def funding_split_regimes(p, focal=FOCAL, min_peers=MIN_PEERS):
    """EXPLORATORY (added after the first results were seen; see ANALYSIS_SPEC.md addendum).
    Splits funding cost into interest paid on deposits and interest paid on everything else
    (borrowings), both per dollar of average earning assets, and gives PNC minus peer average by regime.
    gap_fund_cost = gap_deposit_interest + gap_other_interest holds exactly."""
    q = p.copy()
    q["dep_int_ea"] = q["edep_q"] * 4 / q["avg_ern"] * 100
    q["oth_int_ea"] = (q["eintexp_q"] - q["edep_q"]) * 4 / q["avg_ern"] * 100
    need = ["fund_cost", "dep_int_ea", "oth_int_ea"]
    q = q.dropna(subset=need)
    peers = q[(q["cert"] != focal) & (~q["flag"])]
    g = peers.groupby("repdte")
    peer = pd.DataFrame({"n_peers": g.size(), **{"peer_" + c: g[c].mean() for c in need}})
    f = q[(q["cert"] == focal) & (~q["flag"])].set_index("repdte")[need].add_prefix("pnc_")
    d = f.join(peer, how="inner")
    d = d[d["n_peers"] >= min_peers]
    for c in need:
        d["gap_" + c] = d["pnc_" + c] - d["peer_" + c]
    rows = []
    for name, s, e in REGIMES:
        r = d[(d.index >= s) & (d.index <= e)]
        rows.append({"regime": name, "quarters_used": len(r),
                     "gap_fund_cost": r["gap_fund_cost"].mean(),
                     "gap_deposit_interest": r["gap_dep_int_ea"].mean(),
                     "gap_other_interest": r["gap_oth_int_ea"].mean()})
    return pd.DataFrame(rows)


SNAP = [("nim_q", "Net interest margin %"), ("asset_yield", "Asset yield %"),
        ("fund_cost", "Funding cost %"), ("dep_cost", "Deposit cost %"),
        ("nco_rate", "Net charge-off rate %"), ("nib_share", "Non-interest-bearing deposits % of domestic"),
        ("equity_ratio", "Equity / assets %")]


def snapshot(p, date, focal=FOCAL):
    d = p[(p["repdte"] == pd.Timestamp(date)) & (~p["flag"])]
    rows = []
    for col, label in SNAP:
        v = d[["cert", col]].dropna()
        if focal not in set(v["cert"]):
            continue
        rank = int(v[col].rank(ascending=False, method="min")[v["cert"] == focal].iloc[0])
        rows.append({"metric": label, "pnc": float(v.loc[v["cert"] == focal, col].iloc[0]),
                     "peer_mean": float(v.loc[v["cert"] != focal, col].mean()),
                     "peer_min": float(v.loc[v["cert"] != focal, col].min()),
                     "peer_max": float(v.loc[v["cert"] != focal, col].max()),
                     "rank_highest_is_1": rank, "banks_ranked": len(v)})
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------
# 2. Rate betas
# --------------------------------------------------------------------------
def cycle_betas(p, macro, cycles=CYCLES, metrics=BETA_METRICS):
    ff = macro.set_index("qdate")["fedfunds"]
    rows = []
    for name, (s, e) in cycles.items():
        s, e = pd.Timestamp(s), pd.Timestamp(e)
        for cert, g in p.groupby("cert"):
            g = g.set_index("repdte")
            if s not in g.index or e not in g.index:
                continue
            in_win = g[(g.index > s) & (g.index <= e)]
            for m in metrics:
                def beta(end):
                    if end not in g.index or end not in ff.index or s not in ff.index:
                        return np.nan
                    dff = ff[end] - ff[s]
                    return (g.loc[end, m] - g.loc[s, m]) / dff if abs(dff) > 1e-9 else np.nan
                b = beta(e)
                alts = [beta(qshift(e, -1)), beta(qshift(e, 1))]
                allb = [x for x in [b] + alts if pd.notna(x)]
                rows.append({
                    "cycle": name, "cert": cert, "metric": m, "beta": b,
                    "range_low": min(allb) if allb else np.nan,
                    "range_high": max(allb) if allb else np.nan,
                    "d_fedfunds": ff[e] - ff[s],
                    "d_metric": g.loc[e, m] - g.loc[s, m],
                    "endpoint_flagged": bool(g.loc[s, "flag"] or g.loc[e, "flag"]),
                    "flagged_quarters_in_window": int(in_win["flag"].sum()),
                })
    return pd.DataFrame(rows)


def lag_regression(p, macro, metric, train_end="2021-12-31", test_start="2022-03-31",
                   test_end="2026-09-30", lags=2):
    """One regression per bank. Returns (per-bank DataFrame, pooled dict)."""
    m = macro.sort_values("qdate").set_index("qdate")
    dff_full = m["fedfunds"].diff()
    train_end, test_start, test_end = map(pd.Timestamp, (train_end, test_start, test_end))
    rows, sse_m_all, sse_b_all = [], 0.0, 0.0
    for cert, g in p.groupby("cert"):
        g = g.set_index("repdte").sort_index()
        idx = pd.date_range(g.index.min(), g.index.max(), freq="QE")
        g = g.reindex(idx)
        y = g[metric]
        fl = g["flag"].fillna(True).astype(bool)
        dy = y.diff()
        ok_row = (~fl) & (~fl.shift(1, fill_value=True)) & dy.notna()
        X = pd.DataFrame({"const": 1.0}, index=idx)
        for k in range(lags + 1):
            X[f"dff_l{k}"] = dff_full.reindex(idx).shift(k) if k else dff_full.reindex(idx)
        ok_row &= X.notna().all(axis=1)
        tr = ok_row & (idx >= FIRST_QUARTER) & (idx <= train_end)
        te = ok_row & (idx >= test_start) & (idx <= test_end)
        if tr.sum() < 20 or te.sum() < 5:
            continue
        coef, *_ = np.linalg.lstsq(X[tr].to_numpy(float), dy[tr].to_numpy(float), rcond=None)
        base = dy[tr].mean()
        pred = X[te].to_numpy(float) @ coef
        act = dy[te].to_numpy(float)
        sse_m = float(((act - pred) ** 2).sum())
        sse_b = float(((act - base) ** 2).sum())
        # level path from the last training quarter, all test quarters
        path_idx = (idx > train_end) & (idx <= test_end)
        pr_all = X[path_idx].fillna(0).to_numpy(float) @ coef
        level0 = y[idx <= train_end].dropna().iloc[-1]
        path = level0 + np.cumsum(pr_all)
        act_lvl = y[path_idx]
        keep = (~fl[path_idx]) & act_lvl.notna()
        err_m = (act_lvl[keep].to_numpy() - path[keep.to_numpy()])
        err_b = (act_lvl[keep].to_numpy() - level0)
        rm, rb = float(np.sqrt((err_m ** 2).mean())), float(np.sqrt((err_b ** 2).mean()))
        sse_m_all += sse_m
        sse_b_all += sse_b
        rows.append({
            "cert": cert, "metric": metric, "n_train": int(tr.sum()), "n_test": int(te.sum()),
            "cum_beta": float(coef[1:].sum()), "b0": coef[1], "b1": coef[2], "b2": coef[3] if lags >= 2 else np.nan,
            "oos_r2": 1 - sse_m / sse_b if sse_b > 0 else np.nan,
            "path_rmse_model": rm, "path_rmse_naive": rb,
            "path_skill": 1 - (rm ** 2) / (rb ** 2) if rb > 0 else np.nan,
        })
    pooled = {"metric": metric,
              "pooled_oos_r2": 1 - sse_m_all / sse_b_all if sse_b_all > 0 else np.nan,
              "banks": len(rows)}
    return pd.DataFrame(rows), pooled


# --------------------------------------------------------------------------
# 3. Charge-offs vs unemployment
# --------------------------------------------------------------------------
def credit_oos(p, macro, train=("2010-03-31", "2019-12-31"),
               tests=(("A pandemic 2020Q1-2021Q4", "2020-03-31", "2021-12-31"),
                      ("B 2022Q1-2026Q3", "2022-03-31", "2026-09-30"))):
    m = macro.sort_values("qdate").set_index("qdate")
    un = m["unrate"]
    rows = []
    for cert, g in p.groupby("cert"):
        g = g.set_index("repdte").sort_index()
        idx = pd.date_range(g.index.min(), g.index.max(), freq="QE")
        g = g.reindex(idx)
        fl = g["flag"].fillna(True).astype(bool)
        d = pd.DataFrame({"cert": cert, "y": g["nco_rate"], "y1": g["nco_rate"].shift(1)}, index=idx)
        u = un.reindex(idx)
        d["u1"] = u.shift(1)
        d["du1"] = u.shift(1) - u.shift(5)
        d["ok"] = (~fl) & (~fl.shift(1, fill_value=True))
        rows.append(d)
    d = pd.concat(rows)
    d.index.name = "repdte"
    d = d[d["ok"]].dropna(subset=["y", "y1", "u1", "du1"]).reset_index()
    certs = sorted(d["cert"].unique())

    def design(df, extra):
        cols = [(df["cert"] == c).astype(float).to_numpy() for c in certs]
        cols.append(df["y1"].to_numpy(float))
        for e in extra:
            cols.append(df[e].to_numpy(float))
        return np.column_stack(cols)

    t0, t1 = map(pd.Timestamp, train)
    tr = d[(d["repdte"] >= t0) & (d["repdte"] <= t1)]
    models = {"M0 persistence": [], "M1 + unemployment level": ["u1"], "M2 + 4q change in unemployment": ["du1"]}
    fits = {}
    for name, extra in models.items():
        coef, *_ = np.linalg.lstsq(design(tr, extra), tr["y"].to_numpy(float), rcond=None)
        fits[name] = (coef, extra)
    out = []
    for tname, s, e in tests:
        te = d[(d["repdte"] >= pd.Timestamp(s)) & (d["repdte"] <= pd.Timestamp(e))]
        if len(te) == 0:
            continue
        sse = {}
        for name, (coef, extra) in fits.items():
            pred = design(te, extra) @ coef
            sse[name] = float(((te["y"].to_numpy(float) - pred) ** 2).sum())
        for name, (coef, extra) in fits.items():
            out.append({
                "test_period": tname, "model": name, "n_train": len(tr), "n_test": len(te),
                "rmse": float(np.sqrt(sse[name] / len(te))),
                "skill_vs_M0": 1 - sse[name] / sse["M0 persistence"],
                "coef_persistence": float(coef[len(certs)]),
                "coef_unemployment": float(coef[len(certs) + 1]) if extra else np.nan,
            })
    return pd.DataFrame(out)


# --------------------------------------------------------------------------
# 4. Rate-shock table
# --------------------------------------------------------------------------
def rate_sensitivity(p, betas, date, up_cycle="Hike B", down_cycle="Cut B",
                     shocks=(1, 2, 3)):
    """Annual change in net interest income for a sustained parallel shock:
    earning assets x (asset beta - funding beta) x shock. $ millions."""
    d = p[p["repdte"] == pd.Timestamp(date)]
    rows = []
    for _, r in d.iterrows():
        cert = r["cert"]
        ea = r["ernast"]                       # thousands of dollars
        nii_ann = r["nii_q"] * 4               # thousands of dollars
        for sign, cyc in ((1, up_cycle), (-1, down_cycle)):
            b = betas[(betas["cycle"] == cyc) & (betas["cert"] == cert)].set_index("metric")["beta"]
            if not {"asset_yield", "fund_cost"} <= set(b.index) or b[["asset_yield", "fund_cost"]].isna().any():
                continue
            net = b["asset_yield"] - b["fund_cost"]
            for s in shocks:
                shock = sign * s
                delta = ea * net * shock / 100.0          # thousands of dollars per year
                rows.append({
                    "cert": cert, "shock_pp": shock, "cycle_betas_from": cyc,
                    "asset_beta": b["asset_yield"], "funding_beta": b["fund_cost"],
                    "delta_nii_musd": delta / 1000.0,
                    "pct_of_annualized_nii": 100.0 * delta / nii_ann if nii_ann else np.nan,
                })
    return pd.DataFrame(rows)


def cycle_margin_change(cb):
    """Realized change in margin (pp) over each cycle window per bank:
    change in asset yield minus change in funding cost (exact identity)."""
    a = cb[cb["metric"] == "asset_yield"].set_index(["cycle", "cert"])
    f = cb[cb["metric"] == "fund_cost"].set_index(["cycle", "cert"])
    out = pd.DataFrame({
        "d_fedfunds": a["d_fedfunds"],
        "d_asset_yield": a["d_metric"],
        "d_funding_cost": f["d_metric"],
    })
    out["d_margin"] = out["d_asset_yield"] - out["d_funding_cost"]
    out["endpoint_flagged"] = a["endpoint_flagged"] | f["endpoint_flagged"]
    return out.reset_index()


def sensitivity_endpoint_range(p, macro, date, shocks=(1, 2, 3)):
    """Spec robustness rule applied to the shock table: rerun it with every cycle's end quarter moved one
    quarter earlier and one later. Returns, per bank and shock, the base change in NII (in $ millions and
    as % of annualized NII) with the lowest and highest value across the three versions.
    `sign_unstable` is True when the three versions disagree on whether NII rises or falls."""
    variants = []
    for k in (-1, 0, 1):
        cyc = {n: (s, qshift(pd.Timestamp(e), k)) for n, (s, e) in CYCLES.items()}
        cb = cycle_betas(p, macro, cycles=cyc, metrics=("asset_yield", "fund_cost"))
        sens = rate_sensitivity(p, cb, date, shocks=shocks)
        sens["end_shift"] = k
        variants.append(sens)
    v = pd.concat(variants, ignore_index=True)
    keys = ["cert", "shock_pp", "cycle_betas_from"]
    base = v[v["end_shift"] == 0].set_index(keys)
    g = v.groupby(keys)
    out = pd.DataFrame({
        "delta_nii_musd": base["delta_nii_musd"],
        "delta_nii_musd_low": g["delta_nii_musd"].min(),
        "delta_nii_musd_high": g["delta_nii_musd"].max(),
        "pct_of_annualized_nii": base["pct_of_annualized_nii"],
        "pct_low": g["pct_of_annualized_nii"].min(),
        "pct_high": g["pct_of_annualized_nii"].max(),
        "n_versions": g.size(),
    }).dropna(subset=["delta_nii_musd"])
    out["sign_unstable"] = (out["delta_nii_musd_low"] < 0) & (out["delta_nii_musd_high"] > 0)
    return out.reset_index()
