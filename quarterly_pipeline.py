"""Quarterly stat-arb pipeline on point-in-time SET100, backtest 2025-2026.

Every quarter start (Jan / Apr / Jul / Oct), using only data before that
date:

1. Universe   - SET100 members for that half-year (SET constituent files;
                H2 2026 = H1 2026 + MRDIYT, THAI, THCOM, WHAUP - JAS,
                JMART, SISB, SJWD from the June 2026 announcement news),
                with >= 400 prices in the 2-year lookback, a price on the
                rebalance day, and 60-day average traded value >= 50 M THB.
                EA, BCPG and PRM are always excluded.
2. Candidates - pairs with a business link: same sub-industry or a
                parent / subsidiary / same-group link (``expand_universe``
                groups plus a few names that left the index).
3. Eligible   - market-adjusted return correlation >= 0.30 in BOTH years of
                the lookback, beta250 > 0 on the rebalance day and on >= 90%
                of days in the last year, and the rule signalled at least
                once in each lookback year.  (No past P&L is used.)
4. Selection  - score = the lower of the two yearly correlations; take the
                best 10, with each stock in at most 2 pairs and at most 3
                pairs per sub-industry.
5. Trading    - beta250 / z20, entry |z| >= 2, exit when z crosses 0 or
                after 60 days, no stop-loss, entries only while
                equal-weight SET100 20-day vol >= 1.25x its 1-year median.
                Everything is closed at the quarter end.  Costs 0.02% per
                side per leg + 3% p.a. borrow.  Capital = 10 equal slots.

Comparisons: the same without the volatility gate; every linked candidate
(no selection); 500 random draws of 10 linked candidates and of 10 pairs
from all of SET100; the rank IC between the score and the next quarter's
P&L.

Writes cointegration_output/qp_<date>.xlsx and qp_*.png.
"""

import itertools
import json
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
import expand_universe as ex
import family_walk_forward as fam
import filter_study as fs

warnings.simplefilter("ignore")

HARD_EXCLUDE = {"EA", "BCPG", "PRM"}
QUARTERS = pd.date_range("2025-01-01", "2026-10-01", freq="QS")
LOOKBACK_YEARS = 2
MIN_LOOKBACK_PRICES = 400
MIN_VALUE = 50                 # million THB a day, 60-day average
MIN_CORR = 0.30
MIN_BETA_POS = 0.90
K = 10
MAX_PER_STOCK = 2
MAX_PER_GROUP = 3
VOL_GATE = 1.25
N_RANDOM = 500
RULE = {**fs.BASE, "bwin": 250, "stop": 99.0}
PRIMARY = "gate hold"          # rule used for the random baselines and charts
MAIN = "selected 10 · gate · hold"
EXTRA_GROUPS = {"refiners": ["BSRC"], "beverages": ["COCOCO", "SAPPE"]}
EXTRA_LINKS = [("BCP", "BSRC"), ("ADVANC", "INTUCH"), ("GULF", "INTUCH"),
               ("WHA", "WHAUP")]
OUT_DIR = base.OUT_DIR
HIST_FILE = OUT_DIR / "set100_history.json"
PRICE_FILE = OUT_DIR / "qp_prices.csv"
VALUE_FILE = OUT_DIR / "qp_value.csv"


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------

def load_data(names, download):
    if download or not PRICE_FILE.exists():
        import yfinance as yf
        closes, values = [], []
        for i in range(0, len(names), 60):
            chunk = [n + ".BK" for n in names[i:i + 60]]
            adj = yf.download(chunk, start="2020-09-01", end="2026-11-28",
                              auto_adjust=True, progress=False, threads=True)
            raw = yf.download(chunk, start="2020-09-01", end="2026-11-28",
                              auto_adjust=False, progress=False, threads=True)
            closes.append(adj["Close"])
            values.append(raw["Close"] * raw["Volume"] / 1e6)
        close, value = pd.concat(closes, axis=1), pd.concat(values, axis=1)
        for d in (close, value):
            d.columns = [c.removesuffix(".BK") for c in d.columns]
            d.index = pd.to_datetime(d.index).tz_localize(None)
        close.to_csv(PRICE_FILE)
        value.to_csv(VALUE_FILE)
    close = pd.read_csv(PRICE_FILE, index_col=0, parse_dates=True)
    value = pd.read_csv(VALUE_FILE, index_col=0, parse_dates=True)
    return close.ffill(limit=5), value


def period_of(date):
    return f"{date.year}H{1 if date.month <= 6 else 2}"


def market_series(close, hist):
    """Equal-weight return of the SET100 members of each half-year."""
    rets = np.log(close).diff()
    mret = pd.Series(np.nan, close.index)
    for period, members in hist.items():
        y, h = int(period[:4]), period[-1]
        s = pd.Timestamp(y, 1 if h == "1" else 7, 1)
        e = pd.Timestamp(y, 6 if h == "1" else 12, 30 if h == "1" else 31)
        cols = [m for m in members if m in rets]
        mret.loc[s:e] = rets.loc[s:e, cols].mean(axis=1)
    # before 2025 use the H1 2025 list (only needed for lookback features)
    early = mret.index < pd.Timestamp("2025-01-01")
    cols = [m for m in hist["2025H1"] if m in rets]
    mret[early] = rets.loc[early, cols].mean(axis=1)
    return mret, rets


def links_for(names):
    groups = {g: v.split() for g, v in ex.GROUPS.items()}
    for g, extra in EXTRA_GROUPS.items():
        groups[g] = groups.get(g, []) + extra
    out = {}
    for g, members in groups.items():
        m = sorted({s for s in members if s in names})
        for a, b in itertools.combinations(m, 2):
            out.setdefault(tuple(sorted((a, b))), set()).add(g)
    pairs = list(ex.EXTRA_LINKS.items()) + [(f"group: {a} / {b}", (a, b))
                                            for a, b in EXTRA_LINKS]
    for g, (a, b) in pairs:
        if a in names and b in names:
            out.setdefault(tuple(sorted((a, b))), set()).add(g)
    for key, g in fam.GROUP_OF.items():
        if key <= set(names):
            out.setdefault(tuple(sorted(key)), set()).add(g)
    return {k: " + ".join(sorted(v)) for k, v in out.items()}


