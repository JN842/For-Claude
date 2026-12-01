"""Which conditions improve the pair trades?  Tested on all linked pairs.

Universe: the 158 fundamentally linked SET100 pairs of ``candidate_pairs``
(results also shown for its tier A/B list).  Base rule: rolling beta120 /
z20, entry |z| 2, exit 0, stop 4, max 60 days, traded year by year with
real costs (0.02% per side per leg, 3% p.a. borrow).

1. Signal-day conditions: every base-rule trade is tagged with values known
   on its signal day, then trades are bucketed.  A condition is useful only
   if the same buckets are better in BOTH windows (2022-24 and 2025-26).
   * hl120     half-life of the spread over the last 120 days
   * hl250     half-life of the 250-day regression residual
   * beta_gap  |beta60 - beta250| / beta250  (hedge ratio disagreement)
   * beta_cv   sd / mean of beta120 over the last 60 days (stability)
   * corr120   market-adjusted return correlation, 120 days
   * diverge60 |60-day market-adjusted return gap|
   * z_entry   |z| on the signal day
   * mkt_vol   market (equal-weight SET100) 20-day vol / its 1-year median
2. Rule parameters, one at a time from the base rule.
3. Gated reruns for the conditions that look consistent.

Writes cointegration_output/filters_<date>.xlsx and filters_*.png.
"""

import warnings
from concurrent.futures import ProcessPoolExecutor

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import basket_deepdive as dd
import candidate_pairs as cp
import cointegration_set100 as base
import stop_rules as sr

warnings.simplefilter("ignore")

COST, BORROW, DAYS = 0.0002, 0.03, 245
BASE = dict(entry=2.0, exit=0.0, stop=4.0, hold=60, zwin=20, bwin=120)
VARIANTS = {
    "entry": [1.5, 2.5, 3.0],
    "exit": [0.5, -0.5],
    "stop": [3.0, 99.0],
    "hold": [10, 20],
    "zwin": [10, 40, 60],
    "bwin": [60, 250],
}
WINDOWS = {"2022-24": (2022, 2024), "2025-26": (2025, 2026)}
BUCKETS = {
    "hl120": ([0, 3, 5, 8, 12, 1e9], ["<3", "3–5", "5–8", "8–12", ">12"]),
    "hl250": ([0, 5, 10, 20, 1e9], ["<5", "5–10", "10–20", ">20"]),
    "beta_gap": ([0, 0.1, 0.25, 0.5, 1e9], ["<0.1", "0.1–0.25", "0.25–0.5", ">0.5"]),
    "beta_cv": ([0, 0.05, 0.1, 0.2, 1e9], ["<0.05", "0.05–0.1", "0.1–0.2", ">0.2"]),
    "corr120": ([-1, 0.1, 0.2, 0.3, 0.45, 1], ["<0.1", "0.1–0.2", "0.2–0.3", "0.3–0.45", ">0.45"]),
    "diverge60": ([0, 0.05, 0.1, 0.2, 9], ["<5%", "5–10%", "10–20%", ">20%"]),
    "z_entry": ([2, 2.25, 2.5, 3, 99], ["2–2.25", "2.25–2.5", "2.5–3", ">3"]),
    "mkt_vol": ([0, 0.8, 1.0, 1.25, 1.6, 99], ["<0.8", "0.8–1", "1–1.25", "1.25–1.6", ">1.6"]),
}
OUT_DIR = base.OUT_DIR


def arrays(close, resid, mkt_vol, y, x, bwin, zwin):
    p = close[[y, x]].ffill(limit=5)
    lp = np.log(p)
    out = dict(index=p.index, py=p[y].values, px=p[x].values,
               ly=lp[y].values, lx=lp[x].values)
    for w in sorted({bwin, 60, 120, 250}):
        out[f"b{w}"] = (lp[y].rolling(w).cov(lp[x]) / lp[x].rolling(w).var()).values
    out["beta"] = out[f"b{bwin}"]
    r = lp.rolling(zwin)
    out.update(my=r.mean()[y].values, mx=r.mean()[x].values,
               vy=r.var()[y].values, vx=r.var()[x].values,
               cxy=lp[y].rolling(zwin).cov(lp[x]).values)
    b120 = pd.Series(out["b120"], p.index)
    out["beta_cv"] = (b120.rolling(60).std() / b120.rolling(60).mean().abs()).values
    out["beta_gap"] = np.abs(out["b60"] - out["b250"]) / np.abs(out["b250"])
    ra, rb = resid[y].reindex(p.index), resid[x].reindex(p.index)
    out["corr120"] = ra.rolling(120).corr(rb).values
    out["diverge60"] = (ra.rolling(60).sum() - rb.rolling(60).sum()).abs().values
    out["mkt_vol"] = mkt_vol.reindex(p.index).values
    return out


