"""Filter search, round 2: new play / don't-play filters on a longer history.

Same universe and rules as ``regime_filter.py`` (point-in-time SET100 linked
pairs, hygiene eligibility, all eligible pairs traded, rolling or anchored
exit, no volatility gate, EA / BCPG / PRM excluded), but:

* Learning now covers Jul 2021 - Dec 2024 (SET100 lists for H2 2021 - H2 2022
  added: H2 2022 and H1 2023 from the SET constituent files, H1 2022 and
  H2 2021 rebuilt from the SET review announcements).  Test = 2025-26.
* The seven round-1 filters are re-learned on the longer history and eleven
  new ones are added.

New market-wide filters (one value per day, known at the signal close):
    reversal60   60-day P&L of a cross-sectional 5-day reversal portfolio of
                 SET100 stocks (is short-term mean reversion working now?)
    spread_vr    median variance ratio VR(10) of the eligible pairs' spreads
                 over 120 days (< 1 = spreads mean-reverting)
    mkt_dd       equal-weight market drawdown from its 250-day high
    liquidity    SET100 traded value, 20-day mean / 1-year median
    fx_vol       USD/THB 20-day vol / its 1-year median (foreign-flow stress)
    earnings     inside a results season (Feb 10 - Mar 5, May 1-20,
                 Aug 1-20, Nov 1-20): yes / no
New pair filters (value of the pair itself on the signal day):
    own_corr60   60-day market-adjusted return corr of the two legs
    jump5        largest 1-day spread move in the last 5 days / its usual sd
                 (a news gap rather than drift?)
    vol_spike    larger leg's 5-day traded value / its 60-day average
    z_speed      |z change over the last 5 days|
    own_mr60     mean-reversion speed of the spread over the last 60 days
                 (-AR slope of the daily change on the lagged level)

Protocol (fixed before looking at 2025-26):
1. Continuous filters: tercile cut-offs from learning trades; skip entries in
   the worse END tercile.  ``earnings``: skip inside the window.
2. Learning t = kept minus skipped mean net per trade, clustered by month.
3. Every filter with learning t >= 2 is chosen; the combined filter applies
   all chosen ones together.  With 18 filters x 2 exits, about 2 would pass
   t >= 2 by luck alone, so the test period decides.
4. Portfolios re-run with the filters blocking entries.

Writes cointegration_output/fsr_<date>.xlsx and fsr_*.png.
"""

import warnings
from concurrent.futures import ProcessPoolExecutor

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.ticker
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import quarterly_pipeline_v2 as v2

v2.QUARTERS = pd.date_range("2021-07-01", "2026-10-01", freq="QS")
v2.DATA_START = "2018-01-01"
v2.PRICE_FILE = v2.OUT_DIR / "fsr_prices.csv"
v2.VALUE_FILE = v2.OUT_DIR / "fsr_value.csv"

import basket_deepdive as dd          # noqa: E402
import cointegration_set100 as base   # noqa: E402
import filter_study as fs             # noqa: E402
import quarterly_pipeline as qp       # noqa: E402
import regime_filter as rf            # noqa: E402

warnings.simplefilter("ignore")

QUARTERS = v2.QUARTERS
TEST_START = v2.TEST_START
VARIANTS = rf.VARIANTS
OLD = ["mkt_vol", "mkt_trend", "dispersion", "pair_corr", "breadth", "strat_pnl60",
       "strat_hit60"]
NEW_MKT = ["reversal60", "spread_vr", "mkt_dd", "liquidity", "fx_vol", "earnings"]
PAIR = ["own_corr60", "jump5", "vol_spike", "z_speed", "own_mr60"]
FILTERS = OLD + NEW_MKT + PAIR
BINARY = {"earnings"}
MIN_T = 2.0
OUT_DIR = base.OUT_DIR
FX_FILE = OUT_DIR / "fsr_fx.csv"
LABEL = {**rf.LABEL, "reversal60": "5-day reversal P&L, 60d", "spread_vr": "spread variance ratio",
         "mkt_dd": "market drawdown", "liquidity": "market traded value",
         "fx_vol": "USD/THB vol ratio", "earnings": "results season",
         "own_corr60": "pair's own corr 60d", "jump5": "largest 1-day spread jump",
         "vol_spike": "volume spike", "z_speed": "z speed (5d)", "own_mr60": "pair reversion speed 60d"}
