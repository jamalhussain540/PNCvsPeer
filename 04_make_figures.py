"""Step 4: draw the figures from the CSVs written by 03_run_analysis.py.

Usage:
    python 04_make_figures.py
    python 04_make_figures.py --analysis results/analysis --out results/figures

Needs matplotlib (pip install matplotlib). Colors: PNC = blue, everything else gray, a second hue (orange)
only where a chart has two parts. Hollow markers = the result depends on a flagged quarter.
"""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

BLUE, ORANGE = "#257de0", "#f47230"
INK, INK2 = "#191919", "#666666"
GRID, GRAY_MID, GRAY_LIGHT = "#e6e6e6", "#9c9c9c", "#d9d9d9"

plt.rcParams.update({
    "figure.facecolor": "white", "axes.facecolor": "white", "savefig.facecolor": "white",
    "font.family": "DejaVu Sans", "font.size": 10, "text.color": INK,
    "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
    "axes.titlelocation": "left", "axes.titlesize": 12, "axes.titleweight": "bold", "axes.titlepad": 12,
})


def tidy(ax, xgrid=False):
    ax.grid(axis="x", visible=xgrid)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.tick_params(length=0)


def save(fig, path, note=None):
    fig.tight_layout(rect=(0, 0, 1, 0.95 if fig._suptitle is not None else 1))
    if note:
        fig.text(0.0, -0.03, note, fontsize=8, color=INK2, ha="left", va="top")
    fig.savefig(path, dpi=160, bbox_inches="tight", pad_inches=0.25)
    plt.close(fig)
    print("wrote", path)


# ---------------------------------------------------------------- 1. margin over time
def fig_margin(panel, regimes, out):
    d = panel.copy()
    clean = d[~d["flag"]]
    peers = clean[~clean["is_pnc"]].groupby("repdte")["nim_q"].agg(["mean", "min", "max", "count"])
    peers = peers[peers["count"] >= 5]
    pnc = d[d["is_pnc"]].set_index("repdte").sort_index()
    fig, ax = plt.subplots(figsize=(9.5, 4.8))
    ax.fill_between(peers.index, peers["min"], peers["max"], color=GRAY_LIGHT, alpha=0.6, lw=0, label="Peer range (lowest to highest of 8)")
    ax.plot(peers.index, peers["mean"], color=GRAY_MID, lw=2, label="Peer average")
    ax.plot(pnc.index, pnc["nim_q"], color=BLUE, lw=2, label="PNC")
    fl = pnc[pnc["flag"]]
    ax.scatter(fl.index, fl["nim_q"], s=42, facecolors="white", edgecolors=BLUE, linewidths=1.6, zorder=5,
               label="PNC quarter flagged (assets jumped >6%)")
    ax.set_ylabel("Net interest margin, % (annualized)")
    ax.set_title("PNC's margin vs eight peers, 2010 to 2026", loc="left")
    ax.set_ylim(2.1, 5.25)
    ax.legend(frameon=False, loc="upper right", fontsize=9, ncol=2)
    tidy(ax)
    save(fig, out / "fig1_margin_vs_peers.png",
         "Source: FDIC call reports (bank-level), own calculation. Peer average excludes flagged quarters; shown only when 5+ peers are clean.")


# ---------------------------------------------------------------- 2. gap decomposition by regime
def fig_gap(regimes, loo, out):
    r = regimes.copy()
    r["earns"] = r["gap_asset_yield"]
    r["pays"] = -r["gap_fund_cost"]
    labels = [x.replace(" ", "\n", 1) for x in r["regime"]]
    labels = [l.replace("cuts and pandemic", "cuts &\npandemic") for l in labels]
    labels = [f"{l}\nnet {n:+.2f}" for l, n in zip(labels, r["gap_nim"])]
    x = np.arange(len(r))
    w = 0.32
    fig, ax = plt.subplots(figsize=(9.5, 4.8))
    ax.axhline(0, color=INK2, lw=1)
    ax.bar(x - w / 2 - 0.01, r["earns"], w, color=BLUE, label="Earns on assets (PNC yield minus peers)")
    ax.bar(x + w / 2 + 0.01, r["pays"], w, color=ORANGE, label="Pays for funding (peers' cost minus PNC's)")
    lo = loo.set_index("regime")
    for i, row in r.iterrows():
        net = row["gap_nim"]
        ax.scatter([i], [net], s=70, color=INK, zorder=6)
        a, b = lo.loc[row["regime"], ["gap_nim_min_drop_one", "gap_nim_max_drop_one"]]
        ax.plot([i, i], [a, b], color=INK, lw=1.5, zorder=5)
        for xv, val in ((i - w / 2 - 0.01, row["earns"]), (i + w / 2 + 0.01, row["pays"])):
            ax.annotate(f"{val:+.2f}", (xv, val), textcoords="offset points", xytext=(0, 4 if val >= 0 else -11),
                        ha="center", fontsize=8, color=INK2)
    ax.set_xticks(x, labels, fontsize=9)
    ax.set_ylabel("Percentage points vs peer average\n(above 0 = helps PNC's margin)")
    ax.set_title("Where PNC's margin gap comes from, by rate regime", loc="left")
    ax.set_ylim(-0.6, 0.42)
    ax.legend(frameon=False, fontsize=9, loc="upper right", ncol=1)
    tidy(ax)
    save(fig, out / "fig2_margin_gap_by_regime.png",
         "Black dot = net margin gap (PNC minus peers), also printed under each regime; black line = range when each peer is left out in turn. Blue + orange = black dot, exactly.")


