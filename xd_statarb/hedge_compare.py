"""Compare practical hedges with at most 2 short names on the main trade
(A_rule close -> X-1 close, yield@A >= 3%).

Every choice uses only data up to entry: correlation and beta come from the
same 120-day window that ends 5 days before entry.

    python hedge_compare.py     (needs output/events_rule.csv from run.py)
"""

import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from data import Market
from events import Hedger, EST_GAP, EST_LEN, PEER_BUFFER
from stats import table, fmt, net

warnings.filterwarnings("ignore", category=RuntimeWarning)
HERE = Path(__file__).resolve().parent
OUT = HERE / "output"


def load_tdex(m):
    raw = pd.read_pickle(HERE / "data" / "etf_px.pkl")
    live = raw["Volume"]["TDEX.BK"].gt(0)
    la = np.log(raw["Adj Close"]["TDEX.BK"].where(live)).reindex(m.days).ffill(limit=10)
    return la.to_numpy(), la.diff().to_numpy()


def ols(y, X):
    """Betas of y on columns of X (no intercept in the hedge, intercept in the fit)."""
    ok = np.isfinite(y) & np.isfinite(X).all(axis=1)
    if ok.sum() < 60:
        return None
    A = np.column_stack([np.ones(ok.sum()), X[ok]])
    coef, *_ = np.linalg.lstsq(A, y[ok], rcond=None)
    return coef[1:]


def candidates(h, s, e, x, same_sector):
    pool = h.by_sector[h.m.sector_of[s]] if same_sector else h.m.stocks
    out = []
    for p in pool:
        if p == s or h.has_xd(p, e - PEER_BUFFER, x + PEER_BUFFER):
            continue
        j = h.col[p]
        if np.isfinite(h.la[e, j]) and np.isfinite(h.la[x, j]):
            out.append(p)
    return out


def top_corr(h, s, cands, e, k):
    lo, hi = max(e - EST_GAP - EST_LEN, 1), e - EST_GAP
    y = h.ret[lo:hi, h.col[s]]
    scored = []
    for p in cands:
        r = h.ret[lo:hi, h.col[p]]
        ok = np.isfinite(y) & np.isfinite(r)
        if ok.sum() >= 60:
            scored.append((np.corrcoef(y[ok], r[ok])[0, 1], p))
    scored.sort(reverse=True)
    return [p for _, p in scored[:k]]


def hedged(h, s, e, x, legs, extra=None):
    """Spread with one OLS beta per short leg (legs = stock names; extra = (la, ret) of an ETF)."""
    lo, hi = max(e - EST_GAP - EST_LEN, 1), e - EST_GAP
    y = h.ret[lo:hi, h.col[s]]
    Xs, R = [], []
    for p in legs:
        Xs.append(h.ret[lo:hi, h.col[p]])
        R.append(h.la[x, h.col[p]] - h.la[e, h.col[p]])
    if extra is not None:
        la_f, ret_f = extra
        Xs.append(ret_f[lo:hi])
        R.append(la_f[x] - la_f[e])
    if not Xs or not np.isfinite(R).all():
        return np.nan, np.nan
    b = ols(y, np.column_stack(Xs))
    if b is None:
        return np.nan, np.nan
    r_s = h.la[x, h.col[s]] - h.la[e, h.col[s]]
    return r_s - float(np.dot(b, R)), float(np.sum(np.abs(b)))


