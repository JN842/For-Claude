"""Trading-rule tests on the main trade with the S50F hedge
(yield@A >= 3%, A_rule close -> X-1 close):

1. May P&L year by year
2. sector subset (ELEC, ENERGY, BANK, FIN, POWER, PROP)
3. no trades whose XD falls in May or November (XD month, known at entry)
4. stop loss / take profit on the daily close of the trade's spread

All of 2-3 were picked after looking at breakdown.py, so they are in-sample;
each is also shown for 2015-20 and 2021-26 separately.  The stop/target grid
is a sensitivity table, not a tuned rule.

Stops are checked on the close (the spread is only known at the close);
'same close' exits at that close (optimistic), 'next close' a day later.

    python rules.py     (after futures_hedge.py)
"""

import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from data import Market
from events import Hedger
from hedge_compare import load_tdex
from futures_hedge import load_futures, fit, policy_rate, COST_STOCK, COST_FUT
from stats import t_cluster

warnings.filterwarnings("ignore", category=RuntimeWarning)
OUT = Path(__file__).resolve().parent / "output"
KEEP = ["ELEC", "ENERGY", "BANK", "FIN", "POWER", "PROP"]
NET, GROSS, ALT, ALT2 = "#257de0", "#8c8c8c", "#f47230", "#00b894"


def trade_paths(m, h, D, series):
    """Per trade: daily spread returns (long TR - r - beta * S50F), cost, dates."""
    out = []
    for ev in D.itertuples():
        e, x = m.idx[ev.entry], m.idx[ev.exit]
        fut = "FUT" if np.isfinite(ev.s50f) else "IDX"
        b = fit(h, ev.sym, e, [fut], series)
        if b is None:
            continue
        dt = np.diff(m.days[e:x + 1]).astype("timedelta64[D]").astype(float) / 365
        carry = policy_rate(m.days[e]) * dt
        r = np.diff(h.la[e:x + 1, h.col[ev.sym]]) - carry
        leg = np.diff(series[fut][0][e:x + 1])
        if fut == "IDX":
            leg = leg - carry
        r = np.nan_to_num(r - b[0] * leg)
        out.append({"sym": ev.sym, "sector": ev.sector, "entry": ev.entry, "exit": ev.exit,
                    "days": m.days[e + 1:x + 1], "r": r,
                    "cost": COST_STOCK + abs(b[0]) * COST_FUT})
    return out


def apply_exit(r, sl=None, tp=None, lag=0):
    """Cumulative spread at exit with a stop loss / take profit on the close."""
    c = np.cumsum(r)
    for t in range(len(c)):
        if (sl is not None and c[t] <= -sl) or (tp is not None and c[t] >= tp):
            k = min(t + lag, len(c) - 1)
            return c[k], k + 1
    return c[-1], len(c)


def summarize(T, label):
    x = T.net
    return {"rule": label, "trades": len(T), "net mean %": 100 * x.mean(), "net median %": 100 * x.median(),
            "net t_cl": t_cluster(x, T.ym), "win %": 100 * (x > 0).mean(), "net total %": 100 * x.sum(),
            "worst %": 100 * x.min(), "best %": 100 * x.max(),
            "max DD %": 100 * max_dd(T), "2015-20 mean %": 100 * x[T.period == "2015-20"].mean(),
            "2015-20 t_cl": t_cluster(x[T.period == "2015-20"], T.ym[T.period == "2015-20"]),
            "2021-26 mean %": 100 * x[T.period == "2021-26"].mean(),
            "2021-26 t_cl": t_cluster(x[T.period == "2021-26"], T.ym[T.period == "2021-26"])}


def daily_curve(T):
    s = pd.Series(0.0, index=pd.DatetimeIndex(sorted({d for p in T.path_days for d in p})))
    for days, r, cost in zip(T.path_days, T.path_r, T.cost):
        rr = r.copy()
        rr[0] -= cost / 2
        rr[-1] -= cost / 2
        s.loc[days] += rr
    return s.sort_index().cumsum()


def max_dd(T):
    c = daily_curve(T)
    return (c - c.cummax()).min() if len(c) else np.nan


def frame(paths, sl=None, tp=None, lag=0):
    rows = []
    for p in paths:
        g, k = apply_exit(p["r"], sl, tp, lag)
        rows.append({"sym": p["sym"], "sector": p["sector"], "entry": p["entry"], "exit": p["exit"],
                     "gross": g, "net": g - p["cost"], "cost": p["cost"], "held": k,
                     "path_days": p["days"][:k], "path_r": p["r"][:k]})
    T = pd.DataFrame(rows)
    T["ym"] = T.exit.dt.to_period("M").astype(str)
    T["period"] = np.where(T.exit.dt.year <= 2020, "2015-20", "2021-26")
    T["xd_month"] = T.exit.dt.month          # exit = X-1, so this is the XD month (known at entry)
    return T


