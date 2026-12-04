"""Hedge ratio first: does the choice of hedge ratio matter more than the
correlation filter?

The pipeline sizes each trade as  +1/(1+b) of Y  and  -b/(1+b) of X  (gross 1),
and the spread it trades is  log Y - b log X.  Until now b = beta250 estimated
on LOG PRICE LEVELS over 250 days (so it is NOT 1:1 unless that beta is 1).

Same eligible pair-quarters (point-in-time SET100, Jul 2021 - Nov 2026), same
rule (z20, entry |z| >= 2, exit 0, max 60 days, no gate), same costs; only b
changes:

    beta250 (now)    cov(logY, logX) / var(logX), 250 days, price levels
    beta60           same, 60 days
    1:1 dollar       b = 1
    return beta      cov(rY, rX) / var(rX) of daily log returns, 250 days
    vol parity       sdY / sdX of daily log returns, 250 days (equal risk)

For each: trade stats in learning (2021-24) and test (2025-26), the market
beta left in the position, and whether the "skip high correlation" effect is
still there.  Overlapping trades of the same pair are dropped as in
basket_filter.py.

Writes cointegration_output/ht_<date>.xlsx and ht_*.png.
"""

import warnings
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

import filter_search as fsr          # sets the v2 configuration (Jul 2021 -)
import quarterly_pipeline_v2 as v2
import basket_deepdive as dd
import cointegration_set100 as base
import filter_study as fs
import quarterly_pipeline as qp
import regime_filter as rf

TEST_START = v2.TEST_START
HEDGES = ["beta250 (now)", "beta60", "1:1 dollar", "return beta", "vol parity"]
MODES = ["rolling", "anchored"]
OUT_DIR = base.OUT_DIR


def hedge_series(a, ry, rx):
    out = {"beta250 (now)": a["b250"], "beta60": a["b60"],
           "1:1 dollar": np.ones(len(a["index"]))}
    out["return beta"] = (ry.rolling(250).cov(rx) / rx.rolling(250).var()).values
    out["vol parity"] = (ry.rolling(250).std() / rx.rolling(250).std()).values
    return out


def run(args):
    warnings.simplefilter("ignore")
    y, x, close, resid, mkt_beta, mkt_vol, quarters = args
    a = fs.arrays(close, resid, mkt_vol, y, x, 250, 20)
    idx = a["index"]
    lr = np.log(close[[y, x]].ffill(limit=5)).diff()
    hs = hedge_series(a, lr[y], lr[x])
    c60 = resid[y].rolling(60).corr(resid[x]).reindex(idx).values
    my, mx = mkt_beta[y].reindex(idx).values, mkt_beta[x].reindex(idx).values
    pos = {d: i for i, d in enumerate(idx)}
    rows = []
    for h, b in hs.items():
        a["beta"] = b
        var = a["vy"] - 2 * b * a["cxy"] + b * b * a["vx"]
        ssd = np.sqrt(np.where(var > 0, var, np.nan))
        for k in quarters:
            q0, q1 = v2.QUARTERS[k], v2.quarter_end(k)
            sl = np.flatnonzero((idx >= q0) & (idx <= q1))
            if len(sl) < 5:
                continue
            ext = np.flatnonzero((idx >= q0) & (idx <= base.AS_OF))[:len(sl) + v2.RULE["hold"] + 5]
            for mode in MODES:
                _, tr = qp.trade(a, ext[0], ext[-1], v2.RULE, idx <= q1, mode)
                for t in tr:
                    i = pos[t["signal"]]
                    d = 1.0 if t["side"] == "long Y" else -1.0
                    rows.append({"hedge": h, "variant": mode, "pair": f"{y}/{x}", "Y": y, "X": x,
                                 "k": k, "signal": t["signal"], "entry": t["entry"], "exit": t["exit"],
                                 "days": t["days"], "net": t["net"], "b": b[i],
                                 "corr60": c60[i], "spread_sd20": ssd[i],
                                 "mkt_beta_pos": d * (my[i] - b[i] * mx[i]) / (1 + b[i])})
    return rows