# ---------------------------------------------------------------- 3. cycle betas
def fig_betas(cb, out):
    cycles = ["Hike A", "Cut A (pandemic)", "Hike B", "Cut B"]
    titles = {"dep_cost": "Deposit cost", "asset_yield": "Asset yield", "fund_cost": "Funding cost"}
    fig, axes = plt.subplots(1, 3, figsize=(11.5, 4.4), sharey=True)
    for ax, met in zip(axes, titles):
        for i, cyc in enumerate(cycles):
            s = cb[(cb["cycle"] == cyc) & (cb["metric"] == met)]
            pe, pn = s[s["bank"] != "PNC"], s[s["bank"] == "PNC"].iloc[0]
            ax.plot([pe["beta"].min(), pe["beta"].max()], [i, i], color=GRAY_LIGHT, lw=7, solid_capstyle="round", zorder=2)
            ax.plot([pe["beta"].mean()] * 2, [i - 0.2, i + 0.2], color=GRAY_MID, lw=2, zorder=3)
            ax.plot([pn["range_low"], pn["range_high"]], [i, i], color=BLUE, lw=1.2, zorder=3)
            hollow = bool(pn["endpoint_flagged"])
            ax.scatter([pn["beta"]], [i], s=75, zorder=6, edgecolors=BLUE, linewidths=1.8,
                       facecolors="white" if hollow else BLUE)
        ax.axvline(0, color=INK2, lw=0.8)
        ax.set_yticks(range(len(cycles)), cycles)
        ax.invert_yaxis()
        ax.set_title(titles[met], fontsize=11)
        ax.set_xlabel("Beta (pass-through)")
        tidy(ax, xgrid=True)
        ax.grid(axis="y", visible=False)
    fig.suptitle("How much of each Fed move reached PNC vs its peers, by rate cycle", x=0.01, ha="left", fontsize=12, fontweight="bold")
    handles = [plt.Line2D([], [], color=GRAY_LIGHT, lw=7, label="Peers, lowest to highest"),
               plt.Line2D([], [], color=GRAY_MID, lw=2, label="Peer average"),
               plt.Line2D([], [], marker="o", color=BLUE, lw=0, markersize=8, label="PNC"),
               plt.Line2D([], [], marker="o", mfc="white", mec=BLUE, mew=1.8, color=BLUE, lw=0, markersize=8,
                          label="PNC, end quarter flagged (thin line = range if end moves a quarter)")]
    fig.legend(handles=handles, frameon=False, fontsize=8.5, loc="lower center", ncol=4, bbox_to_anchor=(0.5, -0.1))
    save(fig, out / "fig3_cycle_betas.png", None)


# ---------------------------------------------------------------- 4. credit models
def fig_credit(credit, out):
    c = credit[credit["model"] != "M0 persistence"].copy()
    tests = list(dict.fromkeys(c["test_period"]))
    models = list(dict.fromkeys(c["model"]))
    colors = [BLUE, ORANGE]
    clip = -0.4
    fig, ax = plt.subplots(figsize=(9, 4.4))
    w = 0.34
    for j, mod in enumerate(models):
        for i, t in enumerate(tests):
            v = float(c[(c["test_period"] == t) & (c["model"] == mod)]["skill_vs_M0"].iloc[0])
            xpos = i + (j - 0.5) * (w + 0.02)
            shown = max(v, clip)
            ax.bar(xpos, shown, w, color=colors[j], label=mod if i == 0 else None)
            txt = f"{v:+.2f}" + (" (off scale)" if v < clip else "")
            ax.annotate(txt, (xpos, shown), textcoords="offset points", xytext=(0, -12), ha="center", fontsize=9, color=INK)
    ax.axhline(0, color=INK, lw=1.2)
    ax.set_ylim(clip - 0.08, 0.12)
    ax.set_xticks(range(len(tests)), [t.replace(" ", "\n", 1) for t in tests])
    ax.set_ylabel("Skill vs last quarter's charge-offs\n(above 0 = unemployment helps)")
    ax.set_title("Unemployment does not beat 'same as last quarter' for charge-offs", loc="left")
    ax.legend(frameon=False, fontsize=9, loc="lower right")
    ax.text(0.01, 0.93, "Nothing above zero: no help in either test period", transform=ax.transAxes, fontsize=9, color=INK2)
    tidy(ax)
    save(fig, out / "fig4_chargeoff_models.png",
         "Fit on 2010 to 2019, tested on periods the models never saw. Skill = 1 minus (error of model / error of last-quarter baseline).")


