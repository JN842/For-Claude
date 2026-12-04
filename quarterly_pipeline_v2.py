"""Quarterly stat-arb pipeline v2: hygiene-only eligibility and a selection
score learned walk-forward from past quarters (SET100, point-in-time).

Changes from v1 (``quarterly_pipeline.py``):

* Period 2023-01 .. 2026-11.  2023-24 is the learning period, 2025-26 the
  test.  SET100 lists for every half-year from H1 2023 (SET constituent
  files; H2 2026 from the June 2026 announcement news).
* Eligible = hygiene only: beta250 > 0 at the rebalance and on >= 80% of the
  days of the last year, >= 1 signal in each lookback year, 60-day traded
  value >= 50 M THB, point-in-time SET100 member, not EA / BCPG / PRM.  The
  correlation >= 0.30 filter is gone.
* Features (lookback = 2 years before the quarter, nothing after it):
    corr_min     lower of the two yearly market-adjusted return correlations
    half_life    log half-life of the beta-hedged spread, last 250 days
    revert_rate  share of past signals whose spread returned to its entry
                 mean (anchored exit) within 60 days
    past_net     average net P&L per past signal (same exit as the variant)
    drift60      |60-day change of the spread| / its 250-day sd
    beta_cv      sd / |mean| of beta120 over the last 250 days
    signal_rate  number of signals in the 2 lookback years
* Selection learned walk-forward: at quarter k, for each feature the
  Spearman IC between the feature and the realised P&L of eligible pairs in
  every past quarter j <= k-2 (P&L counted only up to the day before quarter
  k, so nothing unknown is used).  Features with |mean IC| t-stat >= 1 over
  >= 4 quarters get weight = mean IC; score = sum of weight x (percentile
  rank - 0.5).  Top 10, <= 2 pairs per stock, <= 3 per sub-industry.  No
  qualifying feature -> cash.
* Four rule variants each learn their own weights from their own P&L:
  rolling-z exit with / without the volatility gate, anchored exit with /
  without the gate.  The pre-registered main one is rolling exit + gate.
* Baselines: 500 random draws of 10 eligible pairs, all eligible pairs,
  and v1's selection (corr >= 0.3 in both years, top 10 by min corr).

Writes cointegration_output/qp2_<date>.xlsx and qp2_*.png.
"""

import itertools
import json
import warnings
from concurrent.futures import ProcessPoolExecutor

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import basket_deepdive as dd
import cointegration_set100 as base
import filter_study as fs
import quarterly_pipeline as qp

warnings.simplefilter("ignore")

HARD_EXCLUDE = {"EA", "BCPG", "PRM"}
QUARTERS = pd.date_range("2023-01-01", "2026-10-01", freq="QS")
TEST_START = pd.Timestamp("2025-01-01")
LOOKBACK_YEARS = 2
MIN_LOOKBACK_PRICES = 400
MIN_VALUE = 50
MIN_BETA_POS = 0.80
K = 10
MAX_PER_STOCK = 2
MAX_PER_GROUP = 3
VOL_GATE = qp.VOL_GATE
N_RANDOM = 500
MIN_IC_QUARTERS = 4
MIN_T = 1.0
RULE = qp.RULE
FEATURES = ["corr_min", "half_life", "revert_rate", "past_net", "drift60",
            "beta_cv", "signal_rate"]
# variant -> (gate, exit mode, which past_net)
VARIANTS = {"rolling · gate": (True, "rolling", "past_net_roll"),
            "rolling · no gate": (False, "rolling", "past_net_roll"),
            "anchored · gate": (True, "anchored", "past_net_anch"),
            "anchored · no gate": (False, "anchored", "past_net_anch")}
MAIN = "rolling · gate"
OUT_DIR = base.OUT_DIR
HIST_FILE = OUT_DIR / "set100_history.json"
PRICE_FILE = OUT_DIR / "qp2_prices.csv"
VALUE_FILE = OUT_DIR / "qp2_value.csv"
DATA_START = "2019-06-01"


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------