def drop_overlap(t):
    t = t.sort_values(["hedge", "variant", "pair", "entry"]).reset_index(drop=True)
    keep = np.ones(len(t), bool)
    for _, g in t.groupby(["hedge", "variant", "pair"]):
        last = pd.Timestamp.min
        for i, e, x in zip(g.index, g.entry, g.exit):
            if e < last:
                keep[i] = False
            else:
                last = x
    return t[keep].reset_index(drop=True)


def mean_t(y, g):
    """Mean and its t-stat with standard errors clustered by g."""
    y = np.asarray(y, float)
    u = y - y.mean()
    s = pd.Series(u).groupby(np.asarray(g)).sum().values
    se = np.sqrt((s ** 2).sum()) / len(y)
    return y.mean(), y.mean() / se if se > 0 else np.nan


def main():
    D = v2.prepare(False)
    close, resid, rets, mret = D["close"], D["resid"], D["rets"], D["mret"]
    mkt_beta = rets.rolling(250).cov(mret).div(mret.rolling(250).var(), axis=0)
    elig = D["feats"][D["feats"].eligible]
    qs_of = elig.groupby(["Y", "X"]).k.apply(list).to_dict()
    jobs = [(y, x, close[[y, x]], resid[[y, x]], mkt_beta[[y, x]], D["mkt_vol"], qs)
            for (y, x), qs in qs_of.items()]
    with ProcessPoolExecutor() as pool:
        t = pd.DataFrame([r for rr in pool.map(run, jobs, chunksize=4) for r in rr])
    n0 = len(t)
    t = drop_overlap(t)
    t["period"] = np.where(t.signal < TEST_START, "learn", "test")
    t["month"] = t.signal.dt.to_period("M").astype(str)
    print(f"{n0} trades, {n0 - len(t)} overlapping dropped")

    stats, terc = [], []
    for h in HEDGES:
        for vk in MODES:
            tv = t[(t.hedge == h) & (t.variant == vk)]
            cut = tv[tv.period == "learn"].corr60.quantile([1 / 3, 2 / 3]).values
            for per in ("learn", "test"):
                tp = tv[tv.period == per]
                m, tt = mean_t(tp.net, tp.month)
                tc = tp.dropna(subset=["corr60"])
                slope, st = rf.cluster_t(tc.net.values, tc.corr60.rank(pct=True).values, tc.month.values)
                ts = tp.dropna(subset=["spread_sd20"])
                sslope, sst = rf.cluster_t(ts.net.values, ts.spread_sd20.rank(pct=True).values,
                                           ts.month.values)
                hi = tc.corr60 > cut[1]
                stats.append({"hedge": h, "variant": vk, "period": per, "trades": len(tp),
                              "avg_net_%": m * 100, "t_mean": tt, "win": (tp.net > 0).mean(),
                              "sum_net_%": tp.net.sum() * 100, "avg_days": tp.days.mean(),
                              "median_b": tp.b.median(), "b_p10": tp.b.quantile(0.1),
                              "b_p90": tp.b.quantile(0.9),
                              "avg_abs_mkt_beta": tp.mkt_beta_pos.abs().mean(),
                              "avg_net_skip_high_corr_%": tc.net[~hi].mean() * 100,
                              "gain_from_skip_%": (tc.net[~hi].mean() - tc.net.mean()) * 100,
                              "corr_slope_%": slope * 100, "corr_t": st,
                              "spread_slope_%": sslope * 100, "spread_t": sst})
                ci = np.searchsorted(cut, tc.corr60.values, side="right")
                for j, lab in enumerate(["low", "mid", "high"]):
                    s = tc.net[ci == j]
                    terc.append({"hedge": h, "variant": vk, "period": per, "corr60": lab,
                                 "cut_low": cut[0], "cut_high": cut[1], "trades": len(s),
                                 "avg_net_%": s.mean() * 100})
    stats, terc = pd.DataFrame(stats), pd.DataFrame(terc)

    plots(t, stats, terc)
    path = OUT_DIR / f"ht_{base.AS_OF:%Y%m%d}.xlsx"
    cfg = pd.DataFrame({"item": ["universe", "rule", "costs", "hedge sizing", "learning", "test",
                                 "corr60", "overlap"],
                        "value": ["eligible pair-quarters, point-in-time SET100 Jul 2021 - Nov 2026 "
                                  "(EA, BCPG, PRM excluded)",
                                  "z20 of log Y - b log X, entry |z|>=2, exit 0, max 60 days, no gate",
                                  "0.02% per side per leg, 3% p.a. borrow on short leg",
                                  "+1/(1+b) of Y, -b/(1+b) of X (gross 1); trade only if b > 0",
                                  f"signals before {TEST_START:%Y-%m-%d}",
                                  f"signals from {TEST_START:%Y-%m-%d}",
                                  "market-adjusted 60d return correlation of the legs at the signal; "
                                  "tercile cut-offs from learning trades of the same hedge",
                                  f"{n0 - len(t)} overlapping same-pair trades dropped"]})
    with pd.ExcelWriter(path) as xl:
        stats.round(4).to_excel(xl, sheet_name="Summary", index=False)
        terc.round(4).to_excel(xl, sheet_name="Corr_terciles", index=False)
        t.round(5).to_excel(xl, sheet_name="Trades", index=False)
        cfg.to_excel(xl, sheet_name="Config", index=False)
    pd.set_option("display.width", 250)
    print(stats.drop(columns=["b_p10", "b_p90"]).round(3).to_string(index=False))
    print(terc.pivot_table(index=["hedge", "variant", "period"], columns="corr60",
                           values="avg_net_%").reindex(columns=["low", "mid", "high"]).round(3).to_string())
    print(f"Written: {path}")


