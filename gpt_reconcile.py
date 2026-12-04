"""Reconcile our rebuild with ChatGPT's reproduction bundle, then test the
re-entry rule it disclosed afterwards.

The bundle (SET100_Adaptive_Reproduction_1p38.zip) adds a rule the report did
not mention: after an entry, the pair may only enter again once it has been
seen flat at a close with |z| <= 1 ("re-arm").  Its price panels and SET100
rosters are identical to ours; its sector labels differ for MINT (2022H2,
2023H1), NEX (2023H1) and SABUY (2023H1, 2023H2), and it drops BANPU in 2026Q3.

Steps
  1. Four runs: our / report sector set-up x without / with re-arm, against
     the expected trades and pairs in the bundle.
  2. Is the re-arm rule robust?  Re-arm level 0.5 / 1.0 / 1.5 / none, the
     neighbourhood grid (z-band window x entry x reversion cut-off) with
     re-arm 1.0, random-pair placebo, and learning (2022-24) vs test (2025-26).

Writes cointegration_output/rc_<date>.xlsx and rc_*.png.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import matplotlib.ticker as mticker

import gpt_replica as g
import quarterly_pipeline as qp
import basket_deepdive as dd
import cointegration_set100 as base

OUT_DIR = base.OUT_DIR
BUNDLE = OUT_DIR / "gpt_bundle"
EXP_TRADES = pd.read_csv(BUNDLE / "trades.csv", parse_dates=["signal", "entry", "exitSignal", "exit"])
EXP_PAIRS = pd.read_csv(BUNDLE / "pairs.csv")
EXP_NAV = pd.read_csv(BUNDLE / "nav.csv", parse_dates=["date"])


def qlabel(q):
    return f"{q.year}Q{q.quarter}"


def summary(name, run, picker=g.select):
    r, counts, names, qret = g.portfolio(run, picker)
    st = g.stats(r)
    ch = {qlabel(q): picker(res) for q, _, _, _, res in run}
    deals = [(qlabel(q), x["pair"], g.IDX[e], g.IDX[xx], net)
             for q, _, _, _, res in run for x in picker(res) for e, xx, net, _ in x["deals"]]
    ours_pairs = {(k, x["pair"]) for k, v in ch.items() for x in v}
    exp_pairs = set(zip(EXP_PAIRS.quarter, EXP_PAIRS.pair))
    ours_tr = {(p, e) for _, p, e, _, _ in deals}
    exp_tr = set(zip(EXP_TRADES.pair, EXP_TRADES.entry))
    q3 = qret[[qlabel(q) for q in g.QUARTERS].index("2025Q3")]
    return {"run": name, **st, "deals": len(deals), "q3_2025": q3,
            "pairs_matching_bundle": len(ours_pairs & exp_pairs), "pairs_ours": len(ours_pairs),
            "pairs_bundle": len(exp_pairs),
            "entries_matching_bundle": len(ours_tr & exp_tr), "entries_bundle": len(exp_tr)}, r


def main():
    rows, curves, runs = [], {}, {}
    for sectors in ("ours", "report"):
        g.SETUP["sectors"] = sectors
        for rearm in (None, 1.0):
            cfg = {**g.BASE_CFG, "rearm": rearm}
            print("run", sectors, rearm)
            run = g.run_config(cfg)
            runs[(sectors, rearm)] = run
            st, r = summary(f"sectors: {sectors} · re-arm: {'|z|<=1' if rearm else 'none'}", run)
            rows.append(st)
            curves[st["run"]] = r
    recon = pd.DataFrame(rows)

    # robustness of the re-arm rule (report set-up, so the base case is the 1.38 run)
    g.SETUP["sectors"] = "report"
    rob = []
    rearm_runs = {1.0: runs[("report", 1.0)], None: runs[("report", None)]}
    for lv in (0.25, 0.5, 0.75, 1.25, 1.5):
        print("re-arm", lv)
        rearm_runs[lv] = g.run_config({**g.BASE_CFG, "rearm": lv})
    for lv, run in rearm_runs.items():
        for th in (2.0, 2.5, 3.0):
            r, *_ = g.portfolio(run, lambda res: g.select(res, min_stat=th))
            rob.append({"rearm": "none" if lv is None else lv, "min_reversion": th, **g.stats(r)})
    rob = pd.DataFrame(rob)

    grid = []
    for cw in (60, 75, 90, 105, 120):
        for en in (1.25, 1.5, 1.75, 2.0):
            run = runs[("report", 1.0)] if (cw, en) == (90, 1.5) else \
                g.run_config({**g.BASE_CFG, "rearm": 1.0, "cw": cw, "entry": en})
            print("grid", cw, en)
            for th in (2.0, 2.5, 3.0):
                r, *_ = g.portfolio(run, lambda res: g.select(res, min_stat=th))
                grid.append({"center_window": cw, "entry": en, "min_reversion": th, **g.stats(r)})
    grid = pd.DataFrame(grid)
    best = grid.sort_values("sharpe_2022-24", ascending=False).iloc[0]
    rc = grid["sharpe_2022-24"].corr(grid["sharpe_2025-26"], method="spearman")

    rng = np.random.default_rng(11)
    base_run = runs[("report", 1.0)]
    counts = [len(g.select(res)) for _, _, _, _, res in base_run]
    plac = []
    for _ in range(300):
        it = iter(counts)
        r, *_ = g.portfolio(base_run, lambda res: [res[i] for i in rng.choice(
            len(res), min(next(it), len(res)), replace=False)])
        plac.append(g.stats(r))
    plac = pd.DataFrame(plac)

    plots(recon, curves, rob, grid, plac)
    path = OUT_DIR / f"rc_{base.AS_OF:%Y%m%d}.xlsx"
    with pd.ExcelWriter(path) as xl:
        recon.round(4).to_excel(xl, sheet_name="Reconcile", index=False)
        rob.round(4).to_excel(xl, sheet_name="Rearm_levels", index=False)
        grid.round(4).to_excel(xl, sheet_name="Grid_rearm1", index=False)
        plac.describe().round(4).to_excel(xl, sheet_name="Random_pairs")
    pd.set_option("display.width", 250)
    print(recon.round(4).to_string(index=False))
    print(rob.pivot_table(index="rearm", columns="min_reversion", values=["sharpe", "sharpe_2022-24", "sharpe_2025-26"]).round(2).to_string())
    print(grid.pivot_table(index="center_window", columns=["min_reversion", "entry"], values="sharpe").round(2).to_string())
    print("positive cells by cut-off:", grid.groupby("min_reversion").sharpe.apply(lambda s: f"{(s > 0).sum()}/{len(s)}").to_dict())
    print(f"best on 2022-24: {best[['center_window','entry','min_reversion','sharpe_2022-24','sharpe_2025-26']].to_dict()}  rank corr {rc:.2f}")
    print("random:", plac[["sharpe", "sharpe_2022-24", "sharpe_2025-26"]].quantile([.05, .5, .95]).round(2).to_string())
    print(f"Written: {path}")


def plots(recon, curves, rob, grid, plac):
    fig, ax = plt.subplots(figsize=(12, 5.2))
    qp._title(fig, "One undisclosed rule explains the gap",
              "NAV growth, %. Same prices and rosters as ChatGPT's bundle. Dashed = the bundle's "
              "expected NAV (Sharpe 1.38).", top=0.86)
    dd._style(ax, "")
    cols = {"sectors: ours · re-arm: none": "#9c9c9c", "sectors: report · re-arm: none": "#6f6f6f",
            "sectors: ours · re-arm: |z|<=1": "#7aa8e6", "sectors: report · re-arm: |z|<=1": dd.SERIES[0]}
    for n, r in curves.items():
        st = recon.set_index("run").loc[n]
        ax.plot(r.index, ((1 + r).cumprod() - 1) * 100, color=cols[n], lw=1.7,
                label=f"{n}  (Sharpe {st.sharpe:.2f})")
    ax.plot(EXP_NAV.date, (EXP_NAV.nav - 1) * 100, color=dd.SERIES[1], lw=1.2, ls="--",
            label="bundle expected NAV (Sharpe 1.38)")
    ax.axvspan(g.LEARN_END, g.AS_OF, color=dd.OOS_FILL, zorder=0)
    ax.axhline(0, color="#9c9c9c", lw=0.8)
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 7]))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %y"))
    ax.set_ylabel("NAV growth, %", color=dd.TEXT_2, fontsize=8.5)
    ax.legend(loc="upper left", frameon=False, fontsize=8, labelcolor=dd.TEXT)
    fig.savefig(OUT_DIR / "rc_equity.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    fig, axes = plt.subplots(1, 3, figsize=(15, 4.6), gridspec_kw={"wspace": 0.3})
    qp._title(fig, "With the re-arm rule: how fragile is the setting?",
              "Sharpe (full period) for z-band window x entry |z|, re-arm at |z| <= 1, report set-up. "
              "Box = the published spec.", top=0.8)
    for ax, th in zip(axes, (2.0, 2.5, 3.0)):
        m = grid[grid.min_reversion == th].pivot_table(index="center_window", columns="entry", values="sharpe")
        ax.imshow(m.values, cmap="RdBu", vmin=-1.5, vmax=1.5, aspect="auto")
        for i in range(m.shape[0]):
            for j in range(m.shape[1]):
                v = m.values[i, j]
                ax.text(j, i, f"{v:+.2f}", ha="center", va="center", fontsize=8.5,
                        color="white" if abs(v) > 0.9 else dd.TEXT)
        ax.set_xticks(range(m.shape[1]), [f"{c}" for c in m.columns])
        ax.set_yticks(range(m.shape[0]), [f"{c}d" for c in m.index])
        ax.set_xlabel("entry |z|", color=dd.TEXT_2, fontsize=8.5)
        ax.set_title(f"reversion score >= {th}", loc="left", fontsize=10, color=dd.TEXT, fontweight="bold")
        ax.tick_params(colors=dd.TEXT_2, labelsize=8, length=0)
        for s in ax.spines.values():
            s.set_visible(False)
        if th == 2.5:
            i, j = list(m.index).index(90), list(m.columns).index(1.5)
            ax.add_patch(plt.Rectangle((j - 0.5, i - 0.5), 1, 1, fill=False, ec=dd.TEXT, lw=2))
    axes[0].set_ylabel("z-band window", color=dd.TEXT_2, fontsize=8.5)
    fig.savefig(OUT_DIR / "rc_neighbourhood.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(10, 4.6))
    qp._title(fig, "Re-arm level and reversion cut-off",
              "Sharpe of the published spec when only the re-arm level changes "
              "(base = |z| <= 1). Grey band = 5-95% of random pairs.",
              top=0.84)
    dd._style(ax, "")
    order = ["none", 0.25, 0.5, 0.75, 1.0, 1.25, 1.5]
    ax.xaxis.set_major_locator(mticker.FixedLocator(range(len(order))))
    lo, hi = plac.sharpe.quantile([0.05, 0.95])
    ax.axhspan(lo, hi, color="#e9e9e9", zorder=0)
    for i, th in enumerate((2.0, 2.5, 3.0)):
        d = rob[rob.min_reversion == th].set_index("rearm").reindex(order)
        ax.plot(range(len(order)), d.sharpe, marker="o", color=dd.SERIES[i], lw=1.6, label=f"reversion >= {th}")
    ax.xaxis.set_major_formatter(mticker.FixedFormatter(["none"] + [f"|z| <= {x}" for x in order[1:]]))
    ax.axhline(0, color="#9c9c9c", lw=0.8)
    ax.set_ylabel("Sharpe", color=dd.TEXT_2, fontsize=8.5)
    ax.set_xlabel("re-arm rule", color=dd.TEXT_2, fontsize=8.5)
    ax.legend(loc="upper left", frameon=False, fontsize=8, labelcolor=dd.TEXT)
    fig.savefig(OUT_DIR / "rc_rearm.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)


if __name__ == "__main__":
    main()