def group_key(link):
    """First sub-industry of a link, for the per-group cap."""
    return link.split(" + ")[0]


# ---------------------------------------------------------------------------
# Trade engine (exit on rolling z, or anchored to the spread level at entry)
# ---------------------------------------------------------------------------

def _moments(a, t, b):
    var = a["vy"][t] - 2 * b * a["cxy"][t] + b * b * a["vx"][t]
    return a["my"][t] - b * a["mx"][t], np.sqrt(var) if var > 0 else np.nan


def trade(a, t0, t1, prm, entry_ok=None, exit_mode="rolling"):
    """Entry |z20| >= 2 with beta > 0 (and entry_ok); exit when z crosses 0
    (rolling: z20 now; anchored: spread back to its 20-day mean at entry,
    in units of the sd at entry) or after prm['hold'] days; forced close at t1."""
    py, px, ly, lx = a["py"], a["px"], a["ly"], a["lx"]
    COST, BORROW, DAYS = fs.COST, fs.BORROW, fs.DAYS
    pnl = np.zeros(t1 - t0 + 1)
    out, pos, pending = [], None, None

    def close_pos(t, k, reason):
        fee = COST * (abs(pos["sy"] * py[t]) + abs(pos["sx"] * px[t]))
        pnl[k] -= fee
        out.append({"signal": pos["signal"], "entry": a["index"][pos["i"]],
                    "exit": a["index"][t], "days": t - pos["i"],
                    "side": "long Y" if pos["d"] > 0 else "short Y",
                    "net": pos["net"] - fee, "mae": pos["mae"], "reason": reason})

    for t in range(t0, t1 + 1):
        k = t - t0
        if np.isnan(py[t]) or np.isnan(px[t]):
            continue
        if pos is not None and t > pos["i"]:
            g = pos["sy"] * (py[t] - py[t - 1]) + pos["sx"] * (px[t] - px[t - 1])
            fee = BORROW / DAYS * (-min(pos["sy"] * py[t], 0) - min(pos["sx"] * px[t], 0))
            pnl[k] += g - fee
            pos["net"] += g - fee
            pos["mae"] = min(pos["mae"], pos["net"])
        if pending is not None:
            if pending[0] == "enter" and t < t1:
                d, b, sig, mu0, sd0 = pending[1:]
                wy, wx = d / (1 + b), -d * b / (1 + b)
                pos = dict(i=t, d=d, b=b, sy=wy / py[t], sx=wx / px[t], net=-COST,
                           mae=-COST, signal=sig, mu0=mu0, sd0=sd0)
                pnl[k] -= COST
            elif pending[0] == "exit":
                close_pos(t, k, pending[1])
                pos = None
            pending = None
        if t == t1:
            if pos is not None:
                close_pos(t, k, "forced close")
            break
        if pos is not None:
            if exit_mode == "anchored":
                z = (ly[t] - pos["b"] * lx[t] - pos["mu0"]) / pos["sd0"]
            else:
                z = fs.z_at(a, t, pos["b"])
            if pos["d"] * z >= -prm["exit"]:
                pending = ("exit", "target")
            elif t - pos["i"] >= prm["hold"]:
                pending = ("exit", "time")
        else:
            b = a["beta"][t]
            if not b > 0 or (entry_ok is not None and not entry_ok[t]):
                continue
            mu0, sd0 = _moments(a, t, b)
            if not sd0 > 0:
                continue
            z = (ly[t] - b * lx[t] - mu0) / sd0
            if abs(z) >= prm["entry"]:
                pending = ("enter", -np.sign(z), b, a["index"][t], mu0, sd0)
    return pnl, out


# ---------------------------------------------------------------------------
# Per pair work
# ---------------------------------------------------------------------------

def quarter_end(k):
    return (QUARTERS[k + 1] - pd.Timedelta(days=1)) if k + 1 < len(QUARTERS) \
        else base.AS_OF


