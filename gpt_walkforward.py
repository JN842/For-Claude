"""Walk-forward version of the quarterly adaptive spec.

Each quarter, pick the setting (re-arm level, z-band window, entry |z|,
reversion cut-off) using ONLY the results of earlier quarters, then trade the
quarter with it.  No setting is fixed in advance from the full-period result.

  grid       re-arm {none, 0.5, 0.75, 1.0, 1.25, 1.5} x z-band window
             {60, 75, 90, 105, 120} x entry {1.25, 1.5, 1.75, 2.0} x
             reversion cut-off {2.0, 2.5, 3.0}  = 360 settings
  history    quarters 2021Q3 - 2022Q2 are a burn-in (results only used for
             choosing); the walk-forward is scored 2022Q3 - 27 Nov 2026, the
             same window as the ChatGPT report
  score      Sharpe of daily NAV returns over all earlier quarters (expanding);
             variants: last 8 quarters only; top-5 settings averaged;
             re-arm fixed at 1.0 (taking the disclosed rule as given)

Everything else as gpt_replica.py (10 bp per leg, 3% borrow, 10% slots, next
close fills, our sector map; results with the report's sector set-up are
identical, see gpt_reconcile.py).

Writes cointegration_output/wf_<date>.xlsx and wf_*.png.
"""

import itertools
import time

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
g.QUARTERS = pd.date_range("2021-07-01", "2026-10-01", freq="QS")
EVAL_START = pd.Timestamp("2022-07-01")
REARMS = [None, 0.5, 0.75, 1.0, 1.25, 1.5]
CWS, ENTRIES, THRESH = [60, 75, 90, 105, 120], [1.25, 1.5, 1.75, 2.0], [2.0, 2.5, 3.0]
PUBLISHED = (1.0, 90, 1.5, 2.5)
NO_REARM = (None, 90, 1.5, 2.5)
CACHE = OUT_DIR / "wf_returns.pkl"


def build_returns():
    """Daily NAV returns of every setting over 2021Q3 - 2026Q4."""
    if CACHE.exists():
        return _labels(pd.read_pickle(CACHE))
    cols, t0 = {}, time.time()
    for rearm, cw, en in itertools.product(REARMS, CWS, ENTRIES):
        run = g.run_config({**g.BASE_CFG, "rearm": rearm, "cw": cw, "entry": en})
        for th in THRESH:
            r, *_ = g.portfolio(run, lambda res: g.select(res, min_stat=th))
            cols[(rearm, cw, en, th)] = r
        print(f"{len(cols)}/{len(REARMS) * len(CWS) * len(ENTRIES) * len(THRESH)} "
              f"settings, {time.time() - t0:.0f}s", flush=True)
    R = pd.DataFrame(cols)
    R.columns = pd.MultiIndex.from_tuples([("none" if a is None else a, b, c, d) for a, b, c, d in R.columns],
                                          names=["rearm", "cw", "entry", "min_rev"])
    R.to_pickle(CACHE)
    return _labels(R)


def _rl(x):
    """Re-arm level as a string label ('none' for no rule)."""
    return "none" if x is None or x == "none" or (isinstance(x, float) and np.isnan(x)) else str(float(x))


def _labels(R):
    R = R.copy()
    R.columns = pd.MultiIndex.from_tuples([(_rl(a), b, c, d) for a, b, c, d in R.columns],
                                          names=["rearm", "cw", "entry", "min_rev"])
    return R


def key(s):
    return (_rl(s[0]),) + tuple(s[1:])


def walk(R, lookback=None, top=1, only=None):
    """Stitch quarter returns of the setting(s) that scored best before each quarter."""
    cols = R.columns if only is None else [c for c in R.columns if only(c)]
    out, picks = [], []
    for q in g.QUARTERS:
        if q < EVAL_START:
            continue
        nxt = q + pd.offsets.QuarterBegin(startingMonth=1)
        hist = R.loc[R.index < q, cols]
        if lookback is not None:
            hist = hist.loc[hist.index >= q - pd.DateOffset(months=3 * lookback)]
        sh = hist.mean() / hist.std(ddof=1) * np.sqrt(252)
        sh = sh.dropna().sort_values(ascending=False)
        best = list(sh.index[:top])
        seg = R.loc[(R.index >= q) & (R.index < nxt), best].mean(axis=1)
        out.append(seg)
        picks.append({"quarter": f"{q.year}Q{q.quarter}", "settings": " | ".join(
            f"re-arm {b[0]}, {b[1]}d, z {b[2]}, rev {b[3]}" for b in best),
            "past_sharpe": sh.iloc[0], "rearm": best[0][0], "cw": best[0][1], "entry": best[0][2],
            "min_rev": best[0][3], "quarter_return": (1 + seg).prod() - 1,
            "published_rank": int(list(sh.index).index(key(PUBLISHED)) + 1)
            if key(PUBLISHED) in sh.index else None, "n_scored": len(sh)})
    return pd.concat(out), pd.DataFrame(picks)


