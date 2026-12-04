"""Regime filter study: when should the quarterly stat-arb play at all?

Uses the v2 pipeline's universe (point-in-time SET100, linked pairs,
hygiene-only eligibility, EA / BCPG / PRM excluded) and trades EVERY
eligible pair, so there are enough trades to measure a filter (selection
had no out-of-sample skill).  Rule variants: rolling-z exit and anchored
exit, no volatility gate (the gate is one of the candidate filters).

Candidate filters, each a daily value known at the close of the signal day
(entry is at the next close):

    mkt_vol      equal-weight SET100 20-day vol / its 1-year median
    mkt_trend    |60-day market return| / (250-day daily sd x sqrt 60)
    dispersion   cross-sectional sd of members' 20-day returns / its 1y median
    pair_corr    median 60-day market-adjusted return corr of the quarter's
                 eligible pairs (are linked stocks still moving together?)
    breadth      share of the quarter's eligible pairs with |z20| >= 2
                 (many divergences at once = a sector rotation?)
    strat_pnl60  the strategy's own P&L over the last 60 days (all eligible,
                 equal weight) - the classic equity-curve filter
    strat_hit60  share of the strategy's trades closed in the last 60 days
                 that made money

Protocol (fixed before looking at 2025-26):
1. Learning = trades signalled in 2023-24.  Tercile cut-offs of each filter
   come from those trades.  A filter = skip new entries while the value is
   in the worse END tercile (lowest or highest, whichever lost more in
   2023-24).  Middle-tercile "worst" is not allowed.
2. Score in learning = difference in mean net per trade, kept minus
   skipped, with a t-stat clustered by signal month.
3. The filter with the largest learning t (and t >= 2) is THE filter; if
   none reaches 2, no filter.  2025-26 is reported for every filter, but
   only the chosen one counts as the test.
4. Portfolios are re-run with the filter blocking entries (not by dropping
   trades), all eligible pairs, equal weight, costs as before.

Writes cointegration_output/rf_<date>.xlsx and rf_*.png.
"""

import warnings
from concurrent.futures import ProcessPoolExecutor

import matplotlib
import matplotlib.dates
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import basket_deepdive as dd
import cointegration_set100 as base
import filter_study as fs
import quarterly_pipeline as qp
import quarterly_pipeline_v2 as v2

warnings.simplefilter("ignore")

VARIANTS = {"rolling": "rolling · no gate", "anchored": "anchored · no gate"}
MAIN = "rolling"
FILTERS = ["mkt_vol", "mkt_trend", "dispersion", "pair_corr", "breadth",
           "strat_pnl60", "strat_hit60"]
TEST_START = v2.TEST_START
MIN_T = 2.0
OUT_DIR = base.OUT_DIR
QUARTERS = v2.QUARTERS


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def cluster_t(y, d, g):
    """t-stat of the dummy in y = a + b d, standard errors clustered by g."""
    if np.ptp(np.asarray(d, float)) == 0:
        return np.nan, np.nan
    X = np.column_stack([np.ones(len(y)), d.astype(float)])
    xtx = np.linalg.inv(X.T @ X)
    b = xtx @ X.T @ y
    u = y - X @ b
    meat = np.zeros((2, 2))
    for gg in np.unique(g):
        m = g == gg
        s = X[m].T @ u[m]
        meat += np.outer(s, s)
    n, G = len(y), len(np.unique(g))
    V = xtx @ meat @ xtx * G / (G - 1) * (n - 1) / (n - 2)
    return b[1], b[1] / np.sqrt(V[1, 1]) if V[1, 1] > 0 else np.nan


def quarter_of(dates):
    return np.searchsorted(QUARTERS.values, np.asarray(dates, "datetime64[ns]"), side="right") - 1


def zscore_series(a):
    b = a["beta"]
    var = a["vy"] - 2 * b * a["cxy"] + b * b * a["vx"]
    z = ((a["ly"] - b * a["lx"]) - (a["my"] - b * a["mx"])) / np.sqrt(np.where(var > 0, var, np.nan))
    return np.where(b > 0, z, np.nan)