def run_pair(args):
    """All quarters for one pair: features (if linked) and both rules."""
    warnings.simplefilter("ignore")
    y, x, close, resid, mkt_vol, quarters, linked = args
    a = fs.arrays(close, resid, mkt_vol, y, x, 250, 20)
    gate = fs.make_gate(a, [("mkt_vol", VOL_GATE, 99)])
    idx = a["index"]
    out = {}
    for k in quarters:
        q0, q1 = QUARTERS[k], quarter_end(k)
        sl = np.flatnonzero((idx >= q0) & (idx <= q1))
        if len(sl) < 5:
            continue
        res = {}
        for rname, g in [("gate", gate), ("no gate", None)]:
            pnl, tr = trade(a, sl[0], sl[-1], RULE, g)
            res[rname] = (pd.Series(pnl, idx[sl[0]:sl[-1] + 1]),
                          [{**t, "reason": "quarter end" if t["reason"] == "forced close"
                            else t["reason"]} for t in tr])
            # hold-through: entries only inside the quarter, exits run on
            # (target or 60-day limit) past the quarter end
            ext = np.flatnonzero((idx >= q0) & (idx <= base.AS_OF))[:len(sl) + RULE["hold"] + 5]
            entry_ok = (idx <= q1) if g is None else (g & (idx <= q1))
            for mode, suffix in [("rolling", " hold"), ("anchored", " hold anch")]:
                pnl, tr = trade(a, ext[0], ext[-1], RULE, entry_ok, mode)
                res[f"{rname}{suffix}"] = (pd.Series(pnl, idx[ext[0]:ext[-1] + 1]),
                                           [{**t, "reason": "data end" if t["reason"] == "forced close"
                                             else t["reason"]} for t in tr])
        if linked:
            f = {}
            lb0 = q0 - pd.DateOffset(years=LOOKBACK_YEARS)
            mid = q0 - pd.DateOffset(years=1)
            r = resid[[y, x]]
            for name, (s, e) in [("y1", (lb0, mid)), ("y2", (mid, q0))]:
                rr = r.loc[s:e - pd.Timedelta(days=1)].dropna()
                f[f"corr_{name}"] = rr[y].corr(rr[x]) if len(rr) > 120 else np.nan
                lsl = np.flatnonzero((idx >= s) & (idx < e) & np.isfinite(a["beta"]))
                if len(lsl) > 100:
                    _, ltr = trade(a, lsl[0], lsl[-1], RULE, None)
                    f[f"signals_{name}"] = len(ltr)
                else:
                    f[f"signals_{name}"] = 0
            b = pd.Series(a["beta"], idx)
            last = b.loc[mid:q0 - pd.Timedelta(days=1)].dropna()
            f["beta_pos"] = (last > 0).mean() if len(last) else np.nan
            prev = b.loc[:q0 - pd.Timedelta(days=1)].dropna()
            f["beta_now"] = prev.iloc[-1] if len(prev) else np.nan
            res["features"] = f
        out[k] = res
    return (y, x), out


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main(download=True):
    hist = json.load(open(HIST_FILE))
    names = sorted(set().union(*hist.values()))
    close, value = load_data(names, download)
    found = [n for n in names if n in close and close[n].notna().sum() > 0]
    mret, rets = market_series(close, hist)
    beta = rets.rolling(250).cov(mret).div(mret.rolling(250).var(), axis=0)
    resid = rets - beta.mul(mret, axis=0)
    vol20 = mret.rolling(20).std()
    mkt_vol = vol20 / vol20.rolling(245).median()
    value60 = value.rolling(60, min_periods=40).mean()

    # universe per quarter
    uni_rows, members_q, linked_q = [], {}, {}
    for k, q in enumerate(QUARTERS):
        members = hist[period_of(q)]
        lb = close.loc[q - pd.DateOffset(years=LOOKBACK_YEARS):q - pd.Timedelta(days=1)]
        ok = []
        for m in members:
            reason = None
            if m in HARD_EXCLUDE:
                reason = "hard-coded exclude"
            elif m not in found:
                reason = "no price data"
            elif lb[m].notna().sum() < MIN_LOOKBACK_PRICES:
                reason = "short history"
            elif not np.isfinite(close[m].loc[q:].iloc[:5]).any():
                reason = "no price at rebalance"
            elif (value60[m].loc[:q - pd.Timedelta(days=1)].dropna().iloc[-1:]
                  .lt(MIN_VALUE).all()):
                reason = "illiquid"
            uni_rows.append({"quarter": f"{q:%Y-%m}", "ticker": m,
                             "status": reason or "in universe"})
            if reason is None:
                ok.append(m)
        members_q[k] = ok
        linked_q[k] = links_for(set(ok))
    universe = pd.DataFrame(uni_rows)

    # jobs: every pair of each quarter's universe (linked ones get features)
    pair_q = {}
    for k, ok in members_q.items():
        for a, b in itertools.combinations(sorted(ok), 2):
            pair_q.setdefault((a, b), []).append(k)
    all_linked = set().union(*[set(v) for v in linked_q.values()])
    jobs = [(a, b, close[[a, b]], resid[[a, b]], mkt_vol, qs, (a, b) in all_linked)
            for (a, b), qs in pair_q.items()]
    with ProcessPoolExecutor() as pool:
        res = dict(pool.map(run_pair, jobs, chunksize=20))

    # selection
    feat_rows, selected = [], {}
    for k, q in enumerate(QUARTERS):
        rows = []
        for p, link in linked_q[k].items():
            f = res.get(p, {}).get(k, {}).get("features")
            if f is None:
                continue
            corr_min = min(f["corr_y1"], f["corr_y2"])
            elig = (corr_min >= MIN_CORR and f["beta_pos"] >= MIN_BETA_POS
                    and f["beta_now"] > 0 and f["signals_y1"] >= 1
                    and f["signals_y2"] >= 1)
            rules = ("gate", "no gate", "gate hold", "no gate hold")
            nets = {r: sum(t["net"] for t in res[p][k][r][1]) for r in rules}
            ntr = {r: len(res[p][k][r][1]) for r in rules}
            rows.append({"quarter": f"{q:%Y-%m}", "k": k, "pair": f"{p[0]}/{p[1]}",
                         "Y": p[0], "X": p[1], "link": link, **f,
                         "score": corr_min, "eligible": elig,
                         "net_gate": nets["gate"], "net_no_gate": nets["no gate"],
                         "trades_gate": ntr["gate"], "trades_no_gate": ntr["no gate"],
                         "net_gate_hold": nets["gate hold"],
                         "net_no_gate_hold": nets["no gate hold"],
                         "trades_gate_hold": ntr["gate hold"],
                         "trades_no_gate_hold": ntr["no gate hold"]})
        df = pd.DataFrame(rows).sort_values("score", ascending=False)
        chosen, per_stock, per_group = [], {}, {}
        for r in df[df.eligible].itertuples():
            g = group_key(r.link)
            if per_stock.get(r.Y, 0) >= MAX_PER_STOCK or per_stock.get(r.X, 0) >= MAX_PER_STOCK:
                continue
            if per_group.get(g, 0) >= MAX_PER_GROUP:
                continue
            chosen.append((r.Y, r.X))
            per_stock[r.Y] = per_stock.get(r.Y, 0) + 1
            per_stock[r.X] = per_stock.get(r.X, 0) + 1
            per_group[g] = per_group.get(g, 0) + 1
            if len(chosen) == K:
                break
        selected[k] = chosen
        df["selected"] = [(y, x) in chosen for y, x in zip(df.Y, df.X)]
        feat_rows.append(df)
    feats = pd.concat(feat_rows, ignore_index=True)

    days = close.loc[QUARTERS[0]:base.AS_OF].index

    def port(pairs_of_k, rule, slots=K):
        tot = pd.Series(0.0, days)
        for k in range(len(QUARTERS)):
            ps = pairs_of_k(k)
            n = slots if slots else max(len(ps), 1)
            for p in ps:
                tot = tot.add(res[p][k][rule][0].reindex(days).fillna(0) / n)
        return tot

    linked_ok = lambda k: [p for p in linked_q[k] if k in res.get(p, {})]
    # selected portfolio: one continuous run per pair, entries only in the
    # quarters it is selected (no duplicate positions across quarters)
    exact, exact_trades = {}, {}
    sel_pairs = sorted({p for v in selected.values() for p in v})
    for p in sel_pairs:
        a = fs.arrays(close[list(p)], resid[list(p)], mkt_vol, p[0], p[1], 250, 20)
        idx = a["index"]
        mask = np.zeros(len(idx), bool)
        for k, chosen in selected.items():
            if p in chosen:
                mask |= (idx >= QUARTERS[k]) & (idx <= quarter_end(k))
        gate = fs.make_gate(a, [("mkt_vol", VOL_GATE, 99)])
        sl = np.flatnonzero((idx >= QUARTERS[0]) & (idx <= base.AS_OF))
        for vname, ok, mode in [("gate hold", mask & gate, "rolling"),
                                ("no gate hold", mask, "rolling"),
                                ("gate hold anch", mask & gate, "anchored"),
                                ("no gate hold anch", mask, "anchored")]:
            pnl, tr = trade(a, sl[0], sl[-1], RULE, ok, mode)
            exact[(p, vname)] = pd.Series(pnl, idx[sl[0]:sl[-1] + 1]).reindex(days).fillna(0)
            exact_trades[(p, vname)] = tr

    def exact_port(vname):
        return sum(exact[(p, vname)] for p in sel_pairs) / K

    curves = {
        "selected 10 · gate · hold": exact_port("gate hold"),
        "selected 10 · no gate · hold": exact_port("no gate hold"),
        "selected 10 · gate · hold · anchored exit": exact_port("gate hold anch"),
        "selected 10 · no gate · hold · anchored exit": exact_port("no gate hold anch"),
        "selected 10 · gate · close at qtr end": port(lambda k: selected[k], "gate"),
        "selected 10 · no gate · close at qtr end": port(lambda k: selected[k], "no gate"),
        "all linked · gate · hold": port(linked_ok, "gate hold", slots=None),
        "all linked · no gate · hold": port(linked_ok, "no gate hold", slots=None),
        "all linked · no gate · hold · anchored exit": port(linked_ok, "no gate hold anch", slots=None),
    }
    rng = np.random.default_rng(7)
    rand = {"random 10 linked": [], "random 10 of all SET100": []}
    pool_l = {k: [p for p in linked_q[k] if k in res.get(p, {})] for k in range(len(QUARTERS))}
    pool_a = {k: [p for p, qs in pair_q.items() if k in qs and k in res.get(p, {})]
              for k in range(len(QUARTERS))}
    for _ in range(N_RANDOM):
        draw_l = {k: [pool_l[k][i] for i in rng.choice(len(pool_l[k]),
                                                      min(K, len(pool_l[k])), replace=False)]
                  for k in range(len(QUARTERS))}
        draw_a = {k: [pool_a[k][i] for i in rng.choice(len(pool_a[k]), K, replace=False)]
                  for k in range(len(QUARTERS))}
        rand["random 10 linked"].append(port(lambda k: draw_l[k], PRIMARY).cumsum())
        rand["random 10 of all SET100"].append(port(lambda k: draw_a[k], PRIMARY).cumsum())
    bands = {n: pd.concat(v, axis=1) for n, v in rand.items()}

    # trades of the selected portfolio
    trade_rows = []
    for k, chosen in selected.items():
        for p in chosen:
            for rule in ("gate", "no gate"):
                for t in res[p][k][rule][1]:
                    trade_rows.append({"quarter": f"{QUARTERS[k]:%Y-%m}",
                                       "pair": f"{p[0]}/{p[1]}", "rule": rule, **t})
    for (p, vname), trs in exact_trades.items():
        for t in trs:
            trade_rows.append({"quarter": f"{pd.Timestamp(t['signal']).to_period('Q')}",
                               "pair": f"{p[0]}/{p[1]}", "rule": vname, **t})
    trades = pd.DataFrame(trade_rows)

    # summary
    def summ(name, daily, tr=None):
        eq = daily.cumsum()
        row = {"strategy": name, "total_%": daily.sum() * 100,
               "max_dd_%": (eq - eq.cummax()).min() * 100,
               "sharpe": daily.mean() / daily.std() * np.sqrt(245) if daily.std() > 0 else np.nan,
               "quarters_positive": f"{int((daily.groupby(pd.PeriodIndex(daily.index, freq='Q')).sum() > 0).sum())} / {len(QUARTERS)}"}
        if tr is not None and len(tr):
            row.update(trades=len(tr), avg_trade_pct=tr.net.mean() * 100,
                       win=(tr.net > 0).mean())
        return row
    rule_of = {"selected 10 · gate · hold": "gate hold",
               "selected 10 · no gate · hold": "no gate hold",
               "selected 10 · gate · hold · anchored exit": "gate hold anch",
               "selected 10 · no gate · hold · anchored exit": "no gate hold anch",
               "selected 10 · gate · close at qtr end": "gate",
               "selected 10 · no gate · close at qtr end": "no gate"}
    summary = [summ(n, curves[n], trades[trades.rule == r]) for n, r in rule_of.items()]
    summary += [summ(n + " (avg pair)", curves[n]) for n in
                ["all linked · gate · hold", "all linked · no gate · hold",
                 "all linked · no gate · hold · anchored exit"]]
    for n, b in bands.items():
        final = b.iloc[-1] * 100
        summary.append({"strategy": f"{n} (median of {N_RANDOM})",
                        "total_%": final.median()})
    summary = pd.DataFrame(summary)
    sel_total = curves[MAIN].sum()
    pct = {n: (b.iloc[-1] < sel_total).mean() for n, b in bands.items()}

    # IC: score vs next-quarter P&L among eligible / all linked candidates
    ic_rows = []
    for k in range(len(QUARTERS)):
        d = feats[feats.k == k]
        for scope, dd_ in [("all linked", d), ("eligible", d[d.eligible])]:
            for rule in ("gate_hold", "no_gate_hold"):
                v = dd_[["score", f"net_{rule}"]].dropna()
                ic_rows.append({"quarter": f"{QUARTERS[k]:%Y-%m}", "scope": scope,
                                "rule": rule, "n": len(v),
                                "ic": v.score.corr(v[f"net_{rule}"], method="spearman")
                                if len(v) > 5 else np.nan})
    ic = pd.DataFrame(ic_rows)
    ic_sum = ic.groupby(["scope", "rule"]).ic.agg(["mean", "std", "count"])
    ic_sum["t"] = ic_sum["mean"] / ic_sum["std"] * np.sqrt(ic_sum["count"])

    qret = pd.DataFrame({n: c.groupby(pd.PeriodIndex(c.index, freq="Q")).sum() * 100
                         for n, c in curves.items()})
    for n, b in bands.items():
        qb = b.diff().fillna(b.iloc[[0]]).groupby(pd.PeriodIndex(b.index, freq="Q")).sum() * 100
        qret[f"{n} (median)"] = qb.median(axis=1)

    plots(curves, bands, qret, feats, selected, res, trades, ic, universe,
          mkt_vol, linked_q, members_q, close, resid, hist, exact)

    path = OUT_DIR / f"qp_{base.AS_OF:%Y%m%d}.xlsx"
    with pd.ExcelWriter(path) as xl:
        summary.round(3).to_excel(xl, sheet_name="Summary", index=False)
        qret.round(3).to_excel(xl, sheet_name="Quarterly_returns")
        pd.DataFrame([{"quarter": f"{QUARTERS[k]:%Y-%m}",
                       "selected": ", ".join(f"{a}/{b}" for a, b in v)}
                      for k, v in selected.items()]).to_excel(
            xl, sheet_name="Selections", index=False)
        feats.round(4).to_excel(xl, sheet_name="Candidates", index=False)
        trades.round(5).to_excel(xl, sheet_name="Trades", index=False)
        ic.round(3).to_excel(xl, sheet_name="IC", index=False)
        universe.to_excel(xl, sheet_name="Universe", index=False)
        pd.DataFrame([
            ("universe", "point-in-time SET100 per half-year"),
            ("hard-coded exclude", ", ".join(sorted(HARD_EXCLUDE))),
            ("lookback", f"{LOOKBACK_YEARS} years"), ("min liquidity", f"{MIN_VALUE} M THB/day"),
            ("eligibility", f"corr >= {MIN_CORR} both years, beta>0 now and "
                            f">= {MIN_BETA_POS:.0%} of last year, >= 1 signal per year"),
            ("selection", f"top {K} by min yearly corr, <= {MAX_PER_STOCK} per stock, "
                          f"<= {MAX_PER_GROUP} per sub-industry"),
            ("rule", "beta250 / z20, entry 2, exit 0, max 60 days, no stop"),
            ("gate", f"market vol >= {VOL_GATE}x"),
            ("costs", "0.02% per side per leg + 3% p.a. borrow"),
            ("rebalance", "quarterly, close all at quarter end"),
        ], columns=["item", "value"]).to_excel(xl, sheet_name="Config", index=False)

    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    print("missing on Yahoo:", [n for n in names if n not in found])
    print(universe.groupby(["quarter", "status"]).size().unstack(fill_value=0))
    for k, v in selected.items():
        print(f"{QUARTERS[k]:%Y-%m}: {len(v)} selected: " + ", ".join(f"{a}/{b}" for a, b in v))
    print(summary.round(2).to_string(index=False))
    print("selected-10 percentile vs random:", {n: round(v, 3) for n, v in pct.items()})
    print(qret.round(2).to_string())
    print(ic_sum.round(3).to_string())
    print(f"Written: {path}")


# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------

def _quarter_lines(ax):
    for q in QUARTERS:
        ax.axvline(q, color="#d9d9d9", lw=0.8, ls=":", zorder=0)


def _gate_shade(ax, mkt_vol, start, end, z=0):
    hv = (mkt_vol.loc[start:end] >= VOL_GATE)
    on = hv.astype(int).diff().fillna(hv.astype(int).iloc[0])
    for s, e in zip(hv.index[on == 1], list(hv.index[on == -1]) + [hv.index[-1]]):
        ax.axvspan(s, e, color="#f9c9a8", alpha=0.55, lw=0, zorder=z)


def _style_dates(ax):
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 4, 7, 10]))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %y"))


def _title(fig, title, sub, top=0.88):
    """Title and subtitle at fixed inch offsets from the top of the figure."""
    h = fig.get_figheight()
    fig.patch.set_facecolor(dd.SURFACE)
    fig.subplots_adjust(top=min(top, 1 - 1.15 / h))
    fig.suptitle(title, x=0.05, y=1 - 0.12 / h, va="top", ha="left", fontsize=15,
                 color=dd.TEXT, fontweight="bold")
    fig.text(0.05, 1 - 0.5 / h, va="top", fontsize=10, color=dd.TEXT_2, s=sub)


def plots(curves, bands, qret, feats, selected, res, trades, ic, universe,
          mkt_vol, linked_q, members_q, close, resid, hist, exact):
    start, end = QUARTERS[0], base.AS_OF

    # 1. equity
    fig, ax = plt.subplots(figsize=(11, 5.8))
    _title(fig, "Quarterly pipeline: equity curve (Jan 2025 – Nov 2026)",
           "Cumulative net return, % of capital (10 equal slots). Band = 5–95% of 500 random "
           "draws of 10 linked pairs (gate, hold-through). Peach = vol gate open.",
           top=0.83)
    dd._style(ax, "")
    _gate_shade(ax, mkt_vol, start, end)
    _quarter_lines(ax)
    b = bands["random 10 linked"] * 100
    ax.fill_between(b.index, b.quantile(0.05, axis=1), b.quantile(0.95, axis=1),
                    color="#dfe9f7", lw=0, label="random 10 linked (5–95%)")
    ax.plot(b.index, b.median(axis=1), color="#84b9f3", lw=1.2, ls="--",
            label=f"random 10 linked, median ({b.median(axis=1).iloc[-1]:+.1f}%)")
    ba = bands["random 10 of all SET100"] * 100
    ax.plot(ba.index, ba.median(axis=1), color="#9c9c9c", lw=1.2, ls=":",
            label=f"random 10 of all SET100, median ({ba.median(axis=1).iloc[-1]:+.1f}%)")
    styles = {"selected 10 · gate · hold": (dd.SERIES[0], 2.4, "-"),
              "selected 10 · no gate · hold": (dd.SERIES[1], 1.6, "-"),
              "selected 10 · gate · close at qtr end": (dd.SERIES[0], 1.2, "--"),
              "selected 10 · gate · hold · anchored exit": (dd.SERIES[2], 1.8, "-"),
              "selected 10 · no gate · hold · anchored exit": ("#6a4ce2", 1.6, "-"),
              "all linked · gate · hold": ("#4d4d4d", 1.4, "-")}
    for n, (c, lw, ls) in styles.items():
        eq = curves[n].cumsum() * 100
        ax.plot(eq.index, eq, color=c, lw=lw, ls=ls, label=f"{n} ({eq.iloc[-1]:+.1f}%)")
    ax.axhline(0, color="#bdbdbd", lw=0.8)
    ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1.0), frameon=False,
              fontsize=8.5, labelcolor=dd.TEXT)
    _style_dates(ax)
    ax.set_xlim(start - pd.Timedelta(days=5), end + pd.Timedelta(days=5))
    fig.savefig(OUT_DIR / "qp_equity.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 2. quarterly returns
    cols = ["selected 10 · gate · hold", "selected 10 · no gate · hold",
            "all linked · gate · hold", "random 10 linked (median)"]
    colors = [dd.SERIES[0], dd.SERIES[1], "#4d4d4d", "#84b9f3"]
    fig, ax = plt.subplots(figsize=(11, 5))
    _title(fig, "Return per quarter (%)",
           "Pairs chosen at each quarter start with data before it; P&L dated by day (hold-through trades can run into the next quarter).",
           top=0.83)
    x = np.arange(len(qret))
    for i, (c, col) in enumerate(zip(cols, colors)):
        ax.bar(x + (i - 1.5) * 0.2, qret[c], width=0.19, color=col, label=c, zorder=2)
    ax.axhline(0, color="#9c9c9c", lw=0.8)
    ax.set_xticks(x, [str(p) for p in qret.index])
    ax.set_facecolor(dd.SURFACE)
    ax.grid(axis="y", color=dd.GRID, lw=0.8, zorder=0)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.tick_params(colors=dd.TEXT_2, labelsize=9, length=0)
    ax.legend(loc="upper left", frameon=False, fontsize=8.5, ncol=2, labelcolor=dd.TEXT)
    fig.savefig(OUT_DIR / "qp_quarters.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 3. selection heatmap
    sel = feats[feats.selected]
    pairs = sel.groupby("pair").size().sort_values(ascending=False).index.tolist()
    qs = [f"{q:%Y-%m}" for q in QUARTERS]
    fig, ax = plt.subplots(figsize=(11, 0.38 * len(pairs) + 2.2))
    _title(fig, "Which pairs were selected each quarter",
           "Cell colour = net P&L of trades opened that quarter (gate, hold-through, % of gross); "
           "number = selection score (min yearly market-adjusted corr). Blank = not selected.",
           top=1 - 1.25 / (0.38 * len(pairs) + 2.2))
    m = np.full((len(pairs), len(qs)), np.nan)
    sc = np.full_like(m, np.nan)
    for r in sel.itertuples():
        i, j = pairs.index(r.pair), qs.index(r.quarter)
        m[i, j], sc[i, j] = r.net_gate_hold * 100, r.score
    lim = np.nanmax(np.abs(m)) if np.isfinite(m).any() else 1
    ax.imshow(np.ma.masked_invalid(m), cmap="RdBu", vmin=-lim, vmax=lim, aspect="auto")
    for i in range(len(pairs)):
        for j in range(len(qs)):
            if np.isfinite(sc[i, j]):
                ax.text(j, i, f"{sc[i, j]:.2f}", ha="center", va="center", fontsize=7.5,
                        color="white" if abs(m[i, j]) > lim * 0.55 else dd.TEXT)
    ax.set_xticks(range(len(qs)), qs)
    ax.set_yticks(range(len(pairs)), pairs)
    ax.tick_params(colors=dd.TEXT_2, labelsize=8.5, length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    fig.savefig(OUT_DIR / "qp_selection.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 4. z-scores of every selected pair (with trades) and 5. pair equity
    for old in OUT_DIR.glob("qp_zscores_*.png"):
        old.unlink()
    per_page = 8
    for page in range(0, len(pairs), per_page):
        chunk = pairs[page:page + per_page]
        fig, axes = plt.subplots(len(chunk), 1, figsize=(11, 2.1 * len(chunk) + 1.4),
                                 sharex=True, gridspec_kw={"hspace": 0.6})
        axes = np.atleast_1d(axes)
        _title(fig, f"z-score spread of selected pairs ({page // per_page + 1})",
               "β250 / z20. White = quarters the pair was selected (grey = not); ▲▼ = entries "
               "(gate, hold-through), ○ = exits. Peach = vol gate open.",
               top=1 - 1.5 / (2.1 * len(chunk) + 1.4))
        for ax, pname in zip(axes, chunk):
            y, x = pname.split("/")
            a = fs.arrays(close, resid, mkt_vol, y, x, 250, 20)
            idx = a["index"]
            z = pd.Series([fs.z_at(a, t, a["beta"][t]) if a["beta"][t] > 0 else np.nan
                           for t in range(len(idx))], idx).loc[start:end]
            dd._style(ax, pname)
            ax.set_facecolor("#ececec")
            for k, chosen in selected.items():
                if (y, x) in chosen:
                    ax.axvspan(QUARTERS[k], quarter_end(k), color="white", lw=0, zorder=0.1)
            _gate_shade(ax, mkt_vol, start, end, z=0.2)
            for lv in (2, -2):
                ax.axhline(lv, color="#9c9c9c", lw=0.8, ls="--")
            ax.axhline(0, color="#bdbdbd", lw=0.8)
            ax.plot(z.index, z.clip(-4.5, 4.5), color="#4d4d4d", lw=0.8, zorder=2)
            tp = trades[(trades.pair == pname) & (trades.rule == PRIMARY)]
            for side, mk, col in [("long Y", "^", dd.SERIES[0]), ("short Y", "v", dd.SERIES[1])]:
                t_ = tp[tp.side == side]
                xs = pd.to_datetime(t_.signal)
                ax.scatter(xs, z.reindex(xs).clip(-4.5, 4.5), marker=mk, s=45, color=col,
                           edgecolor="white", linewidth=1, zorder=4)
            xs = pd.to_datetime(tp.exit)
            ax.scatter(xs, z.reindex(xs).clip(-4.5, 4.5), marker="o", s=25,
                       facecolor="white", edgecolor="#4d4d4d", linewidth=1, zorder=4)
            ax.set_ylim(-4.5, 4.5)
            tot = tp.net.sum() * 100
            ax.text(0.995, 0.92, f"{len(tp)} trade{'s' if len(tp) != 1 else ''} · {tot:+.1f}%",
                    transform=ax.transAxes,
                    ha="right", va="top", fontsize=8, color=dd.TEXT_2,
                    bbox=dict(facecolor=dd.SURFACE, edgecolor="none", pad=1.2))
            _style_dates(ax)
        axes[-1].set_xlim(start, end + pd.Timedelta(days=5))
        fig.savefig(OUT_DIR / f"qp_zscores_{page // per_page + 1}.png", dpi=200,
                    bbox_inches="tight", facecolor=dd.SURFACE)
        plt.close(fig)

    fig, ax = plt.subplots(figsize=(11, 5.6))
    _title(fig, "Contribution of each selected pair (gate, hold-through)",
           "Cumulative net P&L ÷ 10 slots, % of capital, only in quarters the pair was "
           "selected. Black = portfolio.", top=0.84)
    dd._style(ax, "")
    _quarter_lines(ax)
    days = curves[MAIN].index
    cmap = plt.get_cmap("tab20")
    for i, pname in enumerate(pairs):
        y, x = pname.split("/")
        c = exact[((y, x), PRIMARY)].cumsum() / K * 100
        ax.plot(c.index, c, lw=1.0, color=cmap(i % 20), label=f"{pname} ({c.iloc[-1]:+.1f})")
    eq = curves[MAIN].cumsum() * 100
    ax.plot(eq.index, eq, color=dd.TEXT, lw=2.4, label=f"portfolio ({eq.iloc[-1]:+.1f})")
    ax.axhline(0, color="#bdbdbd", lw=0.8)
    ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1), frameon=False, fontsize=7.5,
              labelcolor=dd.TEXT)
    _style_dates(ax)
    fig.savefig(OUT_DIR / "qp_pair_equity.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 6. IC
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8))
    _title(fig, "Does the selection score predict next-quarter P&L? (rank IC)",
           "Spearman correlation between the score at quarter start and that quarter's "
           "net P&L of each candidate. Positive = higher score, better pair.", top=0.8)
    for ax, scope in zip(axes, ["all linked", "eligible"]):
        d = ic[ic.scope == scope]
        qs_ = d.quarter.unique()
        xx = np.arange(len(qs_))
        for i, (rule, col) in enumerate([("gate_hold", dd.SERIES[0]), ("no_gate_hold", dd.SERIES[1])]):
            v = d[d.rule == rule].set_index("quarter").reindex(qs_).ic
            ax.bar(xx + (i - 0.5) * 0.38, v, width=0.36, color=col,
                   label=f"{rule.replace('_', ' ')} (mean {v.mean():+.2f})", zorder=2)
        ax.axhline(0, color="#9c9c9c", lw=0.8)
        ax.set_xticks(xx, qs_, rotation=45, ha="right")
        ax.set_title(f"{scope} candidates", loc="left", fontsize=11, color=dd.TEXT,
                     fontweight="bold")
        ax.set_facecolor(dd.SURFACE)
        ax.grid(axis="y", color=dd.GRID, lw=0.8, zorder=0)
        for s in ("top", "right", "left"):
            ax.spines[s].set_visible(False)
        ax.tick_params(colors=dd.TEXT_2, labelsize=8.5, length=0)
        ax.legend(loc="lower right" if scope == "eligible" else "upper left",
                  frameon=False, fontsize=8.5, labelcolor=dd.TEXT)
    fig.savefig(OUT_DIR / "qp_ic.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 7. universe / funnel
    funnel = []
    for k, q in enumerate(QUARTERS):
        u = universe[universe.quarter == f"{q:%Y-%m}"]
        f = feats[feats.k == k]
        funnel.append({"quarter": f"{q:%Y-%m}", "SET100 members": len(u),
                       "tradable universe": (u.status == "in universe").sum(),
                       "linked candidates": len(f), "eligible": int(f.eligible.sum()),
                       "selected": int(f.selected.sum())})
    funnel = pd.DataFrame(funnel)
    periods = list(hist)
    changes = [{"period": p, "in": len(set(hist[p]) - set(hist[periods[i - 1]])),
                "out": len(set(hist[periods[i - 1]]) - set(hist[p]))}
               for i, p in enumerate(periods) if i > 0]
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8), gridspec_kw={"width_ratios": [2.2, 1]})
    _title(fig, "Universe and selection funnel",
           "Point-in-time SET100; tradable = data, history and liquidity checks, "
           "EA / BCPG / PRM removed.", top=0.8)
    ax = axes[0]
    cols = ["SET100 members", "tradable universe", "linked candidates", "eligible", "selected"]
    xx = np.arange(len(funnel))
    for i, c in enumerate(cols):
        ax.bar(xx + (i - 2) * 0.16, funnel[c], width=0.15,
               color=["#cfcfcf", "#9c9c9c", "#84b9f3", dd.SERIES[0], dd.SERIES[1]][i],
               label=c, zorder=2)
    ax.set_xticks(xx, funnel.quarter, rotation=45, ha="right")
    ax.legend(loc="upper right", frameon=False, fontsize=8, ncol=2, labelcolor=dd.TEXT)
    ax.set_title("per quarter", loc="left", fontsize=11, color=dd.TEXT, fontweight="bold")
    ax = axes[1]
    xx = np.arange(len(changes))
    ax.bar(xx - 0.18, [c["in"] for c in changes], width=0.34, color=dd.SERIES[2], label="added", zorder=2)
    ax.bar(xx + 0.18, [c["out"] for c in changes], width=0.34, color=dd.SERIES[1], label="removed", zorder=2)
    ax.set_xticks(xx, [c["period"] for c in changes])
    ax.legend(loc="upper right", frameon=False, fontsize=8, labelcolor=dd.TEXT)
    ax.set_title("SET100 changes", loc="left", fontsize=11, color=dd.TEXT, fontweight="bold")
    for ax in axes:
        ax.set_facecolor(dd.SURFACE)
        ax.grid(axis="y", color=dd.GRID, lw=0.8, zorder=0)
        for s in ("top", "right", "left"):
            ax.spines[s].set_visible(False)
        ax.tick_params(colors=dd.TEXT_2, labelsize=8.5, length=0)
    fig.savefig(OUT_DIR / "qp_universe.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 8. trades
    tg = trades[trades.rule == PRIMARY]
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.4))
    _title(fig, "Trades of the selected portfolio (gate, hold-through)",
           f"{len(tg)} trades, average {tg.net.mean() * 100:+.2f}%, win rate "
           f"{(tg.net > 0).mean():.0%}.", top=0.8)
    axes[0].hist(tg.net * 100, bins=25, color=dd.SERIES[0], edgecolor=dd.SURFACE, zorder=2)
    axes[0].axvline(0, color="#9c9c9c", lw=0.8)
    axes[0].set_title("net per trade, %", loc="left", fontsize=11, color=dd.TEXT, fontweight="bold")
    axes[1].hist(tg.days, bins=20, color=dd.SERIES[2], edgecolor=dd.SURFACE, zorder=2)
    axes[1].set_title("days held", loc="left", fontsize=11, color=dd.TEXT, fontweight="bold")
    rs = tg.groupby("reason").net.agg(["size", "mean"])
    axes[2].barh(rs.index, rs["size"], color="#84b9f3", zorder=2)
    for yy, (n, mval) in enumerate(zip(rs["size"], rs["mean"])):
        axes[2].annotate(f"{int(n)} · avg {mval * 100:+.1f}%", (n, yy), xytext=(4, 0),
                         textcoords="offset points", va="center", fontsize=8.5, color=dd.TEXT)
    axes[2].set_title("exit reason", loc="left", fontsize=11, color=dd.TEXT, fontweight="bold")
    for ax in axes:
        ax.set_facecolor(dd.SURFACE)
        ax.grid(axis="y", color=dd.GRID, lw=0.8, zorder=0)
        for s in ("top", "right", "left"):
            ax.spines[s].set_visible(False)
        ax.tick_params(colors=dd.TEXT_2, labelsize=8.5, length=0)
    fig.savefig(OUT_DIR / "qp_trades.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 9. market vol and exposure
    fig, axes = plt.subplots(2, 1, figsize=(11, 6.5), sharex=True, gridspec_kw={"hspace": 0.4})
    _title(fig, "Market volatility gate and open positions",
           "Top: equal-weight SET100 20-day vol ÷ its 1-year median (gate opens at 1.25). "
           "Bottom: number of selected pairs in a trade.", top=0.86)
    ax = axes[0]
    dd._style(ax, "market vol ratio")
    mv = mkt_vol.loc[start:end]
    ax.plot(mv.index, mv, color=dd.SERIES[0], lw=1.4)
    ax.axhline(VOL_GATE, color="#dc3c3d", lw=1, ls="--")
    _gate_shade(ax, mkt_vol, start, end)
    ax = axes[1]
    dd._style(ax, "open positions (gate, hold-through)")
    open_ = pd.Series(0, days)
    for t in tg.itertuples():
        open_.loc[pd.Timestamp(t.entry):pd.Timestamp(t.exit)] += 1
    ax.fill_between(open_.index, 0, open_, step="mid", color=dd.SERIES[0], alpha=0.5, lw=0)
    for a_ in axes:
        _quarter_lines(a_)
        _style_dates(a_)
    axes[-1].set_xlim(start, end + pd.Timedelta(days=5))
    fig.savefig(OUT_DIR / "qp_exposure.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)


if __name__ == "__main__":
    import sys
    main(download="--offline" not in sys.argv)
