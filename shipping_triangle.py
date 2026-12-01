"""PSL / RCL / TTA shipping triangle: with and without stop-loss.

Three pairs (PSL/RCL, PSL/TTA, RCL/TTA), 1/3 of capital each, traded year
by year (closed at year end), daily closes Jan 2022 - Nov 2026, signal at
close t / trade at close t+1, 0.02% per side per leg + 3% p.a. borrow.

Entry rules
* ``β120 / z20``            - the earlier triangle rule, no filter
* ``β250 / z20 + mkt vol``  - enter only when equal-weight SET100 20-day
                              vol >= 1.25x its 1-year median
Exit: z crosses 0 or 60 days, plus one of these stops
* none        - as before (the |z| 4 stop almost never fires with z20)
* z 3         - |z| >= 3 against the trade
* P&L -3/-5/-8% - trade net P&L (incl. costs) at or below that share of
                  gross notional; exit at the next close.

Writes cointegration_output/shipping_<date>.xlsx and shipping_*.png.
"""

import itertools
import warnings

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import basket_deepdive as dd
import cointegration_set100 as base
import filter_study as fs

warnings.simplefilter("ignore")

STOCKS = ["PSL", "RCL", "TTA"]
PAIRS = list(itertools.combinations(STOCKS, 2))
RULES = {"β120 / z20": (120, None), "β250 / z20 + mkt vol": (250, 1.25)}
STOPS = {"no stop": {}, "z 3": {"zstop": 3.0}, "P&L −3%": {"pstop": 0.03},
         "P&L −5%": {"pstop": 0.05}, "P&L −8%": {"pstop": 0.08}}
WINDOWS = fs.WINDOWS
COST, BORROW, DAYS = fs.COST, fs.BORROW, fs.DAYS
OUT_DIR = base.OUT_DIR
PAIR_COLORS = dict(zip([f"{a}/{b}" for a, b in PAIRS], dd.SERIES))


def trade(a, t0, t1, prm, gate, zstop=99.0, pstop=None):
    """Like filter_study.trade, plus a z stop and a P&L stop."""
    py, px = a["py"], a["px"]
    pnl = np.zeros(t1 - t0 + 1)
    out, pos, pending = [], None, None
    for t in range(t0, t1 + 1):
        k = t - t0
        if np.isnan(py[t]) or np.isnan(px[t]):
            continue
        if pos is not None and t > pos["i"]:
            g = pos["sy"] * (py[t] - py[t - 1]) + pos["sx"] * (px[t] - px[t - 1])
            fee = BORROW / DAYS * (-min(pos["sy"] * py[t], 0) - min(pos["sx"] * px[t], 0))
            pnl[k] += g - fee
            pos["net"] += g - fee
            pos["mae"] = min(pos["mae"], pos["net"])
        if pending is not None:
            if pending[0] == "enter" and t < t1:
                d, b, sig = pending[1:]
                wy, wx = d / (1 + b), -d * b / (1 + b)
                pos = dict(i=t, d=d, b=b, sy=wy / py[t], sx=wx / px[t],
                           net=-COST, mae=-COST, signal=sig)
                pnl[k] -= COST
            elif pending[0] == "exit":
                fee = COST * (abs(pos["sy"] * py[t]) + abs(pos["sx"] * px[t]))
                pnl[k] -= fee
                out.append({"signal": pos["signal"], "entry": a["index"][pos["i"]],
                            "exit": a["index"][t], "days": t - pos["i"],
                            "side": "long Y" if pos["d"] > 0 else "short Y",
                            "net": pos["net"] - fee, "mae": pos["mae"],
                            "reason": pending[1]})
                pos = None
            pending = None
        if t == t1:
            if pos is not None:
                fee = COST * (abs(pos["sy"] * py[t]) + abs(pos["sx"] * px[t]))
                pnl[k] -= fee
                out.append({"signal": pos["signal"], "entry": a["index"][pos["i"]],
                            "exit": a["index"][t], "days": t - pos["i"],
                            "side": "long Y" if pos["d"] > 0 else "short Y",
                            "net": pos["net"] - fee, "mae": pos["mae"],
                            "reason": "year end"})
            break
        if pos is not None:
            z = fs.z_at(a, t, pos["b"])
            if pos["d"] * z >= -prm["exit"]:
                pending = ("exit", "target")
            elif pstop is not None and pos["net"] <= -pstop:
                pending = ("exit", "P&L stop")
            elif abs(z) >= zstop:
                pending = ("exit", "z stop")
            elif t - pos["i"] >= prm["hold"]:
                pending = ("exit", "time")
        else:
            b = a["beta"][t]
            if not b > 0 or (gate is not None and not gate[t]):
                continue
            z = fs.z_at(a, t, b)
            if abs(z) >= prm["entry"]:
                pending = ("enter", -np.sign(z), b, a["index"][t])
    return pnl, out


