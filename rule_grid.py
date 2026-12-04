"""Step 2 after the hedge test: choose hedge ratio and entry/exit rule on
learning trades only, then look at the test.

Grid (all on the same eligible pair-quarters, point-in-time SET100,
Jul 2021 - Nov 2026, same costs, no gate, no stop):

    hedge   beta250 (now), beta60, 1:1 dollar, return beta, vol parity
    zwin    20, 40, 60          window of the spread mean / sd
    entry   1.5, 2.0, 2.5       |z| to open
    exit    0, 0.5              close when z is back to within this of 0
    hold    20, 60              max holding days
    mode    rolling, anchored   exit on rolling z, or on mean/sd frozen at entry

= 360 settings.  Selection score = t-stat of the mean net per trade in
learning (signals before 2025), standard errors clustered by month, at least
300 learning trades.  Overlapping trades of the same pair are dropped.

Writes cointegration_output/hr_<date>.xlsx and hr_*.png.
"""

import itertools
import warnings
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import matplotlib.dates as mdates

import filter_search as fsr          # sets the v2 configuration (Jul 2021 -)
import quarterly_pipeline_v2 as v2
import basket_deepdive as dd
import cointegration_set100 as base
import filter_study as fs
import quarterly_pipeline as qp
import hedge_test as ht

TEST_START = v2.TEST_START
ZWINS, ENTRIES, EXITS, HOLDS, MODES = [20, 40, 60], [1.5, 2.0, 2.5], [0.0, 0.5], [20, 60], \
    ["rolling", "anchored"]
GRID = [dict(hedge=h, zwin=z, entry=e, exit=x, hold=d, mode=m)
        for h, z, e, x, d, m in itertools.product(ht.HEDGES, ZWINS, ENTRIES, EXITS, HOLDS, MODES)]
CURRENT = dict(hedge="beta250 (now)", zwin=20, entry=2.0, exit=0.0, hold=60)
MIN_LEARN_TRADES = 300
OUT_DIR = base.OUT_DIR


def run(args):
    warnings.simplefilter("ignore")
    y, x, close, resid, mkt_vol, quarters = args
    lr = np.log(close[[y, x]].ffill(limit=5)).diff()
    out = []
    for zw in ZWINS:
        a = fs.arrays(close, resid, mkt_vol, y, x, 250, zw)
        idx = a["index"]
        hs = ht.hedge_series(a, lr[y], lr[x])
        for gi, g in enumerate(GRID):
            if g["zwin"] != zw:
                continue
            a["beta"] = hs[g["hedge"]]
            prm = {"entry": g["entry"], "exit": g["exit"], "hold": g["hold"]}
            trades = []
            for k in quarters:
                q0, q1 = v2.QUARTERS[k], v2.quarter_end(k)
                sl = np.flatnonzero((idx >= q0) & (idx <= q1))
                if len(sl) < 5:
                    continue
                ext = np.flatnonzero((idx >= q0) & (idx <= base.AS_OF))[:len(sl) + g["hold"] + 5]
                _, tr = qp.trade(a, ext[0], ext[-1], prm, idx <= q1, g["mode"])
                trades += tr
            trades.sort(key=lambda t: t["entry"])
            last = pd.Timestamp.min
            for t in trades:                       # drop overlapping same-pair trades
                if t["entry"] < last:
                    continue
                last = t["exit"]
                out.append((gi, f"{y}/{x}", t["signal"], t["exit"], t["days"], t["net"]))
    return out


def score(t):
    m, tt = ht.mean_t(t.net, t.month) if len(t) > 1 else (np.nan, np.nan)
    return {"trades": len(t), "avg_net_%": m * 100, "t": tt, "win": (t.net > 0).mean(),
            "sum_net_%": t.net.sum() * 100, "avg_days": t.days.mean()}


