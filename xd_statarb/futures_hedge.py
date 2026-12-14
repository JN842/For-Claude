"""S50 futures as the market leg: real continuous-contract prices vs the TDEX proxy.

Futures data: ``data/S50_Daily.xlsx`` (Date, Open, High, Low, Close, Volume),
an *unadjusted* continuous front contract from 2016-12-15.  Checks done on it:
* the level stays at ~100x TDEX's price for ten years -> not back-adjusted
* the roll gap sits on the close of the day before expiry (k = -1): on average
  -0.77% for Mar->Jun (Apr-May index dividends), -0.26% Jun->Sep, ~0 otherwise.
A trader who rolls does not earn that gap, so on each roll day the return is
replaced by SET50 total return (TDEX Adj Close) minus r*dt (fair-value carry).
All other days use the real futures return, basis noise included.

Synthetic leg (for comparison and for trades before mid-2017):
    short future = -(SET50 TR - r * dt), SET50 TR proxied by TDEX.

Costs per leg on notional: stock/ETF 0.20% round trip, S50F 0.06%;
SBL 3% p.a. on stock/ETF shorts; long stock funded at the BOT policy rate.

    python futures_hedge.py      (needs output/events_rule.csv, data/etf_px.pkl, data/S50_Daily.xlsx)
"""

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from data import Market
from events import Hedger, EST_GAP, EST_LEN
from hedge_compare import load_tdex, ols, candidates, top_corr
from stats import table, fmt

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from set50 import contract_expiry  # noqa: E402

warnings.filterwarnings("ignore", category=RuntimeWarning)
HERE = Path(__file__).resolve().parent
OUT = HERE / "output"
FUT_PATH = HERE / "data" / "S50_Daily.xlsx"

COST_STOCK = 0.002     # round trip, per unit notional, stock or ETF
COST_FUT = 0.0006      # round trip, per unit notional, S50 futures
SBL = 0.03             # p.a.

# Bank of Thailand policy rate (approximate step dates)
POLICY = [("2014-01-01", 2.25), ("2014-03-12", 2.00), ("2015-03-11", 1.75), ("2015-04-29", 1.50),
          ("2018-12-19", 1.75), ("2019-08-07", 1.50), ("2019-11-06", 1.25), ("2020-02-05", 1.00),
          ("2020-03-20", 0.75), ("2020-05-20", 0.50), ("2022-08-10", 0.75), ("2022-09-28", 1.00),
          ("2022-11-30", 1.25), ("2023-01-25", 1.50), ("2023-03-29", 1.75), ("2023-05-31", 2.00),
          ("2023-08-02", 2.25), ("2023-09-27", 2.50), ("2024-10-16", 2.25), ("2025-02-26", 2.00),
          ("2025-04-30", 1.75), ("2025-08-13", 1.50), ("2025-12-17", 1.25)]


def policy_rate(date):
    r = 0.0
    for d, v in POLICY:
        if pd.Timestamp(d) <= date:
            r = v / 100
    return r


def load_futures(m, tdex):
    """Roll-adjusted daily log returns of the real S50 front contract on m.days."""
    f = pd.read_excel(FUT_PATH, index_col=0, parse_dates=True).sort_index()
    f = f[~f.index.duplicated()]
    raw = np.log(f["Close"]).diff()
    days = f.index
    holidays = pd.bdate_range(days[0], days[-1]).difference(days)
    tdex_ret = pd.Series(tdex[1], index=m.days).reindex(days)
    roll_days, gaps = [], []
    for y in range(days[0].year, days[-1].year + 1):
        for month in (3, 6, 9, 12):
            x = contract_expiry(y, month, holidays)
            i = days.searchsorted(x)
            if i < 1 or i >= len(days) or days[i] != x:
                continue
            rd = days[i - 1]                                   # roll on close of expiry - 1
            dt = (rd - days[i - 2]).days / 365
            fair = tdex_ret.get(rd, np.nan) - policy_rate(rd) * dt
            gaps.append({"roll_day": rd, "quarter": month, "raw_ret%": 100 * raw[rd],
                         "fair_ret%": 100 * fair, "gap%": 100 * (raw[rd] - fair)})
            roll_days.append((rd, fair))
    G = pd.DataFrame(gaps)
    mean_gap = G.groupby("quarter")["gap%"].mean() / 100
    adj = raw.copy()
    for (rd, fair), q in zip(roll_days, G.quarter):
        adj[rd] = fair if np.isfinite(fair) else raw[rd] - mean_gap[q]
    ret = adj.reindex(m.days)
    la = ret.fillna(0).cumsum().where(m.days >= days[1])
    return la.to_numpy(), ret.to_numpy(), G


def fit(h, s, e, legs, series):
    lo, hi = max(e - EST_GAP - EST_LEN, 1), e - EST_GAP
    y = h.ret[lo:hi, h.col[s]]
    X = [series[p][1][lo:hi] if p in series else h.ret[lo:hi, h.col[p]] for p in legs]
    return ols(y, np.column_stack(X)) if X else None