def z_at(a, t, b):
    var = a["vy"][t] - 2 * b * a["cxy"][t] + b * b * a["vx"][t]
    if not var > 0:
        return np.nan
    return ((a["ly"][t] - b * a["lx"][t]) - (a["my"][t] - b * a["mx"][t])) / np.sqrt(var)


def half_life(s):
    s = s[np.isfinite(s)]
    if len(s) < 20:
        return np.nan
    lag = s[:-1] - s[:-1].mean()
    lam = np.dot(lag, np.diff(s)) / np.dot(lag, lag)
    return -np.log(2) / lam if lam < 0 else 1e6


def features(a, t, b):
    sl = slice(max(0, t - 119), t + 1)
    spread = a["ly"][sl] - b * a["lx"][sl]
    y250, x250 = a["ly"][max(0, t - 249):t + 1], a["lx"][max(0, t - 249):t + 1]
    ok = np.isfinite(y250) & np.isfinite(x250)
    hl250 = np.nan
    if ok.sum() > 200:
        bb, aa = np.polyfit(x250[ok], y250[ok], 1)
        hl250 = half_life(y250[ok] - aa - bb * x250[ok])
    b60, b250 = a["b60"][t], a["b250"][t]
    return {"hl120": half_life(spread), "hl250": hl250,
            "beta_gap": abs(b60 - b250) / abs(b250) if b250 else np.nan,
            "beta_cv": a["beta_cv"][t], "corr120": a["corr120"][t],
            "diverge60": a["diverge60"][t], "mkt_vol": a["mkt_vol"][t]}


def trade(a, t0, t1, prm, gate=None, tag=False):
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
        if pending is not None:
            if pending[0] == "enter" and t < t1:
                d, b, info = pending[1:]
                wy, wx = d / (1 + b), -d * b / (1 + b)
                pos = dict(i=t, d=d, b=b, sy=wy / py[t], sx=wx / px[t],
                           net=-COST, info=info)
                pnl[k] -= COST
            elif pending[0] == "exit":
                fee = COST * (abs(pos["sy"] * py[t]) + abs(pos["sx"] * px[t]))
                pnl[k] -= fee
                out.append({**pos["info"], "net": pos["net"] - fee,
                            "days": t - pos["i"], "reason": pending[1]})
                pos = None
            pending = None
        if t == t1:
            if pos is not None:
                fee = COST * (abs(pos["sy"] * py[t]) + abs(pos["sx"] * px[t]))
                pnl[k] -= fee
                out.append({**pos["info"], "net": pos["net"] - fee,
                            "days": t - pos["i"], "reason": "period end"})
            break
        if pos is not None:
            z = z_at(a, t, pos["b"])
            if pos["d"] * z >= -prm["exit"]:
                pending = ("exit", "target")
            elif abs(z) >= prm["stop"]:
                pending = ("exit", "stop")
            elif t - pos["i"] >= prm["hold"]:
                pending = ("exit", "time")
        else:
            b = a["beta"][t]
            if not b > 0 or (gate is not None and not gate[t]):
                continue
            z = z_at(a, t, b)
            if abs(z) >= prm["entry"]:
                info = {"signal": a["index"][t], "z_entry": abs(z)}
                if tag:
                    info.update(features(a, t, b))
                pending = ("enter", -np.sign(z), b, info)
    return pnl, out


