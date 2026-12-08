"""Which of the 360 quarterly-adaptive settings pass statistical tests on 2022-2026?

Window: 3 Jan 2022 - 27 Nov 2026 (2020-21 left out as a crisis period, at the
user's request). Every setting is tested three ways:

  t      Newey-West t of the mean daily return (10 lags), one setting alone
  DSR    deflated Sharpe ratio (Bailey & Lopez de Prado 2014): the chance the
         true Sharpe is above what the best of N tries would show by luck;
         N = 360 and an effective N from the average correlation of settings
  RW     Romano-Wolf step-down p-value from a stationary bootstrap (mean
         block 20 days, 2,000 draws, all settings resampled together):
         controls the chance of any false pass across all 360
  stable positive Sharpe in at least 4 of the 5 calendar years

The settings that pass are re-run to list every pair they traded, with deals
and net contribution, and the pairs held on 27 Nov 2026.

Writes cointegration_output/st_<date>.xlsx, st_tests.png, st_equity.png.
"""

import warnings

import numpy as np
import pandas as pd
from scipy import stats as sst
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import matplotlib.ticker as mticker

import gpt_walkforward as w
import gpt_replica as g
import quarterly_pipeline as qp
import basket_deepdive as dd
import cointegration_set100 as base

warnings.simplefilter("ignore")
OUT_DIR = base.OUT_DIR
START = pd.Timestamp("2022-01-01")
B, BLOCK, SEED = 2000, 20, 7


def newey_t(x, lags=10):
    x = np.asarray(x, float)
    m = x.mean()
    e = x - m
    n = len(x)
    v = e @ e / n
    for l in range(1, lags + 1):
        v += 2 * (1 - l / (lags + 1)) * (e[l:] @ e[:-l]) / n
    return m / np.sqrt(v / n)


def dsr(x, sr_var, n_trials):
    """Deflated Sharpe ratio, per-period units."""
    x = np.asarray(x, float)
    T = len(x)
    sr = x.mean() / x.std(ddof=1)
    sk, ku = sst.skew(x), sst.kurtosis(x, fisher=False)
    gam = 0.5772156649
    sr0 = np.sqrt(sr_var) * ((1 - gam) * sst.norm.ppf(1 - 1 / n_trials)
                             + gam * sst.norm.ppf(1 - 1 / (n_trials * np.e)))
    den = np.sqrt(max(1 - sk * sr + (ku - 1) / 4 * sr ** 2, 1e-12))
    return float(sst.norm.cdf((sr - sr0) * np.sqrt(T - 1) / den))


def stationary_idx(n, rng):
    idx = np.empty(n, int)
    p = 1 / BLOCK
    i = rng.integers(n)
    for k in range(n):
        if k > 0 and rng.random() < p:
            i = rng.integers(n)
        idx[k] = i
        i = (i + 1) % n
    return idx


def romano_wolf(X):
    """Step-down adjusted p-values for H0: mean <= 0, studentised by full-sample sd."""
    rng = np.random.default_rng(SEED)
    n, k = X.shape
    mu, sd = X.mean(0), X.std(0, ddof=1)
    t = mu / sd * np.sqrt(n)
    Xc = X - mu
    tb = np.empty((B, k))
    for b in range(B):
        ix = stationary_idx(n, rng)
        tb[b] = Xc[ix].mean(0) / sd * np.sqrt(n)
    order = np.argsort(-t)
    p = np.empty(k)
    prev = 0.0
    for j, c in enumerate(order):
        rest = order[j:]
        mx = tb[:, rest].max(1)
        pj = max(prev, (mx >= t[c]).mean())
        p[c] = pj
        prev = pj
    return p


def sharpe(x):
    x = np.asarray(x, float)
    return float(x.mean() / x.std(ddof=1) * np.sqrt(252)) if x.std() > 0 else np.nan


def lab(c):
    return f"re-arm {c[0]}, {c[1]}d, z {c[2]}, rev {c[3]}"


def cfg_of(c):
    return {**g.BASE_CFG, "rearm": None if c[0] == "none" else float(c[0]), "cw": int(c[1]), "entry": float(c[2])}


