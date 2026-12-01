"""Walk-forward on parent-subsidiary / same-group pairs (PTT group etc.).

Pairs are chosen by business relationship, fixed before any backtest, so
there is no hindsight in the choice.  Everything else is the engine and
settings of ``walk_forward``: reselect every 6 months from the previous 2
years, fixed or rolling beta120/z20 hedge, entry |z| 2 / exit 0 / stop 4 /
max 60 days, 0.02% per side per leg + 3% p.a. borrow, equal capital per
pair, all trades closed at each period end.

Methods per period:
* ``parent-sub``   - parent with listed subsidiary (PTT -> PTTEP etc.).
* ``family``       - parent-sub plus siblings and associates in one group.
* ``family coint`` - family pairs that also pass the cointegration screen
                     on the selection window (EG both ways, Johansen,
                     half-life 2-60).
* ``all pairs``    - every SET100 pair with a positive hedge (baseline).

The group links below are from general knowledge of the shareholdings
(not checked against filings); they decide which pairs are tested, not
how they are traded.

Writes cointegration_output/family_wf_<date>.xlsx and family_wf_*.png.
"""

import itertools
import warnings
from concurrent.futures import ProcessPoolExecutor

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import basket_deepdive as dd
import cointegration_set100 as base
import walk_forward as wf

warnings.simplefilter("ignore")

PTT_GROUP = ["PTT", "PTTEP", "OR", "PTTGC", "GPSC", "TOP", "IRPC"]
PARENT_SUB = [("PTT", s) for s in PTT_GROUP[1:]] + [
    ("SCC", "SCGP"), ("BCP", "BCPG"), ("KTB", "KTC"), ("JMART", "JMT"),
    ("STA", "STGT"),
]
ASSOCIATES = [("CK", "BEM"), ("BDMS", "BH"), ("BTS", "VGI"), ("JAS", "JTS")]
SIBLINGS = list(itertools.combinations(PTT_GROUP[1:], 2))
GROUP_OF = {}
for a, b in PARENT_SUB:
    GROUP_OF[frozenset((a, b))] = "PTT parent-sub" if a == "PTT" else "other parent-sub"
for a, b in SIBLINGS:
    GROUP_OF[frozenset((a, b))] = "PTT siblings"
for a, b in ASSOCIATES:
    GROUP_OF[frozenset((a, b))] = "associates"

METHODS = ["parent-sub", "family", "family coint", "all pairs"]
COLORS = {"parent-sub": dd.SERIES[0], "family": dd.SERIES[1],
          "family coint": "#6a4ce2", "all pairs": "#4d4d4d"}
OUT_DIR = base.OUT_DIR