def main():
    D = v2.prepare(False)
    elig = D["feats"][D["feats"].eligible]
    qs_of = elig.groupby(["Y", "X"]).k.apply(list).to_dict()
    jobs = [(y, x, D["close"][[y, x]], D["resid"][[y, x]], D["mkt_vol"], qs)
            for (y, x), qs in qs_of.items()]
    print(f"{len(GRID)} settings x {len(jobs)} pairs")
    with ProcessPoolExecutor() as pool:
        rows = [r for rr in pool.map(run, jobs, chunksize=2) for r in rr]
    t = pd.DataFrame(rows, columns=["g", "pair", "signal", "exit", "days", "net"])
    t["period"] = np.where(t.signal < TEST_START, "learn", "test")
    t["month"] = t.signal.dt.to_period("M").astype(str)

    res = []
    for gi, tg in t.groupby("g"):
        r = dict(g=gi, **GRID[gi])
        for per in ("learn", "test"):
            for kk, vv in score(tg[tg.period == per]).items():
                r[f"{per}_{kk}"] = vv
        res.append(r)
    res = pd.DataFrame(res)
    ok = res.learn_trades >= MIN_LEARN_TRADES
    res["learn_rank"] = res.learn_t.where(ok).rank(ascending=False)
    res["test_rank"] = res.test_t.rank(ascending=False)

    def pick(m):
        return res[m & ok].sort_values("learn_t", ascending=False).iloc[0]

    is_cur = np.all([res[k] == v for k, v in CURRENT.items()], axis=0)
    picks = []
    for mode in MODES:
        picks.append(("current", res[is_cur & (res["mode"] == mode)].iloc[0]))
    picks.append(("best of all (learning)", pick(np.ones(len(res), bool))))
    for h in ht.HEDGES:
        picks.append((f"best rule for {h}", pick(res.hedge == h)))
    pk = pd.DataFrame([{"choice": n, **r.to_dict()} for n, r in picks])

    top = res[ok].sort_values("learn_t", ascending=False)
    topn = pd.DataFrame([{"top_n_by_learning": n, "settings": n,
                          "learn_avg_net_%": top.head(n)["learn_avg_net_%"].mean(),
                          "test_avg_net_%": top.head(n)["test_avg_net_%"].mean(),
                          "test_share_positive": (top.head(n)["test_avg_net_%"] > 0).mean()}
                         for n in (1, 5, 10, 20, 50)] +
                        [{"top_n_by_learning": "all", "settings": ok.sum(),
                          "learn_avg_net_%": res[ok]["learn_avg_net_%"].mean(),
                          "test_avg_net_%": res[ok]["test_avg_net_%"].mean(),
                          "test_share_positive": (res[ok]["test_avg_net_%"] > 0).mean()}])
    rc = res[ok].learn_t.corr(res[ok].test_t, method="spearman")

    marg = []
    for p in ["hedge", "zwin", "entry", "exit", "hold", "mode"]:
        for v, g in res[ok].groupby(p):
            marg.append({"parameter": p, "value": str(v), "settings": len(g),
                         "learn_avg_net_%": g["learn_avg_net_%"].mean(),
                         "test_avg_net_%": g["test_avg_net_%"].mean(),
                         "learn_t_median": g.learn_t.median(), "test_t_median": g.test_t.median()})
    marg = pd.DataFrame(marg)

    curves = {}
    for name, r in [("current · rolling", pk.iloc[0]), ("current · anchored", pk.iloc[1]),
                    ("best of all (learning)", pk.iloc[2]),
                    ("best rule for vol parity", pk[pk.choice == "best rule for vol parity"].iloc[0])]:
        tg = t[t.g == r["g"]].sort_values("exit")
        curves[name] = tg.groupby("exit").net.sum().cumsum() * 100

    plots(res, ok, pk, marg, curves, rc)
    path = OUT_DIR / f"hr_{base.AS_OF:%Y%m%d}.xlsx"
    chosen = t[t.g.isin(pk.g)].copy()
    chosen["setting"] = chosen.g.map({r.g: r.choice for r in pk.itertuples()})
    with pd.ExcelWriter(path) as xl:
        pk.round(4).to_excel(xl, sheet_name="Choices", index=False)
        topn.round(4).to_excel(xl, sheet_name="Top_n", index=False)
        marg.round(4).to_excel(xl, sheet_name="Parameters", index=False)
        res.round(4).to_excel(xl, sheet_name="Grid", index=False)
        chosen.round(5).to_excel(xl, sheet_name="Chosen_trades", index=False)
        pd.DataFrame({"item": ["selection score", "min learning trades", "learning", "test",
                               "costs", "universe", "rank corr learn_t vs test_t"],
                      "value": ["clustered t of mean net per trade (by signal month)",
                                MIN_LEARN_TRADES, f"signals before {TEST_START:%Y-%m-%d}",
                                f"signals from {TEST_START:%Y-%m-%d}",
                                "0.02% per side per leg, 3% p.a. borrow on short leg",
                                "eligible pair-quarters, point-in-time SET100 Jul 2021 - Nov 2026 "
                                "(EA, BCPG, PRM excluded)", round(rc, 3)]}) \
            .to_excel(xl, sheet_name="Config", index=False)
    pd.set_option("display.width", 250)
    cols = ["choice", "hedge", "zwin", "entry", "exit", "hold", "mode", "learn_trades",
            "learn_avg_net_%", "learn_t", "test_trades", "test_avg_net_%", "test_t", "test_win"]
    print(pk[cols].round(3).to_string(index=False))
    print(topn.round(3).to_string(index=False))
    print(marg.round(3).to_string(index=False))
    print(f"rank corr learn_t vs test_t: {rc:.3f}; settings with >= {MIN_LEARN_TRADES} learn trades: {ok.sum()}")
    print(f"Written: {path}")