def plots(t, stats, terc):
    # 1. baseline per hedge
    fig, axes = plt.subplots(1, 2, figsize=(13, 5.2), gridspec_kw={"wspace": 0.25})
    qp._title(fig, "Same pairs, same rule - only the hedge ratio changes",
              "Average net per trade after costs, bars = ±1 clustered s.e. (by month). "
              "Hedge sizing: +1/(1+b) of Y, −b/(1+b) of X.", top=0.83)
    for ax, vk in zip(axes, MODES):
        dd._style(ax, f"{vk} exit")
        xx = np.arange(len(HEDGES))
        for j, (per, lab) in enumerate([("learn", "learning 2021-24"), ("test", "test 2025-26")]):
            d = stats[(stats.variant == vk) & (stats.period == per)].set_index("hedge").reindex(HEDGES)
            se = (d["avg_net_%"] / d["t_mean"]).abs()
            ax.bar(xx + (j - 0.5) * 0.38, d["avg_net_%"], 0.36, yerr=se, color=dd.SERIES[j],
                   label=lab, zorder=2, error_kw={"lw": 0.8, "ecolor": "#555555", "capsize": 2})
            for xi, v, n in zip(xx, d["avg_net_%"], d.trades):
                ax.text(xi + (j - 0.5) * 0.38, 0, f"{n}", ha="center",
                        va="top" if v >= 0 else "bottom", fontsize=6.5, color=dd.TEXT_2)
        ax.axhline(0, color="#9c9c9c", lw=0.8)
        ax.set_xticks(xx, HEDGES, fontsize=8.5)
        ax.set_ylabel("avg net per trade, %", color=dd.TEXT_2, fontsize=8.5)
        ax.legend(loc="upper left", frameon=False, fontsize=8, labelcolor=dd.TEXT)
    fig.text(0.5, 0.0, "Small numbers on the axis = trades.", ha="center", fontsize=8, color=dd.TEXT_2)
    fig.savefig(OUT_DIR / "ht_baseline.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 2. corr terciles under each hedge
    fig, axes = plt.subplots(2, 2, figsize=(13, 8), gridspec_kw={"hspace": 0.45, "wspace": 0.2})
    qp._title(fig, "Does high correlation still hurt under every hedge ratio?",
              "Average net per trade by 60-day market-adjusted correlation tercile "
              "(cut-offs from learning trades of that hedge).", top=0.88)
    cmap = plt.get_cmap("viridis")
    for (r_, vk) in enumerate(MODES):
        for c_, per in enumerate(("learn", "test")):
            ax = axes[r_, c_]
            dd._style(ax, f"{vk} exit · {'learning 2021-24' if per == 'learn' else 'test 2025-26'}")
            for i, h in enumerate(HEDGES):
                d = terc[(terc.hedge == h) & (terc.variant == vk) & (terc.period == per)] \
                    .set_index("corr60").reindex(["low", "mid", "high"])
                ax.plot([0, 1, 2], d["avg_net_%"], marker="o", ms=4,
                        lw=2.2 if h == HEDGES[0] else 1.2, color=cmap(i / (len(HEDGES) - 1) * 0.9),
                        label=h)
            ax.set_xticks([0, 1, 2], ["corr low", "corr mid", "corr high"])
            ax.axhline(0, color="#9c9c9c", lw=0.8)
            ax.set_ylabel("avg net per trade, %", color=dd.TEXT_2, fontsize=8.5)
    axes[0, 0].legend(loc="lower left", frameon=False, fontsize=8, ncol=2, labelcolor=dd.TEXT)
    fig.savefig(OUT_DIR / "ht_corr_by_hedge.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 3. what the current hedge looks like
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.6), gridspec_kw={"wspace": 0.25})
    qp._title(fig, "What hedge ratio are we actually trading?",
              "Left: b at the signal of every trade (rolling exit). "
              "Right: market beta left in the position, average |β|.", top=0.82)
    ax = axes[0]
    dd._style(ax, "distribution of b at the signal")
    ax.xaxis.set_major_locator(mticker.AutoLocator())
    ax.xaxis.set_major_formatter(mticker.ScalarFormatter())
    tv = t[t.variant == "rolling"]
    bins = np.linspace(0, 3, 61)
    for i, h in enumerate(["beta250 (now)", "return beta", "vol parity"]):
        ax.hist(tv[tv.hedge == h].b.clip(0, 3), bins=bins, histtype="step", lw=1.6,
                color=dd.SERIES[i], label=h)
    ax.axvline(1, color="#9c9c9c", lw=0.8, ls=":")
    ax.set_xlabel("b (X notional per 1 of Y)", color=dd.TEXT_2, fontsize=8.5)
    ax.legend(frameon=False, fontsize=8, labelcolor=dd.TEXT)
    ax = axes[1]
    dd._style(ax, "average |market beta| of the position")
    ax.xaxis.set_major_locator(mticker.AutoLocator())
    ax.xaxis.set_major_formatter(mticker.ScalarFormatter())
    d = stats[stats.variant == "rolling"].groupby("hedge")["avg_abs_mkt_beta"].mean().reindex(HEDGES)
    ax.barh(np.arange(len(HEDGES))[::-1], d.values, color=dd.SERIES[0], zorder=2)
    ax.set_yticks(np.arange(len(HEDGES))[::-1], HEDGES, fontsize=8.5)
    for yi, v in zip(np.arange(len(HEDGES))[::-1], d.values):
        ax.text(v, yi, f" {v:.3f}", va="center", fontsize=8, color=dd.TEXT)
    fig.savefig(OUT_DIR / "ht_hedge_profile.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)


if __name__ == "__main__":
    main()