def run_pair(args):
    warnings.simplefilter("ignore")
    y, x, close, resid, mkt_vol, link, jobs = args
    results = {}
    cache = {}
    for name, prm, gate_spec in jobs:
        key = (prm["bwin"], prm["zwin"])
        if key not in cache:
            cache[key] = arrays(close, resid, mkt_vol, y, x, *key)
        a = cache[key]
        gate = make_gate(a, gate_spec)
        trades, pnl_by_window = [], {w: 0.0 for w in WINDOWS}
        for year in range(2022, 2027):
            idx = a["index"]
            s, e = pd.Timestamp(year, 1, 1), min(pd.Timestamp(year, 12, 31), base.AS_OF)
            sl = np.flatnonzero((idx >= s) & (idx <= e) & np.isfinite(a["beta"]))
            if len(sl) < 120:
                continue
            _, tr = trade(a, sl[0], sl[-1], prm, gate, tag=(name == "base"))
            for t_ in tr:
                t_["year"] = year
            trades += tr
        results[name] = trades
    return y, x, link, results


def make_gate(a, spec):
    if spec is None:
        return None
    n = len(a["py"])
    g = np.ones(n, bool)
    for feat, lo, hi in spec:
        if feat == "hl250":
            v = np.full(n, np.nan)
            ly, lx = a["ly"], a["lx"]
            for t in range(250, n):
                yy, xx = ly[t - 249:t + 1], lx[t - 249:t + 1]
                ok = np.isfinite(yy) & np.isfinite(xx)
                if ok.sum() > 200:
                    bb, aa = np.polyfit(xx[ok], yy[ok], 1)
                    v[t] = half_life(yy[ok] - aa - bb * xx[ok])
        elif feat == "hl120":
            v = np.full(n, np.nan)
            for t in range(120, n):
                b = a["beta"][t]
                if b > 0:
                    sl = slice(t - 119, t + 1)
                    v[t] = half_life(a["ly"][sl] - b * a["lx"][sl])
        else:
            v = a[feat]
        g &= (v >= lo) & (v < hi)
    return g


def window_of(year):
    return next(w for w, (a, b) in WINDOWS.items() if a <= year <= b)


