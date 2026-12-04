"""Does the pair's correlation predict the trade - and over which window?

Follow-up to ``basket_filter.py``: trades of pairs whose legs had a HIGH
60-day market-adjusted return correlation did worse.  Here every trade
(same trades: point-in-time SET100 linked pairs, Jul 2021 - Nov 2026,
beta250 / z20, rolling or anchored exit, overlapping trades dropped) gets the
correlation of its two legs measured on the signal day over different
windows:

    corr20 ... corr250   market-adjusted, last N days
    corr60_lag60         market-adjusted, the 60 days BEFORE the last 60
    corr60_lag120        market-adjusted, days t-180 .. t-120
    corr60_change        corr60 - corr60_lag60 (is the link getting tighter?)
    raw_corr60           plain daily-return correlation (market not removed)
    corr_y2, corr_y1     yearly market-adjusted corr of the last / previous
                         year before the quarter start (the selection lookback)
    spread_sd20          sd of the beta-hedged log spread over 20 days at the
                         signal (how wide the band is), to check whether high
                         correlation only matters because it narrows the band

For each: quintiles with cut-offs from learning trades (Jul 2021 - Dec 2024),
average net per trade in learning and test (2025-26), and the slope of net on
the feature's percentile rank with month-clustered t (top vs bottom).

Writes cointegration_output/cw_<date>.xlsx and cw_*.png.
"""

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker

import filter_search as fsr          # sets the v2 configuration (Jul 2021 -)
import quarterly_pipeline_v2 as v2
import basket_deepdive as dd
import basket_filter as bf
import cointegration_set100 as base
import filter_study as fs
import quarterly_pipeline as qp
import regime_filter as rf

TEST_START = v2.TEST_START
WINDOWS = [20, 40, 60, 90, 120, 250]
FEATURES = [f"corr{w}" for w in WINDOWS] + ["corr60_lag60", "corr60_lag120", "corr60_change",
                                             "raw_corr60", "corr_y2", "corr_y1", "spread_sd20"]
OUT_DIR = base.OUT_DIR