def main():
    close = pd.read_csv(OUT_DIR / "set100_close_6y.csv", index_col=0,
                        parse_dates=True).drop(columns=["^SET"],
                                               errors="ignore").ffill(limit=5)
    last = close.index[-1]
    periods, sels = [], []
    for k, reb in enumerate(wf.REBALANCES):
        end = (wf.REBALANCES[k + 1] - pd.Timedelta(days=1)
               if k + 1 < len(wf.REBALANCES) else last)
        sel = wf.select(close, reb)
        if sel is None:
            continue
        key = [frozenset((y, x)) for y, x in zip(sel.Y, sel.X)]
        sel["group"] = [GROUP_OF.get(k_) for k_ in key]
        sel["family"] = sel.group.notna()
        sel["parent-sub"] = sel.group.isin(["PTT parent-sub", "other parent-sub"])
        sel["family coint"] = sel.family & sel.coint
        sel["period"] = len(periods)
        periods.append((reb, end))
        sels.append(sel)
    sel = pd.concat(sels, ignore_index=True)

    flags = sel[METHODS].values
    work = {}
    for k in np.flatnonzero(flags.any(axis=1)):
        r = sel.iloc[k]
        work.setdefault((r.Y, r.X), []).append(
            (int(r.period), [m for m, f in zip(METHODS, flags[k]) if f],
             (r.alpha, r.beta, r.sd)))
    items = [(y, x, u) for (y, x), u in work.items()]
    chunks = [items[i:i + 60] for i in range(0, len(items), 60)]
    with ProcessPoolExecutor() as pool:
        results = list(pool.map(wf.run_chunk,
                                [(close, c, periods) for c in chunks]))
    sums, trades = {}, []
    for s, t in results:
        for k, v in s.items():
            sums[k] = sums.get(k, 0) + v
        trades += t
    trades = pd.DataFrame(trades, columns=["method", "rule", "period", "Y",
                                           "X", "net"])
    trades["group"] = [GROUP_OF.get(frozenset((y, x)))
                       for y, x in zip(trades.Y, trades.X)]
    counts = sel.groupby("period")[METHODS].sum()

    curves, per_period = {}, []
    for m, rule in itertools.product(METHODS, wf.RULES):
        parts = []
        for pi, (s, e) in enumerate(periods):
            idx = close.loc[s:e].index
            n = counts.at[pi, m]
            v = sums.get((m, rule, pi))
            parts.append(pd.Series(v / n, idx) if n and v is not None
                         else pd.Series(0.0, idx))
            t = trades[(trades.method == m) & (trades.rule == rule)
                       & (trades.period == pi)]
            per_period.append({"method": m, "rule": rule,
                               "period": f"{s:%Y-%m}", "pairs": int(n),
                               "trades": len(t), "return": parts[-1].sum()})
        curves[(m, rule)] = pd.concat(parts).fillna(0)
    per_period = pd.DataFrame(per_period)

    def stats(c, t, pp=None):
        eq = c.cumsum()
        return {"trades": len(t), "avg_trade_net": t.net.mean(),
                "trade_t_stat": t.net.mean() / t.net.std() * np.sqrt(len(t))
                if len(t) > 1 else np.nan,
                "win_rate": (t.net > 0).mean(),
                "total_return": c.sum(),
                "sharpe": c.mean() / c.std() * np.sqrt(wf.DAYS)
                if c.std() > 0 else np.nan,
                "max_dd": (eq - eq.cummax()).min(),
                "periods_positive": None if pp is None else
                f"{(pp['return'] > 0).sum()} / {len(pp)}"}

    summary = pd.DataFrame([
        {"method": m, "rule": r,
         "avg_pairs": per_period[(per_period.method == m)
                                 & (per_period.rule == r)].pairs.mean(),
         **stats(curves[(m, r)],
                 trades[(trades.method == m) & (trades.rule == r)],
                 per_period[(per_period.method == m) & (per_period.rule == r)])}
        for m, r in curves])

    # per pair and per group (family method = every family pair, every period)
    fam = trades[trades.method == "family"]
    fam = fam.assign(pair=["/".join(sorted((y, x))) for y, x in
                           zip(fam.Y, fam.X)])
    by_pair = (fam.groupby(["group", "pair", "rule"]).net
               .agg(trades="size", total="sum", avg="mean",
                    win=lambda x: (x > 0).mean()).reset_index())
    by_group = (fam.groupby(["group", "rule"]).net
                .agg(trades="size", avg="mean",
                     t_stat=lambda x: x.mean() / x.std() * np.sqrt(len(x)),
                     win=lambda x: (x > 0).mean()).reset_index())

    plot_equity(curves, periods, OUT_DIR / "family_wf_equity.png")
    plot_pairs(by_pair, OUT_DIR / "family_wf_pairs.png")

    path = OUT_DIR / f"family_wf_{base.AS_OF:%Y%m%d}.xlsx"
    with pd.ExcelWriter(path) as xl:
        summary.round(4).to_excel(xl, sheet_name="Summary", index=False)
        by_group.round(4).to_excel(xl, sheet_name="By_group", index=False)
        by_pair.round(4).to_excel(xl, sheet_name="By_pair", index=False)
        per_period.round(4).to_excel(xl, sheet_name="Per_period", index=False)
        sel[sel.family].round(4).to_excel(xl, sheet_name="Family_selection",
                                          index=False)
        trades[trades.method != "all pairs"].round(5).to_excel(
            xl, sheet_name="Trades", index=False)

    pd.set_option("display.width", 250)
    s = summary.copy()
    for c in ["avg_trade_net", "total_return", "max_dd"]:
        s[c] = (s[c] * 100).round(2)
    print(s.round(3).to_string(index=False))
    g = by_group.copy()
    g["avg"] = (g["avg"] * 100).round(2)
    print("\n", g.round(3).to_string(index=False))
    p = by_pair.copy()
    p[["total", "avg"]] = (p[["total", "avg"]] * 100).round(2)
    print("\n", p.sort_values(["rule", "total"]).round(3).to_string(index=False))
    fc = sel[sel["family coint"]][["rebalance", "Y", "X", "p_max", "hl"]]
    print("\nfamily pairs passing coint per period:\n", fc.to_string(index=False))
    print(f"Written: {path}")