def evaluate(h, s, e, x, legs, kinds, series, carry):
    """Gross spread and the notionals costs are charged on.

    legs: stock names or 'IDX' (TDEX) / 'FUT' (real futures).
    kinds: 'stock', 'etf', 'fut_syn' (IDX minus carry) or 'fut'.
    """
    r_s = h.la[x, h.col[s]] - h.la[e, h.col[s]] - carry          # long, cash funded
    years = (h.m.days[x] - h.m.days[e]).days / 365
    if not legs:
        return r_s, 1.0, 0.0, 0.0
    b = fit(h, s, e, legs, series)
    if b is None:
        return np.nan, np.nan, np.nan, np.nan
    gross, n_stock, n_fut, n_sbl = r_s, 1.0, 0.0, 0.0
    for beta, p, kind in zip(b, legs, kinds):
        if p in series:
            leg = series[p][0][x] - series[p][0][e]
            if kind == "fut_syn":
                leg -= carry
        else:
            leg = h.la[x, h.col[p]] - h.la[e, h.col[p]]
        if not np.isfinite(leg):
            return np.nan, np.nan, np.nan, np.nan
        gross -= beta * leg
        if kind in ("fut", "fut_syn"):
            n_fut += abs(beta)
        else:
            n_stock += abs(beta)
            n_sbl += abs(beta) * years
    return gross, n_stock, n_fut, n_sbl


def with_costs(D, v, c_stock=COST_STOCK, c_fut=COST_FUT, sbl=SBL):
    return D[v] - c_stock * D[v + "_ns"] - c_fut * D[v + "_nf"] - sbl * D[v + "_nsbl"]


VARIANTS = {
    "long_only": "0",
    "sector_top1": "1 stock",
    "sector_top2": "≤2 stocks",
    "tdex": "TDEX (SBL)",
    "s50f_syn": "S50F proxy",
    "s50f": "S50F real",
    "sector_top1+tdex": "1 stock + TDEX",
    "sector_top1+s50f_syn": "1 stock + S50F proxy",
    "sector_top1+s50f": "1 stock + S50F real",
}


def summary(D, variants):
    res = []
    for v in variants:
        g = table(D, v).iloc[0]
        n_ = table(D, v + "_net").iloc[0]
        mk = D[[v, "mkt_move"]].dropna()
        res.append({"hedge": v, "short": VARIANTS.get(v, v), "n": int(g["n"]), "gross%": g["mean%"],
                    "sd%": g["sd%"], "t_cl": g["t_cl"], "net%": n_["mean%"], "net t_cl": n_["t_cl"],
                    "net win%": n_["win%"],
                    "beta to market": np.polyfit(mk.mkt_move, mk[v], 1)[0] if len(mk) > 2 else np.nan})
    return pd.DataFrame(res).set_index("hedge")


