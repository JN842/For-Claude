"""Method D pushed back to 2020: do the hindsight-best settings hold up earlier?

The 360 quarterly-adaptive settings (gpt_walkforward.py) are re-run for
2020Q2 - 2021Q2, which were never used to pick anything. Prices start in
Jan 2018, so 2020Q2 is the first quarter with 502 sessions of history.

Caveat: SET100 rosters are only on file from 2021H2. For 2020H1 - 2021H1 the
2021H2 roster is used (about 10 names change per half-year), and stocks that
left the market before 2021 are missing, so the early period is, if anything,
flattered by survivorship.

Tests
  1  settings ranked on 2022Q3 - Nov 2026 (method D), scored on 2020Q2 - 2022Q2
  2  rank correlation of all 360 Sharpes, early period vs later period
  3  hindsight best over the whole 2020Q2 - Nov 2026 window
  4  walk-forward top-5 with the longer history (starts 2021Q3)

Writes cointegration_output/bc_<date>.xlsx, bc_years.png, bc_equity.png.
"""

import warnings

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import matplotlib.ticker as mticker
from matplotlib.patches import Patch

import gpt_walkforward as w
import gpt_replica as g
import quarterly_pipeline as qp
import basket_deepdive as dd
import cointegration_set100 as base
import sharpe_push as sp

warnings.simplefilter("ignore")
OUT_DIR = base.OUT_DIR
CACHE = OUT_DIR / "bc_returns_2020.pkl"
EARLY = (pd.Timestamp("2020-04-01"), pd.Timestamp("2022-07-01"))
LATE = pd.Timestamp("2022-07-01")


def early_returns():
    if CACHE.exists():
        return w._labels(pd.read_pickle(CACHE))
    for p in ("2020H1", "2020H2", "2021H1"):
        g.HIST[p] = g.HIST["2021H2"]
    g.SETUP["sectors"] = "ours"
    keep = g.QUARTERS
    g.QUARTERS = pd.date_range("2020-04-01", "2021-04-01", freq="QS")
    cols = {}
    for rearm in w.REARMS:
        for cw in w.CWS:
            for en in w.ENTRIES:
                run = g.run_config({**g.BASE_CFG, "rearm": rearm, "cw": cw, "entry": en})
                for th in w.THRESH:
                    r, *_ = g.portfolio(run, lambda res: g.select(res, min_stat=th))
                    cols[("none" if rearm is None else rearm, cw, en, th)] = r
        print(f"re-arm {rearm} done", flush=True)
    g.QUARTERS = keep
    R = pd.DataFrame(cols)
    R.columns = pd.MultiIndex.from_tuples(list(cols), names=["rearm", "cw", "entry", "min_rev"])
    R = R.loc[R.index >= EARLY[0]]
    R.to_pickle(CACHE)
    return w._labels(R)


def sharpe(x):
    x = x.dropna()
    return float(x.mean() / x.std(ddof=1) * np.sqrt(252)) if x.std() > 0 else np.nan


def by_year(r):
    return {str(y): sharpe(r[r.index.year == y]) for y in sorted(set(r.index.year))}