def stats(r):
    s = g.stats(r)
    s["cagr"] = (1 + s["net"]) ** (252 / len(r)) - 1
    return s


def block_boot(r, n=4000, block=20, seed=3):
    rng = np.random.default_rng(seed)
    x = r.values
    m = len(x)
    out = np.empty(n)
    for i in range(n):
        st = rng.integers(0, m - block, int(np.ceil(m / block)))
        y = np.concatenate([x[s:s + block] for s in st])[:m]
        out[i] = y.mean() / y.std(ddof=1) * np.sqrt(252)
    return np.quantile(out, [0.05, 0.5, 0.95]), (out > 0).mean()


def main():
    R = build_returns()
    ev = R.loc[R.index >= EVAL_START]
    fixed = {"published spec, fixed (chosen with hindsight)": key(PUBLISHED),
             "same spec without re-arm, fixed": key(NO_REARM)}
    rows, curves, picks_all = [], {}, {}
    variants = {
        "walk-forward · all 360 settings": dict(),
        "walk-forward · last 8 quarters only": dict(lookback=8),
        "walk-forward · top 5 averaged": dict(top=5),
        "walk-forward · re-arm fixed at 1.0": dict(only=lambda c: c[0] == "1.0"),
        "walk-forward · no re-arm allowed": dict(only=lambda c: c[0] == "none"),
    }
    for name, kw in variants.items():
        r, p = walk(R, **kw)
        ci, pos = block_boot(r)
        rows.append({"portfolio": name, **stats(r), "boot_sharpe_5%": ci[0], "boot_sharpe_95%": ci[2],
                     "boot_share_positive": pos})
        curves[name] = r
        picks_all[name] = p
    for name, c in fixed.items():
        r = ev[c]
        ci, pos = block_boot(r)
        rows.append({"portfolio": name, **stats(r), "boot_sharpe_5%": ci[0], "boot_sharpe_95%": ci[2],
                     "boot_share_positive": pos})
        curves[name] = r
    sh_all = ev.mean() / ev.std(ddof=1) * np.sqrt(252)
    rows.append({"portfolio": "median of all 360 settings (fixed)", "sharpe": sh_all.median()})
    summ = pd.DataFrame(rows)

    # placebo: a random setting every quarter
    rng = np.random.default_rng(5)
    qs = [q for q in g.QUARTERS if q >= EVAL_START]
    rand = []
    for _ in range(500):
        segs = []
        for q in qs:
            nxt = q + pd.offsets.QuarterBegin(startingMonth=1)
            c = R.columns[rng.integers(len(R.columns))]
            segs.append(R.loc[(R.index >= q) & (R.index < nxt), c])
        rand.append(stats(pd.concat(segs))["sharpe"])
    rand = np.array(rand)

    # how did the published setting rank in each walk-forward step?
    pk = picks_all["walk-forward · all 360 settings"]

    plots(curves, summ, pk, rand, sh_all)
    path = OUT_DIR / f"wf_{base.AS_OF:%Y%m%d}.xlsx"
    with pd.ExcelWriter(path) as xl:
        summ.round(4).to_excel(xl, sheet_name="Summary", index=False)
        for i, (n, p) in enumerate(picks_all.items()):
            p.round(4).to_excel(xl, sheet_name=f"Picks_{i + 1}", index=False)
        pd.DataFrame({"sheet": [f"Picks_{i + 1}" for i in range(len(picks_all))],
                      "walk-forward": list(picks_all)}).to_excel(xl, sheet_name="Picks_index", index=False)
        pd.DataFrame({"setting": [str(c) for c in sh_all.index], "sharpe_2022Q3_on": sh_all.values}) \
            .sort_values("sharpe_2022Q3_on", ascending=False).round(4).to_excel(xl, sheet_name="All_settings", index=False)
        pd.Series(rand, name="sharpe").describe(percentiles=[.05, .5, .95]).round(4) \
            .to_excel(xl, sheet_name="Random_setting_each_q")
    pd.set_option("display.width", 250)
    pd.set_option("display.max_colwidth", 80)
    print(summ.round(3).to_string(index=False))
    print("random setting each quarter: Sharpe 5/50/95%:", np.round(np.quantile(rand, [.05, .5, .95]), 2))
    print(pk[["quarter", "settings", "past_sharpe", "quarter_return", "published_rank", "n_scored"]].round(3).to_string(index=False))
    print(f"Written: {path}")