def load_data(names, download):
    if download or not PRICE_FILE.exists():
        import yfinance as yf
        closes, values = [], []
        for i in range(0, len(names), 60):
            chunk = [n + ".BK" for n in names[i:i + 60]]
            adj = yf.download(chunk, start=DATA_START, end="2026-11-28",
                              auto_adjust=True, progress=False, threads=True)
            raw = yf.download(chunk, start=DATA_START, end="2026-11-28",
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


def market_series(close, hist):
    """Equal-weight return of each half-year's SET100 (earliest list before)."""
    rets = np.log(close).diff()
    mret = pd.Series(np.nan, close.index)
    first = min(hist)
    for period, members in hist.items():
        y, h = int(period[:4]), period[-1]
        s = pd.Timestamp(y, 1 if h == "1" else 7, 1)
        e = pd.Timestamp(y, 6 if h == "1" else 12, 30 if h == "1" else 31)
        if period == first:
            s = close.index[0]
        cols = [m for m in members if m in rets]
        mret.loc[s:e] = rets.loc[s:e, cols].mean(axis=1)
    return mret, rets


def quarter_end(k):
    return (QUARTERS[k + 1] - pd.Timedelta(days=1)) if k + 1 < len(QUARTERS) \
        else base.AS_OF


# ---------------------------------------------------------------------------
# Per pair: features and per-quarter P&L of the four variants
# ---------------------------------------------------------------------------

def lookback_features(a, resid, y, x, q0):
    idx = a["index"]
    f = {}
    lb0 = q0 - pd.DateOffset(years=LOOKBACK_YEARS)
    mid = q0 - pd.DateOffset(years=1)
    r = resid[[y, x]]
    for name, (s, e) in [("y1", (lb0, mid)), ("y2", (mid, q0))]:
        rr = r.loc[s:e - pd.Timedelta(days=1)].dropna()
        f[f"corr_{name}"] = rr[y].corr(rr[x]) if len(rr) > 120 else np.nan
    f["corr_min"] = np.nanmin([f["corr_y1"], f["corr_y2"]]) \
        if np.isfinite([f["corr_y1"], f["corr_y2"]]).any() else np.nan
    lsl = np.flatnonzero((idx >= lb0) & (idx < q0) & np.isfinite(a["beta"]))
    f.update(signals_y1=0, signals_y2=0, signal_rate=0, past_net_roll=np.nan,
             past_net_anch=np.nan, revert_rate=np.nan)
    if len(lsl) > 100:
        _, tr = qp.trade(a, lsl[0], lsl[-1], RULE, None, "rolling")
        _, ta = qp.trade(a, lsl[0], lsl[-1], RULE, None, "anchored")
        sig = pd.to_datetime([t["signal"] for t in tr])
        f["signals_y1"] = int((sig < mid).sum())
        f["signals_y2"] = int((sig >= mid).sum())
        f["signal_rate"] = len(tr)
        if tr:
            f["past_net_roll"] = np.mean([t["net"] for t in tr])
        if ta:
            f["past_net_anch"] = np.mean([t["net"] for t in ta])
            f["revert_rate"] = np.mean([t["reason"] == "target" for t in ta])
    b = pd.Series(a["beta"], idx)
    last = b.loc[mid:q0 - pd.Timedelta(days=1)].dropna()
    f["beta_pos"] = (last > 0).mean() if len(last) else np.nan
    prev = b.loc[:q0 - pd.Timedelta(days=1)].dropna()
    f["beta_now"] = prev.iloc[-1] if len(prev) else np.nan
    t_last = np.searchsorted(idx, q0) - 1
    s0 = max(0, t_last - 249)
    f["half_life"] = f["drift60"] = f["beta_cv"] = np.nan
    if t_last > 260 and np.isfinite(f["beta_now"]):
        sp = a["ly"][s0:t_last + 1] - f["beta_now"] * a["lx"][s0:t_last + 1]
        ok = np.isfinite(sp)
        if ok.sum() > 200:
            hl = fs.half_life(sp)
            f["half_life"] = np.log(min(max(hl, 1.0), 1000.0))
            sd = np.nanstd(sp)
            if sd > 0 and np.isfinite(sp[-1]) and np.isfinite(sp[-61]):
                f["drift60"] = abs(sp[-1] - sp[-61]) / sd
        b120 = a["b120"][s0:t_last + 1]
        b120 = b120[np.isfinite(b120)]
        if len(b120) > 200 and abs(b120.mean()) > 0:
            f["beta_cv"] = b120.std() / abs(b120.mean())
    return f


def run_pair(args):
    warnings.simplefilter("ignore")
    y, x, close, resid, mkt_vol, quarters = args
    a = fs.arrays(close, resid, mkt_vol, y, x, 250, 20)
    gate = fs.make_gate(a, [("mkt_vol", VOL_GATE, 99)])
    idx = a["index"]
    out = {}
    for k in quarters:
        q0, q1 = QUARTERS[k], quarter_end(k)
        sl = np.flatnonzero((idx >= q0) & (idx <= q1))
        if len(sl) < 5:
            continue
        res = {"features": lookback_features(a, resid, y, x, q0)}
        ext = np.flatnonzero((idx >= q0) & (idx <= base.AS_OF))[:len(sl) + RULE["hold"] + 5]
        for v, (use_gate, mode, _) in VARIANTS.items():
            entry_ok = (idx <= q1) & gate if use_gate else (idx <= q1)
            pnl, tr = qp.trade(a, ext[0], ext[-1], RULE, entry_ok, mode)
            res[v] = (idx[ext[0]:ext[-1] + 1].values, pnl, tr)
        out[k] = res
    return (y, x), out


# ---------------------------------------------------------------------------
# Selection
# ---------------------------------------------------------------------------

def greedy(df, score_col):
    chosen, per_stock, per_group = [], {}, {}
    for r in df.sort_values(score_col, ascending=False).itertuples():
        g = qp.group_key(r.link)
        if per_stock.get(r.Y, 0) >= MAX_PER_STOCK or per_stock.get(r.X, 0) >= MAX_PER_STOCK:
            continue
        if per_group.get(g, 0) >= MAX_PER_GROUP:
            continue
        chosen.append((r.Y, r.X))
        for s in (r.Y, r.X):
            per_stock[s] = per_stock.get(s, 0) + 1
        per_group[g] = per_group.get(g, 0) + 1
        if len(chosen) == K:
            break
    return chosen


def realised(res, p, k, v, asof=None):
    dates, pnl, _ = res[p][k][v]
    if asof is None:
        return pnl.sum()
    return pnl[dates < np.datetime64(asof)].sum()


def learn(feats, res, k, v):
    """Feature ICs on quarters j <= k-2, P&L known before quarter k."""
    past_net = VARIANTS[v][2]
    rows = []
    for j in range(0, k - 1):
        d = feats[(feats.k == j) & feats.eligible]
        if len(d) < 8:
            continue
        tgt = np.array([realised(res, (r.Y, r.X), j, v, QUARTERS[k]) for r in d.itertuples()])
        if np.std(tgt) == 0:
            continue
        for f in FEATURES:
            col = past_net if f == "past_net" else f
            xv = d[col].values
            ok = np.isfinite(xv)
            if ok.sum() < 8 or np.std(xv[ok]) == 0:
                continue
            ic = pd.Series(xv[ok]).corr(pd.Series(tgt[ok]), method="spearman")
            rows.append({"j": j, "feature": f, "ic": ic})
    ics = pd.DataFrame(rows, columns=["j", "feature", "ic"])
    out = []
    for f in FEATURES:
        s = ics[ics.feature == f].ic.dropna()
        n = len(s)
        m = s.mean() if n else np.nan
        t = m / s.std() * np.sqrt(n) if n >= 2 and s.std() > 0 else np.nan
        use = n >= MIN_IC_QUARTERS and np.isfinite(t) and abs(t) >= MIN_T
        out.append({"feature": f, "n": n, "mean_ic": m, "t": t,
                    "weight": m if use else 0.0})
    return pd.DataFrame(out), ics


def score(d, weights, v):
    past_net = VARIANTS[v][2]
    s = np.zeros(len(d))
    for f, w in weights.items():
        if w == 0:
            continue
        col = past_net if f == "past_net" else f
        rk = d[col].rank(pct=True).fillna(0.5).values - 0.5
        s += w * rk
    return s


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def prepare(download=False):
    """Data, universe, per-pair runs and the candidate table (shared with
    regime_filter.py)."""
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

    uni_rows, members_q, linked_q = [], {}, {}
    for k, q in enumerate(QUARTERS):
        members = hist[qp.period_of(q)]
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
            else:
                v60 = value60[m].loc[:q - pd.Timedelta(days=1)].dropna()
                if v60.empty or v60.iloc[-1] < MIN_VALUE:
                    reason = "illiquid"
            uni_rows.append({"quarter": f"{q:%Y-%m}", "ticker": m,
                             "status": reason or "in universe"})
            if reason is None:
                ok.append(m)
        members_q[k] = ok
        linked_q[k] = qp.links_for(set(ok))
    universe = pd.DataFrame(uni_rows)

    pair_q = {}
    for k, links in linked_q.items():
        for p in links:
            pair_q.setdefault(p, []).append(k)
    jobs = [(a, b, close[[a, b]], resid[[a, b]], mkt_vol, qs) for (a, b), qs in pair_q.items()]
    print(f"{len(jobs)} linked pairs, {sum(len(v) for v in pair_q.values())} pair-quarters")
    with ProcessPoolExecutor() as pool:
        res = dict(pool.map(run_pair, jobs, chunksize=4))

    # candidate table
    rows = []
    for k, q in enumerate(QUARTERS):
        for p, link in linked_q[k].items():
            r = res.get(p, {}).get(k)
            if r is None:
                continue
            f = r["features"]
            elig = (f["beta_now"] > 0 and f["beta_pos"] >= MIN_BETA_POS
                    and f["signals_y1"] >= 1 and f["signals_y2"] >= 1)
            v1 = (elig and f["beta_pos"] >= 0.9 and np.isfinite(f["corr_min"])
                  and f["corr_y1"] >= 0.3 and f["corr_y2"] >= 0.3)
            row = {"quarter": f"{q:%Y-%m}", "k": k, "pair": f"{p[0]}/{p[1]}",
                   "Y": p[0], "X": p[1], "link": link, **f,
                   "eligible": bool(elig), "v1_eligible": bool(v1)}
            for v in VARIANTS:
                row[f"net[{v}]"] = r[v][1].sum()
                row[f"trades[{v}]"] = len(r[v][2])
            rows.append(row)
    feats = pd.DataFrame(rows)
    return dict(hist=hist, names=names, found=found, close=close, value=value,
                mret=mret, rets=rets, resid=resid, mkt_vol=mkt_vol, universe=universe,
                members_q=members_q, linked_q=linked_q, res=res, feats=feats)


def main(download=True):
    D = prepare(download)
    hist, names, found, close = D["hist"], D["names"], D["found"], D["close"]
    resid, mkt_vol, universe, res, feats = (D["resid"], D["mkt_vol"], D["universe"],
                                           D["res"], D["feats"])

    # walk-forward learning and selection
    selected = {v: {} for v in VARIANTS}
    weight_rows, ic_rows, score_ic = [], [], []
    feats["v1_score"] = feats.corr_min
    for v in VARIANTS:
        feats[f"score[{v}]"] = np.nan
        feats[f"sel[{v}]"] = False
    for k in range(len(QUARTERS)):
        d = feats[(feats.k == k) & feats.eligible]
        for v in VARIANTS:
            w, ics = learn(feats, res, k, v)
            weight_rows += [{"quarter": f"{QUARTERS[k]:%Y-%m}", "variant": v, **r}
                            for r in w.to_dict("records")]
            if k == len(QUARTERS) - 1:
                ic_rows += [{"variant": v, "quarter": f"{QUARTERS[int(r.j)]:%Y-%m}",
                             "feature": r.feature, "ic": r.ic} for r in ics.itertuples()]
            wd = dict(zip(w.feature, w.weight))
            if not any(wd.values()) or d.empty:
                selected[v][k] = []
                continue
            sc = score(d, wd, v)
            feats.loc[d.index, f"score[{v}]"] = sc
            dd_ = d.assign(_s=sc)
            chosen = greedy(dd_, "_s")
            selected[v][k] = chosen
            feats.loc[d.index, f"sel[{v}]"] = [(a, b) in chosen for a, b in zip(d.Y, d.X)]
            tgt = d[f"net[{v}]"]
            score_ic.append({"quarter": f"{QUARTERS[k]:%Y-%m}", "variant": v,
                             "n": len(d), "ic": pd.Series(sc, d.index).corr(tgt, method="spearman"),
                             "selected_avg_%": tgt[[(a, b) in chosen for a, b in zip(d.Y, d.X)]].mean() * 100,
                             "eligible_avg_%": tgt.mean() * 100})
    weights = pd.DataFrame(weight_rows)
    feat_ic = pd.DataFrame(ic_rows)
    score_ic = pd.DataFrame(score_ic)
    selected["v1 rule"] = {}
    for k in range(len(QUARTERS)):
        d = feats[(feats.k == k) & feats.v1_eligible]
        selected["v1 rule"][k] = greedy(d, "v1_score") if len(d) else []
    first_k = min(k for k in range(len(QUARTERS)) if selected[MAIN].get(k))
    start = QUARTERS[first_k]
    days = close.loc[start:base.AS_OF].index

    # exact continuous runs for each selection (no duplicate positions)
    def exact(sel, v):
        use_gate, mode, _ = VARIANTS[v]
        tot = pd.Series(0.0, days)
        trs, per_pair = [], {}
        for p in sorted({p for c in sel.values() for p in c}):
            a = fs.arrays(close[list(p)], resid[list(p)], mkt_vol, p[0], p[1], 250, 20)
            idx = a["index"]
            mask = np.zeros(len(idx), bool)
            for k, c in sel.items():
                if p in c:
                    mask |= (idx >= QUARTERS[k]) & (idx <= quarter_end(k))
            if use_gate:
                mask &= fs.make_gate(a, [("mkt_vol", VOL_GATE, 99)])
            sl = np.flatnonzero((idx >= start) & (idx <= base.AS_OF))
            pnl, tr = qp.trade(a, sl[0], sl[-1], RULE, mask, mode)
            s = pd.Series(pnl, idx[sl[0]:sl[-1] + 1]).reindex(days).fillna(0) / K
            tot = tot + s
            per_pair[f"{p[0]}/{p[1]}"] = s
            trs += [{"pair": f"{p[0]}/{p[1]}", **t} for t in tr]
        return tot, pd.DataFrame(trs), per_pair

    curves, trades, pair_curves = {}, {}, {}
    for v in VARIANTS:
        n = f"learned · {v}"
        curves[n], trades[n], pair_curves[n] = exact(selected[v], v)
    curves["v1 rule · rolling · gate"], trades["v1 rule · rolling · gate"], _ = \
        exact(selected["v1 rule"], MAIN)

    # matrices of per-quarter runs for baselines
    pos_of = {d_: i for i, d_ in enumerate(days.values)}
    def vec(p, k, v):
        dates, pnl, _ = res[p][k][v]
        out = np.zeros(len(days))
        for d_, x_ in zip(dates, pnl):
            i = pos_of.get(d_)
            if i is not None:
                out[i] += x_
        return out
    elig_q = {k: [(r.Y, r.X) for r in feats[(feats.k == k) & feats.eligible].itertuples()]
              for k in range(first_k, len(QUARTERS))}
    mats = {v: {k: np.array([vec(p, k, v) for p in ps]) if ps else np.zeros((0, len(days)))
                for k, ps in elig_q.items()} for v in VARIANTS}
    for v in VARIANTS:
        tot = np.zeros(len(days))
        for k, m in mats[v].items():
            if len(m):
                tot += m.mean(axis=0)
        curves[f"all eligible · {v}"] = pd.Series(tot, days)
    rng = np.random.default_rng(7)
    bands = {}
    for v in VARIANTS:
        sims = np.zeros((N_RANDOM, len(days)))
        for i in range(N_RANDOM):
            for k, m in mats[v].items():
                if len(m):
                    pick = rng.choice(len(m), min(K, len(m)), replace=False)
                    sims[i] += m[pick].sum(axis=0) / K
        bands[v] = pd.DataFrame(sims.T, days).cumsum()

    # summary
    def summ(name, daily, tr=None, v=None):
        out = {"strategy": name}
        for lab, s in [("full", daily), ("learn 24", daily[daily.index < TEST_START]),
                       ("test 25-26", daily[daily.index >= TEST_START])]:
            out[f"{lab} %"] = s.sum() * 100
        t = daily[daily.index >= TEST_START]
        eq = t.cumsum()
        out["test max_dd %"] = (eq - eq.cummax()).min() * 100
        out["test sharpe"] = t.mean() / t.std() * np.sqrt(245) if t.std() > 0 else np.nan
        qs = t.groupby(pd.PeriodIndex(t.index, freq="Q")).sum()
        out["test qtrs +"] = f"{int((qs > 0).sum())} / {len(qs)}"
        if tr is not None and len(tr):
            tt = tr[pd.to_datetime(tr.signal) >= TEST_START]
            out.update({"test trades": len(tt), "test avg trade %": tt.net.mean() * 100,
                        "test win": (tt.net > 0).mean()})
        if v is not None:
            b = bands[v]
            fin = (b.iloc[-1] - b[b.index < TEST_START].iloc[-1]) * 100
            out["random test median %"] = fin.median()
            out["pctile vs random"] = (fin < t.sum() * 100).mean()
        return out
    summary = [summ(f"learned · {v}", curves[f"learned · {v}"], trades[f"learned · {v}"], v)
               for v in VARIANTS]
    summary.append(summ("v1 rule · rolling · gate", curves["v1 rule · rolling · gate"],
                        trades["v1 rule · rolling · gate"], MAIN))
    summary += [summ(f"all eligible · {v} (avg pair)", curves[f"all eligible · {v}"])
                for v in VARIANTS]
    summary = pd.DataFrame(summary)

    sic = score_ic.copy()
    sic["period"] = np.where(pd.to_datetime(sic.quarter) >= TEST_START, "test", "learn")
    lift = sic.assign(lift=sic["selected_avg_%"] - sic["eligible_avg_%"]).groupby(
        ["variant", "period"]).agg(quarters=("ic", "size"), mean_ic=("ic", "mean"),
                                   ic_t=("ic", lambda s: s.mean() / s.std() * np.sqrt(len(s))
                                         if len(s) > 1 and s.std() > 0 else np.nan),
                                   lift_pct=("lift", "mean"))

    qret = pd.DataFrame({n: c.groupby(pd.PeriodIndex(c.index, freq="Q")).sum() * 100
                         for n, c in curves.items()})
    for v, b in bands.items():
        qb = b.diff().fillna(b.iloc[[0]]).groupby(pd.PeriodIndex(b.index, freq="Q")).sum() * 100
        qret[f"random 10 eligible · {v} (median)"] = qb.median(axis=1)

    plots(curves, bands, qret, feats, selected, trades, pair_curves, weights, feat_ic,
          score_ic, universe, mkt_vol, close, resid, hist, start)

    path = OUT_DIR / f"qp2_{base.AS_OF:%Y%m%d}.xlsx"
    with pd.ExcelWriter(path) as xl:
        summary.round(3).to_excel(xl, sheet_name="Summary", index=False)
        lift.round(3).to_excel(xl, sheet_name="Selection_skill")
        qret.round(3).to_excel(xl, sheet_name="Quarterly_returns")
        pd.DataFrame([{"quarter": f"{QUARTERS[k]:%Y-%m}", "variant": v,
                       "selected": ", ".join(f"{a}/{b}" for a, b in c) or "(cash)"}
                      for v, s in selected.items() for k, c in s.items()]).to_excel(
            xl, sheet_name="Selections", index=False)
        weights.round(4).to_excel(xl, sheet_name="Learned_weights", index=False)
        feat_ic.round(4).to_excel(xl, sheet_name="Feature_IC", index=False)
        score_ic.round(4).to_excel(xl, sheet_name="Score_IC", index=False)
        feats.round(4).to_excel(xl, sheet_name="Candidates", index=False)
        pd.concat([t.assign(strategy=n) for n, t in trades.items()]).round(5).to_excel(
            xl, sheet_name="Trades", index=False)
        universe.to_excel(xl, sheet_name="Universe", index=False)
        pd.DataFrame([
            ("universe", "point-in-time SET100 per half-year, H1 2023 - H2 2026"),
            ("hard-coded exclude", ", ".join(sorted(HARD_EXCLUDE))),
            ("candidates", "linked pairs (same sub-industry / parent-subsidiary / group)"),
            ("eligible", f"beta250>0 now and on >= {MIN_BETA_POS:.0%} of last year, >= 1 "
                         f"signal per lookback year, value >= {MIN_VALUE} M THB/day"),
            ("features", ", ".join(FEATURES)),
            ("learning", f"Spearman IC vs P&L of quarters <= k-2 (P&L before quarter k); "
                         f"use feature if >= {MIN_IC_QUARTERS} quarters and |t| >= {MIN_T}; "
                         "weight = mean IC; score = sum w x (pct rank - 0.5)"),
            ("selection", f"top {K}, <= {MAX_PER_STOCK} per stock, <= {MAX_PER_GROUP} per "
                          "sub-industry; no feature qualifies -> cash"),
            ("rule", "beta250 / z20, entry 2, exit 0 (rolling or anchored), max 60 days, "
                     "no stop, entries only in selected quarters, hold-through"),
            ("gate", f"market vol >= {VOL_GATE}x"),
            ("costs", "0.02% per side per leg + 3% p.a. borrow"),
            ("test period", f"from {TEST_START:%Y-%m-%d}"),
        ], columns=["item", "value"]).to_excel(xl, sheet_name="Config", index=False)

    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    print("missing on Yahoo:", [n for n in names if n not in found])
    print(universe.groupby(["quarter", "status"]).size().unstack(fill_value=0))
    print(feats.groupby("quarter").agg(linked=("pair", "size"), eligible=("eligible", "sum"),
                                       v1=("v1_eligible", "sum")).T.to_string())
    for v in list(VARIANTS) + ["v1 rule"]:
        print(f"--- {v}")
        for k, c in selected[v].items():
            print(f"  {QUARTERS[k]:%Y-%m}: " + (", ".join(f"{a}/{b}" for a, b in c) or "(cash)"))
    w = weights[weights.weight != 0]
    print(w.pivot_table(index=["variant", "feature"], columns="quarter", values="weight")
          .round(3).to_string())
    print(summary.round(2).to_string(index=False))
    print(lift.round(3).to_string())
    print(qret.round(2).to_string())
    print(f"Written: {path}")


# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------

def _quarter_lines(ax, start):
    for q in QUARTERS:
        if q >= start:
            ax.axvline(q, color="#d9d9d9", lw=0.8, ls=":", zorder=0)


def _test_line(ax):
    ax.axvline(TEST_START, color=dd.TEXT, lw=1.2, ls="--", zorder=3)


def _bar_axes(ax):
    ax.set_facecolor(dd.SURFACE)
    ax.grid(axis="y", color=dd.GRID, lw=0.8, zorder=0)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.tick_params(colors=dd.TEXT_2, labelsize=8.5, length=0)


VCOL = {"rolling · gate": dd.SERIES[0], "rolling · no gate": dd.SERIES[1],
        "anchored · gate": dd.SERIES[2], "anchored · no gate": "#6a4ce2"}


def plots(curves, bands, qret, feats, selected, trades, pair_curves, weights, feat_ic,
          score_ic, universe, mkt_vol, close, resid, hist, start):
    end = base.AS_OF
    qs_all = [f"{q:%Y-%m}" for q in QUARTERS]

    # 1. equity, one panel per variant with its random band
    fig, axes = plt.subplots(2, 2, figsize=(13, 8.4), sharex=True,
                             gridspec_kw={"hspace": 0.35, "wspace": 0.12})
    qp._title(fig, f"Learned selection: equity curves ({start:%b %Y} – Nov 2026)",
              "Cumulative net return, % of capital (10 slots). Band = 5–95% of 500 random draws "
              "of 10 eligible pairs. Dashed line = start of the test period (Jan 2025). "
              "Peach = vol gate open.", top=0.86)
    for ax, v in zip(axes.flat, VARIANTS):
        dd._style(ax, v)
        if VARIANTS[v][0]:
            qp._gate_shade(ax, mkt_vol, start, end)
        _quarter_lines(ax, start)
        b = bands[v] * 100
        ax.fill_between(b.index, b.quantile(0.05, axis=1), b.quantile(0.95, axis=1),
                        color="#dfe9f7", lw=0, label="random 10 eligible (5–95%)")
        ax.plot(b.index, b.median(axis=1), color="#84b9f3", lw=1.2, ls="--",
                label=f"random median ({b.median(axis=1).iloc[-1]:+.1f}%)")
        ae = curves[f"all eligible · {v}"].cumsum() * 100
        ax.plot(ae.index, ae, color="#9c9c9c", lw=1.2, label=f"all eligible ({ae.iloc[-1]:+.1f}%)")
        if v == MAIN:
            e1 = curves["v1 rule · rolling · gate"].cumsum() * 100
            ax.plot(e1.index, e1, color="#4d4d4d", lw=1.2, ls=":",
                    label=f"v1 rule ({e1.iloc[-1]:+.1f}%)")
        eq = curves[f"learned · {v}"].cumsum() * 100
        ax.plot(eq.index, eq, color=VCOL[v], lw=2.4, label=f"learned ({eq.iloc[-1]:+.1f}%)")
        ax.axhline(0, color="#bdbdbd", lw=0.8)
        _test_line(ax)
        ax.legend(loc="upper left", fontsize=7.5, labelcolor=dd.TEXT, frameon=True,
                  facecolor=dd.SURFACE, edgecolor="none", framealpha=0.9).set_zorder(10)
        qp._style_dates(ax)
        ax.tick_params(axis="x", labelsize=7.5)
    axes[0, 0].set_xlim(start - pd.Timedelta(days=5), end + pd.Timedelta(days=5))
    fig.savefig(OUT_DIR / "qp2_equity.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 2. quarterly returns
    fig, ax = plt.subplots(figsize=(12, 5))
    qp._title(fig, "Return per quarter (%), learned selection vs random",
              "Bars = learned selection of each variant; grey line = median of random 10 "
              "eligible (rolling · gate). Dashed = test starts.", top=0.83)
    q = qret.loc[qret.index >= pd.Period(start, "Q")]
    x = np.arange(len(q))
    for i, v in enumerate(VARIANTS):
        ax.bar(x + (i - 1.5) * 0.2, q[f"learned · {v}"], width=0.19, color=VCOL[v],
               label=f"learned · {v}", zorder=2)
    ax.plot(x, q[f"random 10 eligible · {MAIN} (median)"], color="#4d4d4d", marker="o", ms=4,
            lw=1, label="random 10 eligible, rolling · gate (median)", zorder=3)
    ax.axhline(0, color="#9c9c9c", lw=0.8)
    ti = [i for i, p in enumerate(q.index) if p.start_time >= TEST_START]
    if ti:
        ax.axvline(ti[0] - 0.5, color=dd.TEXT, lw=1.2, ls="--")
    ax.set_xticks(x, [str(p) for p in q.index])
    _bar_axes(ax)
    ax.legend(loc="upper left", frameon=False, fontsize=8, ncol=3, labelcolor=dd.TEXT)
    fig.savefig(OUT_DIR / "qp2_quarters.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 3. feature IC heatmaps (as of the last quarter, every past quarter)
    fig, axes = plt.subplots(2, 2, figsize=(13, 7.6), gridspec_kw={"hspace": 0.45, "wspace": 0.25})
    qp._title(fig, "Feature IC by quarter (Spearman rank IC vs that quarter's realised P&L)",
              "Eligible pairs only. Blue = higher feature value, better P&L. These are the "
              "inputs the walk-forward learner averages (only quarters ≤ k−2 at quarter k).",
              top=0.86)
    for ax, v in zip(axes.flat, VARIANTS):
        d = feat_ic[feat_ic.variant == v].pivot_table(index="feature", columns="quarter", values="ic")
        d = d.reindex(index=FEATURES)
        im = ax.imshow(d.values, cmap="RdBu", vmin=-0.5, vmax=0.5, aspect="auto")
        for i in range(d.shape[0]):
            for j in range(d.shape[1]):
                val = d.values[i, j]
                if np.isfinite(val):
                    ax.text(j, i, f"{val:+.2f}", ha="center", va="center", fontsize=6.5,
                            color="white" if abs(val) > 0.3 else dd.TEXT)
        ax.set_xticks(range(d.shape[1]), d.columns, rotation=60, ha="right")
        ax.set_yticks(range(d.shape[0]), d.index)
        ax.set_title(v, loc="left", fontsize=11, color=dd.TEXT, fontweight="bold")
        ax.tick_params(colors=dd.TEXT_2, labelsize=7.5, length=0)
        for s in ax.spines.values():
            s.set_visible(False)
    fig.savefig(OUT_DIR / "qp2_feature_ic.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 4. learned weights per quarter
    fig, axes = plt.subplots(2, 2, figsize=(13, 7.6), gridspec_kw={"hspace": 0.45, "wspace": 0.25})
    qp._title(fig, "Weights the learner used at each quarter start",
              "Weight = mean IC of past quarters, used only when |t| ≥ 1 over ≥ 4 quarters "
              "(blank = not used). A column with no colour = no feature qualified → cash.",
              top=0.86)
    for ax, v in zip(axes.flat, VARIANTS):
        w = weights[weights.variant == v].pivot_table(index="feature", columns="quarter",
                                                      values="weight")
        w = w.reindex(index=FEATURES, columns=qs_all)
        m = np.where(w.values == 0, np.nan, w.values)
        ax.imshow(np.ma.masked_invalid(m), cmap="RdBu", vmin=-0.3, vmax=0.3, aspect="auto")
        for i in range(m.shape[0]):
            for j in range(m.shape[1]):
                if np.isfinite(m[i, j]):
                    ax.text(j, i, f"{m[i, j]:+.2f}", ha="center", va="center", fontsize=6.5,
                            color="white" if abs(m[i, j]) > 0.18 else dd.TEXT)
        ax.set_xticks(range(len(qs_all)), qs_all, rotation=60, ha="right")
        ax.set_yticks(range(len(FEATURES)), FEATURES)
        ax.axvline(qs_all.index(f"{TEST_START:%Y-%m}") - 0.5, color=dd.TEXT, lw=1.2, ls="--")
        ax.set_title(v, loc="left", fontsize=11, color=dd.TEXT, fontweight="bold")
        ax.tick_params(colors=dd.TEXT_2, labelsize=7.5, length=0)
        for s in ax.spines.values():
            s.set_visible(False)
    fig.savefig(OUT_DIR / "qp2_weights.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 5. out-of-sample skill of the learned score
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.8))
    qp._title(fig, "Did the learned score pick better pairs? (out of sample)",
              "Left: rank IC between the score at quarter start and that quarter's P&L of eligible "
              "pairs. Right: average P&L per pair, selected 10 minus all eligible.", top=0.8)
    for i, v in enumerate(VARIANTS):
        d = score_ic[score_ic.variant == v].set_index("quarter").reindex(qs_all)
        xx = np.arange(len(qs_all))
        axes[0].bar(xx + (i - 1.5) * 0.2, d.ic, width=0.19, color=VCOL[v],
                    label=f"{v} (test mean {d.ic[d.index >= f'{TEST_START:%Y-%m}'].mean():+.2f})",
                    zorder=2)
        axes[1].bar(xx + (i - 1.5) * 0.2, d["selected_avg_%"] - d["eligible_avg_%"], width=0.19,
                    color=VCOL[v], zorder=2)
    for ax, t in zip(axes, ["score IC", "selection lift, % per pair"]):
        ax.axhline(0, color="#9c9c9c", lw=0.8)
        ax.axvline(qs_all.index(f"{TEST_START:%Y-%m}") - 0.5, color=dd.TEXT, lw=1.2, ls="--")
        ax.set_xticks(np.arange(len(qs_all)), qs_all, rotation=60, ha="right")
        ax.set_title(t, loc="left", fontsize=11, color=dd.TEXT, fontweight="bold")
        _bar_axes(ax)
    axes[0].legend(loc="upper center", bbox_to_anchor=(1.05, -0.28), ncol=4, frameon=False,
                   fontsize=8, labelcolor=dd.TEXT)
    fig.savefig(OUT_DIR / "qp2_score_ic.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 6. selection heatmap (main variant)
    col_net, col_sc, col_sel = f"net[{MAIN}]", f"score[{MAIN}]", f"sel[{MAIN}]"
    sel = feats[feats[col_sel]]
    pairs = sel.groupby("pair").size().sort_values(ascending=False).index.tolist()
    qs = [f"{q:%Y-%m}" for q in QUARTERS if q >= start]
    h = 0.3 * len(pairs) + 2.4
    fig, ax = plt.subplots(figsize=(11, h))
    qp._title(fig, f"Pairs the learner selected ({MAIN})",
              "Cell colour = net P&L of trades opened that quarter (% of gross); number = "
              "learned score. Blank = not selected.", top=1 - 1.25 / h)
    m = np.full((len(pairs), len(qs)), np.nan)
    sc = np.full_like(m, np.nan)
    for pname, qtr, net, s_ in zip(sel.pair, sel.quarter, sel[col_net], sel[col_sc]):
        i, j = pairs.index(pname), qs.index(qtr)
        m[i, j], sc[i, j] = net * 100, s_
    lim = np.nanmax(np.abs(m)) if np.isfinite(m).any() else 1
    ax.imshow(np.ma.masked_invalid(m), cmap="RdBu", vmin=-lim, vmax=lim, aspect="auto")
    for i in range(len(pairs)):
        for j in range(len(qs)):
            if np.isfinite(sc[i, j]):
                ax.text(j, i, f"{sc[i, j]:.2f}", ha="center", va="center", fontsize=6.5,
                        color="white" if abs(m[i, j]) > lim * 0.55 else dd.TEXT)
    ax.set_xticks(range(len(qs)), qs, rotation=45, ha="right")
    ax.set_yticks(range(len(pairs)), pairs)
    ax.tick_params(colors=dd.TEXT_2, labelsize=7.5, length=0)
    if f"{TEST_START:%Y-%m}" in qs:
        ax.axvline(qs.index(f"{TEST_START:%Y-%m}") - 0.5, color=dd.TEXT, lw=1.2, ls="--")
    for s in ax.spines.values():
        s.set_visible(False)
    fig.savefig(OUT_DIR / "qp2_selection.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 7. z-scores of the main variant's selected pairs
    for old in OUT_DIR.glob("qp2_zscores_*.png"):
        old.unlink()
    tm = trades[f"learned · {MAIN}"]
    per_page = 8
    for page in range(0, len(pairs), per_page):
        chunk = pairs[page:page + per_page]
        fig, axes = plt.subplots(len(chunk), 1, figsize=(11, 2.1 * len(chunk) + 1.4),
                                 sharex=True, gridspec_kw={"hspace": 0.6})
        axes = np.atleast_1d(axes)
        qp._title(fig, f"z-score spread of selected pairs, {MAIN} ({page // per_page + 1})",
                  "β250 / z20. White = quarters the pair was selected (grey = not); ▲▼ = entries, "
                  "○ = exits. Peach = vol gate open. Dashed = test starts.",
                  top=1 - 1.5 / (2.1 * len(chunk) + 1.4))
        for ax, pname in zip(axes, chunk):
            y, x = pname.split("/")
            a = fs.arrays(close, resid, mkt_vol, y, x, 250, 20)
            idx = a["index"]
            z = pd.Series([fs.z_at(a, t, a["beta"][t]) if a["beta"][t] > 0 else np.nan
                           for t in range(len(idx))], idx).loc[start:end]
            dd._style(ax, pname)
            ax.set_facecolor("#ececec")
            for k, c in selected[MAIN].items():
                if (y, x) in c:
                    ax.axvspan(QUARTERS[k], quarter_end(k), color="white", lw=0, zorder=0.1)
            qp._gate_shade(ax, mkt_vol, start, end, z=0.2)
            for lv in (2, -2):
                ax.axhline(lv, color="#9c9c9c", lw=0.8, ls="--")
            ax.axhline(0, color="#bdbdbd", lw=0.8)
            _test_line(ax)
            ax.plot(z.index, z.clip(-4.5, 4.5), color="#4d4d4d", lw=0.8, zorder=2)
            tp = tm[tm.pair == pname] if len(tm) else tm
            for side, mk, col in [("long Y", "^", dd.SERIES[0]), ("short Y", "v", dd.SERIES[1])]:
                t_ = tp[tp.side == side]
                xs = pd.to_datetime(t_.signal)
                ax.scatter(xs, z.reindex(xs).clip(-4.5, 4.5), marker=mk, s=45, color=col,
                           edgecolor="white", linewidth=1, zorder=4)
            xs = pd.to_datetime(tp.exit)
            ax.scatter(xs, z.reindex(xs).clip(-4.5, 4.5), marker="o", s=25,
                       facecolor="white", edgecolor="#4d4d4d", linewidth=1, zorder=4)
            ax.set_ylim(-4.5, 4.5)
            ax.text(0.995, 0.92, f"{len(tp)} trade{'s' if len(tp) != 1 else ''} · "
                    f"{tp.net.sum() * 100:+.1f}%", transform=ax.transAxes, ha="right", va="top",
                    fontsize=8, color=dd.TEXT_2,
                    bbox=dict(facecolor=dd.SURFACE, edgecolor="none", pad=1.2))
            qp._style_dates(ax)
        axes[-1].set_xlim(start, end + pd.Timedelta(days=5))
        fig.savefig(OUT_DIR / f"qp2_zscores_{page // per_page + 1}.png", dpi=200,
                    bbox_inches="tight", facecolor=dd.SURFACE)
        plt.close(fig)

    # 8. contribution of each selected pair (main variant)
    pc = pair_curves[f"learned · {MAIN}"]
    fig, ax = plt.subplots(figsize=(11, 5.8))
    qp._title(fig, f"Contribution of each selected pair ({MAIN})",
              "Cumulative net P&L ÷ 10 slots, % of capital. Black = portfolio. "
              "Only pairs contributing more than ±0.3% are labelled.", top=0.84)
    dd._style(ax, "")
    _quarter_lines(ax, start)
    cmap = plt.get_cmap("tab20")
    for i, (pname, s) in enumerate(sorted(pc.items(), key=lambda kv: -abs(kv[1].sum()))):
        c = s.cumsum() * 100
        big = abs(c.iloc[-1]) > 0.3
        ax.plot(c.index, c, lw=1.0 if big else 0.6, color=cmap(i % 20) if big else "#cfcfcf",
                label=f"{pname} ({c.iloc[-1]:+.1f})" if big else None)
    eq = curves[f"learned · {MAIN}"].cumsum() * 100
    ax.plot(eq.index, eq, color=dd.TEXT, lw=2.4, label=f"portfolio ({eq.iloc[-1]:+.1f})")
    ax.axhline(0, color="#bdbdbd", lw=0.8)
    _test_line(ax)
    ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1), frameon=False, fontsize=7.5,
              labelcolor=dd.TEXT)
    qp._style_dates(ax)
    fig.savefig(OUT_DIR / "qp2_pair_equity.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 9. trades (main variant, test period)
    tg = tm[pd.to_datetime(tm.signal) >= TEST_START] if len(tm) else tm
    if len(tg):
        fig, axes = plt.subplots(1, 3, figsize=(13, 4.4))
        qp._title(fig, f"Trades in the test period ({MAIN})",
                  f"{len(tg)} trades, average {tg.net.mean() * 100:+.2f}%, win rate "
                  f"{(tg.net > 0).mean():.0%}.", top=0.8)
        axes[0].hist(tg.net * 100, bins=25, color=dd.SERIES[0], edgecolor=dd.SURFACE, zorder=2)
        axes[0].axvline(0, color="#9c9c9c", lw=0.8)
        axes[0].set_title("net per trade, %", loc="left", fontsize=11, color=dd.TEXT,
                          fontweight="bold")
        axes[1].hist(tg.days, bins=20, color=dd.SERIES[2], edgecolor=dd.SURFACE, zorder=2)
        axes[1].set_title("days held", loc="left", fontsize=11, color=dd.TEXT, fontweight="bold")
        rs = tg.groupby("reason").net.agg(["size", "mean"])
        axes[2].barh(rs.index, rs["size"], color="#84b9f3", zorder=2)
        for yy, (n, mval) in enumerate(zip(rs["size"], rs["mean"])):
            axes[2].annotate(f"{int(n)} · avg {mval * 100:+.1f}%", (n, yy), xytext=(4, 0),
                             textcoords="offset points", va="center", fontsize=8.5,
                             color=dd.TEXT)
        axes[2].set_title("exit reason", loc="left", fontsize=11, color=dd.TEXT,
                          fontweight="bold")
        for ax in axes:
            _bar_axes(ax)
        fig.savefig(OUT_DIR / "qp2_trades.png", dpi=200, bbox_inches="tight",
                    facecolor=dd.SURFACE)
        plt.close(fig)

    # 10. universe funnel
    funnel = []
    for k, q in enumerate(QUARTERS):
        u = universe[universe.quarter == f"{q:%Y-%m}"]
        f = feats[feats.k == k]
        funnel.append({"quarter": f"{q:%Y-%m}", "SET100 members": len(u),
                       "tradable universe": (u.status == "in universe").sum(),
                       "linked candidates": len(f), "eligible (v2)": int(f.eligible.sum()),
                       "eligible (v1)": int(f.v1_eligible.sum())})
    funnel = pd.DataFrame(funnel)
    periods = list(hist)
    changes = [{"period": p, "in": len(set(hist[p]) - set(hist[periods[i - 1]])),
                "out": len(set(hist[periods[i - 1]]) - set(hist[p]))}
               for i, p in enumerate(periods) if i > 0]
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.8), gridspec_kw={"width_ratios": [2.4, 1]})
    qp._title(fig, "Universe and eligibility funnel",
              "Point-in-time SET100; tradable = data, history and liquidity checks, EA / BCPG / "
              "PRM removed. v2 eligibility is hygiene only; v1 also needed corr ≥ 0.3.", top=0.8)
    ax = axes[0]
    cols = ["SET100 members", "tradable universe", "linked candidates", "eligible (v2)",
            "eligible (v1)"]
    xx = np.arange(len(funnel))
    for i, c in enumerate(cols):
        ax.bar(xx + (i - 2) * 0.16, funnel[c], width=0.15,
               color=["#cfcfcf", "#9c9c9c", "#84b9f3", dd.SERIES[0], dd.SERIES[1]][i],
               label=c, zorder=2)
    ax.set_xticks(xx, funnel.quarter, rotation=45, ha="right")
    ax.legend(loc="upper left", bbox_to_anchor=(0, 1.0), frameon=False, fontsize=8, ncol=3,
              labelcolor=dd.TEXT)
    ax.set_ylim(0, funnel[cols].values.max() * 1.3)
    ax.set_title("per quarter", loc="left", fontsize=11, color=dd.TEXT, fontweight="bold")
    ax = axes[1]
    xx = np.arange(len(changes))
    ax.bar(xx - 0.18, [c["in"] for c in changes], width=0.34, color=dd.SERIES[2],
           label="added", zorder=2)
    ax.bar(xx + 0.18, [c["out"] for c in changes], width=0.34, color=dd.SERIES[1],
           label="removed", zorder=2)
    ax.set_xticks(xx, [c["period"] for c in changes], rotation=45, ha="right")
    ax.legend(loc="upper right", frameon=False, fontsize=8, labelcolor=dd.TEXT)
    ax.set_title("SET100 changes", loc="left", fontsize=11, color=dd.TEXT, fontweight="bold")
    for ax in axes:
        _bar_axes(ax)
    fig.savefig(OUT_DIR / "qp2_universe.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)


if __name__ == "__main__":
    import sys
    main(download="--offline" not in sys.argv)