def plots(res, ok, pk, marg, curves, rc):
    cmap = plt.get_cmap("viridis")
    hcol = {h: cmap(i / (len(ht.HEDGES) - 1) * 0.9) for i, h in enumerate(ht.HEDGES)}

    # 1. learning vs test for every setting
    fig, ax = plt.subplots(figsize=(10, 7))
    qp._title(fig, "Does a good learning result carry into the test?",
              f"Each dot = one of {ok.sum()} settings (hedge x z-window x entry x exit x hold x "
              f"exit mode). Rank correlation of learning t vs test t = {rc:.2f}.", top=0.9)
    dd._style(ax, "")
    for f in (ax.xaxis, ax.yaxis):
        f.set_major_locator(mticker.AutoLocator())
        f.set_major_formatter(mticker.ScalarFormatter())
    for h in ht.HEDGES:
        d = res[ok & (res.hedge == h)]
        ax.scatter(d["learn_avg_net_%"], d["test_avg_net_%"], s=16, color=hcol[h], alpha=0.75,
                   label=h, zorder=2, edgecolor="none")
    for _, r in pk.iterrows():
        if r.choice.startswith("current") or r.choice.startswith("best of all"):
            ax.scatter(r["learn_avg_net_%"], r["test_avg_net_%"], s=90, facecolor="none",
                       edgecolor=dd.TEXT, lw=1.4, zorder=3)
            ax.annotate(f"{r.choice}" + (f" · {r['mode']}" if r.choice == "current" else ""),
                        (r["learn_avg_net_%"], r["test_avg_net_%"]), xytext=(8, 6),
                        textcoords="offset points", fontsize=8, color=dd.TEXT)
    ax.axhline(0, color="#9c9c9c", lw=0.8)
    ax.axvline(0, color="#9c9c9c", lw=0.8)
    ax.set_xlabel("learning 2021-24: avg net per trade, %", color=dd.TEXT_2, fontsize=9)
    ax.set_ylabel("test 2025-26: avg net per trade, %", color=dd.TEXT_2, fontsize=9)
    ax.legend(loc="upper left", frameon=False, fontsize=8, labelcolor=dd.TEXT)
    fig.savefig(OUT_DIR / "hr_scatter.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 2. which parameter matters (average over the grid)
    params = ["hedge", "zwin", "entry", "exit", "hold", "mode"]
    fig, axes = plt.subplots(1, len(params), figsize=(15, 4.6), sharey=True,
                             gridspec_kw={"wspace": 0.12, "width_ratios": [2.4, 1.4, 1.4, 1, 1, 1]})
    qp._title(fig, "Which choice moves the result?",
              "Average net per trade across all settings that share the value "
              "(each value averages over the rest of the grid).", top=0.8)
    for ax, p in zip(axes, params):
        d = marg[marg.parameter == p]
        if p == "hedge":
            d = d.set_index("value").reindex(ht.HEDGES).reset_index()
        xx = np.arange(len(d))
        ax.bar(xx - 0.2, d["learn_avg_net_%"], 0.38, color=dd.SERIES[0], label="learning 2021-24", zorder=2)
        ax.bar(xx + 0.2, d["test_avg_net_%"], 0.38, color=dd.SERIES[1], label="test 2025-26", zorder=2)
        ax.set_xticks(xx, [v.replace(" (now)", "\n(now)").replace(" ", "\n", 1) if p == "hedge" else v
                           for v in d["value"]], fontsize=7.5)
        ax.axhline(0, color="#9c9c9c", lw=0.8)
        ax.set_title(p, loc="left", fontsize=10, color=dd.TEXT, fontweight="bold")
        ax.set_facecolor(dd.SURFACE)
        ax.grid(axis="y", color=dd.GRID, lw=0.8, zorder=0)
        for s in ("top", "right", "left"):
            ax.spines[s].set_visible(False)
        ax.tick_params(colors=dd.TEXT_2, labelsize=7.5, length=0)
    axes[0].set_ylabel("avg net per trade, %", color=dd.TEXT_2, fontsize=8.5)
    axes[0].legend(loc="lower left", frameon=False, fontsize=8, labelcolor=dd.TEXT)
    fig.savefig(OUT_DIR / "hr_parameters.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 3. cumulative trade P&L
    fig, ax = plt.subplots(figsize=(12, 5.2))
    qp._title(fig, "Cumulative net of all trades, by exit date",
              "Sum of per-trade net (each trade = 1 unit gross). Settings chosen on learning only; "
              "shaded = test.", top=0.86)
    dd._style(ax, "")
    ax.axvspan(TEST_START, base.AS_OF, color=dd.OOS_FILL, zorder=0)
    for i, (n, c) in enumerate(curves.items()):
        ax.plot(c.index, c.values, lw=1.6, color=[dd.SERIES[0], "#7aa8e6", dd.SERIES[1], dd.SERIES[2]][i],
                label=n, zorder=2)
    ax.axhline(0, color="#9c9c9c", lw=0.8)
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 7]))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %y"))
    ax.set_ylabel("cumulative net, % (sum of trades)", color=dd.TEXT_2, fontsize=8.5)
    ax.legend(loc="lower left", frameon=False, fontsize=8, labelcolor=dd.TEXT)
    fig.savefig(OUT_DIR / "hr_curves.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)


if __name__ == "__main__":
    main()
