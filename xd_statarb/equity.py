"""Daily equity curves of the main trade (yield@A >= 3%, A_rule close -> X-1 close).

Each trade has the same notional (1 unit long).  P&L is marked daily:
long stock log TR - beta * hedge legs, long funded at the policy rate.
Costs (net curve): round trip charged half at entry, half at exit;
SBL accrues daily on stock shorts.  Hedge betas are fixed at entry.
The S50F leg uses the real roll-adjusted contract when its data cover the
trade, otherwise the proxy (SET50 TR via TDEX minus r), as in futures_hedge.py.

The y axis is the running sum of per-trade returns (in % of one trade's
notional).  Divide by the number of concurrent slots you fund to get a
return on capital; `max_open` in the summary says how many that is.

    python equity.py     (after futures_hedge.py)
"""

import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from data import Market
from events import Hedger
from hedge_compare import load_tdex
from futures_hedge import (load_futures, fit, policy_rate, COST_STOCK, COST_FUT, SBL)

warnings.filterwarnings("ignore", category=RuntimeWarning)
OUT = Path(__file__).resolve().parent / "output"

HEDGES = {"s50f": "Short S50 futures (beta-sized)",
          "sector_top1+s50f": "Short 1 sector peer + S50 futures"}


def daily_pnl(m, h, D, series, which):
    gross = pd.Series(0.0, index=m.days)
    cost = pd.Series(0.0, index=m.days)
    n_open = pd.Series(0, index=m.days)
    rows = []
    for ev in D.itertuples():
        e, x = m.idx[ev.entry], m.idx[ev.exit]
        real = np.isfinite(getattr(ev, "s50f"))
        fut = "FUT" if real else "IDX"
        peers = [ev.peer] if (which == "sector_top1+s50f" and isinstance(ev.peer, str) and ev.peer) else []
        legs = peers + [fut]
        b = fit(h, ev.sym, e, legs, series)
        if b is None:
            continue
        days = m.days[e + 1:x + 1]
        dt = np.diff(m.days[e:x + 1]).astype("timedelta64[D]").astype(float) / 365
        r = np.diff(h.la[e:x + 1, h.col[ev.sym]]) - policy_rate(m.days[e]) * dt
        for beta, p in zip(b, legs):
            if p in series:
                leg = np.diff(series[p][0][e:x + 1])
                if p == "IDX":
                    leg = leg - policy_rate(m.days[e]) * dt
            else:
                leg = np.diff(h.la[e:x + 1, h.col[p]])
            r = r - beta * leg
        r = np.nan_to_num(r)
        rt = COST_STOCK * 1 + sum(abs(bb) * (COST_FUT if p in series else COST_STOCK) for bb, p in zip(b, legs))
        sbl = sum(abs(bb) for bb, p in zip(b, legs) if p not in series) * SBL * dt
        c = sbl.copy()
        c[0] += rt / 2
        c[-1] += rt / 2
        gross.loc[days] += r
        cost.loc[days] += c
        n_open.loc[days] += 1
        rows.append({"sym": ev.sym, "entry": ev.entry, "exit": ev.exit, "gross": r.sum(),
                     "net": r.sum() - c.sum(), "real_futures": real})
    return gross, gross - cost, n_open, pd.DataFrame(rows)


def drawdown(c):
    return c - c.cummax()