def main():
    RE = early_returns()
    RL = w.build_returns()
    R = pd.concat([RE.loc[RE.index < pd.Timestamp("2021-07-01")], RL]).sort_index()
    R = R.fillna(0.0)
    early = R.loc[(R.index >= EARLY[0]) & (R.index < EARLY[1])]
    late = R.loc[R.index >= LATE]
    she = early.apply(sharpe)
    shl = late.apply(sharpe)
    sha = R.apply(sharpe)
    rho = she.rank().corr(shl.rank())
    print(f"rank correlation early vs late Sharpe across 360 settings: {rho:.2f}")

    rows = []
    lab = lambda c: f"re-arm {c[0]}, {c[1]}d, z {c[2]}, rev {c[3]}"
    top_late = shl.sort_values(ascending=False).index[:10]
    for i, c in enumerate(top_late, 1):
        rows.append({"test": "1 D-picked on 2022Q3-2026 (rank)", "rank": i, "setting": lab(c),
                     "sharpe 2022Q3-2026 (picked on)": shl[c], "sharpe 2020Q2-2022Q2 (unseen)": she[c],
                     "sharpe whole 2020Q2-2026": sha[c], **by_year(R[c])})
    pub = w.key(w.PUBLISHED)
    rows.append({"test": "published spec", "rank": int((shl > shl[pub]).sum()) + 1, "setting": lab(pub),
                 "sharpe 2022Q3-2026 (picked on)": shl[pub], "sharpe 2020Q2-2022Q2 (unseen)": she[pub],
                 "sharpe whole 2020Q2-2026": sha[pub], **by_year(R[pub])})
    for i, c in enumerate(sha.sort_values(ascending=False).index[:5], 1):
        rows.append({"test": "3 hindsight best over 2020Q2-2026", "rank": i, "setting": lab(c),
                     "sharpe 2022Q3-2026 (picked on)": shl[c], "sharpe 2020Q2-2022Q2 (unseen)": she[c],
                     "sharpe whole 2020Q2-2026": sha[c], **by_year(R[c])})
    # 4. walk-forward with the longer history
    g.QUARTERS = pd.date_range("2020-04-01", "2026-10-01", freq="QS")
    keep = w.EVAL_START
    out = {}
    for start in (pd.Timestamp("2021-07-01"), LATE):
        w.EVAL_START = start
        for top in (1, 5):
            r = sp.ens(R, top=top)
            out[(start, top)] = r
            rows.append({"test": f"4 walk-forward top {top} from {start:%Y-%m}", "rank": np.nan,
                         "setting": "chosen each quarter from earlier quarters only",
                         "sharpe 2022Q3-2026 (picked on)": sharpe(r[r.index >= LATE]),
                         "sharpe 2020Q2-2022Q2 (unseen)": sharpe(r[r.index < LATE]),
                         "sharpe whole 2020Q2-2026": sharpe(r), **by_year(r)})
    w.EVAL_START = keep
    res = pd.DataFrame(rows)
    for _, x in res.iterrows():
        print(x["test"], x["rank"], x["setting"], round(x["sharpe 2022Q3-2026 (picked on)"], 2),
              round(x["sharpe 2020Q2-2022Q2 (unseen)"], 2), round(x["sharpe whole 2020Q2-2026"], 2))
    print(f"settings with Sharpe > 1: late {(shl > 1).sum()}, early {(she > 1).sum()}, "
          f"both {((shl > 1) & (she > 1)).sum()}, whole {(sha > 1).sum()} of {len(sha)}")
    summ = pd.DataFrame({"sharpe 2020Q2-2022Q2": she, "sharpe 2022Q3-2026": shl, "sharpe whole": sha})
    summ.index = [lab(c) for c in summ.index]
    with pd.ExcelWriter(OUT_DIR / f"bc_{base.AS_OF:%Y%m%d}.xlsx") as xw:
        res.to_excel(xw, sheet_name="tests", index=False)
        summ.sort_values("sharpe 2022Q3-2026", ascending=False).to_excel(xw, sheet_name="all 360 settings")
    plot(R, she, shl, rho, top_late, pub, out[(pd.Timestamp("2021-07-01"), 5)])