def summarise(tr):
    if not len(tr):
        return {}
    out = {}
    for w in WINDOWS:
        t = tr[tr.window == w]
        out[f"{w} trades"] = len(t)
        out[f"{w} avg %"] = t.net.mean() * 100
        out[f"{w} t"] = t.net.mean() / t.net.std() * np.sqrt(len(t)) if len(t) > 1 else np.nan
        out[f"{w} win"] = (t.net > 0).mean()
    return out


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
    pairs = cp.candidate_pairs(set(names))
    tiers = pd.read_excel(OUT_DIR / f"candidates_{base.AS_OF:%Y%m%d}.xlsx",
                          sheet_name="Quality_list")
    tier_ab = {tuple(sorted((r.Y, r.X))) for r in tiers.itertuples()
               if r.tier in ("A", "B")}

    jobs = [("base", BASE, None)]
    for k, vals in VARIANTS.items():
        for v in vals:
            jobs.append((f"{k}={v}", {**BASE, k: v}, None))
    gates = {
        "gate hl120 < 8": [("hl120", 0, 8)],
        "gate beta_gap < 0.25": [("beta_gap", 0, 0.25)],
        "gate corr120 >= 0.2": [("corr120", 0.2, 9)],
        "gate diverge60 < 10%": [("diverge60", 0, 0.10)],
        "gate mkt_vol < 1.25": [("mkt_vol", 0, 1.25)],
    }
    for g, spec in gates.items():
        jobs.append((g, BASE, spec))
    # conditions that looked better in both windows in the bucket table
    combos = {
        "gate hl250 5–10": (BASE, [("hl250", 5, 10)]),
        "gate mkt_vol >= 1.25": (BASE, [("mkt_vol", 1.25, 99)]),
        "gate hl250 5–10 + mkt_vol >= 1.25":
            (BASE, [("hl250", 5, 10), ("mkt_vol", 1.25, 99)]),
        "bwin=250 + gate hl250 5–10": ({**BASE, "bwin": 250}, [("hl250", 5, 10)]),
        "bwin=250 + gate mkt_vol >= 1.25":
            ({**BASE, "bwin": 250}, [("mkt_vol", 1.25, 99)]),
    }
    for g, (prm, spec) in combos.items():
        jobs.append((g, prm, spec))

    args = [(a, b, close[[a, b]], resid[[a, b]], mkt_vol, link, jobs)
            for (a, b), link in pairs.items()]
    with ProcessPoolExecutor() as pool:
        res = list(pool.map(run_pair, args, chunksize=2))

    def collect(name, subset=None):
        rows = []
        for y, x, link, r in res:
            if subset is not None and tuple(sorted((y, x))) not in subset:
                continue
            for t_ in r[name]:
                rows.append({**t_, "pair": f"{y}/{x}"})
        df = pd.DataFrame(rows)
        if len(df):
            df["window"] = df.year.map(window_of)
        return df

    base_tr = collect("base")
    # 1. buckets
    bucket_rows = []
    for feat, (edges, labels) in BUCKETS.items():
        d = base_tr.dropna(subset=[feat]).copy()
        d["bucket"] = pd.cut(d[feat], edges, labels=labels, right=False)
        for (w, bkt), g in d.groupby(["window", "bucket"], observed=True):
            bucket_rows.append({"feature": feat, "bucket": bkt, "window": w,
                                "trades": len(g), "avg %": g.net.mean() * 100,
                                "se %": g.net.std() / np.sqrt(len(g)) * 100,
                                "win": (g.net > 0).mean()})
    buckets = pd.DataFrame(bucket_rows)
    bw = buckets.pivot_table(index=["feature", "bucket"], columns="window",
                             values=["trades", "avg %", "se %"], observed=True)
    bw.columns = [f"{w} {m}" for m, w in bw.columns]
    bw = bw.reindex(columns=[f"{w} {m}" for w in WINDOWS
                             for m in ["trades", "avg %", "se %"]])
    order = {f: i for i, f in enumerate(BUCKETS)}
    bw = bw.reset_index()
    bw["_o"] = bw.feature.map(order)
    bw = bw.sort_values(["_o", "bucket"]).drop(columns="_o")

    # 2 + 3. variants and gates, all linked pairs and tier A/B
    var_rows = []
    for name, _, _ in jobs:
        for scope, sub in [("all linked", None), ("tier A/B", tier_ab)]:
            tr = collect(name, sub)
            var_rows.append({"rule": name, "scope": scope, **summarise(tr)})
    variants = pd.DataFrame(var_rows)

    pair_rows = []
    for y, x, link, r in res:
        if tuple(sorted((y, x))) not in tier_ab:
            continue
        for name in ["base", "gate hl250 5–10", "gate mkt_vol >= 1.25",
                     "bwin=250"]:
            t = pd.DataFrame(r[name])
            if not len(t):
                continue
            t["window"] = t.year.map(window_of)
            row = {"pair": f"{y}/{x}", "link": link, "rule": name}
            for w in WINDOWS:
                tw = t[t.window == w]
                row[f"{w} trades"] = len(tw)
                row[f"{w} avg %"] = tw.net.mean() * 100 if len(tw) else np.nan
            for year, g in t.groupby("year"):
                row[f"net {year} %"] = g.net.sum() * 100
            pair_rows.append(row)
    by_pair = pd.DataFrame(pair_rows)

    plot_buckets(buckets, OUT_DIR / "filters_buckets.png")
    plot_variants(variants, OUT_DIR / "filters_variants.png")

    path = OUT_DIR / f"filters_{base.AS_OF:%Y%m%d}.xlsx"
    with pd.ExcelWriter(path) as xl:
        bw.round(3).to_excel(xl, sheet_name="Signal_conditions", index=False)
        variants.round(3).to_excel(xl, sheet_name="Rules_and_gates", index=False)
        by_pair.round(3).to_excel(xl, sheet_name="Tier_AB_pairs", index=False)
        base_tr.round(5).to_excel(xl, sheet_name="Base_trades", index=False)
    pd.set_option("display.width", 250)
    pd.set_option("display.max_rows", 200)
    print(f"base trades: {len(base_tr)}")
    print(bw.round(2).to_string(index=False))
    print(variants.round(2).to_string(index=False))
    print(by_pair[by_pair.rule == "base"].round(2).to_string(index=False))
    print(f"Written: {path}")


