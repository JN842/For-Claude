"""Can the quarterly adaptive spec reach Sharpe > 1 without hindsight?

Every attempt is scored on 2022Q3 - 27 Nov 2026 and, where a choice is made,
the choice uses earlier quarters only (walk-forward), as in gpt_walkforward.py.

  A  walk-forward ensembles over the 360 cached settings: top-N by past
     Sharpe (N = 1..80), past-Sharpe thresholds, Sharpe weights; expanding
     or last-8-quarter history
  B  walk-forward with neighbourhood-smoothed scores (each setting scored by
     the average of its neighbours)
  C  structural changes on the published spec (fixed, for reference):
     inverse-vol sizing, legs weighted 1/(1+b) and b/(1+b), pairs across
     sectors (3,500 candidates a quarter), 3 or 4 validation folds
  D  hindsight reference: best fixed settings over the same window

Writes cointegration_output/sp_<date>.xlsx and sp_attempts.png.
"""

import warnings

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

import gpt_walkforward as w
import gpt_replica as g
import quarterly_pipeline as qp
import basket_deepdive as dd
import cointegration_set100 as base

warnings.simplefilter("ignore")
OUT_DIR = base.OUT_DIR
KEYS = ("sharpe", "sharpe_2022-24", "sharpe_2025-26", "net", "max_dd")


def ens(R, top=None, thr=None, weight=None, lookback=None, cols=None, score_cols=None):
    cols = list(R.columns) if cols is None else cols
    out = []
    for q in g.QUARTERS:
        if q < w.EVAL_START:
            continue
        nxt = q + pd.offsets.QuarterBegin(startingMonth=1)
        h = R.loc[R.index < q, cols]
        if lookback:
            h = h.loc[h.index >= q - pd.DateOffset(months=3 * lookback)]
        if score_cols is not None:          # smoothed: score = Sharpe of the neighbourhood average
            hx = pd.DataFrame({c: h[score_cols[c]].mean(axis=1) for c in cols})
        else:
            hx = h
        sh = (hx.mean() / hx.std(ddof=1) * np.sqrt(252)).dropna().sort_values(ascending=False)
        sel = sh[sh > thr] if thr is not None else sh.iloc[:top]
        if len(sel) == 0:
            sel = sh.iloc[:1]
        seg = R.loc[(R.index >= q) & (R.index < nxt)]
        if score_cols is not None and weight == "neigh":
            out.append(pd.concat([seg[score_cols[c]].mean(axis=1) for c in sel.index], axis=1).mean(axis=1))
        elif weight == "sharpe":
            wt = sel.clip(lower=0)
            out.append(seg[list(sel.index)] @ (wt / wt.sum()).values)
        else:
            out.append(seg[list(sel.index)].mean(axis=1))
    return pd.concat(out)


def neighbours(cols):
    RA = ["none", "0.5", "0.75", "1.0", "1.25", "1.5"]
    pos = {c: (RA.index(c[0]), w.CWS.index(c[1]), w.ENTRIES.index(c[2]), w.THRESH.index(c[3])) for c in cols}
    out = {}
    for c in cols:
        p = pos[c]
        out[c] = [d for d in cols if ((p[0] == 0) == (pos[d][0] == 0))
                  and all(abs(p[i] - pos[d][i]) <= 1 for i in range(4))]
    return out