def main():
    R = w.build_returns().fillna(0.0)
    W = R.loc[R.index >= START]
    W = W.loc[:, W.std() > 0]
    X = W.values
    years = sorted(set(W.index.year))
    sr_p = X.mean(0) / X.std(0, ddof=1)
    C = np.corrcoef(X.T)
    rho = (C.sum() - len(C)) / (len(C) * (len(C) - 1))
    n_eff = rho + (1 - rho) * len(C)
    print(f"settings {X.shape[1]}, days {X.shape[0]}, average correlation {rho:.2f}, effective N {n_eff:.0f}")
    rw = romano_wolf(X)
    rows = []
    for j, c in enumerate(W.columns):
        x = X[:, j]
        yr = {str(y): sharpe(W[c][W.index.year == y]) for y in years}
        rows.append({"setting": lab(c), "key": c, "sharpe": sharpe(x), "net": float(np.prod(1 + x) - 1),
                     "nw_t": newey_t(x), "p_single": 1 - sst.norm.cdf(newey_t(x)),
                     "dsr_N360": dsr(x, sr_p.var(ddof=1), len(C)),
                     "dsr_Neff": dsr(x, sr_p.var(ddof=1), n_eff),
                     "rw_p": rw[j], "years_positive": sum(v > 0 for v in yr.values()), **yr})
    T = pd.DataFrame(rows).sort_values("sharpe", ascending=False).reset_index(drop=True)
    T["pass_t"] = T.nw_t > 2
    T["pass_dsr"] = T.dsr_Neff > 0.95
    T["pass_rw"] = T.rw_p < 0.05
    T["pass_stable"] = T.years_positive >= 4
    T["pass_all"] = T.pass_t & T.pass_dsr & T.pass_rw & T.pass_stable
    for k in ("pass_t", "pass_dsr", "pass_rw", "pass_stable", "pass_all"):
        print(k, int(T[k].sum()))
    print(T.head(12)[["setting", "sharpe", "nw_t", "dsr_N360", "dsr_Neff", "rw_p", "years_positive"]]
          .round(3).to_string())

    # which settings to run: strictest tier that is not empty
    tiers = [("all four tests", T.pass_all), ("t, DSR and stable", T.pass_t & T.pass_dsr & T.pass_stable),
             ("t and stable", T.pass_t & T.pass_stable)]
    tier, mask = next((n, m) for n, m in tiers if m.any())
    P = T[mask].copy()
    print(f"running tier '{tier}': {len(P)} settings")

    # re-run each passing setting: pairs, deals, and our own cost
    pair_rows, held, curves, ours = [], [], {}, {}
    for _, r in P.iterrows():
        c = r.key
        th = float(c[3])
        for cost, tag in ((g.BASE_CFG["cost"], "10bp"), (0.0002, "2bp")):
            run = g.run_config({**cfg_of(c), "cost": cost})
            pick = lambda res: g.select(res, min_stat=th)
            ret, *_ = g.portfolio(run, pick)
            ret = ret[ret.index >= START]
            if tag == "2bp":
                ours[r.setting] = sharpe(ret.values)
                continue
            curves[r.setting] = ret
            for q, i0, i1, _, res in run:
                if q < START:
                    continue
                for p in pick(res):
                    nets = [d[2] * g.SLOT_GROSS for d in p["deals"]]
                    pair_rows.append({"setting": r.setting, "quarter": f"{q.year}Q{q.quarter}",
                                      "pair": p["pair"], "sector": p["sector"], "beta": p["beta"],
                                      "reversion_t": p["reversion"], "fold_score": p["score"],
                                      "deals": len(p["deals"]), "wins": sum(n > 0 for n in nets),
                                      "net_pct_nav": 100 * sum(nets)})
                    if q == g.QUARTERS[-1]:
                        open_now = any(d[3] == "period end" for d in p["deals"])
                        held.append({"setting": r.setting, "pair": p["pair"], "sector": p["sector"],
                                     "open_on_27_nov": open_now, "deals_this_quarter": len(p["deals"]),
                                     "net_pct_nav": 100 * sum(nets)})
    P["sharpe_our_2bp"] = P.setting.map(ours)
    PR = pd.DataFrame(pair_rows)
    per_pair = (PR.groupby(["pair", "sector"])
                .agg(settings=("setting", "nunique"), quarters=("quarter", "nunique"),
                     slot_quarters=("quarter", "size"), deals=("deals", "sum"), wins=("wins", "sum"),
                     net_pct_nav=("net_pct_nav", "sum"))
                .sort_values("net_pct_nav", ascending=False).reset_index())
    H = pd.DataFrame(held)
    best = P.setting.iloc[0]
    PB = (PR[PR.setting == best].groupby(["pair", "sector"])
          .agg(quarters=("quarter", "size"), first=("quarter", "min"), last=("quarter", "max"),
               deals=("deals", "sum"), wins=("wins", "sum"), net_pct_nav=("net_pct_nav", "sum"))
          .sort_values("net_pct_nav", ascending=False).reset_index())
    print(f"unique pairs {PR.pair.nunique()}, pair-quarter slots {len(PR)}, deals {PR.deals.sum()}")
    for s, d in PR.groupby("setting"):
        print(f"  {s}: unique pairs {d.pair.nunique()}, slots {len(d)}, deals {d.deals.sum()}")
    print(per_pair.head(25).round(3).to_string())
    print(H.to_string())
    print(P[["setting", "sharpe", "sharpe_our_2bp", "net", "nw_t", "dsr_Neff", "rw_p", "years_positive"]]
          .round(3).to_string())

    with pd.ExcelWriter(OUT_DIR / f"st_{base.AS_OF:%Y%m%d}.xlsx") as xw:
        T.drop(columns="key").round(4).to_excel(xw, sheet_name="tests all 360", index=False)
        P.drop(columns="key").round(4).to_excel(xw, sheet_name="passing settings", index=False)
        PB.round(4).to_excel(xw, sheet_name="pairs, best setting", index=False)
        per_pair.round(4).to_excel(xw, sheet_name="pairs, all 6 passing", index=False)
        PR.round(4).to_excel(xw, sheet_name="pairs by quarter", index=False)
        H.round(4).to_excel(xw, sheet_name="held 2026Q4", index=False)
    plot(T, curves, tier, n_eff)