def main():
    D = v2.prepare(False)
    close, resid, mkt_vol, feats = D["close"], D["resid"], D["mkt_vol"], D["feats"]
    rets = np.log(close).diff()
    t, _, dropped = bf.load()
    t = t[["variant", "pair", "Y", "X", "k", "signal", "entry", "exit", "net", "period",
           "month", "own_corr60"]].copy()
    for (y, x), g in t.groupby(["Y", "X"]).groups.items():
        ry, rx = resid[y], resid[x]
        cols = {f"corr{w}": ry.rolling(w).corr(rx) for w in WINDOWS}
        c60 = cols["corr60"]
        cols["corr60_lag60"] = c60.shift(60)
        cols["corr60_lag120"] = c60.shift(120)
        cols["corr60_change"] = c60 - c60.shift(60)
        cols["raw_corr60"] = rets[y].rolling(60).corr(rets[x])
        a = fs.arrays(close, resid, mkt_vol, y, x, 250, 20)
        b = a["beta"]
        var = a["vy"] - 2 * b * a["cxy"] + b * b * a["vx"]
        cols["spread_sd20"] = pd.Series(np.sqrt(np.where(var > 0, var, np.nan)), a["index"])
        sig = t.loc[g, "signal"]
        for c, s in cols.items():
            t.loc[g, c] = s.reindex(sig).values
    yearly = feats[["k", "Y", "X", "corr_y1", "corr_y2"]]
    t = t.merge(yearly, on=["k", "Y", "X"], how="left")

    rows, quint, slopes = [], [], []
    for vk in ("rolling", "anchored"):
        tv = t[t.variant == vk]
        lrn = tv[tv.period == "learn"]
        for f in FEATURES:
            cuts = lrn[f].dropna().quantile([0.2, 0.4, 0.6, 0.8]).values
            for per in ("learn", "test"):
                tp = tv[(tv.period == per) & tv[f].notna()]
                q = np.searchsorted(cuts, tp[f].values, side="right")
                for qi in range(5):
                    s = tp.net[q == qi]
                    quint.append({"variant": vk, "feature": f, "period": per, "quintile": qi + 1,
                                  "trades": len(s), "avg_net_%": s.mean() * 100,
                                  "win": (s > 0).mean() if len(s) else np.nan,
                                  "feature_mid": tp[f][q == qi].median()})
                rk = tp[f].rank(pct=True).values
                slope, tt = rf.cluster_t(tp.net.values, rk, tp.month.values)
                sp = tp[f].corr(tp.net, method="spearman")
                slopes.append({"variant": vk, "feature": f, "period": per, "trades": len(tp),
                               "top_minus_bottom_%": slope * 100, "t": tt, "spearman": sp})
    quint, slopes = pd.DataFrame(quint), pd.DataFrame(slopes)

    # is it only the band width?  corr60 terciles x spread_sd20 terciles
    two = []
    for vk in ("rolling", "anchored"):
        tv = t[t.variant == vk]
        lrn = tv[tv.period == "learn"]
        c_cut = lrn.corr60.quantile([1 / 3, 2 / 3]).values
        s_cut = lrn.spread_sd20.quantile([1 / 3, 2 / 3]).values
        for per in ("learn", "test"):
            tp = tv[tv.period == per].dropna(subset=["corr60", "spread_sd20"])
            ci = np.searchsorted(c_cut, tp.corr60.values, side="right")
            si = np.searchsorted(s_cut, tp.spread_sd20.values, side="right")
            for a_ in range(3):
                for b_ in range(3):
                    s = tp.net[(ci == a_) & (si == b_)]
                    two.append({"variant": vk, "period": per, "corr60": ["low", "mid", "high"][a_],
                                "spread_sd20": ["narrow", "mid", "wide"][b_], "trades": len(s),
                                "avg_net_%": s.mean() * 100})
        # partial effect: regress net on both ranks
    two = pd.DataFrame(two)
    partial = []
    for vk in ("rolling", "anchored"):
        for per in ("learn", "test"):
            tp = t[(t.variant == vk) & (t.period == per)].dropna(subset=["corr60", "spread_sd20"])
            X = np.column_stack([np.ones(len(tp)), tp.corr60.rank(pct=True), tp.spread_sd20.rank(pct=True)])
            y = tp.net.values
            xtx = np.linalg.inv(X.T @ X)
            bcoef = xtx @ X.T @ y
            u = y - X @ bcoef
            meat = np.zeros((3, 3))
            for gg in np.unique(tp.month):
                m = tp.month.values == gg
                s_ = X[m].T @ u[m]
                meat += np.outer(s_, s_)
            V = xtx @ meat @ xtx
            se = np.sqrt(np.diag(V))
            partial.append({"variant": vk, "period": per, "corr60_coef_%": bcoef[1] * 100,
                            "corr60_t": bcoef[1] / se[1], "spread_sd_coef_%": bcoef[2] * 100,
                            "spread_sd_t": bcoef[2] / se[2],
                            "rank_corr(corr60, spread_sd)": tp.corr60.corr(tp.spread_sd20, method="spearman")})
    partial = pd.DataFrame(partial)

    plots(quint, slopes, two)
    path = OUT_DIR / f"cw_{base.AS_OF:%Y%m%d}.xlsx"
    with pd.ExcelWriter(path) as xl:
        slopes.round(4).to_excel(xl, sheet_name="Slopes", index=False)
        quint.round(4).to_excel(xl, sheet_name="Quintiles", index=False)
        two.round(4).to_excel(xl, sheet_name="Corr_x_spread", index=False)
        partial.round(4).to_excel(xl, sheet_name="Partial", index=False)
        t.round(5).to_excel(xl, sheet_name="Trades", index=False)
    pd.set_option("display.width", 250)
    print(slopes.pivot_table(index="feature", columns=["variant", "period"], values="t")
          .reindex(FEATURES).round(2).to_string())
    print(slopes.pivot_table(index="feature", columns=["variant", "period"], values="top_minus_bottom_%")
          .reindex(FEATURES).round(3).to_string())
    print(quint[quint.feature == "corr60"].round(3).to_string(index=False))
    print(two.pivot_table(index=["variant", "period", "corr60"], columns="spread_sd20",
                          values="avg_net_%").round(3).to_string())
    print(partial.round(3).to_string(index=False))
    print(f"Written: {path}")


LAB = {"corr20": "corr 20d", "corr40": "corr 40d", "corr60": "corr 60d", "corr90": "corr 90d",
       "corr120": "corr 120d", "corr250": "corr 250d", "corr60_lag60": "corr 60d, 60 days ago",
       "corr60_lag120": "corr 60d, 120 days ago", "corr60_change": "corr 60d now − 60 days ago",
       "raw_corr60": "raw corr 60d (market in)", "corr_y2": "yearly corr, last year",
       "corr_y1": "yearly corr, year before", "spread_sd20": "spread width (sd 20d)"}