NEW = set(NEW_MKT + PAIR)


def members_by_day(hist, index):
    out = pd.Series(index=index, dtype=object)
    for period, members in hist.items():
        y_, h = int(period[:4]), period[-1]
        s = pd.Timestamp(y_, 1 if h == "1" else 7, 1)
        e = pd.Timestamp(y_, 6 if h == "1" else 12, 30 if h == "1" else 31)
        if period == min(hist):
            s = index[0]
        for d in index[(index >= s) & (index <= e)]:
            out[d] = members
    return out


def earnings_window(index):
    md = index.month * 100 + index.day
    return ((md >= 210) & (md <= 305)) | ((md >= 501) & (md <= 520)) | \
           ((md >= 801) & (md <= 820)) | ((md >= 1101) & (md <= 1120))


def fx_series(download):
    if download or not FX_FILE.exists():
        import yfinance as yf
        d = yf.download("THB=X", start=v2.DATA_START, end="2026-11-28", progress=False,
                        auto_adjust=True)["Close"]
        d = d.squeeze()
        d.index = pd.to_datetime(d.index).tz_localize(None)
        d.rename("THB").to_csv(FX_FILE)
    return pd.read_csv(FX_FILE, index_col=0, parse_dates=True).squeeze()


def main(download=False):
    D = v2.prepare(download)
    close, value, resid, mkt_vol, mret = D["close"], D["value"], D["resid"], D["mkt_vol"], D["mret"]
    feats, res, hist = D["feats"], D["res"], D["hist"]
    elig = feats[feats.eligible]
    idx = close.index
    days = close.loc[QUARTERS[0]:base.AS_OF].index
    n_elig = elig.groupby("k").size()
    pairs = sorted({(r.Y, r.X) for r in elig.itertuples()})
    qk = pd.Series(rf.quarter_of(idx), idx)
    print(f"{len(pairs)} eligible pairs, {len(elig)} pair-quarters, "
          f"{elig.groupby('quarter').size().to_dict()}")

    # ---------------- market-wide features ----------------
    M = pd.DataFrame(index=idx)
    M["mkt_vol"] = mkt_vol
    M["mkt_trend"] = mret.rolling(60).sum().abs() / (mret.rolling(250).std() * np.sqrt(60))
    mem = members_by_day(hist, idx)
    lr = np.log(close).diff()
    r20, r5 = np.log(close).diff(20), np.log(close).diff(5)
    disp, rev = pd.Series(np.nan, idx), pd.Series(np.nan, idx)
    val_tot = pd.Series(np.nan, idx)
    for period, members in hist.items():
        y_, h = int(period[:4]), period[-1]
        s = pd.Timestamp(y_, 1 if h == "1" else 7, 1)
        e = pd.Timestamp(y_, 6 if h == "1" else 12, 30 if h == "1" else 31)
        if period == min(hist):
            s = idx[0]
        cols = [m for m in members if m in close and m not in v2.HARD_EXCLUDE]
        sl = (idx >= s) & (idx <= e)
        disp[sl] = r20.loc[sl, cols].std(axis=1)
        x = r5.loc[sl, cols]
        w = -(x.sub(x.mean(axis=1), axis=0))
        w = w.div(w.abs().sum(axis=1), axis=0)
        nxt = lr[cols].shift(-1).loc[sl]
        rev[sl] = (w * nxt).sum(axis=1, min_count=10)
        val_tot[sl] = value.reindex(idx).loc[sl, [c for c in cols if c in value]].sum(axis=1)
    M["dispersion"] = disp / disp.rolling(245).median()
    rev = rev.shift(1)                  # return of the day-t-1 portfolio, known at t
    M["reversal60"] = rev.rolling(60, min_periods=40).sum()
    eqm = mret.fillna(0).cumsum()
    M["mkt_dd"] = eqm - eqm.rolling(250, min_periods=60).max()
    M["liquidity"] = val_tot.rolling(20).mean() / val_tot.rolling(245).median()
    fx = fx_series(download).reindex(idx).ffill(limit=5)
    fxv = np.log(fx).diff().rolling(20).std()
    M["fx_vol"] = fxv / fxv.rolling(245).median()
    M["earnings"] = earnings_window(idx).astype(float)

    # ---------------- pair features ----------------
    P, corr60, zs, vr = {}, {}, {}, {}
    for p in pairs:
        y, x = p
        a = fs.arrays(close, resid, mkt_vol, y, x, 250, 20)
        z = pd.Series(rf.zscore_series(a), idx)
        sp = pd.Series(a["ly"] - a["beta"] * a["lx"], idx)
        ds = sp.diff()
        corr60[p] = resid[y].rolling(60).corr(resid[x])
        zs[p] = z
        vr[p] = sp.diff(10).rolling(120).var() / (10 * ds.rolling(120).var())
        lag = sp.shift(1)
        dm = ds - ds.rolling(60).mean()
        lm = lag - lag.rolling(60).mean()
        lam = (dm * lm).rolling(60).sum() / (lm * lm).rolling(60).sum()
        vs = pd.concat([value[c].rolling(5).mean() / value[c].rolling(60).mean()
                        for c in (y, x)], axis=1).max(axis=1).reindex(idx)
        P[p] = pd.DataFrame({
            "own_corr60": corr60[p],
            "jump5": ds.abs().rolling(5).max() / ds.rolling(250).std(),
            "vol_spike": vs,
            "z_speed": (z - z.shift(5)).abs(),
            "own_mr60": -lam})
    pc, br, svr = (pd.Series(np.nan, idx) for _ in range(3))
    for k in range(len(QUARTERS)):
        ps = [(r.Y, r.X) for r in elig[elig.k == k].itertuples()]
        dts = qk.index[qk == k]
        if not ps or not len(dts):
            continue
        pc.loc[dts] = pd.concat([corr60[p].loc[dts] for p in ps], axis=1).median(axis=1)
        zz = pd.concat([zs[p].loc[dts] for p in ps], axis=1)
        br.loc[dts] = (zz.abs() >= 2).sum(axis=1) / zz.notna().sum(axis=1)
        svr.loc[dts] = pd.concat([vr[p].loc[dts] for p in ps], axis=1).median(axis=1)
    M["pair_corr"], M["breadth"], M["spread_vr"] = pc, br, svr

    # ---------------- unfiltered trades and strategy P&L ----------------
    strat, trades = {}, []
    for vk, v in VARIANTS.items():
        tot = pd.Series(0.0, idx)
        for r in elig.itertuples():
            dates, pnl, tr = res[(r.Y, r.X)][r.k][v]
            tot = tot.add(pd.Series(pnl, dates) / n_elig[r.k], fill_value=0)
            trades += [{"variant": vk, "pair": r.pair, "Y": r.Y, "X": r.X, "k": r.k, **t}
                       for t in tr]
        strat[vk] = tot
    trades = pd.DataFrame(trades)
    for c in ("signal", "entry", "exit"):
        trades[c] = pd.to_datetime(trades[c])
    trades["period"] = np.where(trades.signal >= TEST_START, "test", "learn")
    trades["month"] = trades.signal.dt.to_period("M").astype(str)
    Mv = {}
    for vk in VARIANTS:
        m = M.copy()
        m["strat_pnl60"] = strat[vk].rolling(60).sum()
        tv = trades[trades.variant == vk]
        cl = tv.groupby("exit").net.agg(["size", lambda s: (s > 0).sum()])
        cl.columns = ["n", "win"]
        cl = cl.reindex(idx, fill_value=0)
        n60, w60 = cl.n.rolling(60).sum(), cl.win.rolling(60).sum()
        m["strat_hit60"] = (w60 / n60).where(n60 >= 10)
        Mv[vk] = m
    mkt_names = OLD + NEW_MKT
    for f in FILTERS:
        trades[f] = np.nan
    for vk in VARIANTS:
        sel = trades.variant == vk
        for f in mkt_names:
            trades.loc[sel, f] = Mv[vk][f].reindex(trades.loc[sel, "signal"]).values
    for (y, x), g in trades.groupby(["Y", "X"]).groups.items():
        for f in PAIR:
            trades.loc[g, f] = P[(y, x)][f].reindex(trades.loc[g, "signal"]).values

    # ---------------- learning ----------------
    rules, buckets = {}, []
    for vk in VARIANTS:
        tv = trades[trades.variant == vk]
        lrn = tv[tv.period == "learn"]
        for f in FILTERS:
            if f in BINARY:
                c1 = c2 = 0.5
                side = "high"
            else:
                vals = lrn[f].dropna()
                c1, c2 = vals.quantile([1 / 3, 2 / 3])
                lo, hi = lrn.net[lrn[f] <= c1].mean(), lrn.net[lrn[f] > c2].mean()
                side = "low" if lo < hi else "high"
            out = {"variant": vk, "filter": f, "new": f in NEW, "cut_low": c1, "cut_high": c2,
                   "skip": side}
            for per in ("learn", "test"):
                t_ = tv[tv.period == per]
                if f in BINARY:
                    labs = np.where(t_[f] > 0.5, "high", "low")
                else:
                    labs = np.select([t_[f] <= c1, t_[f] <= c2, t_[f] > c2],
                                     ["low", "mid", "high"], "n/a")
                for lab in (("low", "high") if f in BINARY else ("low", "mid", "high")):
                    s = t_.net[labs == lab]
                    buckets.append({"variant": vk, "filter": f, "period": per, "tercile": lab,
                                    "trades": len(s), "avg_net_%": s.mean() * 100})
                skip = (t_[f] <= c1) if side == "low" else (t_[f] > c2)
                keep = ~skip.values
                diff, t = rf.cluster_t(t_.net.values, keep, t_.month.values)
                out.update({f"{per}_kept": int(keep.sum()), f"{per}_skipped": int((~keep).sum()),
                            f"{per}_kept_avg_%": t_.net[keep].mean() * 100,
                            f"{per}_skipped_avg_%": t_.net[~keep].mean() * 100,
                            f"{per}_diff_%": diff * 100, f"{per}_t": t})
            rules[(vk, f)] = out
    rules_df = pd.DataFrame(rules.values())
    buckets = pd.DataFrame(buckets)
    chosen = {vk: rules_df[(rules_df.variant == vk) & (rules_df.learn_t >= MIN_T)]["filter"].tolist()
              for vk in VARIANTS}

    # ---------------- portfolios with filters blocking entries ----------------
    def on_mask(vk, f, series):
        r = rules[(vk, f)]
        skip = (series <= r["cut_low"]) if r["skip"] == "low" else (series > r["cut_high"])
        return ~skip.fillna(False).values

    mkt_masks = {(vk, f): on_mask(vk, f, Mv[vk][f]) for vk in VARIANTS for f in mkt_names}
    qs_of = elig.groupby(["Y", "X"]).k.apply(list).to_dict()
    jobs = []
    for (y, x), qs in qs_of.items():
        masks = {(vk, "none"): None for vk in VARIANTS}
        pm = {(vk, f): on_mask(vk, f, P[(y, x)][f]) for vk in VARIANTS for f in PAIR}
        for vk in VARIANTS:
            for f in FILTERS:
                masks[(vk, f)] = mkt_masks[(vk, f)] if f in mkt_names else pm[(vk, f)]
            if chosen[vk]:
                comb = np.ones(len(idx), bool)
                for f in chosen[vk]:
                    comb &= masks[(vk, f)]
                masks[(vk, "combined")] = comb
        jobs.append((y, x, close[[y, x]], resid[[y, x]], mkt_vol, qs, masks))
    with ProcessPoolExecutor() as pool:
        runs = dict(pool.map(rf.run_filtered, jobs, chunksize=4))
    names = ["none"] + FILTERS + ["combined"]
    curves, counts = {}, []
    for vk in VARIANTS:
        for f in names:
            tot = np.zeros(len(days))
            n_tr, net = {"learn": 0, "test": 0}, {"learn": 0.0, "test": 0.0}
            seen = False
            for p, out in runs.items():
                for (k, vk_, fn_), (dates, pnl, ntr, tnet) in out.items():
                    if vk_ != vk or fn_ != f:
                        continue
                    seen = True
                    pos = days.get_indexer(dates)
                    ok = pos >= 0
                    np.add.at(tot, pos[ok], pnl[ok] / n_elig[k])
                    per = "test" if QUARTERS[k] >= TEST_START else "learn"
                    n_tr[per] += ntr
                    net[per] += tnet
            if not seen:
                continue
            curves[(vk, f)] = pd.Series(tot, days)
            counts.append({"variant": vk, "filter": f,
                           **{f"{p_}_trades": n_tr[p_] for p_ in n_tr},
                           **{f"{p_}_avg_trade_%": net[p_] / n_tr[p_] * 100 if n_tr[p_] else np.nan
                              for p_ in n_tr}})
    counts = pd.DataFrame(counts)

    def stats(s):
        out = {}
        for lab, part in [("learn", s[s.index < TEST_START]), ("test", s[s.index >= TEST_START])]:
            eq = part.cumsum()
            out[f"{lab}_%"] = part.sum() * 100
            out[f"{lab}_dd_%"] = (eq - eq.cummax()).min() * 100
            out[f"{lab}_sharpe"] = part.mean() / part.std() * np.sqrt(245) if part.std() > 0 else np.nan
        return out
    port = pd.DataFrame([{"variant": vk, "filter": f, "chosen": f in chosen[vk] or f == "combined",
                          **stats(c)} for (vk, f), c in curves.items()])
    port = port.merge(counts, on=["variant", "filter"])

    plots(rules_df, buckets, chosen, curves, Mv, P, strat, trades)

    path = OUT_DIR / f"fsr_{base.AS_OF:%Y%m%d}.xlsx"
    with pd.ExcelWriter(path) as xl:
        port.round(3).to_excel(xl, sheet_name="Portfolios", index=False)
        rules_df.round(4).to_excel(xl, sheet_name="Filter_rules", index=False)
        buckets.round(3).to_excel(xl, sheet_name="Terciles", index=False)
        trades.round(5).to_excel(xl, sheet_name="Trades", index=False)
        pd.concat({vk: Mv[vk].loc[QUARTERS[0]:] for vk in VARIANTS}, axis=1).round(4) \
            .to_excel(xl, sheet_name="Daily_market_filters")
        pd.DataFrame([
            ("universe", "point-in-time SET100 linked pairs (H2 2021 - H2 2026), hygiene "
                         "eligibility, all eligible traded, EA / BCPG / PRM excluded"),
            ("lists", "H2 2022, H1 2023 and later from SET constituent files; H1 2022 and H2 2021 "
                      "rebuilt from the SET review announcements"),
            ("rules", "beta250 / z20, entry 2, exit 0 rolling or anchored, max 60 days, no gate"),
            ("learning", "trades signalled Jul 2021 - Dec 2024"),
            ("filter", "skip entries in the worse end tercile (earnings: inside the window)"),
            ("choice", f"every filter with month-clustered learning t >= {MIN_T}"),
            ("test", "2025-01 .. 2026-11"),
            ("costs", "0.02% per side per leg + 3% p.a. borrow"),
        ], columns=["item", "value"]).to_excel(xl, sheet_name="Config", index=False)

    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    print("missing on Yahoo:", [n for n in D["names"] if n not in D["found"]])
    print(trades.groupby(["variant", "period"]).net.agg(["size", "mean"]).round(5))
    print(rules_df[["variant", "filter", "skip", "learn_kept", "learn_skipped", "learn_diff_%",
                    "learn_t", "test_kept", "test_skipped", "test_diff_%", "test_t"]]
          .round(3).to_string(index=False))
    print("chosen:", chosen)
    print(port.round(2).to_string(index=False))
    print(f"Written: {path}")


# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------

def plots(rules_df, buckets, chosen, curves, Mv, P, strat, trades):
    start, end = QUARTERS[0], base.AS_OF

    # 1. learning t vs test t for every filter
    fig, axes = plt.subplots(1, 2, figsize=(14, 6.2), gridspec_kw={"wspace": 0.25})
    qp._title(fig, "Does a filter that worked in 2021-24 still work in 2025-26?",
              "Each dot = one filter. x = month-clustered t of (kept − skipped) in learning, y = the "
              "same in the test. Filled = new this round, hollow = round 1. Right of the dashed line "
              "= chosen (t ≥ 2).", top=0.82)
    for ax, vk in zip(axes, VARIANTS):
        dd._style(ax, f"{vk} exit")
        r = rules_df[rules_df.variant == vk]
        for _, rr in r.iterrows():
            col = dd.SERIES[0] if rr["learn_t"] >= MIN_T else "#9c9c9c"
            ax.scatter(rr["learn_t"], np.clip(rr["test_t"], -4.8, 4.8), s=60, zorder=3,
                       facecolor=col if rr["new"] else "white", edgecolor=col, linewidth=1.5)
            if abs(rr["test_t"]) > 5:
                continue
            ax.annotate(rr["filter"], (rr["learn_t"], np.clip(rr["test_t"], -4.8, 4.8)), xytext=(5, 3),
                        textcoords="offset points", fontsize=7.5, color=dd.TEXT_2)
        ax.axhline(0, color="#9c9c9c", lw=0.8)
        ax.axvline(0, color="#9c9c9c", lw=0.8)
        ax.axvline(MIN_T, color=dd.TEXT, lw=1, ls="--")
        ax.axhline(2, color="#cfcfcf", lw=0.8, ls=":")
        ax.axhline(-2, color="#cfcfcf", lw=0.8, ls=":")
        ax.xaxis.set_major_locator(matplotlib.ticker.AutoLocator())
        ax.xaxis.set_major_formatter(matplotlib.ticker.ScalarFormatter())
        ax.set_ylim(-5, 5)
        for _, rr in r[r.test_t.abs() > 5].iterrows():
            ax.annotate(f"{rr['filter']}: test t {rr['test_t']:+.0f}\n(only {rr['test_skipped']} trades skipped)",
                        (rr["learn_t"], 4.6 * np.sign(rr["test_t"])), fontsize=7.5, color=dd.TEXT_2,
                        ha="center", va="top")
        ax.set_xlabel("learning t (2021-24)", color=dd.TEXT_2, fontsize=9)
        ax.set_ylabel("test t (2025-26)", color=dd.TEXT_2, fontsize=9)
    fig.savefig(OUT_DIR / "fsr_carry.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 2. terciles of the new filters
    for vk in VARIANTS:
        fl = [f for f in FILTERS if f in NEW]
        fig, axes = plt.subplots(3, 4, figsize=(14, 9.6), gridspec_kw={"hspace": 0.7, "wspace": 0.3})
        qp._title(fig, f"New filters: average net per trade by tercile ({vk} exit, all eligible pairs)",
                  "Cut-offs from Jul 2021 - Dec 2024 trades. Blue = learning, orange = test (2025-26). "
                  "Panel title: end skipped, learning / test t.", top=0.89)
        for ax, f in zip(axes.flat, fl):
            b = buckets[(buckets.variant == vk) & (buckets["filter"] == f)]
            r = rules_df[(rules_df.variant == vk) & (rules_df["filter"] == f)].iloc[0]
            labs = ["low", "high"] if f in BINARY else ["low", "mid", "high"]
            xx = np.arange(len(labs))
            for i, (per, col) in enumerate([("learn", dd.SERIES[0]), ("test", dd.SERIES[1])]):
                v = b[b.period == per].set_index("tercile").reindex(labs)
                ax.bar(xx + (i - 0.5) * 0.38, v["avg_net_%"], width=0.36, color=col, zorder=2,
                       label=per)
            ax.axhline(0, color="#9c9c9c", lw=0.8)
            ax.set_xticks(xx, ["outside", "inside"] if f in BINARY else labs)
            mark = "  ← chosen" if f in chosen[vk] else ""
            ax.set_title(f"{LABEL[f]}{mark}\nskip {r['skip']} · t {r['learn_t']:+.1f} / "
                         f"{r['test_t']:+.1f}", loc="left", fontsize=9.5, color=dd.TEXT)
            rf.qp_bar(ax)
        axes.flat[0].legend(frameon=False, fontsize=8, labelcolor=dd.TEXT)
        for ax in axes.flat[len(fl):]:
            ax.axis("off")
        fig.savefig(OUT_DIR / f"fsr_terciles_{vk}.png", dpi=200, bbox_inches="tight",
                    facecolor=dd.SURFACE)
        plt.close(fig)

    # 3. equity: no filter, each chosen filter, combined
    fig, axes = plt.subplots(1, 2, figsize=(14, 5.6), gridspec_kw={"wspace": 0.3})
    qp._title(fig, "All eligible pairs: no filter vs the filters chosen on 2021-24",
              "Cumulative net return, % of capital (equal weight over eligible pairs). Grey = all "
              "other filters (not chosen). Dashed = test starts.", top=0.82)
    cmap = plt.get_cmap("tab10")
    for ax, vk in zip(axes, VARIANTS):
        dd._style(ax, f"{vk} exit")
        for f in FILTERS:
            if f in chosen[vk]:
                continue
            c = curves[(vk, f)].cumsum() * 100
            ax.plot(c.index, c, lw=0.6, color="#d0d0d0", zorder=1)
        for i, f in enumerate(chosen[vk]):
            c = curves[(vk, f)].cumsum() * 100
            ax.plot(c.index, c, lw=1.6, color=cmap(i), label=f"{LABEL[f]} ({c.iloc[-1]:+.1f})")
        if (vk, "combined") in curves and len(chosen[vk]) > 1:
            c = curves[(vk, "combined")].cumsum() * 100
            ax.plot(c.index, c, lw=2.4, color=dd.SERIES[0], label=f"all chosen combined ({c.iloc[-1]:+.1f})")
        c = curves[(vk, "none")].cumsum() * 100
        ax.plot(c.index, c, lw=2.4, color=dd.TEXT, label=f"no filter ({c.iloc[-1]:+.1f})")
        ax.axhline(0, color="#bdbdbd", lw=0.8)
        ax.axvline(TEST_START, color=dd.TEXT, lw=1.2, ls="--")
        ax.legend(loc="upper left", bbox_to_anchor=(0, -0.12), ncol=2, frameon=False,
                  fontsize=7.5, labelcolor=dd.TEXT)
        ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 7]))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %y"))
        ax.tick_params(axis="x", labelsize=7.5)
    fig.savefig(OUT_DIR / "fsr_equity.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 4. test-period gain of every filter vs no filter
    fig, axes = plt.subplots(1, 2, figsize=(13, 6.4), gridspec_kw={"wspace": 0.55})
    qp._title(fig, "Return with each filter minus no filter (% of capital)",
              "Blue = learning (Jul 2021 - Dec 2024; cut-offs fitted there, so in-sample), orange = "
              "test (2025-26). Bold = chosen on learning.", top=0.8)
    for ax, vk in zip(axes, VARIANTS):
        base_ = curves[(vk, "none")]
        rows = []
        for f in FILTERS + (["combined"] if (vk, "combined") in curves else []):
            c = curves[(vk, f)] - base_
            rows.append((f, c[c.index < TEST_START].sum() * 100, c[c.index >= TEST_START].sum() * 100))
        rows = rows[::-1]
        yy = np.arange(len(rows))
        ax.barh(yy + 0.2, [r[1] for r in rows], height=0.38, color=dd.SERIES[0], label="learning", zorder=2)
        ax.barh(yy - 0.2, [r[2] for r in rows], height=0.38, color=dd.SERIES[1], label="test", zorder=2)
        ax.set_yticks(yy, [LABEL.get(r[0], r[0]) for r in rows])
        for lab in ax.get_yticklabels():
            fname = next((k for k, v in LABEL.items() if v == lab.get_text()), lab.get_text())
            if fname in chosen[vk] or fname == "combined":
                lab.set_fontweight("bold")
        ax.axvline(0, color="#9c9c9c", lw=0.8)
        ax.set_title(f"{vk} exit", loc="left", fontsize=11, color=dd.TEXT, fontweight="bold")
        ax.set_facecolor(dd.SURFACE)
        ax.grid(axis="x", color=dd.GRID, lw=0.8, zorder=0)
        for s in ("top", "right", "left"):
            ax.spines[s].set_visible(False)
        ax.tick_params(colors=dd.TEXT_2, labelsize=8, length=0)
        ax.legend(frameon=False, fontsize=8, labelcolor=dd.TEXT, loc="lower left",
                  bbox_to_anchor=(0, 1.04), ncol=2)
    fig.savefig(OUT_DIR / "fsr_gain.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 5. new market filters over time
    vk = rf.MAIN
    fl = [f for f in NEW_MKT if f not in BINARY]
    m = Mv[vk].loc[start:end]
    h = 2.0 * (len(fl) + 1) + 1.4
    fig, axes = plt.subplots(len(fl) + 1, 1, figsize=(12, h), sharex=True,
                             gridspec_kw={"hspace": 0.55})
    qp._title(fig, f"New market-wide filters over time ({vk} exit)",
              "Top: cumulative P&L of all eligible pairs, no filter. Grey band = the tercile the rule "
              "skips (cut-offs from 2021-24). Dashed = test starts.", top=1 - 1.5 / h)
    eq = strat[vk].loc[start:end].cumsum() * 100
    dd._style(axes[0], "strategy, all eligible (%)")
    axes[0].plot(eq.index, eq, color=dd.TEXT, lw=1.6)
    axes[0].axhline(0, color="#bdbdbd", lw=0.8)
    for ax, f in zip(axes[1:], fl):
        r = rules_df[(rules_df.variant == vk) & (rules_df["filter"] == f)].iloc[0]
        dd._style(ax, LABEL[f] + ("  ← chosen" if f in chosen[vk] else ""))
        s = m[f]
        ax.plot(s.index, s, color=dd.SERIES[0], lw=1.0)
        lo, hi = np.nanmin(s), np.nanmax(s)
        if r["skip"] == "low":
            ax.axhspan(lo, r["cut_low"], color="#d9d9d9", lw=0, zorder=0)
        else:
            ax.axhspan(r["cut_high"], hi, color="#d9d9d9", lw=0, zorder=0)
    for ax in axes:
        ax.axvline(TEST_START, color=dd.TEXT, lw=1.2, ls="--")
        ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 7]))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %y"))
    axes[-1].set_xlim(start, end)
    fig.savefig(OUT_DIR / "fsr_timeline.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)


if __name__ == "__main__":
    import sys
    main(download="--download" in sys.argv)