# ---------------------------------------------------------------- 5. rate shock
def fig_shock(rng, out):
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.6), sharey=False)
    spec = [(1, "Fed funds +1 pp (2022-24 hiking betas)"),
            (-1, "Fed funds -1 pp (2024-26 cutting betas)")]
    for ax, (shock, title) in zip(axes, spec):
        s = rng[rng["shock_pp"] == shock].sort_values("pct_of_annualized_nii").reset_index(drop=True)
        for i, row in s.iterrows():
            pnc = row["bank"] == "PNC"
            col = BLUE if pnc else GRAY_MID
            ax.plot([row["pct_low"], row["pct_high"]], [i, i], color=col, lw=2.2 if pnc else 1.6, zorder=3)
            ax.scatter([row["pct_of_annualized_nii"]], [i], s=70 if pnc else 40, color=col, zorder=5,
                       facecolors="white" if (pnc and shock < 0) else col, edgecolors=col, linewidths=1.8)
        ax.axvline(0, color=INK2, lw=0.9)
        ax.set_yticks(range(len(s)), s["bank"])
        for lab, (_, row) in zip(ax.get_yticklabels(), s.iterrows()):
            if row["bank"] == "PNC":
                lab.set_color(BLUE)
                lab.set_fontweight("bold")
        ax.set_title(title, fontsize=10, loc="left")
        ax.set_xlabel("Change in annual net interest income, % of current level")
        tidy(ax, xgrid=True)
        ax.grid(axis="y", visible=False)
    fig.suptitle("What the last cycle's pass-through implies for net interest income (history, not a forecast)",
                 x=0.01, ha="left", fontsize=12, fontweight="bold")
    axes[1].text(0.98, 0.36, "PNC hollow: result rests on a\nflagged quarter. Read the whole line,\nnot the dot.", transform=axes[1].transAxes,
                 fontsize=8.5, color=INK2, ha="right", va="bottom")
    save(fig, out / "fig5_rate_shock.png",
         "Line = lowest to highest result when each cycle's end quarter moves one quarter earlier or later. In the cutting cycle asset yields fell less than funding costs (likely old fixed-rate assets repricing up; not tested): not a forecast.")


# ---------------------------------------------------------------- 6. exploratory funding split
def fig_funding(fs, out):
    labels = [x.replace(" ", "\n", 1).replace("cuts and pandemic", "cuts &\npandemic") for x in fs["regime"]]
    x = np.arange(len(fs))
    w = 0.34
    fig, ax = plt.subplots(figsize=(9.5, 4.6))
    ax.axhline(0, color=INK2, lw=1)
    ax.bar(x - w / 2 - 0.01, fs["gap_deposit_interest"], w, color=BLUE, label="Interest paid on deposits")
    ax.bar(x + w / 2 + 0.01, fs["gap_other_interest"], w, color=ORANGE, label="Interest paid on everything else (borrowings etc.)")
    for xv, vals in ((x - w / 2 - 0.01, fs["gap_deposit_interest"]), (x + w / 2 + 0.01, fs["gap_other_interest"])):
        for xx, v in zip(xv, vals):
            ax.annotate(f"{v:+.2f}", (xx, v), textcoords="offset points", xytext=(0, 4 if v >= 0 else -11), ha="center", fontsize=8.5, color=INK2)
    ax.set_xticks(x, labels, fontsize=9)
    ax.set_ylabel("PNC minus peers, pp of earning assets\n(above 0 = PNC pays more)")
    ax.set_title("EXPLORATORY: where PNC's funding-cost gap vs peers sits", loc="left")
    ax.legend(frameon=False, fontsize=9, loc="upper left")
    tidy(ax)
    save(fig, out / "fig6_funding_split_EXPLORATORY.png",
         "Added after the main results were seen, so treat as a lead to check, not a finding. Mixes price and amount: cannot tell 'pays a higher rate' from 'uses more of it'.")


def main():
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser()
    ap.add_argument("--analysis", default=str(here / "results" / "analysis"))
    ap.add_argument("--out", default=str(here / "results" / "figures"))
    a = ap.parse_args()
    d, out = Path(a.analysis), Path(a.out)
    if not (d / "dashboard_panel.csv").exists():
        raise SystemExit(f"Cannot find {d / 'dashboard_panel.csv'}\nRun step 03 first:  python 03_run_analysis.py  (from the project folder).")
    out.mkdir(parents=True, exist_ok=True)
    panel = pd.read_csv(d / "dashboard_panel.csv", parse_dates=["repdte"])
    fig_margin(panel, None, out)
    fig_gap(pd.read_csv(d / "regime_table.csv"), pd.read_csv(d / "regime_gap_leave_one_peer_out.csv"), out)
    fig_betas(pd.read_csv(d / "cycle_betas.csv"), out)
    fig_credit(pd.read_csv(d / "credit_out_of_sample.csv"), out)
    fig_shock(pd.read_csv(d / "rate_sensitivity_endpoint_range.csv"), out)
    fig_funding(pd.read_csv(d / "funding_split_regimes_EXPLORATORY.csv"), out)


if __name__ == "__main__":
    main()