def plot_equity(curves, periods, path):
    fig, axes = plt.subplots(2, 1, figsize=(11, 9), sharex=True,
                             gridspec_kw={"hspace": 0.4})
    fig.patch.set_facecolor(dd.SURFACE)
    fig.subplots_adjust(top=0.87)
    fig.suptitle("Walk-forward on parent–subsidiary / same-group pairs",
                 x=0.06, y=0.985, va="top", ha="left", fontsize=15,
                 color=dd.TEXT, fontweight="bold")
    fig.text(0.06, 0.945, va="top", fontsize=10, color=dd.TEXT_2,
             s="Cumulative net return, % of capital (equal per pair). Pairs "
               "fixed by group links; reselection every 6 months only for "
               "'family coint'.")
    for ax, rule, title in [(axes[0], "fixed", "Fixed hedge from the "
                             "selection window"),
                            (axes[1], "roll", "Rolling β120 / z20")]:
        dd._style(ax, title)
        for s, _ in periods:
            ax.axvline(s, color="#d9d9d9", lw=0.8, ls=":")
        for m in METHODS:
            eq = curves[(m, rule)].cumsum() * 100
            ax.plot(eq.index, eq, color=COLORS[m],
                    lw=1.4 if m == "all pairs" else 1.8,
                    ls="--" if m == "all pairs" else "-",
                    label=f"{m} ({eq.iloc[-1]:+.1f}%)")
        ax.axhline(0, color="#bdbdbd", lw=0.8)
        ax.legend(loc="lower left", frameon=False, fontsize=8.5, ncol=4,
                  labelcolor=dd.TEXT)
        ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 7]))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %y"))
    axes[-1].set_xlim(periods[0][0] - pd.Timedelta(days=10),
                      periods[-1][1] + pd.Timedelta(days=10))
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)


def plot_pairs(by_pair, path):
    order = (by_pair[by_pair.rule == "fixed"].sort_values(["group", "total"])
             .pair.tolist())
    fig, axes = plt.subplots(1, 2, figsize=(12, 0.32 * len(order) + 2.2),
                             sharey=True)
    fig.patch.set_facecolor(dd.SURFACE)
    fig.subplots_adjust(top=1 - 1.3 / (0.32 * len(order) + 2.2), wspace=0.1)
    fig.suptitle("Each family pair: total net over all periods (%)", x=0.06,
                 y=0.995, va="top", ha="left", fontsize=15, color=dd.TEXT,
                 fontweight="bold")
    fig.text(0.06, 1 - 0.75 / (0.32 * len(order) + 2.2), va="top",
             fontsize=10, color=dd.TEXT_2,
             s="Sum of trade returns (1 gross notional per trade). "
               "Label = trades. Colour = group.")
    gcol = {"PTT parent-sub": dd.SERIES[0], "PTT siblings": "#84b9f3",
            "other parent-sub": dd.SERIES[1], "associates": dd.SERIES[2]}
    for ax, rule in zip(axes, ["fixed", "roll"]):
        d = by_pair[by_pair.rule == rule].set_index("pair").reindex(order)
        y = np.arange(len(order))
        ax.barh(y, d.total * 100, color=[gcol.get(g, "#9c9c9c") for g in d.group],
                height=0.7, zorder=2)
        for yy, v, n in zip(y, d.total * 100, d.trades):
            if np.isnan(v):
                continue
            ax.annotate(f"{int(n)}", (v, yy), xytext=(3 if v >= 0 else -3, 0),
                        textcoords="offset points", va="center",
                        ha="left" if v >= 0 else "right", fontsize=7.5,
                        color=dd.TEXT_2)
        ax.axvline(0, color="#9c9c9c", lw=0.8)
        ax.set_yticks(y, order)
        ax.set_title("fixed hedge" if rule == "fixed" else "rolling β120 / z20",
                     loc="left", fontsize=11, color=dd.TEXT, fontweight="bold")
        ax.set_facecolor(dd.SURFACE)
        ax.grid(axis="x", color=dd.GRID, lw=0.8, zorder=0)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.tick_params(colors=dd.TEXT_2, labelsize=8.5, length=0)
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in gcol.values()]
    axes[0].legend(handles, gcol.keys(), loc="upper left", frameon=False,
                   fontsize=8.5, labelcolor=dd.TEXT)
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)


if __name__ == "__main__":
    main()