def plots(curves, summ, pk, rand, sh_all):
    fig, ax = plt.subplots(figsize=(12, 5.4))
    qp._title(fig, "Walk-forward: settings chosen only from earlier quarters",
              "NAV growth, % (10 bp per leg + 3% borrow, 10% slots). Dashed = fixed settings "
              "known only with hindsight.", top=0.86)
    dd._style(ax, "")
    cols = [dd.SERIES[0], "#7aa8e6", dd.SERIES[2], "#8e6fd1", "#c9a227", dd.SERIES[1], "#9c9c9c"]
    for (n, r), c in zip(curves.items(), cols):
        sh = summ.set_index("portfolio").loc[n, "sharpe"]
        ax.plot(r.index, ((1 + r).cumprod() - 1) * 100, color=c, lw=2.0 if n.startswith("walk-forward · all") else 1.3,
                ls="--" if "fixed" in n else "-", label=f"{n}  (Sharpe {sh:.2f})")
    ax.axhline(0, color="#9c9c9c", lw=0.8)
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 7]))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %y"))
    ax.set_ylabel("NAV growth, %", color=dd.TEXT_2, fontsize=8.5)
    ax.legend(loc="upper left", frameon=False, fontsize=8, labelcolor=dd.TEXT)
    fig.savefig(OUT_DIR / "wf_equity.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    fig, axes = plt.subplots(4, 1, figsize=(12, 7.4), sharex=True, gridspec_kw={"hspace": 0.35})
    qp._title(fig, "What the walk-forward picked each quarter",
              "Setting with the best Sharpe over all earlier quarters (main walk-forward). "
              "Dotted = the published spec's value.", top=0.9)
    xx = np.arange(len(pk))
    for ax, (col, lab, ref) in zip(axes, [("rearm", "re-arm |z| <=", 1.0), ("cw", "z-band window", 90),
                                          ("entry", "entry |z|", 1.5), ("min_rev", "reversion cut-off", 2.5)]):
        v = pk[col].replace("none", np.nan).astype(float)
        ax.scatter(xx, v, color=dd.SERIES[0], s=28, zorder=3)
        for i in np.flatnonzero(v.isna()):
            ax.text(i, ref, "none", ha="center", va="center", fontsize=7, color=dd.SERIES[1])
        ax.axhline(ref, color="#9c9c9c", lw=0.8, ls=":")
        ax.set_ylabel(lab, color=dd.TEXT_2, fontsize=8)
        ax.set_facecolor(dd.SURFACE)
        ax.grid(axis="y", color=dd.GRID, lw=0.8)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        ax.tick_params(colors=dd.TEXT_2, labelsize=8, length=0)
    axes[-1].set_xticks(xx, pk.quarter, rotation=45, fontsize=7.5)
    fig.savefig(OUT_DIR / "wf_picks.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(11, 4.6))
    qp._title(fig, "Is the walk-forward better than luck?",
              "Grey = Sharpe of 360 fixed settings over 2022Q3-2026 (hindsight). Orange outline = "
              "500 runs picking a random setting each quarter. Lines = walk-forward variants.", top=0.84)
    dd._style(ax, "")
    ax.xaxis.set_major_locator(mticker.AutoLocator())
    ax.xaxis.set_major_formatter(mticker.ScalarFormatter())
    bins = np.linspace(-2.5, 2.5, 51)
    ax.hist(sh_all.values, bins=bins, color="#cfcfcf", label="fixed settings")
    ax.hist(rand, bins=bins, histtype="step", color=dd.SERIES[1], lw=1.4, label="random setting each quarter")
    for i, (n, s) in enumerate(summ.set_index("portfolio").sharpe.items()):
        if n.startswith("walk-forward"):
            ax.axvline(s, color=[dd.SERIES[0], "#7aa8e6", dd.SERIES[2], "#8e6fd1", "#c9a227"][i], lw=1.6,
                       label=f"{n.replace('walk-forward · ', 'WF: ')} {s:.2f}")
    ax.set_xlabel("Sharpe 2022Q3 - Nov 2026", color=dd.TEXT_2, fontsize=8.5)
    ax.set_ylabel("count", color=dd.TEXT_2, fontsize=8.5)
    ax.legend(loc="upper left", frameon=False, fontsize=7.5, labelcolor=dd.TEXT)
    fig.savefig(OUT_DIR / "wf_luck.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)


if __name__ == "__main__":
    main()