def plots(quint, slopes, two):
    # 1. t of top-minus-bottom for every window, learning vs test
    fig, axes = plt.subplots(1, 2, figsize=(13, 6.4), gridspec_kw={"wspace": 0.5})
    qp._title(fig, "Which correlation window predicts the trade?",
              "Slope of net per trade on the feature's percentile rank (≈ top minus bottom), "
              "t-stat clustered by month. Negative = higher correlation, worse trade. "
              "Dotted = ±2.", top=0.84)
    for ax, vk in zip(axes, ("rolling", "anchored")):
        d = slopes[slopes.variant == vk].pivot_table(index="feature", columns="period", values="t") \
            .reindex(index=FEATURES[::-1], columns=["learn", "test"])
        yy = np.arange(len(d))
        ax.barh(yy + 0.2, d["learn"], height=0.38, color=dd.SERIES[0], label="learning 2021-24", zorder=2)
        ax.barh(yy - 0.2, d["test"], height=0.38, color=dd.SERIES[1], label="test 2025-26", zorder=2)
        ax.set_yticks(yy, [LAB[f] for f in d.index])
        for x_ in (-2, 2):
            ax.axvline(x_, color="#9c9c9c", lw=0.8, ls=":")
        ax.axvline(0, color="#9c9c9c", lw=0.8)
        ax.set_title(f"{vk} exit", loc="left", fontsize=11, color=dd.TEXT, fontweight="bold")
        ax.set_facecolor(dd.SURFACE)
        ax.grid(axis="x", color=dd.GRID, lw=0.8, zorder=0)
        for s in ("top", "right", "left"):
            ax.spines[s].set_visible(False)
        ax.tick_params(colors=dd.TEXT_2, labelsize=8.5, length=0)
        ax.legend(loc="lower left", bbox_to_anchor=(0, -0.14), ncol=2, frameon=False, fontsize=8,
                  labelcolor=dd.TEXT)
    fig.savefig(OUT_DIR / "cw_windows.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 2. quintile profiles for the market-adjusted windows
    fig, axes = plt.subplots(2, 2, figsize=(13, 8), gridspec_kw={"hspace": 0.45, "wspace": 0.2})
    qp._title(fig, "Average net per trade by correlation quintile",
              "Quintile cut-offs from learning trades. Each line = one window (market-adjusted "
              "returns). Q1 = loosest link, Q5 = tightest.", top=0.87)
    cmap = plt.get_cmap("viridis")
    for (r_, vk), (c_, per) in [((0, "rolling"), (0, "learn")), ((0, "rolling"), (1, "test")),
                                ((1, "anchored"), (0, "learn")), ((1, "anchored"), (1, "test"))]:
        ax = axes[r_, c_]
        dd._style(ax, f"{vk} exit · {'learning 2021-24' if per == 'learn' else 'test 2025-26'}")
        ax.xaxis.set_major_locator(matplotlib.ticker.FixedLocator([1, 2, 3, 4, 5]))
        ax.xaxis.set_major_formatter(matplotlib.ticker.FixedFormatter(["Q1", "Q2", "Q3", "Q4", "Q5"]))
        for i, w in enumerate(WINDOWS):
            d = quint[(quint.variant == vk) & (quint.period == per) & (quint.feature == f"corr{w}")]
            ax.plot(d.quintile, d["avg_net_%"], marker="o", ms=4, lw=1.6 if w == 60 else 1.0,
                    color=cmap(i / (len(WINDOWS) - 1)), label=f"{w}d")
        ax.axhline(0, color="#9c9c9c", lw=0.8)
        ax.set_ylabel("avg net per trade, %", color=dd.TEXT_2, fontsize=8.5)
    axes[0, 0].legend(loc="lower left", frameon=False, fontsize=8, ncol=3, labelcolor=dd.TEXT)
    fig.savefig(OUT_DIR / "cw_quintiles.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 3. corr60 x spread width
    fig, axes = plt.subplots(1, 4, figsize=(15, 4.4), gridspec_kw={"wspace": 0.35})
    qp._title(fig, "Is it the correlation, or just a narrow band?",
              "Average net per trade (%) by corr 60d tercile (rows) and spread width tercile "
              "(columns); cut-offs from learning. Number in brackets = trades.", top=0.78)
    for ax, (vk, per) in zip(axes, [("rolling", "learn"), ("rolling", "test"),
                                    ("anchored", "learn"), ("anchored", "test")]):
        d = two[(two.variant == vk) & (two.period == per)]
        m = d.pivot_table(index="corr60", columns="spread_sd20", values="avg_net_%") \
            .reindex(index=["low", "mid", "high"], columns=["narrow", "mid", "wide"])
        n = d.pivot_table(index="corr60", columns="spread_sd20", values="trades") \
            .reindex(index=["low", "mid", "high"], columns=["narrow", "mid", "wide"])
        lim = 1.0
        ax.imshow(m.values, cmap="RdBu", vmin=-lim, vmax=lim, aspect="auto")
        for i in range(3):
            for j in range(3):
                v = m.values[i, j]
                ax.text(j, i, f"{v:+.2f}\n({int(n.values[i, j])})", ha="center", va="center",
                        fontsize=8, color="white" if abs(v) > 0.6 else dd.TEXT)
        ax.set_xticks(range(3), ["narrow", "mid", "wide"])
        ax.set_yticks(range(3), ["corr low", "corr mid", "corr high"])
        ax.set_title(f"{vk} · {'learning' if per == 'learn' else 'test'}", loc="left",
                     fontsize=10, color=dd.TEXT, fontweight="bold")
        ax.tick_params(colors=dd.TEXT_2, labelsize=8, length=0)
        for s in ax.spines.values():
            s.set_visible(False)
    fig.savefig(OUT_DIR / "cw_corr_x_spread.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)


if __name__ == "__main__":
    main()
