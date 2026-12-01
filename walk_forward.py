"""Walk-forward pair selection on SET100: reselect every 6 months.

At each rebalance (1 Jan / 1 Jul, from Jul 2022) pairs are chosen with the
previous 2 years of prices only, traded for the next 6 months, and every
open trade is closed at the end of the period.  Nothing is excluded by
hindsight (EA and JAS stay in).

Selection (both orderings tested; the hedge uses the ordering with the
lower Engle-Granger p):
* ``coint``          - EG p < 0.05 both orderings, Johansen trace > 95%,
                       half-life 2-60 days (the original pair screen).
* ``coint same sector`` - the above, both stocks in one SET sector.
* ``bounded not coint`` - EG p >= 0.05 both ways, Johansen fails, but the
                       formation z stays within +-3, crosses zero >= 20
                       times, hedge ratio >= 0.3.
* ``all pairs``      - every pair with a positive hedge ratio (baseline).

Trading rules:
* ``fixed``   - OLS hedge, mean and sd from the selection window.
* ``roll``    - beta from the last 120 days, z from the last 20 days
                (the triangle rule); beta frozen while a trade is open.
Entry |z| >= 2 (only if beta > 0), exit when z crosses 0, stop |z| >= 4,
max 60 days, signal at close t / trade at close t+1.  Costs: 0.02% per
buy or sell on each leg, 3% a year borrow on the short leg.

Portfolio: equal capital per selected pair in each period (a pair not in
a trade earns nothing), so returns are per unit of capital set aside.

EG here is an ADF test with one lagged difference on the OLS residual,
MacKinnon p-values for 2 variables (faster than statsmodels' autolag
search; same test family).

Writes cointegration_output/walkforward_<date>.xlsx and walkforward_*.png.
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
from statsmodels.tsa.adfvalues import mackinnonp
from statsmodels.tsa.coint_tables import c_sjt

import basket_cointegration as bc
import basket_deepdive as dd
import cointegration_set100 as base

warnings.simplefilter("ignore")

REBALANCES = pd.date_range("2022-07-01", "2026-07-01", freq="6MS")
FORMATION_YEARS = 2
MIN_FORMATION_DAYS = 400
ENTRY, EXIT, STOP, MAX_HOLD = 2.0, 0.0, 4.0, 60
COST_SIDE, BORROW, DAYS = 0.0002, 0.03, 245
ROLL_BETA, ROLL_Z = 120, 20
METHODS = ["coint", "coint same sector", "bounded not coint", "all pairs"]
RULES = ["fixed", "roll"]
OUT_DIR = base.OUT_DIR


# ---------------------------------------------------------------------------
# Selection (vectorised over all pairs)
# ---------------------------------------------------------------------------

def eg_batch(L, ii, jj):
    """EG on ordered pairs (Y = column ii, X = column jj) of log prices L."""
    y, x = L[:, ii], L[:, jj]
    xm, ym = x.mean(0), y.mean(0)
    beta = ((x - xm) * (y - ym)).sum(0) / ((x - xm) ** 2).sum(0)
    alpha = ym - beta * xm
    e = y - alpha - beta * x
    de = np.diff(e, axis=0)
    yy, x1, x2 = de[1:], e[1:-1], de[:-1]
    n = yy.shape[0]
    X = np.stack([np.ones_like(x1), x1, x2], axis=2)          # n, P, 3
    xtx = np.einsum("npi,npj->pij", X, X)
    xty = np.einsum("npi,np->pi", X, yy)
    coef = np.linalg.solve(xtx, xty[:, :, None])[:, :, 0]
    resid = yy - np.einsum("npi,pi->np", X, coef)
    s2 = (resid ** 2).sum(0) / (n - 3)
    se = np.sqrt(s2 * np.linalg.inv(xtx)[:, 1, 1])
    t = coef[:, 1] / se
    p = np.array([mackinnonp(v, regression="c", N=2) for v in t])
    sd = e.std(0)
    lag = e[:-1] - e[:-1].mean(0)
    lam = (lag * de).sum(0) / (lag ** 2).sum(0)
    hl = np.where(lam < 0, -np.log(2) / lam, np.inf)
    z = e / sd
    sign = np.sign(z)
    cross = (sign[1:] * sign[:-1] < 0).sum(0)
    return dict(p=p, alpha=alpha, beta=beta, sd=sd, hl=hl,
                max_z=np.abs(z).max(0), cross=cross)


def select(close, reb):
    start = reb - pd.DateOffset(years=FORMATION_YEARS)
    form = close.loc[start:reb - pd.Timedelta(days=1)]
    ok = (form.notna().mean() >= 0.95) & close.loc[reb:].iloc[:5].notna().all()
    form = form.loc[:, ok].ffill().bfill()
    if len(form) < MIN_FORMATION_DAYS:
        return None
    names = list(form.columns)
    L = np.log(form.values)
    pairs = np.array(list(itertools.combinations(range(len(names)), 2)))
    a, b = pairs[:, 0], pairs[:, 1]
    ab, ba = eg_batch(L, a, b), eg_batch(L, b, a)
    trace, _ = bc.johansen_batch(bc.Moments(L), pairs)
    joh = trace > c_sjt(2, 0)[1]
    use_ab = ab["p"] <= ba["p"]
    pick = lambda k: np.where(use_ab, ab[k], ba[k])
    df = pd.DataFrame({
        "Y": np.where(use_ab, np.array(names)[a], np.array(names)[b]),
        "X": np.where(use_ab, np.array(names)[b], np.array(names)[a]),
        "p_min": np.minimum(ab["p"], ba["p"]),
        "p_max": np.maximum(ab["p"], ba["p"]),
        "johansen": joh,
        **{k: pick(k) for k in ["alpha", "beta", "sd", "hl", "max_z", "cross"]},
    })
    sec = base.SECTOR_OF
    df["same_sector"] = [sec.get(y) == sec.get(x) and sec.get(y) is not None
                         for y, x in zip(df.Y, df.X)]
    coint = (df.p_max < 0.05) & df.johansen & df.hl.between(2, 60)
    bounded = ((df.p_min >= 0.05) & ~df.johansen & (df.max_z <= 3)
               & (df.cross >= 20) & (df.beta >= 0.3))
    df["coint"] = coint
    df["coint same sector"] = coint & df.same_sector
    df["bounded not coint"] = bounded
    df["all pairs"] = df.beta > 0
    df["rebalance"] = reb
    return df


# ---------------------------------------------------------------------------
# Lean backtest
# ---------------------------------------------------------------------------

def pair_arrays(close, y, x):
    p = close[[y, x]].ffill(limit=5)
    lp = np.log(p)
    cov = lp[y].rolling(ROLL_BETA).cov(lp[x])
    beta120 = cov / lp[x].rolling(ROLL_BETA).var()
    r = lp.rolling(ROLL_Z)
    return dict(index=p.index, py=p[y].values, px=p[x].values,
                ly=lp[y].values, lx=lp[x].values, beta120=beta120.values,
                my=r.mean()[y].values, mx=r.mean()[x].values,
                vy=r.var()[y].values, vx=r.var()[x].values,
                cxy=lp[y].rolling(ROLL_Z).cov(lp[x]).values)


def zscore(a, t, rule, b, fixed):
    if rule == "fixed":
        alpha, _, sd = fixed
        return (a["ly"][t] - alpha - b * a["lx"][t]) / sd
    var = a["vy"][t] - 2 * b * a["cxy"][t] + b * b * a["vx"][t]
    if not var > 0:
        return np.nan
    s = a["ly"][t] - b * a["lx"][t]
    m = a["my"][t] - b * a["mx"][t]
    return (s - m) / np.sqrt(var)


def trade(a, t0, t1, rule, fixed):
    """Daily net P&L over [t0, t1] and the list of trade nets."""
    py, px = a["py"], a["px"]
    pnl = np.zeros(t1 - t0 + 1)
    nets, pos, pending = [], None, None
    for t in range(t0, t1 + 1):
        k = t - t0
        if np.isnan(py[t]) or np.isnan(px[t]):
            continue
        if pos is not None and t > pos["i"]:
            g = pos["sy"] * (py[t] - py[t - 1]) + pos["sx"] * (px[t] - px[t - 1])
            short = -min(pos["sy"] * py[t], 0) - min(pos["sx"] * px[t], 0)
            fee = BORROW / DAYS * short
            pnl[k] += g - fee
            pos["net"] += g - fee
        if pending is not None:
            if pending[0] == "enter" and t == t1:
                pass                    # no new trade on the period's last day
            elif pending[0] == "enter":
                d, b = pending[1], pending[2]
                wy, wx = d / (1 + b), -d * b / (1 + b)
                pos = dict(i=t, d=d, b=b, sy=wy / py[t], sx=wx / px[t],
                           net=-COST_SIDE)
                pnl[k] -= COST_SIDE
            else:
                fee = COST_SIDE * (abs(pos["sy"] * py[t]) + abs(pos["sx"] * px[t]))
                pnl[k] -= fee
                nets.append(pos["net"] - fee)
                pos = None
            pending = None
        if t == t1:
            if pos is not None:
                fee = COST_SIDE * (abs(pos["sy"] * py[t]) + abs(pos["sx"] * px[t]))
                pnl[k] -= fee
                nets.append(pos["net"] - fee)
            break
        if pos is not None:
            z = zscore(a, t, rule, pos["b"], fixed)
            if pos["d"] * z >= -EXIT:
                pending = ("exit",)
            elif abs(z) >= STOP or t - pos["i"] >= MAX_HOLD:
                pending = ("exit",)
        else:
            b = fixed[1] if rule == "fixed" else a["beta120"][t]
            if not b > 0:
                continue
            z = zscore(a, t, rule, b, fixed)
            if z <= -ENTRY:
                pending = ("enter", +1, b)
            elif z >= ENTRY:
                pending = ("enter", -1, b)
    return pnl, nets


def run_chunk(args):
    """args: close, list of (Y, X, [(period_idx, method, alpha, beta, sd)])."""
    warnings.simplefilter("ignore")
    close, jobs, periods = args
    sums, counts, trades = {}, {}, []
    for y, x, uses in jobs:
        a = pair_arrays(close, y, x)
        idx = a["index"]
        for pi, methods, fixed in uses:
            t0 = idx.searchsorted(periods[pi][0])
            t1 = idx.searchsorted(periods[pi][1], side="right") - 1
            for rule in RULES:
                pnl, nets = trade(a, t0, t1, rule, fixed)
                for m in methods:
                    key = (m, rule, pi)
                    sums[key] = sums.get(key, 0) + pnl
                    trades += [(m, rule, pi, y, x, n) for n in nets]
    return sums, trades


# ---------------------------------------------------------------------------

def main():
    close = pd.read_csv(OUT_DIR / "set100_close_6y.csv", index_col=0,
                        parse_dates=True).drop(columns=["^SET"],
                                               errors="ignore")
    close = close.ffill(limit=5)
    last = close.index[-1]
    periods, selections = [], []
    for k, reb in enumerate(REBALANCES):
        end = (REBALANCES[k + 1] - pd.Timedelta(days=1)
               if k + 1 < len(REBALANCES) else last)
        sel = select(close, reb)
        if sel is None:
            continue
        sel["period"] = len(periods)
        periods.append((reb, end))
        selections.append(sel)
    sel = pd.concat(selections, ignore_index=True)

    # group work by pair so rolling arrays are built once per pair
    work = {}
    flags = sel[METHODS].values
    for k in np.flatnonzero(flags.any(axis=1)):
        r = sel.iloc[k]
        methods = [m for m, f in zip(METHODS, flags[k]) if f]
        work.setdefault((r.Y, r.X), []).append(
            (int(r.period), methods, (r.alpha, r.beta, r.sd)))
    items = [(y, x, u) for (y, x), u in work.items()]
    chunks = [items[i:i + 60] for i in range(0, len(items), 60)]
    with ProcessPoolExecutor() as pool:
        results = list(pool.map(run_chunk, [(close, c, periods) for c in chunks]))

    sums, trades = {}, []
    for s, t in results:
        for k, v in s.items():
            sums[k] = sums.get(k, 0) + v
        trades += t
    trades = pd.DataFrame(trades, columns=["method", "rule", "period", "Y",
                                           "X", "net"])
    counts = sel.groupby("period")[METHODS].sum()

    # stitch portfolio daily returns
    curves, per_period = {}, []
    for m, rule in itertools.product(METHODS, RULES):
        parts = []
        for pi, (s, e) in enumerate(periods):
            idx = close.loc[s:e].index
            n = counts.at[pi, m]
            v = sums.get((m, rule, pi))
            r = (pd.Series(v / n, idx) if n and v is not None
                 else pd.Series(0.0, idx))
            parts.append(r)
            t = trades[(trades.method == m) & (trades.rule == rule)
                       & (trades.period == pi)]
            per_period.append({"method": m, "rule": rule,
                               "period": f"{s:%Y-%m}", "pairs": int(n),
                               "trades": len(t), "return": r.sum(),
                               "avg_trade": t.net.mean() if len(t) else np.nan})
        curves[(m, rule)] = pd.concat(parts).fillna(0)
    per_period = pd.DataFrame(per_period)

    summary = []
    for (m, rule), c in curves.items():
        eq = c.cumsum()
        t = trades[(trades.method == m) & (trades.rule == rule)]
        pp = per_period[(per_period.method == m) & (per_period.rule == rule)]
        summary.append({
            "method": m, "rule": rule,
            "avg_pairs_per_period": pp.pairs.mean(),
            "trades": len(t),
            "avg_trade_net": t.net.mean(),
            "trade_t_stat": t.net.mean() / t.net.std() * np.sqrt(len(t))
            if len(t) > 1 else np.nan,
            "win_rate": (t.net > 0).mean(),
            "total_return": c.sum(),
            "ann_return": c.mean() * DAYS,
            "ann_vol": c.std() * np.sqrt(DAYS),
            "sharpe": c.mean() / c.std() * np.sqrt(DAYS) if c.std() > 0 else np.nan,
            "max_dd": (eq - eq.cummax()).min(),
            "periods_positive": f"{(pp['return'] > 0).sum()} / {len(pp)}",
        })
    summary = pd.DataFrame(summary)

    plot_curves(curves, periods, OUT_DIR / "walkforward_equity.png")
    plot_periods(per_period, OUT_DIR / "walkforward_periods.png")

    path = OUT_DIR / f"walkforward_{base.AS_OF:%Y%m%d}.xlsx"
    with pd.ExcelWriter(path) as xl:
        summary.round(4).to_excel(xl, sheet_name="Summary", index=False)
        per_period.round(4).to_excel(xl, sheet_name="Per_period", index=False)
        counts.assign(period=[f"{s:%Y-%m}" for s, _ in periods]) \
            .to_excel(xl, sheet_name="Pairs_selected")
        pd.DataFrame({f"{m} | {r}": c.cumsum() for (m, r), c in curves.items()}) \
            .round(5).to_excel(xl, sheet_name="Equity")
        sel[sel[["coint", "bounded not coint"]].any(axis=1)] \
            .round(4).to_excel(xl, sheet_name="Selections", index=False)
        trades.round(5).to_excel(xl, sheet_name="Trades", index=False)

    pd.set_option("display.width", 250)
    s = summary.copy()
    for c in ["avg_trade_net", "total_return", "ann_return", "ann_vol", "max_dd"]:
        s[c] = (s[c] * 100).round(2)
    print(s.round(3).to_string(index=False))
    pv = per_period.pivot_table(index="period", columns=["method", "rule"],
                                values="return") * 100
    print("\nreturn per period (%):\n", pv.round(1).to_string())
    print("\npairs selected:\n", counts.to_string())
    print(f"Written: {path}")


# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------

COLORS = dict(zip(METHODS, dd.SERIES + ["#9c9c9c"]))
COLORS["coint same sector"] = "#6a4ce2"
COLORS["bounded not coint"] = dd.SERIES[1]
COLORS["coint"] = dd.SERIES[0]
COLORS["all pairs"] = "#4d4d4d"


def plot_curves(curves, periods, path):
    fig, axes = plt.subplots(2, 1, figsize=(11, 9), sharex=True,
                             gridspec_kw={"hspace": 0.4})
    fig.patch.set_facecolor(dd.SURFACE)
    fig.subplots_adjust(top=0.87)
    fig.suptitle("Walk-forward: reselect pairs every 6 months", x=0.06,
                 y=0.985, va="top", ha="left", fontsize=15, color=dd.TEXT,
                 fontweight="bold")
    fig.text(0.06, 0.945, va="top", fontsize=10, color=dd.TEXT_2,
             s="Portfolio cumulative net return, % of capital (equal per "
               "selected pair). Pairs chosen with the previous 2 years only. "
               "Dotted lines = rebalances.")
    for ax, rule, title in [(axes[0], "fixed", "Fixed hedge from the "
                             "selection window (entry ±2, exit 0)"),
                            (axes[1], "roll", "Rolling β120 / z20 "
                             "(the triangle rule)")]:
        dd._style(ax, title)
        for s, _ in periods:
            ax.axvline(s, color="#d9d9d9", lw=0.8, ls=":")
        for m in METHODS:
            eq = curves[(m, rule)].cumsum() * 100
            ax.plot(eq.index, eq, color=COLORS[m], lw=1.8 if m != "all pairs"
                    else 1.4, ls="-" if m != "all pairs" else "--",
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


def plot_periods(per_period, path):
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8), sharey=True)
    fig.patch.set_facecolor(dd.SURFACE)
    fig.subplots_adjust(top=0.76, wspace=0.08)
    fig.suptitle("Return in each 6-month period (%)", x=0.06, y=0.97,
                 va="top", ha="left", fontsize=15, color=dd.TEXT,
                 fontweight="bold")
    fig.text(0.06, 0.88, va="top", fontsize=10, color=dd.TEXT_2,
             s="Each period's pairs were chosen before it started.")
    for ax, rule in zip(axes, RULES):
        pv = per_period[per_period.rule == rule].pivot(
            index="period", columns="method", values="return")[METHODS] * 100
        x = np.arange(len(pv))
        w = 0.2
        for k, m in enumerate(METHODS):
            ax.bar(x + (k - 1.5) * w, pv[m], width=w - 0.02,
                   color=COLORS[m], label=m, zorder=2)
        ax.axhline(0, color="#9c9c9c", lw=0.8)
        ax.set_xticks(x, pv.index, rotation=45, ha="right")
        ax.set_title("fixed hedge" if rule == "fixed" else "rolling β120 / z20",
                     loc="left", fontsize=11, color=dd.TEXT, fontweight="bold")
        ax.set_facecolor(dd.SURFACE)
        ax.grid(axis="y", color=dd.GRID, lw=0.8, zorder=0)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.tick_params(colors=dd.TEXT_2, labelsize=8.5, length=0)
    axes[0].legend(loc="upper left", frameon=False, fontsize=8, ncol=2,
                   labelcolor=dd.TEXT)
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)




# ---------------------------------------------------------------------------
# Single split (bounded_pairs.py windows): combined equity of its groups
# ---------------------------------------------------------------------------

def single_split():
    """Equal-capital portfolios over the screen's test window, fixed hedge.

    * bounded in training (865, chosen without test data)  -> honest
    * bounded in both windows (73, chosen with test data)  -> hindsight
    * all pairs                                            -> baseline
    """
    import bounded_pairs as bp
    close = pd.read_csv(OUT_DIR / "set100_close_6y.csv", index_col=0,
                        parse_dates=True).drop(columns=["^SET"],
                                               errors="ignore").ffill(limit=5)
    allp = pd.read_excel(OUT_DIR / f"bounded_{base.AS_OF:%Y%m%d}.xlsx",
                         sheet_name="All_pairs")
    groups = {
        "all pairs": allp.index,
        "bounded in training (no test data used)":
            allp.index[allp.not_cointegrated & allp.bounded_train],
        "bounded in both windows (uses test data)":
            allp.index[allp.not_cointegrated & allp.bounded_train
                       & allp.bounded_test],
    }
    logp = np.log(close)
    curves, stats = {}, []
    test_idx = close.loc[bp.TEST[0]:bp.TEST[1]].index
    pnl_by_pair, trades_by_pair = {}, {}
    for k, r in allp.iterrows():
        tr = logp.loc[bp.TRAIN[0]:bp.TRAIN[1], [r.Y, r.X]].dropna()
        alpha = tr[r.Y].mean() - r.beta * tr[r.X].mean()
        sd = (tr[r.Y] - alpha - r.beta * tr[r.X]).std()
        a = pair_arrays(close, r.Y, r.X)
        t0 = a["index"].searchsorted(bp.TEST[0])
        t1 = a["index"].searchsorted(bp.TEST[1], side="right") - 1
        pnl, nets = trade(a, t0, t1, "fixed", (alpha, r.beta, sd))
        pnl_by_pair[k] = pd.Series(pnl, a["index"][t0:t1 + 1]).reindex(test_idx).fillna(0)
        trades_by_pair[k] = nets
    for g, ix in groups.items():
        c = pd.concat([pnl_by_pair[k] for k in ix], axis=1).mean(axis=1)
        nets = np.concatenate([trades_by_pair[k] for k in ix]) if len(ix) else []
        curves[g] = c
        eq = c.cumsum()
        stats.append({"group": g, "pairs": len(ix), "trades": len(nets),
                      "avg_trade_net": np.mean(nets) if len(nets) else np.nan,
                      "t_stat": np.mean(nets) / np.std(nets) * np.sqrt(len(nets))
                      if len(nets) > 1 else np.nan,
                      "total_return": c.sum(),
                      "max_dd": (eq - eq.cummax()).min()})
    stats = pd.DataFrame(stats)

    fig, ax = plt.subplots(figsize=(11, 4.8))
    fig.patch.set_facecolor(dd.SURFACE)
    fig.subplots_adjust(top=0.76)
    fig.suptitle("Single split: combined equity, test window Dec 2025 – Nov 2026",
                 x=0.06, y=0.97, va="top", ha="left", fontsize=15,
                 color=dd.TEXT, fontweight="bold")
    fig.text(0.06, 0.885, va="top", fontsize=10, color=dd.TEXT_2,
             s="Equal capital per pair, fixed training hedge, entry ±2 / exit 0,"
               " real costs. Only the middle line was chosen without test data.")
    dd._style(ax, "Cumulative net return, % of capital")
    colors = ["#4d4d4d", dd.SERIES[0], dd.SERIES[1]]
    for (g, c), col in zip(curves.items(), colors):
        eq = c.cumsum() * 100
        s = stats.set_index("group").loc[g]
        ax.plot(eq.index, eq, color=col, lw=1.8,
                ls="--" if g == "all pairs" else "-",
                label=f"{g}: {int(s.pairs)} pairs, {int(s.trades)} trades")
        dd._end_label(ax, eq.index[-1], eq.iloc[-1], f"{eq.iloc[-1]:+.1f}%")
    ax.axhline(0, color="#bdbdbd", lw=0.8)
    ax.legend(loc="upper left", frameon=False, fontsize=8.5,
              labelcolor=dd.TEXT)
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %y"))
    ax.set_xlim(test_idx[0], test_idx[-1] + pd.Timedelta(days=40))
    fig.savefig(OUT_DIR / "walkforward_single_split.png", dpi=200,
                bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)
    return stats


if __name__ == "__main__":
    main()
    st = single_split()
    pd.set_option("display.width", 250)
    print("\nSingle split (test window):\n",
          st.assign(avg_trade_net=st.avg_trade_net * 100,
                    total_return=st.total_return * 100,
                    max_dd=st.max_dd * 100).round(2).to_string(index=False))
