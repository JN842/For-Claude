"""S50 futures as the market leg, compared with TDEX and stock hedges.

No S50 futures history is available here, so the futures leg is synthetic:
at fair value F = S * exp((r - q) T), and a short future earns
    -(total return of SET50 - r * dt)
(no dividend to pay, no SBL, no cash outlay; the basis converges at r - q).
SET50 total return is proxied by TDEX Adj Close (tracks SET50 TR less ~0.3% p.a.).
Real futures add basis noise around fair value; that noise is not modelled.

All variants are put on the same footing:
* the long stock is funded with cash, so it earns its total return minus r * dt
* costs are charged per leg on notional (|beta| for hedge legs):
  stock or ETF round trip 0.20%, S50 futures round trip 0.06%
* SBL 3% p.a. on stock and ETF short notional only

    python futures_hedge.py      (needs output/events_rule.csv and data/etf_px.pkl)
"""

import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from data import Market
from events import Hedger, EST_GAP, EST_LEN
from hedge_compare import load_tdex, ols, candidates, top_corr
from stats import table, fmt

warnings.filterwarnings("ignore", category=RuntimeWarning)
OUT = Path(__file__).resolve().parent / "output"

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


def fit(h, s, e, legs, tdex):
    """One OLS beta per hedge leg; legs are stock names or the string 'IDX' (SET50 via TDEX)."""
    lo, hi = max(e - EST_GAP - EST_LEN, 1), e - EST_GAP
    y = h.ret[lo:hi, h.col[s]]
    X = [tdex[1][lo:hi] if p == "IDX" else h.ret[lo:hi, h.col[p]] for p in legs]
    return ols(y, np.column_stack(X)) if X else None


def evaluate(h, s, e, x, legs, kinds, tdex, carry):
    """Gross spread and the notionals costs are charged on.

    kinds[i] in {'stock', 'etf', 'fut'} for legs[i].  Returns
    (gross, stock_etf_notional_incl_long, fut_notional, sbl_notional_x_years).
    """
    r_s = h.la[x, h.col[s]] - h.la[e, h.col[s]] - carry          # long, cash funded
    years = (h.m.days[x] - h.m.days[e]).days / 365
    if not legs:
        return r_s, 1.0, 0.0, 0.0
    b = fit(h, s, e, legs, tdex)
    if b is None:
        return np.nan, np.nan, np.nan, np.nan
    gross, n_stock, n_fut, n_sbl = r_s, 1.0, 0.0, 0.0
    for beta, p, kind in zip(b, legs, kinds):
        if p == "IDX":
            leg = tdex[0][x] - tdex[0][e]
            if kind == "fut":
                leg -= carry                                        # short future earns r over TR
        else:
            leg = h.la[x, h.col[p]] - h.la[e, h.col[p]]
        if not np.isfinite(leg):
            return np.nan, np.nan, np.nan, np.nan
        gross -= beta * leg
        if kind == "fut":
            n_fut += abs(beta)
        else:
            n_stock += abs(beta)
            n_sbl += abs(beta) * years
    return gross, n_stock, n_fut, n_sbl


def with_costs(D, v, c_stock=COST_STOCK, c_fut=COST_FUT, sbl=SBL):
    return D[v] - c_stock * D[v + "_ns"] - c_fut * D[v + "_nf"] - sbl * D[v + "_nsbl"]


