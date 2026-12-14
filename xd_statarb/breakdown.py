"""Breakdowns of the main trade with the S50F hedge (yield@A >= 3%, A_rule -> X-1):
by sector, the distribution of trade returns, and monthly / yearly P&L.

Units: % of one trade's notional (the same as equity_curve.png).

    python breakdown.py     (after futures_hedge.py and equity.py)
"""

from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats as st

from stats import t_cluster

OUT = Path(__file__).resolve().parent / "output"
GROSS, NET = "#8c8c8c", "#257de0"
G_COL, N_COL = "s50f_mixed", "s50f_mixed_net"


def style(ax, grid="y"):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.grid(axis=grid, color="#eeeeee")
    ax.set_axisbelow(True)


def sector_table(D):
    g = D.groupby("sector")
    T = pd.DataFrame({
        "trades": g.size(),
        "gross total %": 100 * g[G_COL].sum(),
        "net total %": 100 * g[N_COL].sum(),
        "net mean %": 100 * g[N_COL].mean(),
        "net median %": 100 * g[N_COL].median(),
        "net t_cl": g.apply(lambda x: t_cluster(x[N_COL], x.ym)),
        "net win %": 100 * g[N_COL].apply(lambda x: (x > 0).mean()),
        "worst %": 100 * g[N_COL].min(),
        "best %": 100 * g[N_COL].max(),
    }).sort_values("net total %", ascending=False)
    T["share of net %"] = 100 * T["net total %"] / T["net total %"].sum()
    return T


def plot_sector(T, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    T = T.sort_values("net total %")
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 5.2), dpi=150, sharey=True)
    y = np.arange(len(T))
    a1.barh(y - 0.2, T["gross total %"], height=0.38, color=GROSS, label="before costs")
    a1.barh(y + 0.2, T["net total %"], height=0.38, color=NET, label="after costs")
    for i, (v, n) in enumerate(zip(T["net total %"], T.trades)):
        a1.annotate(f"{v:+.0f}%  (n={n})", (max(v, T['gross total %'].iloc[i], 0), i), xytext=(4, 0),
                    textcoords="offset points", va="center", fontsize=7.5, color="#191919")
    a1.set_yticks(y, T.index)
    a1.axvline(0, color="#999999", lw=1)
    a1.set_xlabel("total P&L, % of one trade's notional")
    a1.set_title("Total P&L by sector", fontsize=10, loc="left")
    a1.legend(frameon=False, fontsize=8, loc="lower right")
    style(a1, "x")
    a2.barh(y, T["net mean %"], height=0.6, color=NET)
    for i, (v, t) in enumerate(zip(T["net mean %"], T["net t_cl"])):
        a2.annotate(f"{v:+.2f}%  t {t:.1f}", (max(v, 0), i), xytext=(4, 0), textcoords="offset points",
                    va="center", fontsize=7.5, color="#191919")
    a2.axvline(0, color="#999999", lw=1)
    a2.set_xlabel("mean net return per trade (%)")
    a2.set_title("Average trade after costs", fontsize=10, loc="left")
    style(a2, "x")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def distribution(D):
    x = 100 * D[N_COL].dropna().sort_values(ascending=False).reset_index(drop=True)
    total = x.sum()
    q = x.quantile([0.05, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95])
    rows = {"trades": len(x), "mean %": x.mean(), "median %": x.median(), "sd %": x.std(),
            "skew": st.skew(x), "excess kurtosis": st.kurtosis(x), "win %": 100 * (x > 0).mean(),
            "avg win %": x[x > 0].mean(), "avg loss %": x[x <= 0].mean(),
            "profit factor": x[x > 0].sum() / -x[x <= 0].sum()}
    rows.update({f"p{int(k * 100)} %": v for k, v in q.items()})
    for k in (5, 10, 20):
        rows[f"share of net from top {k} trades %"] = 100 * x.iloc[:k].sum() / total
    for k in (5, 10, 20):
        rest = x.iloc[k:]
        rows[f"mean net without top {k} %"] = rest.mean()
        rows[f"t_cl without top {k}"] = t_cluster(D.loc[D[N_COL].rank(ascending=False) > k, N_COL],
                                                 D.loc[D[N_COL].rank(ascending=False) > k, "ym"])
    for p in (0.01, 0.05):
        lo, hi = x.quantile(p), x.quantile(1 - p)
        rows[f"mean net winsorized {int(p * 100)}% %"] = x.clip(lo, hi).mean()
    return pd.Series(rows), x


