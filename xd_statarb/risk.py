"""Month whitelist + % stop loss + position caps, with drawdown on capital.

Main trade with the S50F hedge (yield@A >= 3%, A_rule close -> X-1 close).
Month = XD month (known at entry).  Whitelist: Feb, Mar, Apr, Aug, Sep, Oct.

Stop loss: per trade, on the cumulative spread at the close.  On SET a manual
trader can watch the spread before the close and send an ATC order, so
'same close' is the base case; 'next close' (one day late) is the stress case.

Capital view: capital split into K slots; a trade uses one slot; when more
than K trades are open every open trade is scaled down so the long book never
exceeds capital.  Drawdown is then % of capital.

    python risk.py     (after futures_hedge.py)
"""

import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from data import Market
from events import Hedger
from hedge_compare import load_tdex
from futures_hedge import load_futures
from rules import trade_paths, apply_exit
from stats import t_cluster

warnings.filterwarnings("ignore", category=RuntimeWarning)
OUT = Path(__file__).resolve().parent / "output"
MONTHS = [2, 3, 4, 8, 9, 10]
NET, GROSS, ALT, ALT2 = "#257de0", "#8c8c8c", "#f47230", "#00b894"


def build(paths, sl=None, lag=0, months=None, sector_cap=None, max_open=None):
    """Trades after the month filter, position caps (first come first served) and stop."""
    paths = sorted(paths, key=lambda p: (p["entry"], p["sym"]))
    rows, open_ = [], []
    for p in paths:
        if months is not None and p["exit"].month not in months:
            continue
        open_ = [o for o in open_ if o["exit_date"] > p["entry"]]
        if sector_cap is not None and sum(o["sector"] == p["sector"] for o in open_) >= sector_cap:
            continue
        if max_open is not None and len(open_) >= max_open:
            continue
        g, k = apply_exit(p["r"], sl, None, lag)
        row = {"sym": p["sym"], "sector": p["sector"], "entry": p["entry"], "planned_exit": p["exit"],
               "exit_date": p["days"][k - 1], "gross": g, "net": g - p["cost"], "cost": p["cost"],
               "stopped": k < len(p["r"]), "days": p["days"][:k], "r": p["r"][:k].copy()}
        rows.append(row)
        open_.append(row)
    T = pd.DataFrame(rows)
    T["ym"] = T.planned_exit.dt.to_period("M").astype(str)
    T["period"] = np.where(T.planned_exit.dt.year <= 2020, "2015-20", "2021-26")
    return T


def books(T):
    """Daily net P&L summed over trades (units of one trade) and number open."""
    idx = pd.DatetimeIndex(sorted({d for ds in T.days for d in ds}))
    pnl = pd.Series(0.0, index=idx)
    n = pd.Series(0, index=idx)
    for ds, r, c in zip(T.days, T.r, T.cost):
        rr = r.copy()
        rr[0] -= c / 2
        rr[-1] -= c / 2
        pnl.loc[ds] += rr
        n.loc[ds] += 1
    return pnl, n


def capital(T, k):
    pnl, n = books(T)
    # scale each day's P&L by the weight per trade on that day
    w = np.minimum(1 / k, 1 / n.clip(lower=1))
    r = pnl * w
    eq = r.cumsum()
    years = (eq.index[-1] - eq.index[0]).days / 365.25
    return {"per year %": 100 * r.sum() / years, "capital max DD %": 100 * (eq - eq.cummax()).min(),
            "worst month %": 100 * r.resample("ME").sum().min(), "curve": eq}


def summary(T, label, k=10):
    x = T.net
    pnl, n = books(T)
    c = pnl.cumsum()
    cap = capital(T, k)
    return {"rule": label, "trades": len(T), "net mean %": 100 * x.mean(), "median %": 100 * x.median(),
            "t_cl": t_cluster(x, T.ym), "win %": 100 * (x > 0).mean(), "worst trade %": 100 * x.min(),
            "stopped %": 100 * T.stopped.mean(),
            "DD (trade units) %": 100 * (c - c.cummax()).min(), "max open": int(n.max()),
            f"K={k}: per year %": cap["per year %"], f"K={k}: max DD %": cap["capital max DD %"],
            f"K={k}: worst month %": cap["worst month %"],
            "2015-20 mean %": 100 * x[T.period == "2015-20"].mean(),
            "2021-26 mean %": 100 * x[T.period == "2021-26"].mean()}