def plot_buckets(buckets, path):
    feats = list(BUCKETS)
    fig, axes = plt.subplots(2, 4, figsize=(14, 7.5))
    fig.patch.set_facecolor(dd.SURFACE)
    fig.subplots_adjust(top=0.85, hspace=0.6, wspace=0.3)
    fig.suptitle("Average net per trade by signal-day condition (%)", x=0.04,
                 y=0.985, va="top", ha="left", fontsize=15, color=dd.TEXT,
                 fontweight="bold")
    fig.text(0.04, 0.935, va="top", fontsize=10, color=dd.TEXT_2,
             s="158 linked pairs, rolling β120 / z20, real costs. Blue = 2022–24, "
               "orange = 2025–26. Whisker = ±1 standard error. A useful "
               "condition separates buckets the same way in both windows.")
    for ax, feat in zip(axes.flat, feats):
        d = buckets[buckets.feature == feat]
        labels = BUCKETS[feat][1]
        x = np.arange(len(labels))
        for k, (w, color) in enumerate(zip(WINDOWS, [dd.SERIES[0], dd.SERIES[1]])):
            dw = d[d.window == w].set_index("bucket").reindex(labels)
            ax.bar(x + (k - 0.5) * 0.38, dw["avg %"], width=0.36, color=color,
                   yerr=dw["se %"], error_kw=dict(lw=0.8, ecolor="#666666"),
                   zorder=2, label=w)
        ax.axhline(0, color="#9c9c9c", lw=0.8)
        ax.set_xticks(x, labels, rotation=30, ha="right")
        ax.set_title(feat, loc="left", fontsize=10.5, color=dd.TEXT,
                     fontweight="bold")
        ax.set_facecolor(dd.SURFACE)
        ax.grid(axis="y", color=dd.GRID, lw=0.8, zorder=0)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.tick_params(colors=dd.TEXT_2, labelsize=8, length=0)
    axes.flat[0].legend(loc="upper left", frameon=False, fontsize=8,
                        labelcolor=dd.TEXT)
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)


def plot_variants(variants, path):
    v = variants[variants.scope == "all linked"].copy()
    fig, ax = plt.subplots(figsize=(10, 0.36 * len(v) + 2))
    fig.patch.set_facecolor(dd.SURFACE)
    fig.subplots_adjust(top=1 - 1.2 / (0.36 * len(v) + 2))
    fig.suptitle("Rule changes and gates: average net per trade (%)", x=0.06,
                 y=0.995, va="top", ha="left", fontsize=15, color=dd.TEXT,
                 fontweight="bold")
    fig.text(0.06, 1 - 0.7 / (0.36 * len(v) + 2), va="top", fontsize=10,
             color=dd.TEXT_2, s="158 linked pairs. Label = trades. "
                                "Better than base only counts if both windows improve.")
    y = np.arange(len(v))
    for k, (w, color) in enumerate(zip(WINDOWS, [dd.SERIES[0], dd.SERIES[1]])):
        ax.barh(y + (k - 0.5) * 0.38, v[f"{w} avg %"], height=0.36, color=color,
                label=w, zorder=2)
        for yy, val, n in zip(y + (k - 0.5) * 0.38, v[f"{w} avg %"], v[f"{w} trades"]):
            ax.annotate(f"{int(n)}", (val, yy), xytext=(3 if val >= 0 else -3, 0),
                        textcoords="offset points", va="center",
                        ha="left" if val >= 0 else "right", fontsize=7,
                        color=dd.TEXT_2)
    b = v[v.rule == "base"]
    for k, w in enumerate(WINDOWS):
        ax.axvline(b[f"{w} avg %"].iloc[0], color=[dd.SERIES[0], dd.SERIES[1]][k],
                   lw=1, ls=":")
    ax.axvline(0, color="#9c9c9c", lw=0.8)
    ax.set_yticks(y, v.rule)
    ax.invert_yaxis()
    ax.set_facecolor(dd.SURFACE)
    ax.grid(axis="x", color=dd.GRID, lw=0.8, zorder=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.tick_params(colors=dd.TEXT_2, labelsize=8.5, length=0)
    ax.legend(loc="lower right", frameon=False, fontsize=9, labelcolor=dd.TEXT)
    ax.text(0.995, 1.0, "dotted = base rule", transform=ax.transAxes,
            ha="right", va="bottom", fontsize=8, color=dd.TEXT_2)
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)


if __name__ == "__main__":
    main()