def plot(curves, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(2, len(curves), figsize=(6.2 * len(curves), 6.2), dpi=150,
                             sharex=True, gridspec_kw={"height_ratios": [3, 1]}, squeeze=False)
    ymax = max(100 * c["gross"].max() for c in curves.values())
    ymin = min(100 * min(c["net"].min(), drawdown(c["net"]).min()) for c in curves.values())
    ymin_dd = min(100 * drawdown(c["net"]).min() for c in curves.values())
    for k, (name, c) in enumerate(curves.items()):
        ax, ad = axes[0, k], axes[1, k]
        for col, color, lab in [("gross", "#8c8c8c", "before costs"), ("net", "#257de0", "after costs")]:
            y = 100 * c[col]
            ax.plot(y.index, y.values, lw=2, color=color, label=lab)
            ax.annotate(f"{lab}\n{y.iloc[-1]:+.0f}%", (y.index[-1], y.iloc[-1]), xytext=(4, 0),
                        textcoords="offset points", va="center", fontsize=8, color="#191919")
        ax.axhline(0, color="#cccccc", lw=1)
        ax.set_ylim(-10, ymax * 1.08)
        ax.set_title(f"{HEDGES[name]}\n{c.attrs['n']} trades · net/trade {c.attrs['net_mean']:+.2f}% · "
                     f"t_cl {c.attrs['t_cl']:.1f}", fontsize=9, loc="left")
        ax.set_ylabel("cumulative P&L, % of one trade's notional" if k == 0 else "")
        ax.legend(frameon=False, fontsize=8, loc="upper left")
        dd = 100 * drawdown(c["net"])
        ad.fill_between(dd.index, dd.values, 0, color="#257de0", alpha=0.35, lw=0)
        ad.set_ylabel("drawdown, net (%)" if k == 0 else "")
        ad.annotate(f"max {dd.min():.0f}%", (dd.idxmin(), dd.min()), xytext=(-6, 0),
                    textcoords="offset points", fontsize=8, color="#191919", va="center", ha="right")
        ad.set_ylim(ymin_dd * 1.15, 3)
        for a in (ax, ad):
            for side in ("top", "right"):
                a.spines[side].set_visible(False)
            a.grid(axis="y", color="#eeeeee")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def capital_table(curves, slots=(5, 10, 13)):
    """Return on capital if capital is split into K equal slots (one trade per slot).

    When more than K trades are open, every open trade is scaled down so the
    long book never exceeds capital.  Idle capital earns nothing here.
    """
    rows = []
    for name, c in curves.items():
        for col in ("gross", "net"):
            pnl = c[col].diff().fillna(0)
            for k in slots:
                w = np.minimum(1 / k, 1 / c.open.clip(lower=1))
                r = pnl * w
                eq = r.cumsum()
                years = (c.index[-1] - c.index[0]).days / 365.25
                ann = r.sum() / years
                vol = r.std() * np.sqrt(250)
                rows.append({"hedge": name, "costs": col, "slots K": k,
                             "total %": 100 * r.sum(), "per year %": 100 * ann,
                             "max DD %": 100 * (eq - eq.cummax()).min(),
                             "Sharpe (calendar)": ann / vol if vol > 0 else np.nan})
    T = pd.DataFrame(rows).set_index(["hedge", "costs", "slots K"])
    return ("\n## Return on capital (capital split into K slots, simple sum of daily returns)\n\n"
            + T.round(2).to_markdown() + "\n")


def main():
    from stats import t_cluster
    m = Market()
    h = Hedger(m)
    tdex = load_tdex(m)
    fut_la, fut_ret, _ = load_futures(m, tdex)
    series = {"IDX": tdex, "FUT": (fut_la, fut_ret)}
    D = pd.read_csv(OUT / "futures_hedge_events.csv", parse_dates=["X", "entry", "exit"])
    curves, text = {}, ["# Equity curves (yield@A ≥3%, A_rule close → X−1 close, 1 unit notional per trade)\n"]
    for which in HEDGES:
        g, n, n_open, T = daily_pnl(m, h, D, series, which)
        c = pd.DataFrame({"gross": g.cumsum(), "net": n.cumsum(), "open": n_open})
        start = c.index[c.open.gt(0).argmax()] - pd.Timedelta(days=20)
        c = c.loc[start:]
        T["ym"] = pd.to_datetime(T.exit).dt.to_period("M").astype(str)
        c.attrs.update(n=len(T), net_mean=100 * T.net.mean(), t_cl=t_cluster(T.net, T.ym))
        curves[which] = c
        c.to_csv(OUT / f"equity_{which.replace('+', '_')}.csv")
        yr = T.assign(year=pd.to_datetime(T.exit).dt.year).groupby("year").agg(
            trades=("net", "size"), gross_sum=("gross", lambda x: 100 * x.sum()),
            net_sum=("net", lambda x: 100 * x.sum()), net_win=("net", lambda x: 100 * (x > 0).mean()))
        dd = drawdown(c.net)
        text += [f"\n## {HEDGES[which]}\n",
                 f"trades {len(T)} · gross total {100 * T.gross.sum():+.0f}% · net total {100 * T.net.sum():+.0f}% · "
                 f"net per trade {100 * T.net.mean():+.2f}% · max drawdown (net) {100 * dd.min():.1f}% · "
                 f"max open positions {int(c.open.max())} · days with ≥1 position {int(c.open.gt(0).sum())}\n",
                 yr.round(2).to_markdown()]
    text.append(capital_table(curves))
    plot(curves, OUT / "equity_curve.png")
    (OUT / "equity.md").write_text("\n".join(text) + "\n")
    print("\n".join(text))


if __name__ == "__main__":
    main()
