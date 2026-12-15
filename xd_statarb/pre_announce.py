"""Enter before the announcement, using last year's calendar, and confirm later.

For every past ex-date X0 (DPS0) of a stock, the projected ex-date is
X^ = first trading day >= X0 + 364 days.  Entry = close of X^ - lead.
Entry filter: expected yield DPS0 / close(entry) >= 3%, X^ month in the
whitelist, and no XD of the stock already in [X^ - 60, entry].

Decision: the next actual ex-date x_a (in (entry+1, X^+40]) is surely public
on its rule-based announcement day A_rule(x_a).  Deadline = X^ + 2 (an XD up
to ~10 trading days later than expected is public by then).
* public by the deadline, yield at A_rule >= 3% -> hold to x_a - 1   ("confirmed")
* public, yield < 3% (cut)                       -> exit at A_rule(x_a)
* nothing public by the deadline                 -> exit at the deadline
Using A_rule is conservative: most real announcements come earlier.

Hedge: short S50F, beta-sized (real contract when it covers the trade).
Optional % stop loss on the close.  Costs as in futures_hedge.py.

    python pre_announce.py
"""

import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from data import Market, yahoo_events
from events import Hedger
from hedge_compare import load_tdex
from futures_hedge import load_futures, fit, policy_rate, COST_STOCK, COST_FUT
from rules import apply_exit
from risk import books, capital
from stats import t_cluster

warnings.filterwarnings("ignore", category=RuntimeWarning)
OUT = Path(__file__).resolve().parent / "output"
MONTHS = [2, 3, 4, 8, 9, 10]


def path(m, h, series, s, e, x):
    """Daily S50F-hedged spread returns over (e, x]."""
    fut = "FUT"
    b = fit(h, s, e, [fut], series)
    if b is None or not np.isfinite(series["FUT"][0][e]):
        fut = "IDX"
        b = fit(h, s, e, [fut], series)
    if b is None:
        return None
    dt = np.diff(m.days[e:x + 1]).astype("timedelta64[D]").astype(float) / 365
    carry = policy_rate(m.days[e]) * dt
    r = np.diff(h.la[e:x + 1, h.col[s]]) - carry
    leg = np.diff(series[fut][0][e:x + 1])
    if fut == "IDX":
        leg = leg - carry
    return np.nan_to_num(r - b[0] * leg), COST_STOCK + abs(b[0]) * COST_FUT


def candidates(m, h, ev, lead):
    rows = []
    by_sym = {s: g.sort_values("i_x") for s, g in ev.groupby("sym")}
    for s in m.stocks:
        xs = h.xd[s]
        if len(xs) == 0:
            continue
        groups, cur = [], [xs[0]]
        for x in xs[1:]:
            if x - cur[-1] <= 20:
                cur.append(x)
            else:
                groups.append(cur)
                cur = [x]
        groups.append(cur)
        g_ev = by_sym.get(s)
        for g in groups:
            x0 = g[-1]
            dps0 = m.div[s].iloc[g].sum()
            xhat = m.first_on_or_after(m.days[x0] + pd.Timedelta(days=364))
            e = xhat - lead
            if xhat + 1 >= len(m.days) or e <= x0 + 5:
                continue
            if m.days[min(xhat, len(m.days) - 1)].month not in MONTHS:
                continue
            if h.has_xd(s, xhat - 60, e):
                continue
            pe = m.close[s].iloc[:e + 1].dropna()
            if pe.empty or not 0.03 <= dps0 / pe.iloc[-1] <= 0.25:
                continue
            c = xhat + 2                      # deadline: an XD up to ~10 days late is still public by now
            status, exit_, x_a, y_a, dec = "not public by deadline", c, None, np.nan, c
            if g_ev is not None:
                nxt = g_ev[(g_ev.i_x > e + 1) & (g_ev.i_x <= xhat + 40)]
                if len(nxt):
                    a = nxt.iloc[0]
                    if a.i_a_rule <= c:
                        x_a = int(a.i_x)
                        dec = max(int(a.i_a_rule), e)          # day the dividend is surely public
                        pa = m.close[s].iloc[:dec + 1].dropna().iloc[-1]
                        y_a = a.dps / pa
                        if y_a >= 0.03:
                            status, exit_ = "confirmed", x_a - 1
                        else:
                            status, exit_ = "announced, yield < 3%", max(dec, e + 1)
            c = dec
            exit_ = min(exit_, len(m.days) - 1)
            if exit_ <= e:
                continue
            rows.append({"sym": s, "sector": m.sector_of[s], "entry_i": e, "exit_i": exit_,
                         "checkpoint_i": c, "x_a": x_a, "X_hat": m.days[xhat],
                         "exp_yield": dps0 / pe.iloc[-1], "act_yield": y_a, "status": status})
    return pd.DataFrame(rows)