def main():
    R = w.build_returns()
    rows = []

    def add(group, name, r):
        s = w.stats(r)
        rows.append({"group": group, "attempt": name, **{k: s[k] for k in KEYS}})
        print(rows[-1]["group"], name, {k: round(s[k], 3) for k in KEYS}, flush=True)

    # A. ensembles
    for lb in (None, 8):
        tag = "all past quarters" if lb is None else "last 8 quarters"
        for top in (1, 3, 5, 10, 20, 40, 80):
            add("A walk-forward ensemble", f"top {top}, {tag}", ens(R, top=top, lookback=lb))
        for thr in (0.5, 0.75, 1.0):
            add("A walk-forward ensemble", f"past Sharpe > {thr}, {tag}", ens(R, thr=thr, lookback=lb))
        for top in (10, 20):
            add("A walk-forward ensemble", f"top {top} Sharpe-weighted, {tag}", ens(R, top=top, weight="sharpe", lookback=lb))
    # B. smoothed
    nb = neighbours(list(R.columns))
    for lb in (None, 8):
        tag = "all past quarters" if lb is None else "last 8 quarters"
        for top in (1, 3):
            add("B smoothed walk-forward", f"top {top} centre, {tag}", ens(R, top=top, lookback=lb, score_cols=nb))
            add("B smoothed walk-forward", f"top {top} neighbourhood, {tag}",
                ens(R, top=top, lookback=lb, score_cols=nb, weight="neigh"))

    # C. structural changes on the published spec (fixed; for reference only)
    ev = w.EVAL_START
    g.SETUP["sectors"] = "report"     # falls back to our sectors before 2022H2

    def fixed(cfg, picker=g.select, **kw):
        run = g.run_config(cfg)
        r, *_ = g.portfolio(run, picker, **kw)
        return r[r.index >= ev]

    pub = {**g.BASE_CFG, "rearm": 1.0}
    add("C structure (fixed spec)", "published spec as is", fixed(pub))
    add("C structure (fixed spec)", "inverse-vol sizing", fixed(pub, sizing="invvol"))
    add("C structure (fixed spec)", "legs weighted by beta", fixed({**pub, "legs": "beta"}))
    add("C structure (fixed spec)", "3 validation folds", fixed({**pub, "nfolds": 3}))
    add("C structure (fixed spec)", "4 validation folds", fixed({**pub, "nfolds": 4}))
    g.SETUP["pairs"] = "all"
    add("C structure (fixed spec)", "pairs across sectors, max 1 per stock",
        fixed(pub, picker=lambda res: g.select(res, max_stock=1)))
    g.SETUP["pairs"] = "sector"

    # D. hindsight
    evR = R.loc[R.index >= ev]
    sh = (evR.mean() / evR.std(ddof=1) * np.sqrt(252)).sort_values(ascending=False)
    for c in sh.index[:3]:
        add("D hindsight (not tradable)", f"best fixed: re-arm {c[0]}, {c[1]}d, z {c[2]}, rev {c[3]}", evR[c])
    res = pd.DataFrame(rows)
    res.to_excel(OUT_DIR / f"sp_{base.AS_OF:%Y%m%d}.xlsx", index=False)
    plot(res, (sh > 1).sum(), len(sh))
    print(f"fixed settings with Sharpe > 1 in hindsight: {(sh > 1).sum()} of {len(sh)}")


def plot(res, n_above, n_all):
    d = res.copy()
    fig, ax = plt.subplots(figsize=(11, 12))
    qp._title(fig, "Every attempt to reach Sharpe > 1",
              f"Sharpe 2022Q3 - Nov 2026. Groups A-B choose from earlier quarters only; C are fixed "
              f"structural variants; D is hindsight ({n_above} of {n_all} fixed settings clear 1.0 "
              "after the fact).", top=0.94)
    dd._style(ax, "")
    for f in (ax.xaxis, ax.yaxis):
        f.set_major_locator(mticker.AutoLocator())
        f.set_major_formatter(mticker.ScalarFormatter())
    cols = {"A walk-forward ensemble": dd.SERIES[0], "B smoothed walk-forward": "#7aa8e6",
            "C structure (fixed spec)": dd.SERIES[2], "D hindsight (not tradable)": "#9c9c9c"}
    yy = np.arange(len(d))[::-1]
    ax.barh(yy, d.sharpe, color=[cols[x] for x in d.group], zorder=2)
    ax.set_yticks(yy, d.attempt, fontsize=7.5)
    ax.axvline(1, color=dd.SERIES[1], lw=1.2, ls="--", zorder=3)
    ax.axvline(0, color="#9c9c9c", lw=0.8)
    ax.grid(axis="x", color=dd.GRID, lw=0.8)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("Sharpe", color=dd.TEXT_2, fontsize=8.5)
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(color=c, label=n) for n, c in cols.items()],
              loc="lower right", frameon=False, fontsize=8, labelcolor=dd.TEXT)
    fig.savefig(OUT_DIR / "sp_attempts.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)


if __name__ == "__main__":
    main()