def stats(daily, tr):
    eq = daily.cumsum()
    n = tr.net.values if len(tr) else np.array([])
    row = {"trades": len(n), "avg_%": n.mean() * 100 if len(n) else np.nan,
           "win": (n > 0).mean() if len(n) else np.nan,
           "worst_trade_%": n.min() * 100 if len(n) else np.nan,
           "worst_mae_%": tr.mae.min() * 100 if len(tr) else np.nan,
           "stops_hit": int(tr.reason.str.contains("stop").sum()) if len(tr) else 0,
           "total_%": daily.sum() * 100,
           "max_dd_%": (eq - eq.cummax()).min() * 100,
           "sharpe": daily.mean() / daily.std() * np.sqrt(DAYS) if daily.std() > 0 else np.nan}
    for w, (y0, y1) in WINDOWS.items():
        tw = tr[(tr.year >= y0) & (tr.year <= y1)] if len(tr) else tr
        row[f"trades {w}"] = len(tw)
        row[f"avg % {w}"] = tw.net.mean() * 100 if len(tw) else np.nan
    for y, v in daily.groupby(daily.index.year).sum().items():
        row[f"{y} %"] = v * 100
    return row


def main():
    close = pd.read_csv(OUT_DIR / "prices_ext_6y.csv", index_col=0,
                        parse_dates=True).ffill(limit=5)
    s100 = pd.read_csv(OUT_DIR / "set100_close_6y.csv", index_col=0,
                       parse_dates=True).drop(columns=["^SET"], errors="ignore").ffill(limit=5)
    univ = [c for c in s100 if s100[c].loc["2021":].notna().mean() >= 0.95]
    mret = np.log(s100[univ]).diff().mean(axis=1)
    vol20 = mret.rolling(20).std()
    mkt_vol = vol20 / vol20.rolling(245).median()
    rets = np.log(close[STOCKS]).diff()
    beta = rets.rolling(250).cov(mret).div(mret.rolling(250).var(), axis=0)
    resid = rets - beta.mul(mret, axis=0)

    days = close.loc["2022-01-01":base.AS_OF].index
    rows, all_trades, curves, legs_of = [], [], {}, {}
    for (rname, (bwin, thr)), (sname, sp) in itertools.product(RULES.items(), STOPS.items()):
        legs, trs = [], []
        prm = {**fs.BASE, "bwin": bwin}
        for y, x in PAIRS:
            a = fs.arrays(close, resid, mkt_vol, y, x, bwin, 20)
            gate = None if thr is None else fs.make_gate(a, [("mkt_vol", thr, 99)])
            idx = a["index"]
            parts = []
            for year in range(2022, 2027):
                s, e = pd.Timestamp(year, 1, 1), min(pd.Timestamp(year, 12, 31), base.AS_OF)
                sl = np.flatnonzero((idx >= s) & (idx <= e) & np.isfinite(a["beta"]))
                if len(sl) < 100:
                    continue
                pnl, tr = trade(a, sl[0], sl[-1], prm, gate, **sp)
                parts.append(pd.Series(pnl, idx[sl[0]:sl[-1] + 1]))
                trs += [{**t, "year": year, "pair": f"{y}/{x}"} for t in tr]
            legs.append(pd.concat(parts).reindex(days).fillna(0))
        tr = pd.DataFrame(trs)
        tr["rule"], tr["stop"] = rname, sname
        all_trades.append(tr)
        daily = pd.concat(legs, axis=1).mean(axis=1)
        curves[(rname, sname)] = daily
        legs_of[(rname, sname)] = legs
        rows.append({"rule": rname, "stop": sname, **stats(daily, tr)})
        for (y, x), leg in zip(PAIRS, legs):
            tp = tr[tr.pair == f"{y}/{x}"]
            rows.append({"rule": rname, "stop": sname, "pair": f"{y}/{x}",
                         **stats(leg, tp)})
    summary = pd.DataFrame(rows)
    trades = pd.concat(all_trades, ignore_index=True)

    status = current_status(close, resid, mkt_vol)
    plot_equity(curves, mkt_vol.reindex(days), OUT_DIR / "shipping_equity.png")
    plot_diag(close, resid, mkt_vol, OUT_DIR / "shipping_diag.png")
    plot_combined(curves, legs_of, OUT_DIR / "shipping_combined.png")

    path = OUT_DIR / f"shipping_{base.AS_OF:%Y%m%d}.xlsx"
    with pd.ExcelWriter(path) as xl:
        summary[summary.pair.isna()].drop(columns="pair").round(3) \
            .to_excel(xl, sheet_name="Portfolio", index=False)
        summary[summary.pair.notna()].round(3).to_excel(xl, sheet_name="By_pair", index=False)
        status.round(3).to_excel(xl, sheet_name="Status_now", index=False)
        trades.round(5).to_excel(xl, sheet_name="Trades", index=False)
    pd.set_option("display.width", 260)
    pd.set_option("display.max_columns", 40)
    port = summary[summary.pair.isna()].drop(columns="pair")
    print(port.round(2).to_string(index=False))
    bp = summary[summary.pair.notna() & summary.stop.isin(["no stop", "P&L −5%"])]
    print(bp[["rule", "stop", "pair", "trades", "avg_%", "win", "worst_trade_%",
              "total_%", "max_dd_%", "stops_hit"]].round(2).to_string(index=False))
    print(status.round(2).to_string(index=False))
    print(f"Written: {path}")