def run(m, h, series, C, sl=None):
    out = []
    for r in C.itertuples():
        p = path(m, h, series, r.sym, r.entry_i, r.exit_i)
        if p is None:
            continue
        rr, cost = p
        g, k = apply_exit(rr, sl)
        # split of the confirmed trades: before / after the checkpoint
        split = r.checkpoint_i - r.entry_i
        pre = rr[:max(min(split, len(rr)), 0)].sum()
        out.append({"sym": r.sym, "sector": r.sector, "entry": m.days[r.entry_i],
                    "planned_exit": m.days[r.exit_i], "exit_date": m.days[r.entry_i + k],
                    "status": r.status, "exp_yield": r.exp_yield, "act_yield": r.act_yield,
                    "gross": g, "net": g - cost, "cost": cost, "stopped": k < len(rr),
                    "pre_checkpoint": pre, "post_checkpoint": rr.sum() - pre, "hold": k,
                    "days": m.days[r.entry_i + 1:r.entry_i + k + 1], "r": rr[:k].copy()})
    T = pd.DataFrame(out)
    T["ym"] = T.planned_exit.dt.to_period("M").astype(str)
    T["period"] = np.where(T.planned_exit.dt.year <= 2020, "2015-20", "2021-26")
    return T


def summ(T, label, k=10):
    x = T.net
    cap = capital(T, k)
    pnl, n = books(T)
    c = pnl.cumsum()
    return {"design": label, "trades": len(T), "hold (days)": T.hold.mean(),
            "net mean %": 100 * x.mean(), "median %": 100 * x.median(), "sd %": 100 * x.std(),
            "t_cl": t_cluster(x, T.ym), "win %": 100 * (x > 0).mean(),
            "worst %": 100 * x.min(), "DD (trade units) %": 100 * (c - c.cummax()).min(),
            "K=10: per year %": cap["per year %"], "K=10: max DD %": cap["capital max DD %"],
            "2015-20 %": 100 * x[T.period == "2015-20"].mean(),
            "2021-26 %": 100 * x[T.period == "2021-26"].mean()}


def main():
    m = Market()
    h = Hedger(m)
    tdex = load_tdex(m)
    fut_la, fut_ret, _ = load_futures(m, tdex)
    series = {"IDX": tdex, "FUT": (fut_la, fut_ret)}
    ev = yahoo_events(m)

    # post-announcement design on the same whitelist, for comparison
    from risk import build
    from rules import trade_paths
    D = pd.read_csv(OUT / "futures_hedge_events.csv", parse_dates=["X", "entry", "exit"])
    D = D[D.s50f_mixed.notna()]
    post = build(trade_paths(m, h, D, series), months=MONTHS)
    post["hold"] = post.r.map(len)
    post_sl = build(trade_paths(m, h, D, series), sl=0.05, months=MONTHS)
    post_sl["hold"] = post_sl.r.map(len)

    rows = [summ(post, "after announcement (A_rule → X−1)"),
            summ(post_sl, "after announcement + SL 5%")]
    detail = {}
    for lead in (15, 20):
        C = candidates(m, h, ev, lead)
        T = run(m, h, series, C)
        Ts = run(m, h, series, C, sl=0.05)
        detail[lead] = T
        rows.append(summ(T, f"before announcement, X^−{lead}, confirm"))
        rows.append(summ(Ts, f"before announcement, X^−{lead}, confirm + SL 5%"))
    R = pd.DataFrame(rows).set_index("design")

    T = detail[20]
    st = T.groupby("status").agg(trades=("net", "size"), share=("net", lambda x: 100 * len(x) / len(T)),
                                 net_mean=("net", lambda x: 100 * x.mean()),
                                 net_total=("net", lambda x: 100 * x.sum()),
                                 hold=("hold", "mean"))
    conf = T[T.status == "confirmed"]
    split = pd.Series({"confirmed trades": len(conf),
                       "mean return entry → A_rule %": 100 * conf.pre_checkpoint.mean(),
                       "mean return A_rule → X−1 %": 100 * conf.post_checkpoint.mean(),
                       "t_cl entry → A_rule": t_cluster(conf.pre_checkpoint, conf.ym),
                       "t_cl A_rule → X−1": t_cluster(conf.post_checkpoint, conf.ym)})
    T.drop(columns=["days", "r"]).to_csv(OUT / "pre_announce_trades.csv", index=False)
    text = ["# Enter before the announcement vs after it (S50F hedge, months 2,3,4,8,9,10)\n",
            "K = 10 slots of capital. Announcement day = 14-day rule (latest possible), so the confirm step is late, i.e. conservative.\n",
            "## Designs\n", R.round(2).to_markdown(),
            "\n\n## What happens to the X^−20 entries\n", st.round(2).to_markdown(),
            "\n\n## Confirmed trades: where the return is earned\n", split.round(2).to_frame("value").to_markdown(), "\n"]
    (OUT / "pre_announce.md").write_text("\n".join(text))
    print("\n".join(text))


if __name__ == "__main__":
    main()