def plot(T, curves, tier, n_eff):
    fig, ax = plt.subplots(figsize=(11, 6))
    qp._title(fig, "Which of 360 settings pass the tests, 2022 - Nov 2026",
              f"Each dot is one setting. Romano-Wolf p controls false passes across all 360; "
              f"DSR uses effective N = {n_eff:.0f}. Filled: passes '{tier}'.", top=0.90)
    dd._style(ax, "")
    for f in (ax.xaxis, ax.yaxis):
        f.set_major_locator(mticker.AutoLocator())
        f.set_major_formatter(mticker.ScalarFormatter())
    ok = T.setting.isin(curves)
    ax.scatter(T.sharpe[~ok], T.rw_p[~ok], s=14, facecolor="none", edgecolor=dd.SERIES[0], lw=0.8, alpha=0.6,
               label="does not pass")
    ax.scatter(T.sharpe[ok], T.rw_p[ok], s=30, color=dd.SERIES[1], zorder=3, label="passes")
    ax.axhline(0.05, color=dd.SERIES[1], ls="--", lw=1)
    ax.text(T.sharpe.min(), 0.06, "Romano-Wolf p = 0.05", fontsize=8, color=dd.TEXT_2)
    ax.axvline(1, color="#9c9c9c", ls=":", lw=1)
    ax.set_xlabel("Sharpe 2022 - Nov 2026 (10 bp a leg)", color=dd.TEXT_2, fontsize=8.5)
    ax.set_ylabel("Romano-Wolf adjusted p-value", color=dd.TEXT_2, fontsize=8.5)
    ax.grid(color=dd.GRID, lw=0.8)
    ax.legend(frameon=False, fontsize=8.5, labelcolor=dd.TEXT, loc="upper right")
    fig.savefig(OUT_DIR / "st_tests.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(12, 5.4))
    qp._title(fig, "Settings that pass, 2022 - Nov 2026",
              "Cumulative net return at 10 bp a leg plus 3% borrow; each line is one passing setting, "
              "black is their equal-weight average.", top=0.90)
    dd._style(ax, "")
    cols = [dd.SERIES[1], "#f2a27a", dd.SERIES[2], dd.SERIES[0], "#7aa8e6", "#9c9c9c"]
    for i, (n, r) in enumerate(curves.items()):
        ax.plot(r.index, r.cumsum() * 100, lw=1.3, color=cols[i % len(cols)],
                label=f"{n} (Sharpe {sharpe(r.values):.2f})" if i < 6 else None, alpha=0.9)
    if len(curves) > 1:
        avg = pd.concat(curves.values(), axis=1).mean(axis=1)
        ax.plot(avg.index, avg.cumsum() * 100, lw=2, color=dd.TEXT,
                label=f"average of {len(curves)} (Sharpe {sharpe(avg.values):.2f})")
    ax.axhline(0, color="#9c9c9c", lw=0.8)
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.yaxis.set_major_locator(mticker.MultipleLocator(2))
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.set_ylabel("cumulative net return, % of NAV", color=dd.TEXT_2, fontsize=8.5)
    ax.grid(color=dd.GRID, lw=0.8)
    ax.legend(frameon=False, fontsize=8, labelcolor=dd.TEXT, loc="upper left")
    fig.savefig(OUT_DIR / "st_equity.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)


if __name__ == "__main__":
    main()