def plot_may(T, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    may = T[T.xd_month == 5]
    years = range(T.exit.dt.year.min(), T.exit.dt.year.max() + 1)
    by = may.groupby(may.exit.dt.year).agg(net=("net", "sum"), n=("net", "size"),
                                            win=("net", lambda x: (x > 0).mean() * 100)).reindex(years)
    rest = T[T.xd_month != 5].groupby(T.exit.dt.year)["net"].sum().reindex(years)
    fig, ax = plt.subplots(figsize=(9, 4.2), dpi=150)
    x = np.arange(len(by))
    ax.bar(x - 0.2, 100 * by.net.fillna(0), 0.38, color=ALT, label="trades with XD in May")
    ax.bar(x + 0.2, 100 * rest.fillna(0), 0.38, color=NET, label="all other months")
    for i, (v, n) in enumerate(zip(100 * by.net.fillna(0), by.n.fillna(0).astype(int))):
        ax.annotate(f"{v:+.0f}\n(n={n})", (i - 0.2, v), xytext=(0, 3 if v >= 0 else -20),
                    textcoords="offset points", ha="center", fontsize=7, color="#191919")
    ax.set_xticks(x, [str(y) for y in years], fontsize=8)
    ax.axhline(0, color="#999999", lw=1)
    ax.set_ylim(bottom=100 * min(by.net.min(), 0) * 1.35)
    ax.set_ylabel("net P&L, % of one trade's notional")
    ax.set_title("May vs the rest of the year, after costs (S50F hedge)", fontsize=10, loc="left")
    ax.legend(frameon=False, fontsize=8)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.grid(axis="y", color="#eeeeee")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return by.assign(net=100 * by.net, rest=100 * rest)


def plot_rules(curves, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(9, 4.6), dpi=150)
    for (label, c), color in zip(curves.items(), [GROSS, NET, ALT, ALT2]):
        y = 100 * c
        ax.plot(y.index, y.values, lw=2, color=color, label=label)
        ax.annotate(f"{y.iloc[-1]:+.0f}%", (y.index[-1], y.iloc[-1]), xytext=(4, 0),
                    textcoords="offset points", va="center", fontsize=8, color="#191919")
    ax.axhline(0, color="#cccccc", lw=1)
    ax.set_ylabel("cumulative net P&L, % of one trade's notional")
    ax.set_title("Filters (in-sample), after costs, S50F hedge", fontsize=10, loc="left")
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.grid(axis="y", color="#eeeeee")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def main():
    m = Market()
    h = Hedger(m)
    tdex = load_tdex(m)
    fut_la, fut_ret, _ = load_futures(m, tdex)
    series = {"IDX": tdex, "FUT": (fut_la, fut_ret)}
    D = pd.read_csv(OUT / "futures_hedge_events.csv", parse_dates=["X", "entry", "exit"])
    D = D[D.s50f_mixed.notna()]
    paths = trade_paths(m, h, D, series)
    T = frame(paths)

    # 1. May by year
    may = plot_may(T, OUT / "may_by_year.png")

    # 2-3. filters
    sets = {
        "all trades": T,
        "6 sectors only": T[T.sector.isin(KEEP)],
        "skip XD in May & Nov": T[~T.xd_month.isin([5, 11])],
        "6 sectors + skip May & Nov": T[T.sector.isin(KEEP) & ~T.xd_month.isin([5, 11])],
    }
    F = pd.DataFrame([summarize(v, k) for k, v in sets.items()]).set_index("rule")
    plot_rules({k: daily_curve(v) for k, v in sets.items()}, OUT / "rules_filters.png")
    may_sector = T[T.xd_month == 5].groupby("sector")["net"].agg(["size", "mean", "sum"])
    may_sector[["mean", "sum"]] *= 100

    # 4. stop loss / take profit grid (all trades)
    grid = []
    for lag, lag_name in [(0, "same close"), (1, "next close")]:
        for sl in [None, 0.02, 0.03, 0.04, 0.05, 0.07]:
            for tp in [None, 0.03, 0.05, 0.08, 0.12]:
                if lag == 1 and tp is not None:
                    continue
                G = frame(paths, sl, tp, lag)
                s = summarize(G, "")
                grid.append({"exit on": lag_name, "stop loss %": "none" if sl is None else round(100 * sl),
                             "take profit %": "none" if tp is None else round(100 * tp),
                             "net mean %": s["net mean %"], "net t_cl": s["net t_cl"], "win %": s["win %"],
                             "worst %": s["worst %"], "max DD %": s["max DD %"],
                             "stopped %": 100 * ((G.held < T.held) & (G.gross < 0)).mean(),
                             "target hit %": 100 * ((G.held < T.held) & (G.gross > 0)).mean()})
    S = pd.DataFrame(grid).set_index(["exit on", "stop loss %", "take profit %"])

    # how often a trade that is down 3% at some close recovers by exit
    dip = []
    for p in paths:
        c = np.cumsum(p["r"])
        hit = np.flatnonzero(c <= -0.03)
        if len(hit):
            dip.append({"at_stop": c[hit[0]], "final": c[-1]})
    dip = pd.DataFrame(dip)

    text = ["# Trading rules, S50F hedge (yield@A ≥3%, A_rule → X−1; % of one trade's notional)\n",
            "## May, year by year (trades with XD in May vs all other months, net)\n",
            may.round(2).to_markdown(),
            "\n\n## May by sector (net)\n", may_sector.round(2).to_markdown(),
            "\n\n## Filters (in-sample: chosen after seeing the breakdown)\n", F.round(2).to_markdown(),
            "\n\n## Stop loss / take profit (all trades; checked on the close)\n", S.round(2).to_markdown(),
            f"\n\nTrades that touched −3% at a close: {len(dip)} · mean spread at that close "
            f"{100 * dip.at_stop.mean():.2f}% · mean at planned exit {100 * dip.final.mean():.2f}% · "
            f"recovered above the stop level {100 * (dip.final > dip.at_stop).mean():.0f}%\n"]
    (OUT / "rules.md").write_text("\n".join(text))
    print("\n".join(text))


if __name__ == "__main__":
    main()