def current_status(close, resid, mkt_vol):
    rows = []
    for y, x in PAIRS:
        r = {"pair": f"{y}/{x}"}
        for b in (120, 250):
            a = fs.arrays(close, resid, mkt_vol, y, x, b, 20)
            t = len(a["index"]) - 1
            r[f"beta{b}"] = a["beta"][t]
            r[f"z (β{b}/z20)"] = fs.z_at(a, t, a["beta"][t])
        rr = resid[[y, x]].dropna()
        r["corr exmkt 120d"] = rr[y].iloc[-120:].corr(rr[x].iloc[-120:])
        rows.append(r)
    out = pd.DataFrame(rows)
    out["mkt vol now"] = mkt_vol.iloc[-1]
    return out


def plot_equity(curves, mv, path):
    fig, axes = plt.subplots(2, 1, figsize=(11, 9.5), sharex=True,
                             gridspec_kw={"hspace": 0.4})
    fig.patch.set_facecolor(dd.SURFACE)
    fig.subplots_adjust(top=0.87)
    fig.suptitle("PSL / RCL / TTA triangle: stop-loss vs no stop", x=0.06,
                 y=0.985, va="top", ha="left", fontsize=15, color=dd.TEXT,
                 fontweight="bold")
    fig.text(0.06, 0.948, va="top", fontsize=10, color=dd.TEXT_2,
             s="Cumulative net return, % of capital (1/3 per pair), real costs. "
               "Peach bands = market vol ≥ 1.25× normal.")
    colors = {"no stop": "#4d4d4d", "z 3": dd.SERIES[2], "P&L −3%": dd.SERIES[1],
              "P&L −5%": dd.SERIES[0], "P&L −8%": "#6a4ce2"}
    hv = mv >= 1.25
    for ax, rname in zip(axes, RULES):
        dd._style(ax, rname)
        on = hv.astype(int).diff().fillna(0)
        for s, e in zip(hv.index[on == 1], list(hv.index[on == -1]) + [hv.index[-1]]):
            ax.axvspan(s, e, color="#fde7d9", lw=0, zorder=0)
        for sname, color in colors.items():
            eq = curves[(rname, sname)].cumsum() * 100
            ax.plot(eq.index, eq, color=color, lw=2.0 if sname == "no stop" else 1.4,
                    ls="-" if sname == "no stop" else "-",
                    label=f"{sname} ({eq.iloc[-1]:+.1f}%)")
        ax.axhline(0, color="#bdbdbd", lw=0.8)
        ax.legend(loc="upper left", frameon=False, fontsize=8.5, ncol=3,
                  labelcolor=dd.TEXT)
        ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 7]))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %y"))
    axes[-1].set_xlim(pd.Timestamp("2022-01-01"), base.AS_OF + pd.Timedelta(days=10))
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)


def plot_combined(curves, legs_of, path, stops=("no stop", "P&L −5%")):
    """Portfolio equity with each pair's contribution, per rule and stop."""
    fig, axes = plt.subplots(len(RULES), len(stops), figsize=(13, 8.5),
                             sharex=True, sharey=True,
                             gridspec_kw={"hspace": 0.4, "wspace": 0.08})
    fig.patch.set_facecolor(dd.SURFACE)
    fig.subplots_adjust(top=0.86)
    fig.suptitle("PSL / RCL / TTA: combined equity and each pair's share",
                 x=0.05, y=0.985, va="top", ha="left", fontsize=15,
                 color=dd.TEXT, fontweight="bold")
    fig.text(0.05, 0.94, va="top", fontsize=10, color=dd.TEXT_2,
             s="Thick line = triangle portfolio (1/3 capital per pair). Thin "
               "lines = each pair's contribution (sum of thin lines = thick line).")
    for i, rname in enumerate(RULES):
        for j, sname in enumerate(stops):
            ax = axes[i, j]
            dd._style(ax, f"{rname} · {sname}")
            for (y, x), leg in zip(PAIRS, legs_of[(rname, sname)]):
                c = leg.cumsum() / len(PAIRS) * 100
                ax.plot(c.index, c, color=PAIR_COLORS[f"{y}/{x}"], lw=1.1,
                        label=f"{y}/{x} ({c.iloc[-1]:+.1f}%)")
            eq = curves[(rname, sname)].cumsum() * 100
            ax.plot(eq.index, eq, color=dd.TEXT, lw=2.2,
                    label=f"triangle ({eq.iloc[-1]:+.1f}%)")
            ax.axhline(0, color="#bdbdbd", lw=0.8)
            ax.legend(loc="upper left", frameon=False, fontsize=8, labelcolor=dd.TEXT)
            ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1]))
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)