def plot(curves, path, title):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, (a1, a2) = plt.subplots(2, 1, figsize=(9, 6.2), dpi=150, sharex=True,
                                 gridspec_kw={"height_ratios": [3, 1.2]})
    ends = sorted(((100 * eq.iloc[-1], label) for label, eq in curves.items()), reverse=True)
    span = max(100 * eq.max() for eq in curves.values())
    placed, last = {}, None
    for v, label in ends:                       # keep end labels at least 4% of the axis apart
        y_lab = v if last is None else min(v, last - 0.045 * span)
        placed[label], last = y_lab, y_lab
    for (label, eq), color in zip(curves.items(), [GROSS, NET, ALT, ALT2]):
        y = 100 * eq
        a1.plot(y.index, y.values, lw=2, color=color, label=label)
        a1.annotate(f"{y.iloc[-1]:+.1f}%", (y.index[-1], placed[label]), xytext=(6, 0),
                    textcoords="offset points", va="center", fontsize=8, color=color)
        dd = y - y.cummax()
        a2.plot(dd.index, dd.values, lw=1.5, color=color)
    a1.axhline(0, color="#cccccc", lw=1)
    a1.set_ylabel("cumulative net return on capital (%)")
    a1.set_title(title, fontsize=10, loc="left")
    a1.legend(frameon=False, fontsize=8, loc="upper left")
    a2.set_ylabel("drawdown (% of capital)")
    for a in (a1, a2):
        for side in ("top", "right"):
            a.spines[side].set_visible(False)
        a.grid(axis="y", color="#eeeeee")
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

    base = {
        "all months, no stop": build(paths),
        "Feb-Apr & Aug-Oct, no stop": build(paths, months=MONTHS),
    }
    rows = [summary(v, k) for k, v in base.items()]
    for lag, lag_name in [(0, "same close"), (1, "next close")]:
        for sl in [0.02, 0.03, 0.04, 0.05, 0.07, 0.10]:
            rows.append(summary(build(paths, sl, lag, MONTHS), f"months + SL {int(sl * 100)}% ({lag_name})"))
    for cap in [2, 3]:
        rows.append(summary(build(paths, None, 0, MONTHS, sector_cap=cap), f"months + ≤{cap} per sector"))
        rows.append(summary(build(paths, 0.05, 0, MONTHS, sector_cap=cap), f"months + ≤{cap} per sector + SL 5%"))
    rows.append(summary(build(paths, 0.05, 0, MONTHS, sector_cap=2, max_open=8), "months + ≤2/sector + ≤8 open + SL 5%"))
    R = pd.DataFrame(rows).set_index("rule")

    # month table
    T_all = build(paths)
    T_all["xd_month"] = T_all.planned_exit.dt.month
    M = T_all.groupby("xd_month").agg(trades=("net", "size"), mean=("net", "mean"), total=("net", "sum"),
                                      win=("net", lambda x: (x > 0).mean()))
    M[["mean", "total", "win"]] *= 100

    curves = {
        "all months, no stop": capital(build(paths), 10)["curve"],
        "Feb-Apr & Aug-Oct": capital(build(paths, months=MONTHS), 10)["curve"],
        "+ SL 5%": capital(build(paths, 0.05, 0, MONTHS), 10)["curve"],
        "+ SL 5% + ≤2 per sector": capital(build(paths, 0.05, 0, MONTHS, sector_cap=2), 10)["curve"],
    }
    plot(curves, OUT / "risk_capital.png", "Return on capital, 10 slots, after costs (S50F hedge)")
    W = build(paths, 0.05, 0, MONTHS, sector_cap=2)
    yr = W.groupby(W.planned_exit.dt.year)["net"].agg(["size", "sum", "mean"])
    yr[["sum", "mean"]] *= 100
    text = ["# Month whitelist, % stop loss and caps (S50F hedge, yield@A ≥3%, A_rule → X−1)\n",
            "K = 10 slots of capital. Trade units = % of one trade's notional.\n",
            "## By XD month (all trades, no stop)\n", M.round(2).to_markdown(),
            "\n\n## Rules\n", R.round(2).to_markdown(),
            "\n\n## Feb-Apr & Aug-Oct + SL 5% + ≤2 per sector, by year (trade units)\n", yr.round(2).to_markdown(), "\n"]
    (OUT / "risk.md").write_text("\n".join(text))
    print("\n".join(text))


if __name__ == "__main__":
    main()