def main():
    m = Market()
    h = Hedger(m)
    tdex = load_tdex(m)
    E = pd.read_csv(OUT / "events_rule.csv", parse_dates=["X", "trade_entry_date", "trade_exit_date"])
    E = E[(E.yield_A >= 0.03) & E.trade_entry_date.notna()].copy()
    rows = []
    for ev in E.itertuples():
        s, e, x = ev.sym, m.idx[ev.trade_entry_date], m.idx[ev.trade_exit_date]
        r = {"sym": s, "X": ev.X, "ym": ev.ym, "period": ev.period, "sector": ev.sector,
             "hold": x - e, "long_only": h.la[x, h.col[s]] - h.la[e, h.col[s]],
             "basket_all_peers": ev.trade_spread_beta, "basket_gross_beta": ev.trade_beta_peer}
        mkt = [c for c in range(h.la.shape[1]) if np.isfinite(h.la[e, c]) and np.isfinite(h.la[x, c])]
        r["mkt_move"] = np.nanmean(h.la[x, mkt] - h.la[e, mkt])
        same = candidates(h, s, e, x, True)
        anyc = candidates(h, s, e, x, False)
        for name, pool, k in [("sector_top1", same, 1), ("sector_top2", same, 2),
                              ("any_top1", anyc, 1), ("any_top2", anyc, 2)]:
            legs = top_corr(h, s, pool, e, k)
            r[name], r[name + "_gross"] = hedged(h, s, e, x, legs) if legs else (np.nan, np.nan)
            r[name + "_names"] = ",".join(legs)
        r["tdex"], r["tdex_gross"] = hedged(h, s, e, x, [], tdex)
        legs = top_corr(h, s, same, e, 1)
        r["sector_top1+tdex"], r["sector_top1+tdex_gross"] = (
            hedged(h, s, e, x, legs, tdex) if legs else hedged(h, s, e, x, [], tdex))
        rows.append(r)
    D = pd.DataFrame(rows)
    D.to_csv(OUT / "hedge_compare_events.csv", index=False)

    variants = ["long_only", "basket_all_peers", "sector_top1", "sector_top2",
                "any_top1", "any_top2", "tdex", "sector_top1+tdex"]
    shorts = {"long_only": "0", "basket_all_peers": "all peers (median 2, max 7)",
              "sector_top1": "1", "sector_top2": "≤2", "any_top1": "1", "any_top2": "2",
              "tdex": "1 (ETF)", "sector_top1+tdex": "2"}
    res = []
    common = D.dropna(subset=variants)
    for v in variants:
        g = table(D, v).iloc[0]
        c = table(common, v).iloc[0]
        cost = 0.002 if v == "long_only" else 0.004
        n_ = table(D.assign(n=net(D, v, "hold", cost=cost, sbl=0 if v == "long_only" else 0.03,
                                  beta_col=None if v in ("long_only", "basket_all_peers") else v + "_gross")), "n").iloc[0]
        mk = D[[v, "mkt_move"]].dropna()
        res.append({"hedge": v, "short names": shorts[v], "n": int(g["n"]), "mean%": g["mean%"],
                    "sd%": g["sd%"], "t_cl": g["t_cl"], "net%": n_["mean%"], "net t_cl": n_["t_cl"],
                    "mean% (common n)": c["mean%"], "sd% (common n)": c["sd%"],
                    "beta to market": np.polyfit(mk.mkt_move, mk[v], 1)[0]})
    R = pd.DataFrame(res).set_index("hedge")
    text = (f"# Hedge with ≤2 short names (yield@A ≥3%, A_rule → X−1)\n\n"
            f"common sample (all variants available): n = {len(common)}\n\n" + fmt(R).to_markdown() +
            "\n\nnet: 0.4% round trip (0.2% for long only) + SBL 3% p.a. on the short notional (sum |beta|).\n")
    by = pd.concat({v: table(D, v, "period")[["n", "mean%", "t_cl"]] for v in
                    ["basket_all_peers", "sector_top1", "any_top1", "tdex", "sector_top1+tdex"]}, axis=1)
    text += "\n## By period\n\n" + fmt(by).to_markdown() + "\n"
    names = pd.concat([D.any_top1_names.value_counts().head(10).rename("any_top1"),
                       D.sector_top1_names.value_counts().head(10).rename("sector_top1")], axis=1)
    text += "\n## Most used short names\n\n" + names.fillna(0).astype(int).to_markdown() + "\n"
    (OUT / "hedge_compare.md").write_text(text)
    print(text)


if __name__ == "__main__":
    main()