def run_filtered(args):
    """All filter settings for one pair: per quarter it is eligible."""
    warnings.simplefilter("ignore")
    y, x, close, resid, mkt_vol, quarters, masks = args
    a = fs.arrays(close, resid, mkt_vol, y, x, 250, 20)
    idx = a["index"]
    out = {}
    for k in quarters:
        q0, q1 = QUARTERS[k], v2.quarter_end(k)
        sl = np.flatnonzero((idx >= q0) & (idx <= q1))
        if len(sl) < 5:
            continue
        ext = np.flatnonzero((idx >= q0) & (idx <= base.AS_OF))[:len(sl) + v2.RULE["hold"] + 5]
        inq = idx <= q1
        for (vk, fname), on in masks.items():
            mode = "rolling" if vk == "rolling" else "anchored"
            ok = inq if on is None else (inq & on)
            pnl, tr = qp.trade(a, ext[0], ext[-1], v2.RULE, ok, mode)
            out[(k, vk, fname)] = (idx[ext[0]:ext[-1] + 1].values, pnl, len(tr),
                                   sum(t["net"] for t in tr))
    return (y, x), out


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    D = v2.prepare(False)
    close, resid, mkt_vol, mret, rets = D["close"], D["resid"], D["mkt_vol"], D["mret"], D["rets"]
    feats, res, hist = D["feats"], D["res"], D["hist"]
    elig = feats[feats.eligible]
    days = close.loc[QUARTERS[0]:base.AS_OF].index
    n_elig = elig.groupby("k").size()

    # ---- regime features (daily) ----
    F = pd.DataFrame(index=close.index)
    F["mkt_vol"] = mkt_vol
    sd250 = mret.rolling(250).std()
    F["mkt_trend"] = mret.rolling(60).sum().abs() / (sd250 * np.sqrt(60))
    r20 = np.log(close).diff(20)
    disp = pd.Series(np.nan, close.index)
    for period, members in hist.items():
        y_, h = int(period[:4]), period[-1]
        s = pd.Timestamp(y_, 1 if h == "1" else 7, 1)
        e = pd.Timestamp(y_, 6 if h == "1" else 12, 30 if h == "1" else 31)
        if period == min(hist):
            s = close.index[0]
        cols = [m for m in members if m in r20 and m not in v2.HARD_EXCLUDE]
        disp.loc[s:e] = r20.loc[s:e, cols].std(axis=1)
    F["dispersion"] = disp / disp.rolling(245).median()
    pairs = sorted({(r.Y, r.X) for r in elig.itertuples()})
    corr60, zs = {}, {}
    for p in pairs:
        corr60[p] = resid[p[0]].rolling(60).corr(resid[p[1]])
        a = fs.arrays(close, resid, mkt_vol, p[0], p[1], 250, 20)
        zs[p] = pd.Series(zscore_series(a), a["index"])
    qk = pd.Series(quarter_of(close.index), close.index)
    pc, br = pd.Series(np.nan, close.index), pd.Series(np.nan, close.index)
    for k in range(len(QUARTERS)):
        ps = [(r.Y, r.X) for r in elig[elig.k == k].itertuples()]
        dts = qk.index[qk == k]
        if not ps or not len(dts):
            continue
        pc.loc[dts] = pd.concat([corr60[p].loc[dts] for p in ps], axis=1).median(axis=1)
        zz = pd.concat([zs[p].loc[dts] for p in ps], axis=1)
        br.loc[dts] = (zz.abs() >= 2).sum(axis=1) / zz.notna().sum(axis=1)
    F["pair_corr"], F["breadth"] = pc, br

    # strategy P&L and trades (unfiltered, all eligible, equal weight)
    strat, trades = {}, []
    for vk, v in VARIANTS.items():
        tot = pd.Series(0.0, close.index)
        for r in elig.itertuples():
            dates, pnl, tr = res[(r.Y, r.X)][r.k][v]
            tot = tot.add(pd.Series(pnl, dates) / n_elig[r.k], fill_value=0)
            trades += [{"variant": vk, "pair": r.pair, "k": r.k, **t} for t in tr]
        strat[vk] = tot
    trades = pd.DataFrame(trades)
    for c in ("signal", "entry", "exit"):
        trades[c] = pd.to_datetime(trades[c])
    trades["period"] = np.where(trades.signal >= TEST_START, "test", "learn")
    trades["month"] = trades.signal.dt.to_period("M").astype(str)

    Fv = {}
    for vk in VARIANTS:
        f = F.copy()
        f["strat_pnl60"] = strat[vk].rolling(60).sum()
        tv = trades[trades.variant == vk]
        closed = tv.groupby("exit").net.agg(["size", lambda s: (s > 0).sum()])
        closed.columns = ["n", "win"]
        closed = closed.reindex(close.index, fill_value=0)
        n60, w60 = closed.n.rolling(60).sum(), closed.win.rolling(60).sum()
        f["strat_hit60"] = (w60 / n60).where(n60 >= 10)
        Fv[vk] = f

    # feature value at each signal date
    for fname in FILTERS:
        trades[fname] = np.nan
        for vk in VARIANTS:
            m = trades.variant == vk
            trades.loc[m, fname] = Fv[vk][fname].reindex(trades.loc[m, "signal"]).values

    # ---- learning: terciles, which end to skip, clustered t ----
    rules, buckets = {}, []
    for vk in VARIANTS:
        tv = trades[trades.variant == vk]
        lrn = tv[tv.period == "learn"]
        for fname in FILTERS:
            v = lrn[fname].dropna()
            c1, c2 = v.quantile([1 / 3, 2 / 3])
            for per in ("learn", "test"):
                t_ = tv[tv.period == per]
                b = np.select([t_[fname] <= c1, t_[fname] <= c2, t_[fname] > c2],
                              ["low", "mid", "high"], "n/a")
                for lab in ("low", "mid", "high"):
                    s = t_.net[b == lab]
                    buckets.append({"variant": vk, "filter": fname, "period": per,
                                    "tercile": lab, "trades": len(s),
                                    "avg_net_%": s.mean() * 100,
                                    "win": (s > 0).mean() if len(s) else np.nan})
            lo, hi = lrn.net[lrn[fname] <= c1].mean(), lrn.net[lrn[fname] > c2].mean()
            side = "low" if lo < hi else "high"
            out = {"variant": vk, "filter": fname, "cut_low": c1, "cut_high": c2,
                   "skip": side}
            for per in ("learn", "test"):
                t_ = tv[tv.period == per]
                skip = (t_[fname] <= c1) if side == "low" else (t_[fname] > c2)
                keep = ~skip.values
                diff, t = cluster_t(t_.net.values, keep, t_.month.values)
                out.update({f"{per}_kept": int(keep.sum()), f"{per}_skipped": int((~keep).sum()),
                            f"{per}_kept_avg_%": t_.net[keep].mean() * 100,
                            f"{per}_skipped_avg_%": t_.net[~keep].mean() * 100,
                            f"{per}_diff_%": diff * 100, f"{per}_t": t})
            rules[(vk, fname)] = out
    rules_df = pd.DataFrame(rules.values())
    buckets = pd.DataFrame(buckets)
    chosen = {}
    for vk in VARIANTS:
        r = rules_df[rules_df.variant == vk].sort_values("learn_t", ascending=False).iloc[0]
        chosen[vk] = r["filter"] if r["learn_t"] >= MIN_T else None

    # ---- portfolios re-run with the filters blocking entries ----
    masks_by_v = {}
    for vk in VARIANTS:
        masks_by_v[(vk, "none")] = None
        for fname in FILTERS:
            r = rules[(vk, fname)]
            val = Fv[vk][fname]
            skip = (val <= r["cut_low"]) if r["skip"] == "low" else (val > r["cut_high"])
            masks_by_v[(vk, fname)] = ~skip.fillna(False).values
    qs_of = elig.groupby(["Y", "X"]).k.apply(list).to_dict()
    jobs = [(y, x, close[[y, x]], resid[[y, x]], mkt_vol, qs, masks_by_v)
            for (y, x), qs in qs_of.items()]
    with ProcessPoolExecutor() as pool:
        runs = dict(pool.map(run_filtered, jobs, chunksize=4))
    curves, counts = {}, []
    for (vk, fname) in masks_by_v:
        tot = pd.Series(0.0, days)
        n_tr, net = {"learn": 0, "test": 0}, {"learn": 0.0, "test": 0.0}
        for p, out in runs.items():
            for (k, vk_, fn_), (dates, pnl, ntr, tnet) in out.items():
                if vk_ != vk or fn_ != fname:
                    continue
                tot = tot.add(pd.Series(pnl, dates).reindex(days).fillna(0) / n_elig[k],
                              fill_value=0)
                per = "test" if QUARTERS[k] >= TEST_START else "learn"
                n_tr[per] += ntr
                net[per] += tnet
        curves[(vk, fname)] = tot
        counts.append({"variant": vk, "filter": fname,
                       **{f"{p}_trades": n_tr[p] for p in n_tr},
                       **{f"{p}_avg_trade_%": net[p] / n_tr[p] * 100 if n_tr[p] else np.nan
                          for p in n_tr}})
    counts = pd.DataFrame(counts)

    def stats(s):
        out = {}
        for lab, part in [("learn", s[s.index < TEST_START]), ("test", s[s.index >= TEST_START])]:
            eq = part.cumsum()
            out[f"{lab}_%"] = part.sum() * 100
            out[f"{lab}_dd_%"] = (eq - eq.cummax()).min() * 100
            out[f"{lab}_sharpe"] = part.mean() / part.std() * np.sqrt(245) if part.std() > 0 else np.nan
            out[f"{lab}_days_in_market_%"] = np.nan
        return out
    port = pd.DataFrame([{"variant": vk, "filter": fn, "chosen": fn == chosen[vk],
                          **stats(c)} for (vk, fn), c in curves.items()])
    port = port.drop(columns=[c for c in port if c.endswith("days_in_market_%")])
    port = port.merge(counts, on=["variant", "filter"])
    on_share = []
    for vk in VARIANTS:
        for fname in FILTERS:
            m = pd.Series(masks_by_v[(vk, fname)], close.index)
            on_share.append({"variant": vk, "filter": fname,
                             "on_learn_%": m.loc[QUARTERS[0]:TEST_START - pd.Timedelta(days=1)].mean() * 100,
                             "on_test_%": m.loc[TEST_START:base.AS_OF].mean() * 100})
    port = port.merge(pd.DataFrame(on_share), on=["variant", "filter"], how="left")

    plots(trades, buckets, rules_df, chosen, curves, Fv, strat)

    path = OUT_DIR / f"rf_{base.AS_OF:%Y%m%d}.xlsx"
    with pd.ExcelWriter(path) as xl:
        port.round(3).to_excel(xl, sheet_name="Portfolios", index=False)
        rules_df.round(4).to_excel(xl, sheet_name="Filter_rules", index=False)
        buckets.round(3).to_excel(xl, sheet_name="Terciles", index=False)
        trades.round(5).to_excel(xl, sheet_name="Trades", index=False)
        pd.concat({vk: Fv[vk][FILTERS].loc[QUARTERS[0]:] for vk in VARIANTS}, axis=1).round(4) \
            .to_excel(xl, sheet_name="Daily_filters")
        pd.DataFrame([
            ("universe", "v2: point-in-time SET100 linked pairs, hygiene eligibility, all eligible traded"),
            ("rules", "beta250 / z20, entry 2, exit 0 rolling or anchored, max 60 days, no gate, hold-through"),
            ("learning", "trades signalled 2023-24; terciles from them"),
            ("filter", "skip entries while value is in the worse end tercile"),
            ("choice", f"largest clustered t in learning, needs t >= {MIN_T}"),
            ("test", "2025-01 .. 2026-11"),
            ("costs", "0.02% per side per leg + 3% p.a. borrow"),
        ], columns=["item", "value"]).to_excel(xl, sheet_name="Config", index=False)

    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    print(trades.groupby(["variant", "period"]).net.agg(["size", "mean"]).round(5))
    print(rules_df[["variant", "filter", "skip", "learn_kept", "learn_skipped", "learn_kept_avg_%",
                    "learn_skipped_avg_%", "learn_t", "test_kept_avg_%", "test_skipped_avg_%",
                    "test_t"]].round(3).to_string(index=False))
    print("chosen:", chosen)
    print(port.round(2).to_string(index=False))
    print(f"Written: {path}")


# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------

LABEL = {"mkt_vol": "market vol ratio", "mkt_trend": "market trend strength",
         "dispersion": "return dispersion", "pair_corr": "pair corr (60d)",
         "breadth": "share of pairs |z|≥2", "strat_pnl60": "strategy P&L, last 60d",
         "strat_hit60": "strategy win rate, last 60d"}


def plots(trades, buckets, rules_df, chosen, curves, Fv, strat):
    start, end = QUARTERS[0], base.AS_OF

    # 1. terciles
    for vk in VARIANTS:
        fig, axes = plt.subplots(2, 4, figsize=(14, 7), gridspec_kw={"hspace": 0.55, "wspace": 0.3})
        qp._title(fig, f"Average net per trade by filter tercile ({vk} exit, all eligible pairs)",
                  "Tercile cut-offs from 2023-24 trades. Blue = learning (2023-24), orange = test "
                  "(2025-26). Title: which end the rule skips and its learning / test t-stat.",
                  top=0.86)
        for ax, fname in zip(axes.flat, FILTERS):
            b = buckets[(buckets.variant == vk) & (buckets["filter"] == fname)]
            r = rules_df[(rules_df.variant == vk) & (rules_df["filter"] == fname)].iloc[0]
            xx = np.arange(3)
            for i, (per, col) in enumerate([("learn", dd.SERIES[0]), ("test", dd.SERIES[1])]):
                v = b[b.period == per].set_index("tercile").reindex(["low", "mid", "high"])
                ax.bar(xx + (i - 0.5) * 0.38, v["avg_net_%"], width=0.36, color=col, zorder=2,
                       label=per)
            ax.axhline(0, color="#9c9c9c", lw=0.8)
            ax.set_xticks(xx, ["low", "mid", "high"])
            star = "  ← chosen" if chosen[vk] == fname else ""
            ax.set_title(f"{LABEL[fname]}{star}\nskip {r['skip']} · t {r['learn_t']:+.1f} / "
                         f"{r['test_t']:+.1f}", loc="left", fontsize=9.5, color=dd.TEXT)
            qp_bar(ax)
        axes.flat[0].legend(frameon=False, fontsize=8, labelcolor=dd.TEXT)
        axes.flat[-1].axis("off")
        fig.savefig(OUT_DIR / f"rf_terciles_{vk}.png", dpi=200, bbox_inches="tight",
                    facecolor=dd.SURFACE)
        plt.close(fig)

    # 2. equity: unfiltered vs each filter
    fig, axes = plt.subplots(1, 2, figsize=(14, 5.6), gridspec_kw={"wspace": 0.35})
    qp._title(fig, "All eligible pairs, with and without each filter",
              "Cumulative net return, % of capital (equal weight over eligible pairs). Thick black "
              "= no filter; coloured thick line = the filter chosen on 2023-24. Dashed = test starts.",
              top=0.82)
    cmap = plt.get_cmap("tab10")
    for ax, vk in zip(axes, VARIANTS):
        dd._style(ax, f"{vk} exit")
        for i, fname in enumerate(FILTERS):
            c = curves[(vk, fname)].cumsum() * 100
            thick = chosen[vk] == fname
            ax.plot(c.index, c, lw=2.2 if thick else 0.9, color=cmap(i), alpha=1 if thick else 0.75,
                    label=f"{LABEL[fname]} ({c.iloc[-1]:+.1f})")
        c = curves[(vk, "none")].cumsum() * 100
        ax.plot(c.index, c, lw=2.4, color=dd.TEXT, label=f"no filter ({c.iloc[-1]:+.1f})")
        ax.axhline(0, color="#bdbdbd", lw=0.8)
        ax.axvline(TEST_START, color=dd.TEXT, lw=1.2, ls="--")
        ax.legend(loc="upper left", bbox_to_anchor=(0, -0.12), ncol=2, frameon=False,
                  fontsize=7.5, labelcolor=dd.TEXT)
        ax.xaxis.set_major_locator(matplotlib.dates.MonthLocator(bymonth=[1, 7]))
        ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%b %y"))
        ax.tick_params(axis="x", labelsize=7.5)
    fig.savefig(OUT_DIR / "rf_equity.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 3. timeline of the filters with the strategy equity
    vk = MAIN
    f = Fv[vk].loc[start:end]
    fig, axes = plt.subplots(len(FILTERS) + 1, 1, figsize=(12, 2.0 * (len(FILTERS) + 1) + 1.4),
                             sharex=True, gridspec_kw={"hspace": 0.55})
    qp._title(fig, f"Filters over time ({vk} exit)",
              "Top: cumulative P&L of all eligible pairs, no filter. Below: each filter; grey band = "
              "the tercile the rule skips (cut-offs from 2023-24). Dashed = test starts.",
              top=1 - 1.5 / (2.0 * (len(FILTERS) + 1) + 1.4))
    eq = strat[vk].loc[start:end].cumsum() * 100
    dd._style(axes[0], "strategy, all eligible (%)")
    axes[0].plot(eq.index, eq, color=dd.TEXT, lw=1.6)
    axes[0].axhline(0, color="#bdbdbd", lw=0.8)
    for ax, fname in zip(axes[1:], FILTERS):
        r = rules_df[(rules_df.variant == vk) & (rules_df["filter"] == fname)].iloc[0]
        dd._style(ax, LABEL[fname] + ("  ← chosen" if chosen[vk] == fname else ""))
        s = f[fname]
        ax.plot(s.index, s, color=dd.SERIES[0], lw=1.0)
        lo, hi = np.nanmin(s), np.nanmax(s)
        if r["skip"] == "low":
            ax.axhspan(lo, r["cut_low"], color="#d9d9d9", lw=0, zorder=0)
        else:
            ax.axhspan(r["cut_high"], hi, color="#d9d9d9", lw=0, zorder=0)
    for ax in axes:
        ax.axvline(TEST_START, color=dd.TEXT, lw=1.2, ls="--")
        qp._style_dates(ax)
    axes[-1].set_xlim(start, end)
    fig.savefig(OUT_DIR / "rf_timeline.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 4. learning vs test effect of every filter
    fig, ax = plt.subplots(figsize=(8, 6))
    qp._title(fig, "Does a filter's 2023-24 effect carry into 2025-26?",
              "Each dot = one filter and one exit rule. x = kept minus skipped, avg net per trade "
              "(learning), y = same in the test. Top-right = worked in both.", top=0.85)
    dd._style(ax, "")
    for vk, mk in [("rolling", "o"), ("anchored", "s")]:
        r = rules_df[rules_df.variant == vk]
        ax.scatter(r["learn_diff_%"], r["test_diff_%"], marker=mk, s=60,
                   color=dd.SERIES[0] if vk == "rolling" else dd.SERIES[1], label=f"{vk} exit",
                   zorder=3, edgecolor="white")
        for _, rr in r.iterrows():
            ax.annotate(rr["filter"], (rr["learn_diff_%"], rr["test_diff_%"]), xytext=(4, 3),
                        textcoords="offset points", fontsize=7.5, color=dd.TEXT_2)
    ax.axhline(0, color="#9c9c9c", lw=0.8)
    ax.axvline(0, color="#9c9c9c", lw=0.8)
    ax.set_xlabel("learning: kept − skipped, % per trade", color=dd.TEXT_2, fontsize=9)
    ax.set_ylabel("test: kept − skipped, % per trade", color=dd.TEXT_2, fontsize=9)
    ax.legend(frameon=False, fontsize=8.5, labelcolor=dd.TEXT, loc="lower right")
    fig.savefig(OUT_DIR / "rf_carry.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)


def qp_bar(ax):
    ax.set_facecolor(dd.SURFACE)
    ax.grid(axis="y", color=dd.GRID, lw=0.8, zorder=0)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.tick_params(colors=dd.TEXT_2, labelsize=8.5, length=0)


if __name__ == "__main__":
    main()