def plot_diag(close, resid, mkt_vol, path):
    lp = np.log(close[STOCKS]).loc["2022":]
    fig, axes = plt.subplots(4, 1, figsize=(11, 12.5), sharex=True,
                             gridspec_kw={"hspace": 0.45})
    fig.patch.set_facecolor(dd.SURFACE)
    fig.subplots_adjust(top=0.9)
    fig.suptitle("PSL / RCL / TTA: diagnostics", x=0.06, y=0.985, va="top",
                 ha="left", fontsize=15, color=dd.TEXT, fontweight="bold")
    fig.text(0.06, 0.957, va="top", fontsize=10, color=dd.TEXT_2,
             s="Daily adjusted closes. PSL and TTA are mainly dry bulk, RCL "
               "container shipping.")

    def style(ax, title):
        dd._style(ax, title)
        ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 7]))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %y"))

    ax = axes[0]
    style(ax, "Log price, rebased to 0 in Jan 2022")
    for i, s in enumerate(STOCKS):
        v = lp[s] - lp[s].dropna().iloc[0]
        ax.plot(v.index, v, color=dd.SERIES[i], lw=1.4, label=s)
    ax.axhline(0, color="#bdbdbd", lw=0.8)
    ax.legend(loc="upper right", frameon=False, fontsize=9, ncol=3, labelcolor=dd.TEXT)

    arrs = {f"{y}/{x}": fs.arrays(close, resid, mkt_vol, y, x, 250, 20) for y, x in PAIRS}
    ax = axes[1]
    style(ax, "Hedge ratio β, 250-day (dashed grey = PSL/TTA implied via RCL)")
    for name, a in arrs.items():
        b = pd.Series(a["beta"], a["index"]).loc["2022":]
        ax.plot(b.index, b, color=PAIR_COLORS[name], lw=1.5, label=name)
    imp = (pd.Series(arrs["PSL/RCL"]["beta"], arrs["PSL/RCL"]["index"])
           * pd.Series(arrs["RCL/TTA"]["beta"], arrs["RCL/TTA"]["index"])).loc["2022":]
    ax.plot(imp.index, imp, color="#4d4d4d", lw=1.0, ls="--", label="implied PSL/TTA")
    ax.axhline(0, color="#bdbdbd", lw=0.8)
    ax.legend(loc="upper left", frameon=False, fontsize=8.5, ncol=4, labelcolor=dd.TEXT)

    ax = axes[2]
    style(ax, "Market-adjusted return correlation, 120-day")
    for y, x in PAIRS:
        rr = resid[y].rolling(120).corr(resid[x]).loc["2022":]
        ax.plot(rr.index, rr, color=PAIR_COLORS[f"{y}/{x}"], lw=1.4, label=f"{y}/{x}")
    ax.axhline(0, color="#bdbdbd", lw=0.8)
    ax.legend(loc="upper left", frameon=False, fontsize=8.5, ncol=3, labelcolor=dd.TEXT)

    ax = axes[3]
    style(ax, "z-score (β 250-day, z 20-day)")
    for name, a in arrs.items():
        z = pd.Series([fs.z_at(a, t, a["beta"][t]) if a["beta"][t] > 0 else np.nan
                       for t in range(len(a["index"]))], a["index"]).loc["2022":]
        ax.plot(z.index, z.clip(-5, 5), color=PAIR_COLORS[name], lw=0.8, label=name)
    for lv in (2, -2):
        ax.axhline(lv, color="#9c9c9c", lw=0.9, ls="--")
    ax.legend(loc="upper left", frameon=False, fontsize=8.5, ncol=3, labelcolor=dd.TEXT)
    axes[-1].set_xlim(pd.Timestamp("2022-01-01"), base.AS_OF + pd.Timedelta(days=10))
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)


if __name__ == "__main__":
    main()