def plot(R, she, shl, rho, top_late, pub, wf):
    # scatter + yearly bars
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(14, 6.2), gridspec_kw={"width_ratios": [1, 1.25]})
    qp._title(fig, "Settings picked on 2022-26 do not carry back to 2020-22",
              f"Left: each dot is one of 360 settings; rank correlation between the two periods {rho:.2f}. "
              "Right: Sharpe by year for the 3 best settings picked on 2022Q3 - Nov 2026 and the published spec.",
              top=0.90)
    for ax in (a1, a2):
        dd._style(ax, "")
        for f in (ax.xaxis, ax.yaxis):
            f.set_major_locator(mticker.AutoLocator())
            f.set_major_formatter(mticker.ScalarFormatter())
    a1.scatter(shl, she, s=12, color=dd.SERIES[0], alpha=0.55, lw=0, zorder=2)
    a1.scatter(shl[list(top_late[:3])], she[list(top_late[:3])], s=40, color=dd.SERIES[1], zorder=3,
               label="3 best on 2022-26")
    a1.scatter([shl[pub]], [she[pub]], s=40, color=dd.SERIES[2], zorder=3, label="published spec")
    for v in (0, 1):
        a1.axhline(v, color=dd.SERIES[1] if v else "#9c9c9c", lw=0.9, ls="--" if v else "-")
        a1.axvline(v, color=dd.SERIES[1] if v else "#9c9c9c", lw=0.9, ls="--" if v else "-")
    a1.set_xlabel("Sharpe 2022Q3 - Nov 2026 (period the settings were picked on)", color=dd.TEXT_2, fontsize=8.5)
    a1.set_ylabel("Sharpe 2020Q2 - 2022Q2 (unseen)", color=dd.TEXT_2, fontsize=8.5)
    a1.legend(frameon=False, fontsize=8, labelcolor=dd.TEXT, loc="lower right")
    a1.grid(color=dd.GRID, lw=0.8)
    years = sorted(set(R.index.year))
    sets = [(f"#{i + 1} on 2022-26", c, col) for i, (c, col) in
            enumerate(zip(top_late[:3], [dd.SERIES[1], "#f2a27a", "#f7c9ae"]))]
    sets.append(("published spec", pub, dd.SERIES[2]))
    wd = 0.2
    for k, (n, c, col) in enumerate(sets):
        vals = [sharpe(R[c][R.index.year == y]) for y in years]
        a2.bar(np.arange(len(years)) + (k - 1.5) * wd, vals, wd, color=col, label=n, zorder=2)
    a2.set_xticks(np.arange(len(years)), [f"{y}" + (" (Apr-)" if y == 2020 else "") for y in years])
    a2.axhline(1, color=dd.SERIES[1], lw=1, ls="--")
    a2.axhline(0, color="#9c9c9c", lw=0.8)
    a2.axvspan(-0.5, 2.0, color="#9c9c9c", alpha=0.10, lw=0)
    a2.text(0.75, a2.get_ylim()[1] * 0.92, "unseen 2020-22H1", ha="center", fontsize=8, color=dd.TEXT_2)
    a2.set_ylabel("Sharpe", color=dd.TEXT_2, fontsize=8.5)
    a2.grid(axis="y", color=dd.GRID, lw=0.8)
    a2.legend(frameon=False, fontsize=8, labelcolor=dd.TEXT, loc="lower right")
    fig.savefig(OUT_DIR / "bc_years.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(12, 5.4))
    qp._title(fig, "Equity 2020Q2 - Nov 2026",
              "Fixed settings picked on 2022Q3 onward (hindsight there), and a walk-forward top-5 that "
              "only uses earlier quarters. Shaded: period not used to pick the fixed settings.", top=0.90)
    dd._style(ax, "")
    for n, c, col in sets[:1] + sets[3:]:
        ax.plot(R.index, R[c].cumsum() * 100, color=col, lw=1.6, label=n)
    ax.plot(wf.index, wf.cumsum() * 100, color=dd.SERIES[0], lw=1.6, label="walk-forward top 5 (from 2021Q3)")
    ax.axvspan(EARLY[0], EARLY[1], color="#9c9c9c", alpha=0.12, lw=0)
    ax.axhline(0, color="#9c9c9c", lw=0.8)
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.yaxis.set_major_locator(mticker.MultipleLocator(2))
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.set_ylabel("cumulative net return, % of NAV", color=dd.TEXT_2, fontsize=8.5)
    ax.grid(color=dd.GRID, lw=0.8)
    ax.legend(frameon=False, fontsize=8.5, labelcolor=dd.TEXT, loc="upper left")
    fig.savefig(OUT_DIR / "bc_equity.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)


if __name__ == "__main__":
    main()
