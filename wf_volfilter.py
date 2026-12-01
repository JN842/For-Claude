"""Walk-forward with the market-volatility filter on the 5 chosen pairs.

Pairs: JMART/JMT, BDMS/BH, BBL/TTB, IRPC/PTTGC, MTC/SAWAD (chosen in
``filter_study`` with data up to 2026, so the pair choice itself is not
out of sample; the rule choice below is).

Rules: rolling beta window (120 / 250) x entry gate on market volatility
(none, >= 1.0, >= 1.25, >= 1.5 times its 1-year median), z 20-day, entry
|z| 2, exit 0, stop 4, max 60 days, real costs.  Trades are closed at the
end of every half-year block.

Walk-forward: at the start of each half-year from Jan 2023 the rule with
the best average net per trade over the previous 2 years (4 blocks, at
least 2) on ALL 158 linked pairs is chosen and traded on the 5 pairs.

Portfolios: equal capital per pair (a pair out of a trade earns nothing).

Writes cointegration_output/wf_volfilter_<date>.xlsx and wf_volfilter_*.png.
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
import candidate_pairs as cp
import cointegration_set100 as base
import filter_study as fs
import stop_rules as sr

warnings.simplefilter("ignore")

FIVE = [("JMART", "JMT"), ("BDMS", "BH"), ("BBL", "TTB"), ("IRPC", "PTTGC"),
        ("MTC", "SAWAD")]
RULES = [(b, v) for b in (120, 250) for v in (None, 1.0, 1.25, 1.5)]
BLOCKS = [(pd.Timestamp(y, m, 1), pd.Timestamp(y, m + 5, 30 if m + 5 == 6 else 31))
          for y in range(2022, 2027) for m in (1, 7)]
WF_START = pd.Timestamp("2023-01-01")
LOOKBACK_BLOCKS = 4
OUT_DIR = base.OUT_DIR


def rule_name(r):
    b, v = r
    return f"β{b} · " + ("no filter" if v is None else f"mkt vol ≥ {v:g}")


def run_pair(args):
    """Daily P&L and trade nets per (rule, block) for one pair."""
    warnings.simplefilter("ignore")
    y, x, close, resid, mkt_vol = args
    out = {}
    for b, v in RULES:
        a = fs.arrays(close, resid, mkt_vol, y, x, b, 20)
        gate = None if v is None else fs.make_gate(a, [("mkt_vol", v, 99)])
        prm = {**fs.BASE, "bwin": b}
        idx = a["index"]
        for k, (s, e) in enumerate(BLOCKS):
            e = min(e, base.AS_OF)
            sl = np.flatnonzero((idx >= s) & (idx <= e) & np.isfinite(a["beta"]))
            if len(sl) < 60:
                continue
            pnl, tr = fs.trade(a, sl[0], sl[-1], prm, gate)
            out[((b, v), k)] = (pd.Series(pnl, idx[sl[0]:sl[-1] + 1]),
                                [t["net"] for t in tr])
    return (y, x), out


def stats(daily, nets):
    eq = daily.cumsum()
    nets = np.asarray(nets)
    return {"trades": len(nets),
            "avg_trade_%": nets.mean() * 100 if len(nets) else np.nan,
            "t_stat": nets.mean() / nets.std() * np.sqrt(len(nets))
            if len(nets) > 1 else np.nan,
            "win": (nets > 0).mean() if len(nets) else np.nan,
            "total_%": daily.sum() * 100,
            "max_dd_%": (eq - eq.cummax()).min() * 100,
            "sharpe": daily.mean() / daily.std() * np.sqrt(245)
            if daily.std() > 0 else np.nan}


def main():
    close = pd.read_csv(OUT_DIR / "set100_close_6y.csv", index_col=0,
                        parse_dates=True).drop(columns=["^SET"],
                                               errors="ignore").ffill(limit=5)
    cov = close.loc["2021-07-01":].notna().mean()
    names = [s for s in close.columns if cov[s] >= 0.75]
    resid, universe = sr.market_resid(close)
    mret = np.log(close[universe]).diff().mean(axis=1)
    vol20 = mret.rolling(20).std()
    mkt_vol = vol20 / vol20.rolling(245).median()
    pairs = list(cp.candidate_pairs(set(names)))
    assert all(p in pairs for p in FIVE)

    with ProcessPoolExecutor() as pool:
        res = dict(pool.map(run_pair, [(a, b, close[[a, b]], resid[[a, b]], mkt_vol)
                                       for a, b in pairs], chunksize=2))
    days = close.loc[BLOCKS[0][0]:base.AS_OF].index

    def portfolio(pair_list, rule_of_block):
        """Equal-capital daily P&L; rule_of_block(k) -> rule or None."""
        legs, nets = [], []
        for p in pair_list:
            parts = []
            for k in range(len(BLOCKS)):
                r = rule_of_block(k)
                if r is None or (r, k) not in res[p]:
                    continue
                s, n = res[p][(r, k)]
                parts.append(s)
                nets += n
            legs.append(pd.concat(parts).reindex(days).fillna(0)
                        if parts else pd.Series(0.0, days))
        return pd.concat(legs, axis=1).mean(axis=1), nets, legs

    # walk-forward rule choice on all linked pairs
    choice, wf_rows = {}, []
    for k, (s, e) in enumerate(BLOCKS):
        if s < WF_START:
            continue
        past = list(range(max(0, k - LOOKBACK_BLOCKS), k))
        scores = {}
        for r in RULES:
            nets = [n for p in pairs for kk in past
                    for n in res[p].get((r, kk), (None, []))[1]]
            if len(nets) >= 100:
                scores[r] = np.mean(nets)
        best = max(scores, key=scores.get)
        choice[k] = best
        wf_rows.append({"block": f"{s:%Y-%m}", "chosen_rule": rule_name(best),
                        "score_past_avg_%": scores[best] * 100,
                        **{f"past {rule_name(r)}": v * 100 for r, v in scores.items()}})
    wf_table = pd.DataFrame(wf_rows)

    fixed = {
        "β120 · no filter": (120, None),
        "β120 · mkt vol ≥ 1.25": (120, 1.25),
        "β250 · mkt vol ≥ 1.25": (250, 1.25),
    }
    curves, summary, legs_wf = {}, [], None
    for scope, plist in [("5 pairs", FIVE), ("158 linked pairs", pairs)]:
        for label, r in fixed.items():
            d, n, _ = portfolio(plist, lambda k, r=r: r)
            curves[(scope, label)] = d
            summary.append({"scope": scope, "rule": label, "period": "2022-01 →",
                            **stats(d, n)})
        d, n, legs = portfolio(plist, lambda k: choice.get(k))
        curves[(scope, "walk-forward choice")] = d
        if scope == "5 pairs":
            legs_wf = legs
        summary.append({"scope": scope, "rule": "walk-forward choice",
                        "period": "2023-01 →", **stats(d.loc[WF_START:], n)})
        for label, r in fixed.items():
            d = curves[(scope, label)].loc[WF_START:]
            n = [x for p in plist for k in choice
                 for x in res[p].get((r, k), (None, []))[1]]
            summary.append({"scope": scope, "rule": label, "period": "2023-01 →",
                            **stats(d, n)})
    summary = pd.DataFrame(summary)

    # per block results of the WF on 5 pairs
    blk = []
    for k in choice:
        s, e = BLOCKS[k]
        d = curves[("5 pairs", "walk-forward choice")].loc[s:e]
        n = [x for p in FIVE for x in res[p].get((choice[k], k), (None, []))[1]]
        blk.append({"block": f"{s:%Y-%m}", "rule": rule_name(choice[k]),
                    "trades": len(n), "return_%": d.sum() * 100})
    blk = pd.DataFrame(blk)
    wf_table = wf_table.merge(blk, on="block")

    # per pair under the WF choice
    per_pair = []
    for p, leg in zip(FIVE, legs_wf):
        n = [x for k in choice for x in res[p].get((choice[k], k), (None, []))[1]]
        per_pair.append({"pair": "/".join(p), **stats(leg.loc[WF_START:] * 1, n)})
    per_pair = pd.DataFrame(per_pair)

    hv = (mkt_vol.reindex(days) >= 1.25)
    plot_equity(curves, hv, OUT_DIR / "wf_volfilter_equity.png")
    plot_pairs(legs_wf, hv, OUT_DIR / "wf_volfilter_pairs.png")

    path = OUT_DIR / f"wf_volfilter_{base.AS_OF:%Y%m%d}.xlsx"
    with pd.ExcelWriter(path) as xl:
        summary.round(3).to_excel(xl, sheet_name="Summary", index=False)
        wf_table.round(3).to_excel(xl, sheet_name="Walk_forward_choice", index=False)
        per_pair.round(3).to_excel(xl, sheet_name="Five_pairs_WF", index=False)
        pd.DataFrame({f"{s} | {r}": c.cumsum() for (s, r), c in curves.items()}) \
            .round(5).to_excel(xl, sheet_name="Equity")
    pd.set_option("display.width", 250)
    print(summary.round(2).to_string(index=False))
    print(wf_table[["block", "chosen_rule", "score_past_avg_%", "trades",
                    "return_%"]].round(2).to_string(index=False))
    print(per_pair.round(2).to_string(index=False))
    print(f"time with mkt vol >= 1.25: {hv.mean():.0%}")
    print(f"Written: {path}")


def _shade(ax, hv):
    on = hv.astype(int).diff().fillna(hv.astype(int).iloc[0])
    starts = hv.index[on == 1]
    ends = hv.index[on == -1]
    if len(ends) < len(starts):
        ends = ends.append(pd.Index([hv.index[-1]]))
    for s, e in zip(starts, ends):
        ax.axvspan(s, e, color="#fde7d9", lw=0, zorder=0)


def plot_equity(curves, hv, path):
    fig, axes = plt.subplots(2, 1, figsize=(11, 9.5), sharex=True,
                             gridspec_kw={"hspace": 0.4})
    fig.patch.set_facecolor(dd.SURFACE)
    fig.subplots_adjust(top=0.87)
    fig.suptitle("Equity curves: market-volatility filter", x=0.06, y=0.985,
                 va="top", ha="left", fontsize=15, color=dd.TEXT,
                 fontweight="bold")
    fig.text(0.06, 0.948, va="top", fontsize=10, color=dd.TEXT_2,
             s="Cumulative net return, % of capital (equal per pair), real costs. "
               "Peach bands = market vol ≥ 1.25× normal (filter open). "
               "Walk-forward line starts Jan 2023.")
    colors = {"β120 · no filter": "#9c9c9c", "β120 · mkt vol ≥ 1.25": dd.SERIES[0],
              "β250 · mkt vol ≥ 1.25": dd.SERIES[2],
              "walk-forward choice": dd.SERIES[1]}
    for ax, scope in zip(axes, ["5 pairs", "158 linked pairs"]):
        dd._style(ax, f"{scope}" + (": JMART/JMT, BDMS/BH, BBL/TTB, IRPC/PTTGC, "
                                    "MTC/SAWAD" if scope == "5 pairs" else ""))
        _shade(ax, hv)
        for label, color in colors.items():
            c = curves[(scope, label)]
            if label == "walk-forward choice":
                c = c.loc[WF_START:]
            eq = c.cumsum() * 100
            ax.plot(eq.index, eq, color=color,
                    lw=2.2 if label == "walk-forward choice" else 1.6,
                    ls="--" if "no filter" in label else "-",
                    label=f"{label} ({eq.iloc[-1]:+.1f}%)")
        ax.axhline(0, color="#bdbdbd", lw=0.8)
        ax.legend(loc="upper left", frameon=False, fontsize=8.5, ncol=2,
                  labelcolor=dd.TEXT)
        ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 7]))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %y"))
    axes[-1].set_xlim(BLOCKS[0][0] - pd.Timedelta(days=10),
                      base.AS_OF + pd.Timedelta(days=10))
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)


def plot_pairs(legs, hv, path):
    fig, axes = plt.subplots(len(FIVE), 1, figsize=(11, 2.3 * len(FIVE) + 1.2),
                             sharex=True, gridspec_kw={"hspace": 0.55})
    fig.patch.set_facecolor(dd.SURFACE)
    fig.subplots_adjust(top=1 - 1.4 / (2.3 * len(FIVE) + 1.2))
    fig.suptitle("Walk-forward rule on each pair (Jan 2023 →)", x=0.06,
                 y=0.995, va="top", ha="left", fontsize=15, color=dd.TEXT,
                 fontweight="bold")
    fig.text(0.06, 1 - 0.6 / (2.3 * len(FIVE) + 1.2), va="top", fontsize=10,
             color=dd.TEXT_2, s="Cumulative net %, 1 gross notional per trade. "
                                "Peach bands = market vol ≥ 1.25× normal.")
    for ax, p, leg in zip(axes, FIVE, legs):
        eq = leg.loc[WF_START:].cumsum() * 100
        dd._style(ax, "/".join(p))
        _shade(ax, hv.loc[WF_START:])
        ax.plot(eq.index, eq, color=dd.SERIES[0], lw=1.6)
        ax.axhline(0, color="#bdbdbd", lw=0.8)
        dd._end_label(ax, eq.index[-1], eq.iloc[-1], f"{eq.iloc[-1]:+.1f}%")
        ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 7]))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %y"))
    axes[-1].set_xlim(WF_START - pd.Timedelta(days=10),
                      base.AS_OF + pd.Timedelta(days=60))
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)


if __name__ == "__main__":
    main()