def main():
    m = Market()
    h = Hedger(m)
    tdex = load_tdex(m)
    fut_la, fut_ret, G = load_futures(m, tdex)
    series = {"IDX": tdex, "FUT": (fut_la, fut_ret)}
    E = pd.read_csv(OUT / "events_rule.csv", parse_dates=["X", "trade_entry_date", "trade_exit_date"])
    E = E[(E.yield_A >= 0.03) & E.trade_entry_date.notna()]
    rows = []
    for ev in E.itertuples():
        s, e, x = ev.sym, m.idx[ev.trade_entry_date], m.idx[ev.trade_exit_date]
        carry = policy_rate(m.days[e]) * (m.days[x] - m.days[e]).days / 365
        same = candidates(h, s, e, x, True)
        top1 = top_corr(h, s, same, e, 1)
        top2 = top_corr(h, s, same, e, 2)
        st = ["stock"] * len(top1)
        specs = {
            "long_only": ([], []),
            "sector_top1": (top1, st) if top1 else (None, None),
            "sector_top2": (top2, ["stock"] * len(top2)) if top1 else (None, None),
            "tdex": (["IDX"], ["etf"]),
            "s50f_syn": (["IDX"], ["fut_syn"]),
            "s50f": (["FUT"], ["fut"]),
            "sector_top1+tdex": (top1 + ["IDX"], st + ["etf"]),
            "sector_top1+s50f_syn": (top1 + ["IDX"], st + ["fut_syn"]),
            "sector_top1+s50f": (top1 + ["FUT"], st + ["fut"]),
        }
        r = {"sym": s, "X": ev.X, "ym": ev.ym, "period": ev.period, "sector": ev.sector,
             "entry": m.days[e], "exit": m.days[x], "peer": ",".join(top1),
             "crosses_roll": bool(((G.roll_day > m.days[e]) & (G.roll_day <= m.days[x])).any())}
        for name, (legs, kinds) in specs.items():
            if legs is None:
                r[name] = r[name + "_ns"] = r[name + "_nf"] = r[name + "_nsbl"] = np.nan
                continue
            r[name], r[name + "_ns"], r[name + "_nf"], r[name + "_nsbl"] = evaluate(
                h, s, e, x, legs, kinds, series, carry)
        r["fut_leg"] = fut_la[x] - fut_la[e]
        r["syn_leg"] = tdex[0][x] - tdex[0][e] - carry
        b = fit(h, s, e, top1 + ["FUT"], series)
        r["beta_peer_in_combo"] = b[0] if b is not None and len(b) == 2 else np.nan
        r["beta_fut_in_combo"] = b[-1] if b is not None else np.nan
        b1 = fit(h, s, e, ["FUT"], series)
        r["beta_fut_alone"] = b1[0] if b1 is not None else np.nan
        mkt = [c for c in range(h.la.shape[1]) if np.isfinite(h.la[e, c]) and np.isfinite(h.la[x, c])]
        r["mkt_move"] = np.nanmean(h.la[x, mkt] - h.la[e, mkt])
        rows.append(r)
    D = pd.DataFrame(rows)
    for v in VARIANTS:
        D[v + "_net"] = with_costs(D, v)
    # full sample: real futures where available, proxy before
    for real, syn in [("s50f", "s50f_syn"), ("sector_top1+s50f", "sector_top1+s50f_syn")]:
        mix = real + "_mixed"
        use = D[real].notna()
        for suf in ["", "_ns", "_nf", "_nsbl", "_net"]:
            D[mix + suf] = D[real + suf].where(use, D[syn + suf])
    D.to_csv(OUT / "futures_hedge_events.csv", index=False)
    G.to_csv(OUT / "futures_roll_gaps.csv", index=False)

    R = D[D.s50f.notna()]
    trk = R[["fut_leg", "syn_leg"]].dropna()
    text = ["# S50 futures hedge: real continuous contract vs proxy (yield@A ≥3%, A_rule → X−1)\n",
            "Costs per leg on notional: stock/ETF 0.20% round trip, S50F 0.06%; SBL 3% p.a. on stock/ETF "
            "shorts only; long funded at the BOT policy rate.\n",
            "## Roll gap in the continuous series (close of expiry − 1, vs SET50 TR − r·dt)\n",
            fmt(G.groupby("quarter")["gap%"].agg(["count", "mean", "std"])).to_markdown(),
            f"\n\n## Real vs proxy futures leg on the same trades\n\n"
            f"n = {len(trk)}, corr = {trk.corr().iloc[0, 1]:.3f}, "
            f"mean real − proxy = {100 * (trk.fut_leg - trk.syn_leg).mean():+.3f}%, "
            f"tracking SD = {100 * (trk.fut_leg - trk.syn_leg).std():.2f}% per trade; "
            f"trades crossing a roll day: {int(R.crosses_roll.sum())}\n",
            f"\n## A. Real-futures sample only (entry {R.entry.min():%Y-%m} onwards, same events for every row)\n",
            fmt(summary(R, list(VARIANTS))).to_markdown(),
            "\n\n### Net by period (real-futures sample)\n",
            fmt(pd.concat({v: table(R, v + "_net", "period")[["n", "mean%", "t_cl"]]
                           for v in ["sector_top1", "s50f", "sector_top1+s50f"]}, axis=1)).to_markdown(),
            "\n\n### Net ex-property (real-futures sample)\n",
            fmt(pd.concat({v: table(R[R.sector != "PROP"], v + "_net").iloc[0][["n", "mean%", "t_cl"]]
                           for v in ["sector_top1", "s50f", "sector_top1+s50f"]}, axis=1).T).to_markdown(),
            "\n\n## B. Full sample (real futures where available, proxy before)\n",
            fmt(summary(D, ["sector_top1", "s50f_mixed", "sector_top1+s50f_mixed"])).to_markdown(),
            "\n\n### Net by period (full sample)\n",
            fmt(pd.concat({v: table(D, v + "_net", "period")[["n", "mean%", "t_cl"]]
                           for v in ["sector_top1", "s50f_mixed", "sector_top1+s50f_mixed"]}, axis=1)).to_markdown()]
    sens = []
    for c_stock in [0.002, 0.003, 0.004]:
        for c_fut in [0.0006, 0.0015]:
            row = {"stock RT %": 100 * c_stock, "S50F RT %": 100 * c_fut}
            for v in ["sector_top1", "s50f_mixed", "sector_top1+s50f_mixed"]:
                t_ = table(D.assign(n=with_costs(D, v, c_stock, c_fut)), "n").iloc[0]
                row[f"{v} net%"], row[f"{v} t_cl"] = t_["mean%"], t_["t_cl"]
            sens.append(row)
    text += ["\n\n### Cost sensitivity (full sample, net)\n",
             fmt(pd.DataFrame(sens).set_index(["stock RT %", "S50F RT %"])).to_markdown(),
             "\n\n## Hedge ratios (median)\n",
             D[["beta_fut_alone", "beta_peer_in_combo", "beta_fut_in_combo"]].median().round(2)
             .to_frame("median").to_markdown(), "\n"]
    (OUT / "futures_hedge.md").write_text("\n".join(text))
    print("\n".join(text))


if __name__ == "__main__":
    main()
