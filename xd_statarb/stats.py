"""Summary statistics: plain t, month-clustered t, costs, capacity."""

import numpy as np
import pandas as pd

COST_RT = 0.004        # baseline round-trip cost for the whole spread (both legs)
SBL_FEE = 0.03         # p.a., on the short notional


def t_plain(x):
    x = pd.Series(x).dropna()
    return x.mean() / (x.std(ddof=1) / np.sqrt(len(x))) if len(x) > 2 else np.nan


def t_cluster(x, g):
    """t of the mean with cluster-robust SE (clusters = calendar month)."""
    d = pd.DataFrame({"x": x, "g": g}).dropna()
    n, G = len(d), d.g.nunique()
    if n < 3 or G < 2:
        return np.nan
    u = d.x - d.x.mean()
    s = u.groupby(d.g).sum()
    se = np.sqrt((s ** 2).sum() * G / (G - 1)) / n
    return d.x.mean() / se if se > 0 else np.nan


def net(df, col, hold_col, cost=COST_RT, sbl=SBL_FEE, beta_col=None):
    """Spread after round-trip cost and SBL fee on the short leg (calendar days ~ hold*1.4)."""
    short = df[beta_col].clip(lower=0).fillna(1.0) if beta_col else 1.0
    return df[col] - cost - sbl * short * df[hold_col] * 1.4 / 365


def summ(df, col, cluster="ym"):
    x = df[col]
    ok = x.notna()
    return pd.Series({
        "n": int(ok.sum()),
        "mean%": 100 * x.mean(),
        "median%": 100 * x.median(),
        "sd%": 100 * x.std(),
        "t": t_plain(x),
        "t_cl": t_cluster(x, df[cluster]),
        "win%": 100 * (x[ok] > 0).mean(),
        "clusters": df.loc[ok, cluster].nunique(),
    })


def table(df, col, by=None, cluster="ym"):
    if by is None:
        return summ(df, col, cluster).to_frame("all").T
    return df.groupby(by, observed=True).apply(lambda g: summ(g, col, cluster))


def fmt(t, digits=2):
    t = t.copy()
    if "n" in t:
        t["n"] = t["n"].astype(int)
    if "clusters" in t:
        t["clusters"] = t["clusters"].astype(int)
    return t.round(digits)
