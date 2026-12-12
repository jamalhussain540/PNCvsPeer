"""Tests for analysis.py using PLANTED answers. Run:  python3 tests/test_analysis.py

Fake banks are built so the right answer is known in advance (a chosen deposit beta, a chosen
unemployment effect on charge-offs). The analysis code has to recover those numbers, and has to
notice when the planted relationship changes. Everything here is synthetic and TEST ONLY.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import analysis as A

PASSED, FAILED = [], []


def check(name, cond, detail=""):
    (PASSED if cond else FAILED).append(name)
    print(("ok    " if cond else "FAIL  ") + name + (f"  [{detail}]" if detail and not cond else ""))


QS = pd.date_range("2009-12-31", "2026-09-30", freq="QE")


def synth_macro(plateau_end=True):
    """Fake Fed funds path with the same shape as the real one. With plateau_end=True the
    last cut ends in 2026Q1 and the rate then sits flat (like the real data), so the lagged
    pass-through has finished by the end of the Cut B window. plateau_end=False keeps cutting
    until the window ends, which is used to check the shortfall maths."""
    cut_end = "2026-03-31" if plateau_end else "2026-06-30"
    anchors = [("2009-12-31", 0.1), ("2015-12-31", 0.15), ("2019-03-31", 2.4), ("2019-06-30", 2.4),
               ("2020-06-30", 0.1),
               ("2022-03-31", 0.1), ("2023-12-31", 5.3), ("2024-06-30", 5.3), (cut_end, 3.6),
               ("2026-06-30", 3.6), ("2026-09-30", 3.7)]
    x = np.array([pd.Timestamp(a).toordinal() for a, _ in anchors], float)
    y = np.array([v for _, v in anchors])
    t = np.array([d.toordinal() for d in QS], float)
    ff = np.interp(t, x, y)
    ua = [("2009-12-31", 9.9), ("2015-12-31", 5.0), ("2019-12-31", 3.6), ("2020-06-30", 13.0),
          ("2021-12-31", 4.2), ("2023-12-31", 3.8), ("2026-09-30", 4.1)]
    ux = np.array([pd.Timestamp(a).toordinal() for a, _ in ua], float)
    uy = np.array([v for _, v in ua])
    un = np.interp(t, ux, uy)
    return pd.DataFrame({"qdate": QS, "fedfunds": ff, "unrate": un})


def synth_panel(macro, dep_beta=0.5, dep_beta_after=None, asset_beta=0.7, fund_beta=0.45,
                gamma=0.08, rho=0.6, seed=0, banks=(6384, 6548, 9846, 6672, 57957, 12368, 17534, 588, 6560)):
    """dep_beta: planted cumulative deposit beta (spread over 3 quarters: 50/30/20 percent).
    dep_beta_after: if given, the beta from 2022Q1 on (a planted break)."""
    rng = np.random.default_rng(seed)
    ff = macro.set_index("qdate")["fedfunds"]
    dff = ff.diff().fillna(0).to_numpy()
    un = macro["unrate"].to_numpy()
    w = np.array([0.5, 0.3, 0.2])
    rows = []
    for j, cert in enumerate(banks):
        bj = dep_beta + 0.02 * j
        dep = [0.3]
        ay = [3.5]
        fc = [0.5]
        nco = [0.5 + 0.05 * j]
        for i in range(1, len(QS)):
            b = bj if (dep_beta_after is None or QS[i] < pd.Timestamp("2022-01-01")) else dep_beta_after + 0.02 * j
            inc = sum(w[k] * b * dff[i - k] for k in range(3) if i - k >= 0)
            dep.append(dep[-1] + inc + rng.normal(0, 0.008))
            incA = sum(w[k] * (asset_beta + 0.01 * j) * dff[i - k] for k in range(3) if i - k >= 0)
            ay.append(ay[-1] + incA + rng.normal(0, 0.008))
            incF = sum(w[k] * (fund_beta + 0.01 * j) * dff[i - k] for k in range(3) if i - k >= 0)
            fc.append(fc[-1] + incF + rng.normal(0, 0.008))
            c = (1 - rho) * (0.3 + 0.05 * j) + rho * nco[-1] + gamma * un[i - 1] * (1 - rho) + rng.normal(0, 0.02)
            nco.append(c)
        d = pd.DataFrame({"cert": cert, "repdte": QS, "dep_cost": dep, "asset_yield": ay, "fund_cost": fc,
                          "nco_rate": nco})
        d["nim_q"] = d["asset_yield"] - d["fund_cost"]
        d["asset_qoq"] = 0.01
        d["ernast"] = 100_000_000.0 * (1 + 0.1 * j)
        d["nii_q"] = d["ernast"] * d["nim_q"] / 100 / 4
        d["nib_share"] = 25.0
        d["equity_ratio"] = 10.0
        rows.append(d)
    return pd.concat(rows, ignore_index=True)


def main():
    macro = synth_macro()

    # ---- flags ---------------------------------------------------------
    pan = synth_panel(macro)
    pan.loc[(pan.cert == 6548) & (pan.repdte == "2016-06-30"), "asset_qoq"] = 0.07
    pan.loc[(pan.cert == 9846) & (pan.repdte == "2017-03-31"), "fund_cost"] = -0.1
    p, m = A.prepare(pan, macro)
    check("flag: 7% asset jump flagged", bool(p[(p.cert == 6548) & (p.repdte == "2016-06-30")]["flag"].iloc[0]))
    check("flag: negative funding cost flagged", bool(p[(p.cert == 9846) & (p.repdte == "2017-03-31")]["flag"].iloc[0]))
    check("flag: normal rows not flagged", int(p["flag"].sum()) == 2, str(int(p["flag"].sum())))
    check("prepare drops 2009Q4", p["repdte"].min() == pd.Timestamp("2010-03-31"))

    # ---- margin gap identity and peer exclusion -------------------------
    pan = synth_panel(macro)
    pan.loc[(pan.cert == 6548) & (pan.repdte == "2016-06-30"), "asset_qoq"] = 0.30
    pan.loc[(pan.cert == 6548) & (pan.repdte == "2016-06-30"), "asset_yield"] = 99.0   # absurd, must be excluded
    pan.loc[(pan.cert == 6548) & (pan.repdte == "2016-06-30"), "nim_q"] = 98.0
    p, m = A.prepare(pan, macro)
    g = A.margin_gap(p)
    ident = (g["gap_nim_q"] - (g["gap_asset_yield"] - g["gap_fund_cost"])).abs().max()
    check("gap identity: gap_nim = gap_yield - gap_cost (max error < 1e-9)", ident < 1e-9, str(ident))
    row = g[g.repdte == "2016-06-30"].iloc[0]
    check("flagged peer row left out of peer mean", row["n_peers"] == 7 and row["peer_asset_yield"] < 20,
          f"n_peers={row['n_peers']} peer_yield={row['peer_asset_yield']}")
    by_hand = p[(p.repdte == "2016-12-31") & (p.cert != 6384)]["asset_yield"].mean()
    check("peer mean equals hand calculation", abs(g[g.repdte == "2016-12-31"]["peer_asset_yield"].iloc[0] - by_hand) < 1e-12)
    pan2 = pan.copy()
    pan2.loc[(pan2.cert != 6384) & (pan2.cert != 6548) & (pan2.cert != 9846) & (pan2.cert != 6672)
             & (pan2.repdte == "2018-03-31"), "asset_qoq"] = 0.5
    p2, _ = A.prepare(pan2, macro)
    g2 = A.margin_gap(p2)
    check("fewer than 5 clean peers -> gap left blank", pd.isna(g2[g2.repdte == "2018-03-31"]["gap_nim_q"].iloc[0]))
    rt = A.regime_table(g)
    check("regime table has 5 regimes", len(rt) == 5)
    check("regime quarters counted (near-zero regime = 23 quarters)", int(rt.iloc[0]["quarters_used"]) == 23,
          str(rt.iloc[0]["quarters_used"]))

    # ---- leave-one-peer-out: an odd peer widens the range ------------------
    pan = synth_panel(macro)
    odd = pan.copy()
    odd.loc[odd.cert == 588, "asset_yield"] += 2.0
    odd.loc[odd.cert == 588, "nim_q"] += 2.0
    po, _ = A.prepare(odd, macro)
    lo = A.regime_gap_leave_one_out(po)
    pn, _ = A.prepare(pan, macro)
    ln = A.regime_gap_leave_one_out(pn)
    check("leave-one-out: all-peer gap sits between the min and max",
          ((lo["gap_nim_all_peers"] >= lo["gap_nim_min_drop_one"] - 1e-12) &
           (lo["gap_nim_all_peers"] <= lo["gap_nim_max_drop_one"] + 1e-12)).all())
    w_odd = (lo["gap_nim_max_drop_one"] - lo["gap_nim_min_drop_one"]).mean()
    w_norm = (ln["gap_nim_max_drop_one"] - ln["gap_nim_min_drop_one"]).mean()
    check("leave-one-out: a peer 2 points off the pack widens the range a lot", w_odd > w_norm + 0.15,
          f"{w_odd:.3f} vs {w_norm:.3f}")

    # ---- exploratory funding split adds up exactly ---------------------------
    pan = synth_panel(macro)
    pan["avg_ern"] = pan["ernast"]
    pan["edep_q"] = pan["ernast"] * pan["dep_cost"] / 100 / 4 * 0.9      # deposit interest
    pan["eintexp_q"] = pan["ernast"] * pan["fund_cost"] / 100 / 4        # total interest expense
    p, m = A.prepare(pan, macro)
    fs = A.funding_split_regimes(p)
    check("funding split: gap_fund_cost = gap_deposit_interest + gap_other_interest",
          (fs["gap_fund_cost"] - fs["gap_deposit_interest"] - fs["gap_other_interest"]).abs().max() < 1e-9)
    check("funding split: 5 regimes with quarters", len(fs) == 5 and (fs["quarters_used"] > 0).all())
    cm = A.cycle_margin_change(A.cycle_betas(p, m))
    want = (A.cycle_betas(p, m).query("cycle=='Hike B' and cert==6384 and metric=='asset_yield'")["d_metric"].iloc[0]
            - A.cycle_betas(p, m).query("cycle=='Hike B' and cert==6384 and metric=='fund_cost'")["d_metric"].iloc[0])
    got = cm.query("cycle=='Hike B' and cert==6384")["d_margin"].iloc[0]
    nim_change = (p[(p.cert == 6384) & (p.repdte == "2024-06-30")]["nim_q"].iloc[0]
                  - p[(p.cert == 6384) & (p.repdte == "2022-03-31")]["nim_q"].iloc[0])
    check("cycle margin change = change in yield minus change in cost = change in margin",
          abs(got - want) < 1e-12 and abs(got - nim_change) < 1e-9, f"{got} {want} {nim_change}")

    # ---- endpoint-range version of the shock table -------------------------------
    rng = A.sensitivity_endpoint_range(p, m, "2026-09-30")
    base_tab = A.rate_sensitivity(p, A.cycle_betas(p, m), "2026-09-30").set_index(["cert", "shock_pp"])
    r2 = rng.set_index(["cert", "shock_pp"])
    same = (r2["delta_nii_musd"] - base_tab["delta_nii_musd"]).abs().max()
    check("endpoint range: base column equals the ordinary shock table", same < 1e-9, same)
    check("endpoint range: low <= base <= high everywhere",
          ((r2["delta_nii_musd_low"] <= r2["delta_nii_musd"] + 1e-9) & (r2["delta_nii_musd"] <= r2["delta_nii_musd_high"] + 1e-9)).all())
    # shock scales linearly, so +2 pp is exactly twice +1 pp inside each bank
    l1 = r2.xs(1, level="shock_pp")["delta_nii_musd_high"]; l2 = r2.xs(2, level="shock_pp")["delta_nii_musd_high"]
    check("endpoint range: +2 pp is twice +1 pp", ((l2 - 2 * l1).abs() < 1e-6).all())

    # ---- snapshot ranks --------------------------------------------------
    pan = synth_panel(macro)
    pan.loc[pan.repdte == "2026-09-30", "nim_q"] = np.where(pan.loc[pan.repdte == "2026-09-30", "cert"] == 6384, 9.0, 3.0)
    p, m = A.prepare(pan, macro)
    s = A.snapshot(p, "2026-09-30")
    r = s[s.metric == "Net interest margin %"].iloc[0]
    check("snapshot: highest margin ranks 1 of 9", r["rank_highest_is_1"] == 1 and r["banks_ranked"] == 9)

    # ---- cycle betas recover planted betas -------------------------------
    pan = synth_panel(macro, dep_beta=0.5, asset_beta=0.7, fund_beta=0.45)
    p, m = A.prepare(pan, macro)
    cb = A.cycle_betas(p, m)
    ok_all = True
    detail = []
    for j, cert in enumerate((6384, 6548, 9846, 6672, 57957, 12368, 17534, 588, 6560)):
        for cyc in ("Hike A", "Hike B", "Cut B"):
            for met, base in (("dep_cost", 0.5), ("asset_yield", 0.7), ("fund_cost", 0.45)):
                step = 0.02 if met == "dep_cost" else 0.01
                want = base + step * j
                got = cb[(cb.cycle == cyc) & (cb.cert == cert) & (cb.metric == met)]["beta"].iloc[0]
                if abs(got - want) > 0.08:
                    ok_all = False
                    detail.append((cyc, cert, met, round(got, 3), want))
    # tolerance 0.08 = random scatter (about 0.013 sd) plus the small known shortfall when a cycle has just ended
    check("cycle betas recover planted betas (all banks, cycles, metrics within 0.08)", ok_all, str(detail[:4]))
    row = cb[(cb.cycle == "Hike B") & (cb.cert == 6384) & (cb.metric == "dep_cost")].iloc[0]
    check("robustness range brackets the beta", row["range_low"] <= row["beta"] <= row["range_high"])
    check("cycle ff change matches the path (Hike B about +5.2)", abs(row["d_fedfunds"] - 5.2) < 0.15, str(row["d_fedfunds"]))

    # ---- cycle beta when the cycle is still moving: matches the hand-computed shortfall ----
    mm = synth_macro(plateau_end=False)
    pm = synth_panel(mm, dep_beta=0.5)
    pmm, mmm = A.prepare(pm, mm)
    cbm = A.cycle_betas(pmm, mmm)
    got = cbm[(cbm.cycle == "Cut B") & (cbm.cert == 6384) & (cbm.metric == "dep_cost")]["beta"].iloc[0]
    ffq = mm.set_index("qdate")["fedfunds"]
    dffq = ffq.diff()
    S, T = pd.Timestamp("2024-06-30"), pd.Timestamp("2026-06-30")
    cum = {0: 0.5, 1: 0.8}
    num = 0.0
    for s in dffq.index[(dffq.index > S) & (dffq.index <= T)]:
        lag = int(round((T - s).days / 91.3))
        num += dffq[s] * cum.get(lag, 1.0)
    expect = 0.5 * num / (ffq[T] - ffq[S])
    check("cycle beta in a cycle still moving equals the lag-shortfall maths (within 0.02)",
          abs(got - expect) < 0.02 and expect < 0.5 - 0.02, f"got {got:.3f} expected {expect:.3f}")

    # ---- lag regression: no break -> predicts well ------------------------
    per, pooled = A.lag_regression(p, m, "dep_cost")
    check("lag regression: 9 banks fitted", len(per) == 9)
    check("lag regression recovers cumulative beta (all within 0.06)",
          all(abs(r.cum_beta - (0.5 + 0.02 * i)) < 0.06 for i, r in enumerate(per.sort_values("cert", key=lambda s: s.map(
              {c: k for k, c in enumerate((6384, 6548, 9846, 6672, 57957, 12368, 17534, 588, 6560))})).itertuples())),
          str(per[["cert", "cum_beta"]].round(3).values.tolist()))
    check("no break: pooled out-of-sample R2 above 0.9", pooled["pooled_oos_r2"] > 0.9, str(pooled))
    check("no break: level path beats 'no change' baseline by a wide margin", (per["path_skill"] > 0.9).all(),
          str(per["path_skill"].round(3).tolist()))

    # ---- lag regression: planted break after 2022 -> score drops ----------
    panb = synth_panel(macro, dep_beta=0.5, dep_beta_after=1.0)
    pb, mb = A.prepare(panb, macro)
    perb, pooledb = A.lag_regression(pb, mb, "dep_cost")
    check("planted beta break lowers out-of-sample R2 by more than 0.2",
          pooledb["pooled_oos_r2"] < pooled["pooled_oos_r2"] - 0.2, f"{pooledb['pooled_oos_r2']:.3f} vs {pooled['pooled_oos_r2']:.3f}")
    check("planted beta break: model underpredicts the level path (path skill lower)",
          perb["path_skill"].mean() < per["path_skill"].mean() - 0.1)

    # ---- credit: planted unemployment effect is found ---------------------
    panc = synth_panel(macro, gamma=0.25, rho=0.6)
    pc, mc = A.prepare(panc, macro)
    co = A.credit_oos(pc, mc)
    a = co[(co.test_period.str.startswith("A")) & (co.model.str.startswith("M1"))].iloc[0]
    b = co[(co.test_period.str.startswith("B")) & (co.model.str.startswith("M1"))].iloc[0]
    check("planted unemployment effect: M1 beats persistence in pandemic test", a["skill_vs_M0"] > 0.3, str(a["skill_vs_M0"]))
    check("planted unemployment effect: coefficient has the right sign and size",
          0.05 < a["coef_unemployment"] < 0.3 and 0.4 < a["coef_persistence"] < 0.8,
          f"gamma={a['coef_unemployment']:.3f} rho={a['coef_persistence']:.3f}")
    check("M0 skill against itself is exactly 0", abs(co[co.model.str.startswith("M0")]["skill_vs_M0"]).max() < 1e-12)
    pann = synth_panel(macro, gamma=0.0, rho=0.6)
    pn, mn = A.prepare(pann, macro)
    con = A.credit_oos(pn, mn)
    bn = con[(con.test_period.str.startswith("B")) & (con.model.str.startswith("M1"))].iloc[0]
    an = con[(con.test_period.str.startswith("A")) & (con.model.str.startswith("M1"))].iloc[0]
    check("no unemployment effect planted: M1 adds nothing (skill below 0.05 in both tests)",
          bn["skill_vs_M0"] < 0.05 and an["skill_vs_M0"] < 0.05, f"{an['skill_vs_M0']:.3f} {bn['skill_vs_M0']:.3f}")

    # ---- sensitivity table is exactly the formula ------------------------
    pan = synth_panel(macro)
    p, m = A.prepare(pan, macro)
    cb = A.cycle_betas(p, m)
    sens = A.rate_sensitivity(p, cb, "2026-09-30")
    r = p[(p.repdte == "2026-09-30") & (p.cert == 6384)].iloc[0]
    bA = cb[(cb.cycle == "Hike B") & (cb.cert == 6384) & (cb.metric == "asset_yield")]["beta"].iloc[0]
    bF = cb[(cb.cycle == "Hike B") & (cb.cert == 6384) & (cb.metric == "fund_cost")]["beta"].iloc[0]
    want = r["ernast"] * (bA - bF) * 2 / 100 / 1000
    got = sens[(sens.cert == 6384) & (sens.shock_pp == 2)]["delta_nii_musd"].iloc[0]
    check("sensitivity +2pp equals earning assets x (asset beta - funding beta) x 2%", abs(got - want) < 1e-9, f"{got} vs {want}")
    cbd = cb[(cb.cycle == "Cut B") & (cb.cert == 6384)].set_index("metric")["beta"]
    want_d = r["ernast"] * (cbd["asset_yield"] - cbd["fund_cost"]) * (-3) / 100 / 1000
    got_d = sens[(sens.cert == 6384) & (sens.shock_pp == -3)]["delta_nii_musd"].iloc[0]
    check("down shock uses the Cut B betas", abs(got_d - want_d) < 1e-9, f"{got_d} vs {want_d}")
    check("sensitivity table has 6 shocks per bank", (sens.groupby("cert").size() == 6).all())
    pct = sens[(sens.cert == 6384) & (sens.shock_pp == 1)]["pct_of_annualized_nii"].iloc[0]
    want_pct = 100 * (r["ernast"] * (bA - bF) / 100) / (r["nii_q"] * 4)
    check("percent of annualized NII computed on NII x 4", abs(pct - want_pct) < 1e-9)

    print(f"\n{len(PASSED)} passed, {len(FAILED)} failed")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()
