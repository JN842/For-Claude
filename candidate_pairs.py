"""Shortlist fundamentally linked pairs with a well-behaved z-score.

No cointegration test.  Candidates are pairs with a business link (same
sub-industry, or parent / subsidiary / associate).  Each pair is traded
with the rolling beta120 / z20 rule from ``walk_forward`` (no per-pair
fitting), calendar year by calendar year, with real costs.

Selection window 2022-2024, check window 2025 - Nov 2026.  A pair is
shortlisted on the selection window only:

* at least 1 trade in every year it has data for,
* average net per trade > 0 and positive in at least 2 of the 3 years,
* market-adjusted return correlation >= MIN_CORR (they share a driver),
* hedge ratio (beta120) positive on >= 90% of days,
* when |z| reaches 2, z gets back to 0 within 20 days >= 60% of the time.

That P&L-based shortlist does not predict the check window, so the final
candidate list (tiers) uses only traits that persist between windows:
market-adjusted correlation >= Q_MIN_CORR in both windows, >= 1 trade a
year in both, hedge ratio positive (A: >= 90% of days, B: >= 80%), and
liquidity (weaker leg >= Q_MIN_VALUE million THB/day; C = 40-100).

The check window then shows whether the shortlist keeps working, compared
with the candidates that were not shortlisted.

Writes cointegration_output/candidates_<date>.xlsx and candidates_*.png.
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
import family_walk_forward as fam
import stop_rules as sr
import walk_forward as wf

warnings.simplefilter("ignore")

# Sub-industry groups (finer than SET sectors).  Business links only.
GROUPS = {
    "banks": "BBL KBANK KTB SCB TTB KKP TISCO TCAP",
    "consumer finance": "KTC MTC SAWAD AEONTS",
    "debt collection": "JMT BAM",
    "power producers": "GPSC RATCH EGCO BGRIM BCPG GUNKUL EA",
    "refiners": "TOP BCP SPRC IRPC",
    "fuel retail": "OR PTG BCP",
    "petrochemicals": "PTTGC IVL IRPC",
    "upstream / gas": "PTT PTTEP",
    "hospitals": "BDMS BH BCH CHG PR9",
    "hotels": "MINT CENTEL ERW AWC",
    "aviation": "AOT AAV BA",
    "retail": "CPALL CRC BJC",
    "home improvement": "HMPRO GLOBAL DOHOME",
    "IT retail": "COM7 JMART",
    "residential property": "AP LH QH SIRI SPALI",
    "industrial estates": "AMATA WHA",
    "commercial property": "CPN AWC",
    "construction materials": "SCC TASCO TOA SCGP",
    "protein food": "CPF GFPT TFG BTG TU",
    "beverages": "CBG OSP ICHI",
    "electronics": "DELTA HANA KCE CCET",
    "telecom": "ADVANC TRUE",
    "transport infrastructure": "BEM BTS",
    "shipping": "PRM RCL",
    "rubber": "STA STGT",
    "insurance": "BLA TLI",
    "out-of-home media": "PLANB VGI",
    "education": "SISB",
}
SELECT = (pd.Timestamp("2022-01-01"), pd.Timestamp("2024-12-31"))
CHECK = (pd.Timestamp("2025-01-01"), base.AS_OF)
MIN_CORR = 0.15
MIN_BETA_POS = 0.9
MIN_REVERT = 0.6
REVERT_DAYS = 20
MIN_DAYS_YEAR = 200            # a year counts only with this much data
N_CHARTS = 8
# Quality screen (v2): only traits that persist between windows.  Past
# P&L, win rate and reversion rate do not persist (rank correlation ~0
# between the windows), market-adjusted correlation does (~0.7).
Q_MIN_CORR = 0.30             # in both windows
Q_MIN_VALUE = 100             # million THB/day traded, weaker leg
VALUE_FILE = "avg_traded_value_1y.csv"
OUT_DIR = base.OUT_DIR


def candidate_pairs(names):
    links = {}
    for g, members in GROUPS.items():
        m = [s for s in members.split() if s in names]
        for a, b in itertools.combinations(m, 2):
            links.setdefault(frozenset((a, b)), set()).add(g)
    for key, g in fam.GROUP_OF.items():
        if key <= set(names):
            links.setdefault(key, set()).add(g)
    return {tuple(sorted(k)): " + ".join(sorted(v)) for k, v in links.items()}


def z_series(a):
    z = np.full(len(a["py"]), np.nan)
    for t in range(len(z)):
        b = a["beta120"][t]
        if b > 0:
            z[t] = wf.zscore(a, t, "roll", b, None)
    return z


def reversion(z, idx, start, end):
    """Share of |z|>=2 episodes that reach 0 within REVERT_DAYS."""
    sl = (idx >= start) & (idx <= end)
    zz = z[sl]
    hits, ok, i = 0, 0, 0
    while i < len(zz):
        if np.isfinite(zz[i]) and abs(zz[i]) >= 2:
            sign = np.sign(zz[i])
            hits += 1
            j = i
            while j < len(zz) and j - i <= REVERT_DAYS and np.isfinite(zz[j]) \
                    and np.sign(zz[j]) == sign:
                j += 1
            if j < len(zz) and j - i <= REVERT_DAYS and np.isfinite(zz[j]):
                ok += 1
            while j < len(zz) and np.isfinite(zz[j]) and np.sign(zz[j]) == sign:
                j += 1
            i = j
        else:
            i += 1
    return (ok / hits if hits else np.nan), hits


def evaluate(args):
    warnings.simplefilter("ignore")
    y, x, close, resid, link = args
    a = wf.pair_arrays(close, y, x)
    idx = a["index"]
    valid = np.isfinite(a["py"]) & np.isfinite(a["px"]) & np.isfinite(a["beta120"])
    row = {"Y": y, "X": x, "link": link}
    year_rows = []
    for year in range(2022, 2027):
        s, e = pd.Timestamp(year, 1, 1), min(pd.Timestamp(year, 12, 31), base.AS_OF)
        sl = np.flatnonzero((idx >= s) & (idx <= e) & valid)
        if len(sl) < (MIN_DAYS_YEAR if year < 2026 else 150):
            year_rows.append({"year": year, "eligible": False})
            continue
        pnl, nets = wf.trade(a, sl[0], sl[-1], "roll", None)
        year_rows.append({"year": year, "eligible": True, "trades": len(nets),
                          "net": float(np.sum(nets)), "nets": nets})
    yr = pd.DataFrame(year_rows)
    z = z_series(a)
    for name, (s, e) in [("sel", SELECT), ("chk", CHECK)]:
        years = yr[(yr.year >= s.year) & (yr.year <= e.year) & yr.eligible]
        nets = np.concatenate([n for n in years.nets]) if len(years) else np.array([])
        row[f"{name}_years"] = len(years)
        row[f"{name}_min_trades_year"] = int(years.trades.min()) if len(years) else 0
        row[f"{name}_trades"] = len(nets)
        row[f"{name}_avg"] = nets.mean() if len(nets) else np.nan
        row[f"{name}_total"] = nets.sum() if len(nets) else np.nan
        row[f"{name}_win"] = (nets > 0).mean() if len(nets) else np.nan
        row[f"{name}_worst"] = nets.min() if len(nets) else np.nan
        row[f"{name}_years_pos"] = int((years.net > 0).sum()) if len(years) else 0
        sl = (idx >= s) & (idx <= e)
        b = a["beta120"][sl]
        row[f"{name}_beta_pos"] = np.mean(b[np.isfinite(b)] > 0) if np.isfinite(b).any() else np.nan
        row[f"{name}_beta_med"] = np.nanmedian(b)
        row[f"{name}_revert"], row[f"{name}_episodes"] = reversion(z, idx, s, e)
        r = resid[[y, x]].loc[s:e].dropna()
        row[f"{name}_corr_exmkt"] = r[y].corr(r[x]) if len(r) > 60 else np.nan
    for year in range(2022, 2027):
        yy = yr[yr.year == year]
        row[f"net_{year}"] = yy.net.iloc[0] if len(yy) and yy.eligible.iloc[0] else np.nan
        row[f"trades_{year}"] = yy.trades.iloc[0] if len(yy) and yy.eligible.iloc[0] else np.nan
    return row


def plot_pair(close, r, path):
    a = wf.pair_arrays(close, r.Y, r.X)
    idx = a["index"]
    z = pd.Series(z_series(a), idx).loc[SELECT[0]:CHECK[1]]
    legs, trades = [], []
    for year in range(2022, 2027):
        s, e = pd.Timestamp(year, 1, 1), min(pd.Timestamp(year, 12, 31), base.AS_OF)
        sl = np.flatnonzero((idx >= s) & (idx <= e) & np.isfinite(a["beta120"]))
        if len(sl) < 50:
            continue
        pnl, nets = wf.trade(a, sl[0], sl[-1], "roll", None)
        legs.append(pd.Series(pnl, idx[sl[0]:sl[-1] + 1]))
        trades += nets
    eq = pd.concat(legs).cumsum() * 100
    fig, axes = plt.subplots(2, 1, figsize=(11, 7.5), sharex=True,
                             gridspec_kw={"hspace": 0.4, "height_ratios": [1.2, 1]})
    fig.patch.set_facecolor(dd.SURFACE)
    fig.subplots_adjust(top=0.85)
    fig.suptitle(f"{r.Y} / {r.X}  ·  {r.link}  ·  tier {r.tier}", x=0.06, y=0.985, va="top",
                 ha="left", fontsize=15, color=dd.TEXT, fontweight="bold")
    fig.text(0.06, 0.935, va="top", fontsize=9.5, color=dd.TEXT_2, s=(
        f"Rolling β120 / z20, real costs. Selection 2022–24: {r.sel_trades} trades, "
        f"{r.sel_avg:+.2%}/trade, z back to 0 within 20d {r.sel_revert:.0%}, "
        f"ex-market corr {r.sel_corr_exmkt:.2f}.  Check 2025–26 (grey): "
        f"{r.chk_trades} trades, {r.chk_avg:+.2%}/trade."))
    ax = axes[0]
    dd._style(ax, "z-score (β 120-day, z 20-day)")
    ax.axvspan(CHECK[0], CHECK[1], color=dd.OOS_FILL, zorder=0, lw=0)
    for lv, ls in [(2, "--"), (-2, "--"), (4, ":"), (-4, ":")]:
        ax.axhline(lv, color="#9c9c9c", lw=0.9, ls=ls)
    ax.axhline(0, color="#bdbdbd", lw=0.8)
    ax.plot(z.index, z.clip(-5, 5), color="#4d4d4d", lw=0.8)
    ax.set_ylim(-5, 5)
    ax.text(0.995, 0.03, "dashed ±2 entry · dotted ±4 stop · grey = check window",
            transform=ax.transAxes, ha="right", fontsize=8, color=dd.TEXT_2,
            bbox=dict(facecolor=dd.SURFACE, edgecolor="none", pad=1.5))
    ax = axes[1]
    dd._style(ax, "Cumulative net P&L, % of gross notional (1 unit per trade)")
    ax.axvspan(CHECK[0], CHECK[1], color=dd.OOS_FILL, zorder=0, lw=0)
    ax.plot(eq.index, eq, color=dd.SERIES[0], lw=1.8)
    ax.axhline(0, color="#bdbdbd", lw=0.8)
    dd._end_label(ax, eq.index[-1], eq.iloc[-1], f"{eq.iloc[-1]:+.1f}%")
    for a_ in axes:
        a_.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 7]))
        a_.xaxis.set_major_formatter(mdates.DateFormatter("%b %y"))
    axes[-1].set_xlim(SELECT[0], CHECK[1] + pd.Timedelta(days=50))
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)


def plot_scatter(df, path):
    fig, ax = plt.subplots(figsize=(9, 6.5))
    fig.patch.set_facecolor(dd.SURFACE)
    fig.subplots_adjust(top=0.84)
    fig.suptitle("Does the 2022–24 screen predict 2025–26?", x=0.06, y=0.97,
                 va="top", ha="left", fontsize=15, color=dd.TEXT,
                 fontweight="bold")
    fig.text(0.06, 0.915, va="top", fontsize=10, color=dd.TEXT_2,
             s="Average net per trade, rolling β120 / z20. Each dot = one "
               "fundamentally linked pair.")
    d = df.dropna(subset=["sel_avg", "chk_avg"])
    lim = 4
    for flag, color, size, label in [(False, "#bdbdbd", 18, "not shortlisted"),
                                     (True, dd.SERIES[0], 40, "shortlisted")]:
        s = d[d.shortlist == flag]
        ax.scatter((s.sel_avg * 100).clip(-lim, lim), (s.chk_avg * 100).clip(-lim, lim),
                   s=size, color=color, edgecolor="white", linewidth=0.8,
                   label=f"{label} ({len(s)})", zorder=3 if flag else 2)
    for _, r in d[d.shortlist].iterrows():
        ax.annotate(f"{r.Y}/{r.X}", (np.clip(r.sel_avg * 100, -lim, lim),
                                     np.clip(r.chk_avg * 100, -lim, lim)),
                    xytext=(4, 3), textcoords="offset points", fontsize=7.5,
                    color=dd.TEXT)
    ax.axhline(0, color="#9c9c9c", lw=0.8)
    ax.axvline(0, color="#9c9c9c", lw=0.8)
    ax.set_xlabel("2022–24 avg net per trade, % (clipped ±4)", color=dd.TEXT_2, fontsize=9)
    ax.set_ylabel("2025–26 avg net per trade, % (clipped ±4)", color=dd.TEXT_2, fontsize=9)
    ax.set_facecolor(dd.SURFACE)
    ax.grid(color=dd.GRID, lw=0.8, zorder=0)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.tick_params(colors=dd.TEXT_2, labelsize=9, length=0)
    ax.legend(loc="lower right", frameon=False, fontsize=9, labelcolor=dd.TEXT)
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)


def main():
    close = pd.read_csv(OUT_DIR / "set100_close_6y.csv", index_col=0,
                        parse_dates=True).drop(columns=["^SET"],
                                               errors="ignore").ffill(limit=5)
    cov = close.loc["2021-07-01":].notna().mean()
    names = [s for s in close.columns if cov[s] >= 0.75]
    resid, _ = sr.market_resid(close)
    pairs = candidate_pairs(set(names))
    # orientation: alphabetical Y; the rule is symmetric up to the hedge
    jobs = [(a, b, close[[a, b]], resid[[a, b]], link)
            for (a, b), link in pairs.items()]
    with ProcessPoolExecutor() as pool:
        df = pd.DataFrame(list(pool.map(evaluate, jobs, chunksize=4)))

    df["shortlist"] = (
        (df.sel_years >= 2) & (df.sel_min_trades_year >= 1)
        & (df.sel_avg > 0) & (df.sel_years_pos >= df.sel_years - 1)
        & (df.sel_corr_exmkt >= MIN_CORR)
        & (df.sel_beta_pos >= MIN_BETA_POS)
        & (df.sel_revert >= MIN_REVERT))
    df["held_up"] = (df.chk_min_trades_year >= 1) & (df.chk_avg > 0)

    persist = pd.DataFrame([{
        "metric": m, "spearman_select_vs_check":
            df[[f"sel_{m}", f"chk_{m}"]].dropna().corr(method="spearman").iloc[0, 1]}
        for m in ["corr_exmkt", "revert", "avg", "win", "beta_pos"]])

    value = pd.read_csv(OUT_DIR / VALUE_FILE, index_col=0).iloc[:, 0]
    df["min_leg_value_mthb"] = [min(value.get(y, np.nan), value.get(x, np.nan))
                                for y, x in zip(df.Y, df.X)]
    df["corr_min"] = df[["sel_corr_exmkt", "chk_corr_exmkt"]].min(axis=1)
    core = ((df.corr_min >= Q_MIN_CORR)
            & (df.sel_min_trades_year >= 1) & (df.chk_min_trades_year >= 1))
    beta_min = df[["sel_beta_pos", "chk_beta_pos"]].min(axis=1)
    df["tier"] = None
    df.loc[core & (beta_min >= MIN_BETA_POS)
           & (df.min_leg_value_mthb >= Q_MIN_VALUE), "tier"] = "A"
    df.loc[core & (beta_min >= 0.8) & (beta_min < MIN_BETA_POS)
           & (df.min_leg_value_mthb >= Q_MIN_VALUE), "tier"] = "B"
    df.loc[core & (beta_min >= MIN_BETA_POS)
           & df.min_leg_value_mthb.between(40, Q_MIN_VALUE), "tier"] = "C (thin)"
    quality = df[df.tier.notna()].sort_values(["tier", "corr_min"],
                                              ascending=[True, False])

    # Does the screen predict?  Pool trades: shortlist vs the rest.
    comp = []
    for flag in [True, False]:
        d = df[df.shortlist == flag]
        comp.append({"group": "shortlisted" if flag else "not shortlisted",
                     "pairs": len(d),
                     "check_trades": int(d.chk_trades.sum()),
                     "check_avg_per_trade": (d.chk_avg * d.chk_trades).sum()
                     / d.chk_trades.sum(),
                     "check_pairs_positive": (d.chk_total > 0).mean(),
                     "held_up": int(d.held_up.sum())})
    comp = pd.DataFrame(comp)

    short = df[df.shortlist].copy()
    short["score"] = (short.sel_avg.rank(pct=True) + short.sel_revert.rank(pct=True)
                      + short.sel_corr_exmkt.rank(pct=True)
                      + short.sel_min_trades_year.rank(pct=True))
    short = short.sort_values("score", ascending=False)

    charts = []
    for old in OUT_DIR.glob("candidates_[0-9]*_*.png"):
        old.unlink()
    for i, r in enumerate(quality[quality.tier.isin(["A", "B"])].itertuples(),
                          start=1):
        path = OUT_DIR / f"candidates_{i}_{r.Y}_{r.X}.png"
        plot_pair(close, r, path)
        charts.append(path.name)
    plot_scatter(df, OUT_DIR / "candidates_scatter.png")

    cols = ["Y", "X", "link", "sel_trades", "sel_min_trades_year", "sel_avg",
            "sel_win", "sel_worst", "sel_years_pos", "sel_years",
            "sel_corr_exmkt", "sel_beta_pos", "sel_beta_med", "sel_revert",
            "sel_episodes", "chk_trades", "chk_min_trades_year", "chk_avg",
            "chk_win", "chk_worst", "chk_corr_exmkt", "chk_revert",
            "chk_beta_pos", "held_up",
            *[f"net_{y}" for y in range(2022, 2027)],
            *[f"trades_{y}" for y in range(2022, 2027)]]
    path = OUT_DIR / f"candidates_{base.AS_OF:%Y%m%d}.xlsx"
    with pd.ExcelWriter(path) as xl:
        quality[["tier"] + cols + ["corr_min", "min_leg_value_mthb"]].round(4).to_excel(
            xl, sheet_name="Quality_list", index=False)
        persist.round(3).to_excel(xl, sheet_name="What_persists", index=False)
        comp.round(4).to_excel(xl, sheet_name="Screen_predicts", index=False)
        short[cols].round(4).to_excel(xl, sheet_name="Shortlist", index=False)
        df.sort_values("sel_avg", ascending=False)[cols + ["shortlist"]] \
            .round(4).to_excel(xl, sheet_name="All_candidates", index=False)

    pd.set_option("display.width", 260)
    print(f"candidate pairs: {len(df)}  shortlisted: {int(df.shortlist.sum())}")
    print(comp.round(4).to_string(index=False))
    show = short[["Y", "X", "link", "sel_trades", "sel_min_trades_year",
                  "sel_avg", "sel_win", "sel_years_pos", "sel_corr_exmkt",
                  "sel_revert", "sel_beta_med", "chk_trades", "chk_avg",
                  "chk_win", "held_up"]].copy()
    for c in ["sel_avg", "chk_avg"]:
        show[c] = (show[c] * 100).round(2)
    print(show.round(2).to_string(index=False))
    print(persist.round(2).to_string(index=False))
    q = quality[["tier", "Y", "X", "link", "sel_corr_exmkt", "chk_corr_exmkt",
                 "sel_beta_med", "sel_beta_pos", "chk_beta_pos", "sel_trades",
                 "chk_trades", "sel_avg",
                 "chk_avg", "sel_revert", "chk_revert", "min_leg_value_mthb"]].copy()
    for c in ["sel_avg", "chk_avg"]:
        q[c] = (q[c] * 100).round(2)
    print(f"\nquality list: {len(quality)}")
    print(q.round(2).to_string(index=False))
    print("charts:", charts)
    print(f"Written: {path}")


if __name__ == "__main__":
    main()