def main():
    m = Market()
    h = Hedger(m)
    tdex = load_tdex(m)
    E = pd.read_csv(OUT / "events_rule.csv", parse_dates=["X", "trade_entry_date", "trade_exit_date"])
    E = E[(E.yield_A >= 0.03) & E.trade_entry_date.notna()]
    rows = []
    for ev in E.itertuples():
        s, e, x = ev.sym, m.idx[ev.trade_entry_date], m.idx[ev.trade_exit_date]
        dt = (m.days[x] - m.days[e]).days / 365
        carry = policy_rate(m.days[e]) * dt
        same = candidates(h, s, e, x, True)
        top1 = top_corr(h, s, same, e, 1)
        top2 = top_corr(h, s, same, e, 2)
        specs = {
            "long_only": ([], []),
            "sector_top1": (top1, ["stock"] * len(top1)),
            "sector_top2": (top2, ["stock"] * len(top2)),
            "tdex": (["IDX"], ["etf"]),
            "s50f": (["IDX"], ["fut"]),
            "sector_top1+tdex": (top1 + ["IDX"], ["stock"] * len(top1) + ["etf"]),
            "sector_top1+s50f": (top1 + ["IDX"], ["stock"] * len(top1) + ["fut"]),
        }
        r = {"sym": s, "X": ev.X, "ym": ev.ym, "period": ev.period, "sector": ev.sector,
             "peer": ",".join(top1)}
        if not top1:                      # no peer: stock-only hedges are undefined
            specs["sector_top1"] = specs["sector_top2"] = (None, None)
        for name, (legs, kinds) in specs.items():
            if legs is None:
                r[name] = r[name + "_ns"] = r[name + "_nf"] = r[name + "_nsbl"] = np.nan
                continue
            r[name], r[name + "_ns"], r[name + "_nf"], r[name + "_nsbl"] = evaluate(h, s, e, x, legs, kinds, tdex, carry)
        b = fit(h, s, e, top1 + ["IDX"], tdex)
        r["beta_peer_in_combo"], r["beta_s50f_in_combo"] = (b[0], b[1]) if b is not None and len(b) == 2 else (np.nan, b[0] if b is not None else np.nan)
        r["beta_s50f_alone"] = fit(h, s, e, ["IDX"], tdex)[0] if fit(h, s, e, ["IDX"], tdex) is not None else np.nan
        mkt = [c for c in range(h.la.shape[1]) if np.isfinite(h.la[e, c]) and np.isfinite(h.la[x, c])]
        r["mkt_move"] = np.nanmean(h.la[x, mkt] - h.la[e, mkt])
        rows.append(r)
    D = pd.DataFrame(rows)
    for v in ["long_only", "sector_top1", "sector_top2", "tdex", "s50f", "sector_top1+tdex", "sector_top1+s50f"]:
        D[v + "_net"] = with_costs(D, v)
    D.to_csv(OUT / "futures_hedge_events.csv", index=False)

    names = {"long_only": "0", "sector_top1": "1 stock", "sector_top2": "≤2 stocks",
             "tdex": "TDEX (SBL)", "s50f": "S50 futures",
             "sector_top1+tdex": "1 stock + TDEX", "sector_top1+s50f": "1 stock + S50F"}
    res = []
    for v in names:
        g = table(D, v).iloc[0]
        n_ = table(D, v + "_net").iloc[0]
        mk = D[[v, "mkt_move"]].dropna()
        res.append({"hedge": v, "short": names[v], "n": int(g["n"]), "gross%": g["mean%"], "sd%": g["sd%"],
                    "t_cl": g["t_cl"], "net%": n_["mean%"], "net t_cl": n_["t_cl"], "net win%": n_["win%"],
                    "beta to market": np.polyfit(mk.mkt_move, mk[v], 1)[0]})
    R = pd.DataFrame(res).set_index("hedge")
    per = pd.concat({v: table(D, v + "_net", "period")[["n", "mean%", "t_cl"]]
                     for v in ["sector_top1", "s50f", "sector_top1+tdex", "sector_top1+s50f"]}, axis=1)
    exprop = pd.concat({v: table(D[D.sector != "PROP"], v + "_net").iloc[0][["n", "mean%", "t_cl"]]
                        for v in ["sector_top1", "s50f", "sector_top1+s50f"]}, axis=1).T
    sens = []
    for c_stock in [0.002, 0.003, 0.004]:
        for c_fut in [0.0006, 0.0015]:
            row = {"stock/ETF RT %": 100 * c_stock, "S50F RT %": 100 * c_fut}
            for v in ["sector_top1", "s50f", "sector_top1+s50f"]:
                t_ = table(D.assign(n=with_costs(D, v, c_stock, c_fut)), "n").iloc[0]
                row[f"{v} net%"], row[f"{v} t_cl"] = t_["mean%"], t_["t_cl"]
            sens.append(row)
    sens = pd.DataFrame(sens).set_index(["stock/ETF RT %", "S50F RT %"])
    text = ("# S50 futures as the market leg (yield@A ≥3%, A_rule → X−1)\n\n"
            "Costs per leg on notional: stock/ETF 0.20% round trip, S50F 0.06%; SBL 3% p.a. on stock/ETF shorts only; "
            "long leg funded at the BOT policy rate. Futures leg = −(SET50 TR − r·dt), SET50 TR proxied by TDEX.\n\n"
            + fmt(R).to_markdown() + "\n\n## Net by period\n\n" + fmt(per).to_markdown()
            + "\n\n## Net ex-property\n\n" + fmt(exprop).to_markdown()
            + "\n\n## Cost sensitivity (net)\n\n" + fmt(sens).to_markdown()
            + "\n\n## Hedge ratios (median)\n\n"
            + D[["beta_s50f_alone", "beta_peer_in_combo", "beta_s50f_in_combo"]].median().round(2).to_frame("median").to_markdown() + "\n")
    (OUT / "futures_hedge.md").write_text(text)
    print(text)


if __name__ == "__main__":
    main()