def plot_distribution(x, D, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.6), dpi=150)
    bins = np.arange(np.floor(x.min()), np.ceil(x.max()) + 0.5, 0.5)
    a1.hist(x, bins=bins, color=NET, edgecolor="white", linewidth=0.6)
    for v, lab, ls in [(x.mean(), f"mean {x.mean():+.2f}%", "-"), (x.median(), f"median {x.median():+.2f}%", "--")]:
        a1.axvline(v, color="#191919", lw=1, ls=ls)
        a1.annotate(lab, (v, a1.get_ylim()[1] * (0.95 if ls == "-" else 0.86)), xytext=(4, 0),
                    textcoords="offset points", fontsize=8, color="#191919")
    a1.axvline(0, color="#999999", lw=1)
    a1.set_xlabel("net return per trade (%)")
    a1.set_ylabel("trades")
    a1.set_title(f"Distribution of {len(x)} trades after costs  ·  skew {st.skew(x):.2f}, "
                 f"win {100 * (x > 0).mean():.0f}%", fontsize=10, loc="left")
    style(a1)
    # total P&L as the best trades are removed one by one
    ks = np.arange(0, 41)
    tot = [x.iloc[k:].sum() for k in ks]
    a2.plot(ks, tot, color=NET, lw=2)
    a2.axhline(0, color="#999999", lw=1)
    for k in (0, 10, 20, 40):
        a2.plot(k, tot[k], "o", color=NET, ms=5)
        a2.annotate(f"{tot[k]:+.0f}%", (k, tot[k]), xytext=(4, 6), textcoords="offset points", fontsize=8)
    a2.set_xlabel("best trades removed")
    a2.set_ylabel("total net P&L, % of one trade's notional")
    a2.set_title("How much depends on the best trades", fontsize=10, loc="left")
    style(a2)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def periods(eq):
    """Monthly and yearly P&L from the daily curve (sum of daily P&L)."""
    d = eq[["gross", "net"]].diff().fillna(eq[["gross", "net"]].iloc[0])
    monthly = 100 * d.resample("ME").sum()
    yearly = 100 * d.resample("YE").sum()
    yearly.index = yearly.index.year
    cal = monthly.groupby(monthly.index.month).sum()
    cal_hit = monthly.net.groupby(monthly.index.month).apply(lambda s: (s[s != 0] > 0).mean() * 100)
    cal_n = monthly.net.groupby(monthly.index.month).apply(lambda s: int((s != 0).sum()))
    cal = cal.assign(**{"months traded": cal_n, "positive months %": cal_hit})
    return monthly, yearly, cal


def plot_periods(monthly, yearly, cal, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig = plt.figure(figsize=(12, 8), dpi=150)
    gs = fig.add_gridspec(2, 2, height_ratios=[1, 1.05])
    a1, a2, a3 = fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[0, 1]), fig.add_subplot(gs[1, :])
    w = 0.4
    x = np.arange(len(yearly))
    a1.bar(x - w / 2, yearly.gross, w, color=GROSS, label="before costs")
    a1.bar(x + w / 2, yearly.net, w, color=NET, label="after costs")
    for i, v in enumerate(yearly.net):
        a1.annotate(f"{v:+.0f}", (i + w / 2, v), xytext=(0, 2 if v >= 0 else -9), textcoords="offset points",
                    ha="center", fontsize=7, color="#191919")
    a1.set_xticks(x, [str(y)[2:] if i else str(y) for i, y in enumerate(yearly.index)], fontsize=8)
    a1.axhline(0, color="#999999", lw=1)
    a1.set_title("Yearly P&L (% of one trade's notional)", fontsize=10, loc="left")
    a1.legend(frameon=False, fontsize=8)
    style(a1)
    names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    cal = cal.reindex(range(1, 13), fill_value=0)
    x = np.arange(12)
    a2.bar(x - w / 2, cal.gross, w, color=GROSS, label="before costs")
    a2.bar(x + w / 2, cal.net, w, color=NET, label="after costs")
    for i, v in enumerate(cal.net):
        if v != 0:
            a2.annotate(f"{v:+.0f}", (i + w / 2, v), xytext=(0, 2 if v >= 0 else -9), textcoords="offset points",
                        ha="center", fontsize=7, color="#191919")
    a2.set_xticks(x, names, fontsize=8)
    a2.axhline(0, color="#999999", lw=1)
    a2.set_title("By calendar month, all years summed", fontsize=10, loc="left")
    style(a2)
    m = monthly.loc[monthly.index >= monthly.index[(monthly.net != 0).argmax()]]
    a3.bar(m.index, m.net, width=25, color=NET)
    a3.axhline(0, color="#999999", lw=1)
    big = m.net.abs().sort_values().tail(8).index
    for d in big:
        v = m.net[d]
        a3.annotate(f"{d:%b%y} {v:+.0f}", (d, v), xytext=(0, 2 if v >= 0 else -9), textcoords="offset points",
                    ha="center", fontsize=7, color="#191919")
    a3.set_title("Monthly P&L after costs (% of one trade's notional); months with no trade are 0",
                 fontsize=10, loc="left")
    style(a3)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def main():
    D = pd.read_csv(OUT / "futures_hedge_events.csv", parse_dates=["X", "entry", "exit"])
    D = D[D[N_COL].notna()]
    T = sector_table(D)
    plot_sector(T, OUT / "by_sector.png")
    S, x = distribution(D)
    plot_distribution(x, D, OUT / "distribution.png")
    eq = pd.read_csv(OUT / "equity_s50f.csv", index_col=0, parse_dates=True)
    monthly, yearly, cal = periods(eq)
    plot_periods(monthly, yearly, cal, OUT / "returns_by_period.png")
    top = D.sort_values(N_COL, ascending=False).head(15)[["sym", "sector", "entry", "exit", G_COL, N_COL]]
    top[[G_COL, N_COL]] *= 100
    text = ["# Breakdown, S50F hedge (yield@A ≥3%, A_rule → X−1; % of one trade's notional)\n",
            "## By sector\n", T.round(2).to_markdown(),
            "\n\n## Distribution of trade returns (net)\n", S.round(2).to_frame("value").to_markdown(),
            "\n\n## 15 best trades\n", top.round(2).to_markdown(index=False),
            "\n\n## Yearly P&L\n", yearly.round(1).to_markdown(),
            "\n\n## By calendar month (all years)\n", cal.round(1).to_markdown(),
            "\n\n## Monthly P&L (months with a trade)\n",
            monthly[monthly.net != 0].round(1).set_axis(monthly[monthly.net != 0].index.strftime("%Y-%m")).to_markdown(), "\n"]
    (OUT / "breakdown.md").write_text("\n".join(text))
    print("\n".join(text[:9]))


if __name__ == "__main__":
    main()
