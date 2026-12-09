"""Rebuild the ChatGPT "Quarterly Adaptive" SET100 stat-arb spec on our data,
then take it apart.

Spec (from SET100_StatsArb_Quarterly_Adaptive.html, "main" = fast_reversion):

  universe   point-in-time SET100 per quarter, EA / BCPG / PRM excluded,
             502 trading days of closes and >= 99% opens before the quarter
  pairs      every pair inside the same SET sector (A = first alphabetically)
  fit        beta = cov(dlogA, dlogB) / var(dlogB) over 250 days,
             spread = logA - beta logB, mean and sd of the spread over the
             90 days before the round; beta, mean, sd frozen for the round
  screen     (1) reversion: OLS of d(spread) on spread(t-1) + const over the
             250 days before the quarter, -t >= 2.5
             (2) two 126-day validation folds before the quarter (each refit
             as above, beta > 0): net > 0 and >= 2 closed deals in each fold,
             both with next-day OPEN fills and next-day CLOSE fills
             rank by the lowest of the 4 fold Sharpes; max 10 pairs,
             max 2 pairs per stock, max 3 per sector; empty slots = cash
  trade      1.5 <= |z| < 4: enter at next close, gross 10% of quarter-start
             NAV per pair, equal money on both legs; exit |z| <= 0.5, stop
             |z| >= 4, time stop 20 days, close at quarter end
  costs      10 bp per leg per trade + 3% p.a. borrow on the short leg
             (also run with our 2 bp)

Period 2022Q3 - 27 Nov 2026 (18 quarters).  Sector map:
cointegration_output/set100_sectors_all.csv.

Outputs cointegration_output/gr_<date>.xlsx and gr_*.png.
"""

import json
import itertools
import multiprocessing as mp
import warnings
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import matplotlib.ticker as mticker

import cointegration_set100 as base
import quarterly_pipeline as qp
import basket_deepdive as dd

OUT_DIR = base.OUT_DIR
HIST = json.load(open(OUT_DIR / "set100_history.json"))
SECTOR = pd.read_csv(OUT_DIR / "set100_sectors_all.csv").set_index("symbol").sector.to_dict()
GPT_FILE = OUT_DIR / "gpt_report_data.json"
EXCLUDE = {"EA", "BCPG", "PRM"}
# "ours": our sector map, no extra exclusions.  "report": the per-period sectors
# from ChatGPT's reproduction bundle and BANPU excluded in 2026Q3, as its README says.
SETUP = {"sectors": "ours", "pairs": "sector"}   # pairs: "sector" (same SET sector) or "all"
ROSTER_SECTORS = json.load(open(OUT_DIR / "gpt_rosters.json"))
EXTRA_EXCLUDE = {"2026Q3": {"BANPU"}}


def sector_of(q, t):
    if SETUP["sectors"] == "report" and qp.period_of(q) in ROSTER_SECTORS:
        return ROSTER_SECTORS[qp.period_of(q)].get(t)
    return SECTOR.get(t)
QUARTERS = pd.date_range("2022-07-01", "2026-10-01", freq="QS")
LEARN_END = pd.Timestamp("2025-01-01")
AS_OF = pd.Timestamp("2026-11-27")

BASE_CFG = dict(fit=250, cw=90, entry=1.5, stop=4.0, target=0.5, hold=20, fold=126,
                min_trades=2, cost=0.001, borrow=0.03, band="frozen")
SLOT_GROSS, MAX_SLOTS = 0.10, 10

# ---------------------------------------------------------------------------
# data (module level so forked workers share it)
# ---------------------------------------------------------------------------
def load_prices(close, open_):
    """Set the module-level price arrays (also used by paper_trade.py with fresh data)."""
    global CLOSE, RAW_CLOSE, OPEN, RAW_OPEN, IDX, GAP, LC, C_ARR, O_ARR, L_ARR, R_ARR
    RAW_CLOSE = close.copy()
    CLOSE = close.ffill(limit=5)
    OPEN = open_.reindex(index=CLOSE.index, columns=CLOSE.columns)
    RAW_OPEN = OPEN.copy()
    OPEN = OPEN.fillna(CLOSE)
    IDX = CLOSE.index
    GAP = np.r_[1, np.diff(IDX.values).astype("timedelta64[D]").astype(int)]
    LC = np.log(CLOSE)
    C_ARR = {c: CLOSE[c].values for c in CLOSE}
    O_ARR = {c: OPEN[c].values for c in OPEN}
    L_ARR = {c: LC[c].values for c in LC}
    R_ARR = {c: np.diff(L_ARR[c], prepend=np.nan) for c in LC}


load_prices(pd.read_csv(OUT_DIR / "fsr_prices.csv", index_col=0, parse_dates=True),
            pd.read_csv(OUT_DIR / "fsr_open.csv", index_col=0, parse_dates=True))


def quarter_bounds(q):
    i0 = int(IDX.searchsorted(q))
    nxt = q + pd.offsets.QuarterBegin(startingMonth=1)
    i1 = int(IDX.searchsorted(nxt)) - 1
    i1 = min(i1, int(IDX.searchsorted(AS_OF, side="right")) - 1)
    return i0, i1


def universe(q, i0):
    mem = HIST[qp.period_of(q)]
    ok = []
    for m in sorted(set(mem)):
        if m in EXCLUDE or m not in CLOSE or (
                SETUP["sectors"] == "report" and m in EXTRA_EXCLUDE.get(f"{q.year}Q{q.quarter}", ())):
            continue
        c = RAW_CLOSE[m].values[i0 - 502:i0]
        o = RAW_OPEN[m].values[i0 - 502:i0]
        if np.isfinite(c).sum() < 500 or np.isfinite(o).mean() < 0.99:
            continue
        if not np.isfinite(C_ARR[m][i0]):
            continue
        ok.append(m)
    return ok


def sector_pairs(names, q):
    out = []
    for a, b in itertools.combinations(sorted(names), 2):
        if SETUP["pairs"] == "all" or (sector_of(q, a) is not None and sector_of(q, a) == sector_of(q, b)):
            out.append((a, b))
    return out


# ---------------------------------------------------------------------------
# one pair
# ---------------------------------------------------------------------------
def fit_return_beta(a, b, e, n):
    ra, rb = R_ARR[a][e - n:e], R_ARR[b][e - n:e]
    m = np.isfinite(ra) & np.isfinite(rb)
    if m.sum() < 0.9 * n:
        return np.nan
    ra, rb = ra[m], rb[m]
    vb = rb.var()
    return np.cov(ra, rb, bias=True)[0, 1] / vb if vb > 0 else np.nan


def band(a, b, e, cfg, t0, t1):
    """beta, spread and per-day mean/sd arrays for days t0..t1 (fit before e)."""
    if cfg["band"] == "ours":                                   # rolling beta250 log-price, z20
        la, lb = pd.Series(L_ARR[a]), pd.Series(L_ARR[b])
        lo = t0 - 300
        la, lb = la.iloc[lo:t1 + 1], lb.iloc[lo:t1 + 1]
        bet = (la.rolling(250).cov(lb) / lb.rolling(250).var()).values
        s = la.values - bet * lb.values
        # mean / sd of the spread with today's beta over the last 20 days
        mu = np.full(len(s), np.nan)
        sd = np.full(len(s), np.nan)
        LA, LB = la.values, lb.values
        for k in range(len(s)):
            if k >= 19 and np.isfinite(bet[k]):
                w = LA[k - 19:k + 1] - bet[k] * LB[k - 19:k + 1]
                mu[k], sd[k] = w.mean(), w.std(ddof=1)
        off = t0 - lo
        return (np.nanmedian(bet[off:]) if np.isfinite(bet[off:]).any() else np.nan,
                s[off:], mu[off:], sd[off:], bet[off:])
    beta = fit_return_beta(a, b, e, cfg["fit"])
    if not np.isfinite(beta):
        return np.nan, None, None, None, None
    s_full = L_ARR[a] - beta * L_ARR[b]
    s = s_full[t0:t1 + 1]
    if cfg["band"] == "frozen":
        h = s_full[e - cfg["cw"]:e]
        h = h[np.isfinite(h)]
        mu = np.full(len(s), h.mean())
        sd = np.full(len(s), h.std(ddof=1))
    else:                                                       # rolling z20 on the frozen-beta spread
        ss = pd.Series(s_full[t0 - 25:t1 + 1])
        mu = ss.rolling(20).mean().values[25:]
        sd = ss.rolling(20).std().values[25:]
    return beta, s, mu, sd, np.full(len(s), beta)


def simulate(a, b, t0, t1, s, mu, sd, bet, cfg, fill, state=None):
    """Daily P&L per unit of gross over days t0..t1, and closed deals.

    With a dict as `state` (live paper trading), day t1 is not treated as the
    quarter end unless state["quarter_end"] is true; the open position, the
    order for the next session and the last z are written into `state`.
    """
    live = state is not None and not state.get("quarter_end", False)
    ca, cb = C_ARR[a], C_ARR[b]
    fa_arr, fb_arr = (O_ARR[a], O_ARR[b]) if fill == "open" else (ca, cb)
    n = t1 - t0 + 1
    pnl = np.zeros(n)
    deals = []
    pos, pend = 0, None
    qa = qb = 0.0
    ent = 0
    net = 0.0
    cost, rate = cfg["cost"], cfg["borrow"]
    rearm = cfg.get("rearm")
    armed = True
    for k in range(n):
        t = t0 + k
        pa, pb = ca[t], cb[t]
        if not (pa == pa and pb == pb):
            continue
        if pos != 0 and k > ent:       # borrow on the previous close's short value, calendar days
            bor = rate * GAP[t] / 365 * (abs(qa * ca[t - 1]) if qa < 0 else abs(qb * cb[t - 1]))
        else:
            bor = 0.0
        if pend is not None and pend[0] == "in" and k == n - 1 and not live:
            pend = None                # no new fills on the final session
        if pend is not None:
            fa, fb = fa_arr[t], fb_arr[t]
            if pend[0] == "in":
                d = pend[1]
                if cfg.get("legs", "equal") == "beta":   # legs 1/(1+b) and b/(1+b), as the spread
                    bb = min(max(bet[k - 1] if k > 0 else bet[k], 0.2), 5.0)
                    wa, wb = 1 / (1 + bb), bb / (1 + bb)
                else:
                    wa = wb = 0.5
                if fill == "open":     # sized on the signal-day closes, filled at the open
                    qa, qb = d * wa / ca[t - 1], -d * wb / cb[t - 1]
                else:
                    qa, qb = d * wa / fa, -d * wb / fb
                g = -cost * (abs(qa * fa) + abs(qb * fb)) + qa * (pa - fa) + qb * (pb - fb)
                pos, ent, net = d, k, g
                armed = False
                pnl[k] += g
            else:
                g = qa * (fa - ca[t - 1]) + qb * (fb - cb[t - 1]) \
                    - cost * (abs(qa * fa) + abs(qb * fb)) - bor
                pnl[k] += g
                deals.append((t0 + ent, t, net + g, pend[1]))
                pos = 0
            pend = None
        elif pos != 0:
            g = qa * (pa - ca[t - 1]) + qb * (pb - cb[t - 1]) - bor
            pnl[k] += g
            net += g
        if k == n - 1 and not live:
            if pos != 0:
                g = -cost * (abs(qa * pa) + abs(qb * pb))
                pnl[k] += g
                deals.append((t0 + ent, t, net + g, "period end"))
                pos = 0
            break
        if not (sd[k] > 0) or not (bet[k] > 0):
            continue
        z = (s[k] - mu[k]) / sd[k]
        if pos == 0:
            if rearm is not None and not armed and abs(z) <= rearm:
                armed = True
            if (rearm is None or armed) and cfg["entry"] <= abs(z) < cfg["stop"]:
                pend = ("in", -1 if z > 0 else 1)
        else:
            if pos * z >= -cfg["target"]:
                pend = ("out", "target")
            elif pos * z <= -cfg["stop"]:
                pend = ("out", "stop")
            elif k - ent >= cfg["hold"] - 1:       # report: exit signal 19 days after entry
                pend = ("out", "time")
    if state is not None:
        last = n - 1
        zl = (s[last] - mu[last]) / sd[last] if sd[last] > 0 else np.nan
        state.update(pos=pos, qa=qa, qb=qb, entry_k=ent if pos else None, pend=pend, z=zl,
                     armed=armed, net_open=net if pos else 0.0)
    return pnl, deals


def sharpe(x):
    sd = x.std(ddof=1)
    return x.mean() / sd * np.sqrt(252) if sd > 0 else np.nan


def eval_pair(a, b, i0, i1, cfg):
    out = {"pair": f"{a}/{b}", "a": a, "b": b, "sector": SECTOR.get(a)}
    # reversion strength on the 250 days before the quarter
    beta0 = fit_return_beta(a, b, i0, cfg["fit"])
    out["beta"] = beta0
    # risk of the position per unit gross over the 250 days before the quarter (for inverse-vol sizing)
    if np.isfinite(beta0) and beta0 > 0:
        bb = min(max(beta0, 0.2), 5.0)
        wa, wb = ((1 / (1 + bb), bb / (1 + bb)) if cfg.get("legs", "equal") == "beta" else (0.5, 0.5))
        x = wa * R_ARR[a][i0 - 250:i0] - wb * R_ARR[b][i0 - 250:i0]
        out["pos_vol"] = np.nanstd(x)
    else:
        out["pos_vol"] = np.nan
    if np.isfinite(beta0):
        s = (L_ARR[a] - beta0 * L_ARR[b])[i0 - 250:i0]
        s = s[np.isfinite(s)]
        y, x = np.diff(s), s[:-1]
        X = np.column_stack([np.ones(len(x)), x])
        coef, res, *_ = np.linalg.lstsq(X, y, rcond=None)
        u = y - X @ coef
        se = np.sqrt(u @ u / (len(y) - 2) * np.linalg.inv(X.T @ X)[1, 1])
        out["reversion"] = -coef[1] / se
        out["half_life"] = -np.log(2) / coef[1] if coef[1] < 0 else np.nan
    else:
        out["reversion"] = np.nan
    # validation folds
    folds = []
    ok = True
    nf = cfg.get("nfolds", 2)
    for f0 in [i0 - j * cfg["fold"] for j in range(nf, 0, -1)]:
        f1 = f0 + cfg["fold"] - 1
        bt, s, mu, sd, bet = band(a, b, f0, cfg, f0, f1)
        if s is None or not bt > 0:
            ok = False
            break
        for fill in ("open", "close"):
            p, dl = simulate(a, b, f0, f1, s, mu, sd, bet, cfg, fill)
            folds.append((p.sum(), sharpe(p), len(dl)))
    if ok and len(folds) == 2 * nf:
        out["fold_pass"] = all(f[0] > 0 and f[2] >= cfg["min_trades"] for f in folds)
        out["score"] = min(f[1] for f in folds)
    else:
        out["fold_pass"], out["score"] = False, np.nan
    # trading the quarter
    bt, s, mu, sd, bet = band(a, b, i0, cfg, i0, i1)
    if s is None or not bt > 0:
        out["pnl"], out["deals"] = np.zeros(i1 - i0 + 1), []
    else:
        out["pnl"], out["deals"] = simulate(a, b, i0, i1, s, mu, sd, bet, cfg, "close")
    return out


def run_quarter(args):
    warnings.simplefilter("ignore")
    q, cfg = args
    i0, i1 = quarter_bounds(q)
    names = universe(q, i0)
    pairs = sector_pairs(names, q)
    res = [eval_pair(a, b, i0, i1, cfg) for a, b in pairs]
    for r in res:
        sa, sb = sector_of(q, r["a"]), sector_of(q, r["b"])
        r["sector"] = sa if sa == sb else "cross: " + " / ".join(sorted([str(sa), str(sb)]))
    return q, i0, i1, len(names), res


def run_config(cfg):
    ctx = mp.get_context("fork")
    with ProcessPoolExecutor(max_workers=4, mp_context=ctx) as pool:
        out = list(pool.map(run_quarter, [(q, cfg) for q in QUARTERS]))
    return out


# ---------------------------------------------------------------------------
# portfolios
# ---------------------------------------------------------------------------
def select(res, min_stat=2.5, use_fold=True, max_stock=2, max_sector=3, rank="score"):
    cand = [r for r in res
            if (min_stat is None or (np.isfinite(r["reversion"]) and r["reversion"] >= min_stat))
            and (not use_fold or r["fold_pass"])]
    key = (lambda r: (-r["score"], r["pair"])) if rank == "score" else (lambda r: (-r["reversion"], r["pair"]))
    cand.sort(key=key)
    chosen, ns, nsec = [], {}, {}
    for r in cand:
        if len(chosen) >= MAX_SLOTS:
            break
        if ns.get(r["a"], 0) >= max_stock or ns.get(r["b"], 0) >= max_stock:
            continue
        if nsec.get(r["sector"], 0) >= max_sector:
            continue
        chosen.append(r)
        for s in (r["a"], r["b"]):
            ns[s] = ns.get(s, 0) + 1
        nsec[r["sector"]] = nsec.get(r["sector"], 0) + 1
    return chosen


def portfolio(run, picker, gross=SLOT_GROSS, sizing="equal", cap=2.0):
    """Daily NAV returns over all quarters for a selection rule."""
    rets, counts, names, qret = [], [], [], []
    for q, i0, i1, _, res in run:
        ch = picker(res)
        g = gross(len(ch), len(res)) if callable(gross) else gross
        pnl = np.zeros(i1 - i0 + 1)
        if sizing == "invvol" and ch:
            # same total gross as equal slots; each pair scaled by median risk / its own risk
            ref = np.nanmedian([r["pos_vol"] for r in res])
            wts = [min(ref / r["pos_vol"], cap) if r["pos_vol"] > 0 else 1.0 for r in ch]
        else:
            wts = [1.0] * len(ch)
        for r, wt in zip(ch, wts):
            pnl += g * wt * r["pnl"]
        nav = 1 + np.concatenate([[0], np.cumsum(pnl)])
        rets.append(pd.Series(pnl / nav[:-1], IDX[i0:i1 + 1]))
        counts.append(len(ch))
        names.append(", ".join(r["pair"] for r in ch))
        qret.append(nav[-1] - 1)
    r = pd.concat(rets)
    return r, counts, names, qret


def stats(r):
    nav = (1 + r).cumprod()
    dd_ = (nav / nav.cummax() - 1).min()
    out = {"net": nav.iloc[-1] - 1, "sharpe": sharpe(r.values), "max_dd": dd_}
    for nm, m in (("2022-24", r.index < LEARN_END), ("2025-26", r.index >= LEARN_END)):
        x = r[m]
        out[f"net_{nm}"] = (1 + x).prod() - 1
        out[f"sharpe_{nm}"] = sharpe(x.values)
    return out


# ---------------------------------------------------------------------------
def main():
    gpt = json.load(open(GPT_FILE))
    runs = {}
    specs = {"gpt spec (10 bp)": BASE_CFG,
             "gpt spec (our 2 bp)": {**BASE_CFG, "cost": 0.0002},
             "band: rolling z20": {**BASE_CFG, "band": "rolling"},
             "band: ours (beta250 log-price, z20, entry 2, exit 0, 60d)":
                 {**BASE_CFG, "band": "ours", "entry": 2.0, "target": 0.0, "hold": 60, "stop": 99.0}}
    for name, cfg in specs.items():
        print("running", name)
        runs[name] = run_config(cfg)

    # neighbourhood grid of the execution (selection thresholds applied afterwards)
    grid_runs = {}
    for cw in (60, 75, 90, 105, 120):
        for en in (1.25, 1.5, 1.75, 2.0):
            key = (cw, en)
            if key == (90, 1.5):
                grid_runs[key] = runs["gpt spec (10 bp)"]
                continue
            print("grid", key)
            grid_runs[key] = run_config({**BASE_CFG, "cw": cw, "entry": en})

    main_run = runs["gpt spec (10 bp)"]
    rows, curves, quarterly = [], {}, []

    def add(name, run, picker, gross=SLOT_GROSS, keep=True):
        r, counts, names, qret = portfolio(run, picker, gross)
        st = stats(r)
        rows.append({"portfolio": name, **st, "pairs_per_q_min": min(counts),
                     "pairs_per_q_max": max(counts), "cash_quarters": sum(c == 0 for c in counts),
                     "deals": sum(len(x["deals"]) for _, _, _, _, res in run for x in picker(res))})
        if keep:
            curves[name] = r
            for q, c, n, qr in zip(QUARTERS, counts, names, qret):
                quarterly.append({"portfolio": name, "quarter": f"{q.year}Q{q.quarter}",
                                  "pairs": c, "return": qr, "names": n})
        return st

    add("gpt spec · main (max 2 per stock)", main_run, lambda res: select(res))
    add("gpt spec · unique stocks", main_run, lambda res: select(res, max_stock=1))
    add("gpt spec · reversion >= 3.0", main_run, lambda res: select(res, min_stat=3.0))
    add("no reversion screen", main_run, lambda res: select(res, min_stat=None), keep=False)
    add("no fold screen (rank by reversion)", main_run,
        lambda res: select(res, use_fold=False, rank="reversion"), keep=False)
    add("no screens: all sector pairs (60% gross spread evenly)", main_run, lambda res: res,
        gross=lambda n, m: 0.6 / max(n, 1), keep=False)
    add("gpt spec · our 2 bp cost", runs["gpt spec (our 2 bp)"], lambda res: select(res), keep=False)
    add("band: rolling z20 instead of frozen 90d", runs["band: rolling z20"], lambda res: select(res),
        keep=False)
    add("band: our rule (beta250 log-price, z20, 2/0/60d)",
        runs["band: ours (beta250 log-price, z20, entry 2, exit 0, 60d)"], lambda res: select(res),
        keep=False)
    abl = pd.DataFrame(rows)

    # placebo: random pairs, same number as the main spec each quarter
    rng = np.random.default_rng(7)
    main_counts = [len(select(res)) for _, _, _, _, res in main_run]
    plac = []
    for _ in range(300):
        picks = iter(main_counts)
        r, *_ = portfolio(main_run, lambda res: [res[i] for i in
                                                  rng.choice(len(res), min(next(picks), len(res)),
                                                             replace=False)])
        plac.append(stats(r))
    plac = pd.DataFrame(plac)

    # neighbourhood
    nb = []
    for (cw, en), run in grid_runs.items():
        for th in (2.0, 2.5, 3.0):
            r, counts, *_ = portfolio(run, lambda res: select(res, min_stat=th))
            nb.append({"center_window": cw, "entry": en, "min_reversion": th, **stats(r),
                       "deals": sum(len(x["deals"]) for _, _, _, _, res in run
                                    for x in select(res, min_stat=th))})
    nb = pd.DataFrame(nb)
    best = nb.sort_values("sharpe_2022-24", ascending=False).iloc[0]
    rc = nb["sharpe_2022-24"].corr(nb["sharpe_2025-26"], method="spearman")

    # compare pair lists with the report
    gm = gpt["models"]["main"]
    cmp_rows = []
    for k, (q, i0, i1, nelig, res) in enumerate(main_run):
        ours = {r["pair"] for r in select(res)}
        rd = gm["rounds"][k]
        theirs = {"/".join(p["a"]) + "/" + "/".join(p["b"]) for p in rd["selection"]}
        cmp_rows.append({"quarter": f"{q.year}Q{q.quarter}", "our_eligible": nelig,
                         "their_eligible": rd["eligible"], "our_pairs_examined": len(res),
                         "their_examined": rd["examined"],
                         "our_qualified": sum(1 for r in res if r["fold_pass"] and r["reversion"] >= 2.5),
                         "their_qualified": rd["qualified"], "ours": ", ".join(sorted(ours)),
                         "theirs": ", ".join(sorted(theirs)), "overlap": len(ours & theirs),
                         "our_return": portfolio([main_run[k]], lambda res: select(res))[3][0],
                         "their_return": gm["quarterReturns"][k]})
    cmp_ = pd.DataFrame(cmp_rows)

    # per-deal table for the main spec
    deals = []
    for q, i0, i1, _, res in main_run:
        for r in select(res):
            for e, x, net, why in r["deals"]:
                deals.append({"quarter": f"{q.year}Q{q.quarter}", "pair": r["pair"], "sector": r["sector"],
                              "entry": IDX[e], "exit": IDX[x], "days": x - e, "net_on_gross": net,
                              "reason": why, "reversion": r["reversion"], "score": r["score"]})
    deals = pd.DataFrame(deals)

    plots(curves, gpt, abl, plac, nb, cmp_)
    path = OUT_DIR / f"gr_{base.AS_OF:%Y%m%d}.xlsx"
    with pd.ExcelWriter(path) as xl:
        abl.round(4).to_excel(xl, sheet_name="Ablation", index=False)
        plac.describe().round(4).to_excel(xl, sheet_name="Random_pairs")
        nb.round(4).to_excel(xl, sheet_name="Neighbourhood", index=False)
        cmp_.round(4).to_excel(xl, sheet_name="Vs_report", index=False)
        pd.DataFrame(quarterly).round(4).to_excel(xl, sheet_name="Quarterly", index=False)
        deals.round(5).to_excel(xl, sheet_name="Deals", index=False)
        pd.DataFrame({"item": list(BASE_CFG) + ["slot gross", "max slots", "max per stock", "max per sector",
                                                "period", "learning / test split"],
                      "value": [str(v) for v in BASE_CFG.values()] +
                               [SLOT_GROSS, MAX_SLOTS, 2, 3, "2022-07-01 to 2026-11-27",
                                "2022Q3-2024Q4 / 2025Q1-2026Q4"]}) \
            .to_excel(xl, sheet_name="Config", index=False)
    pd.set_option("display.width", 250)
    pd.set_option("display.max_colwidth", 60)
    print(abl.round(3).to_string(index=False))
    print("random pairs:", plac[["net", "sharpe", "sharpe_2022-24", "sharpe_2025-26"]].quantile([.05, .5, .95]).round(3).to_string())
    print(nb.pivot_table(index="center_window", columns=["min_reversion", "entry"], values="sharpe").round(2).to_string())
    print(f"best on 2022-24: {best[['center_window','entry','min_reversion','sharpe_2022-24','sharpe_2025-26']].to_dict()}  rank corr={rc:.2f}")
    print(cmp_.drop(columns=["ours", "theirs"]).round(3).to_string(index=False))
    print(f"Written: {path}")


def plots(curves, gpt, abl, plac, nb, cmp_):
    # 1. equity: our rebuild vs the report
    fig, ax = plt.subplots(figsize=(12, 5.2))
    qp._title(fig, "Same spec, our data: does the ChatGPT result reproduce?",
              "NAV growth, % (10% gross per pair, cash otherwise, 10 bp per leg + 3% borrow). "
              "Dashed = numbers from the ChatGPT report.", top=0.86)
    dd._style(ax, "")
    gd = pd.to_datetime(gpt["dates"])
    cols = [dd.SERIES[0], "#7aa8e6", dd.SERIES[2]]
    for (n, r), c in zip(curves.items(), cols):
        ax.plot(r.index, ((1 + r).cumprod() - 1) * 100, color=c, lw=1.7, label=f"rebuilt · {n}")
    for k, c in (("main", dd.SERIES[0]), ("unique", "#7aa8e6")):
        ax.plot(gd, (np.array(gpt["models"][k]["full"]) - 1) * 100, color=c, lw=1.1, ls="--",
                label=f"report · {k}")
    ax.plot(gd, (np.array(gpt["models"]["prior"]["full"]) - 1) * 100, color="#9c9c9c", lw=1.1, ls="--",
            label="report · prior selection")
    ax.axvspan(LEARN_END, AS_OF, color=dd.OOS_FILL, zorder=0)
    ax.axhline(0, color="#9c9c9c", lw=0.8)
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 7]))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %y"))
    ax.set_ylabel("NAV growth, %", color=dd.TEXT_2, fontsize=8.5)
    ax.legend(loc="upper left", frameon=False, fontsize=8, labelcolor=dd.TEXT, ncol=2)
    fig.savefig(OUT_DIR / "gr_equity.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 2. ablation + random placebo
    fig, ax = plt.subplots(figsize=(12, 5.6))
    qp._title(fig, "What makes the spec work? Take one piece out at a time",
              "Sharpe of daily NAV returns (incl. cash days), rebuilt on our data. Grey band = "
              "5-95% of 300 portfolios of RANDOM sector pairs, same count per quarter.", top=0.86)
    dd._style(ax, "")
    ax.yaxis.set_major_locator(mticker.AutoLocator())
    ax.yaxis.set_major_formatter(mticker.ScalarFormatter())
    d = abl.iloc[::-1]
    yy = np.arange(len(d))
    lo, hi = plac.sharpe.quantile([0.05, 0.95])
    ax.axvspan(lo, hi, color="#e9e9e9", zorder=0)
    ax.barh(yy + 0.27, d["sharpe"], 0.26, color=dd.TEXT, label="full period", zorder=2)
    ax.barh(yy, d["sharpe_2022-24"], 0.26, color=dd.SERIES[0], label="2022-24", zorder=2)
    ax.barh(yy - 0.27, d["sharpe_2025-26"], 0.26, color=dd.SERIES[1], label="2025-26", zorder=2)
    ax.set_yticks(yy, d.portfolio, fontsize=8.5)
    ax.axvline(0, color="#9c9c9c", lw=0.8)
    ax.xaxis.set_major_locator(mticker.AutoLocator())
    ax.xaxis.set_major_formatter(mticker.ScalarFormatter())
    ax.grid(axis="x", color=dd.GRID, lw=0.8)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("Sharpe", color=dd.TEXT_2, fontsize=8.5)
    ax.legend(loc="lower right", frameon=False, fontsize=8, labelcolor=dd.TEXT)
    fig.savefig(OUT_DIR / "gr_ablation.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 3. neighbourhood heatmaps
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.6), gridspec_kw={"wspace": 0.3})
    qp._title(fig, "How fragile is the chosen setting?",
              "Sharpe (full period) for z-band window x entry |z|, at three reversion cut-offs. "
              "Box = the ChatGPT spec (90 days, 1.5, 2.5).", top=0.8)
    for ax, th in zip(axes, (2.0, 2.5, 3.0)):
        m = nb[nb.min_reversion == th].pivot_table(index="center_window", columns="entry", values="sharpe")
        ax.imshow(m.values, cmap="RdBu", vmin=-1.5, vmax=1.5, aspect="auto")
        for i in range(m.shape[0]):
            for j in range(m.shape[1]):
                v = m.values[i, j]
                ax.text(j, i, f"{v:+.2f}", ha="center", va="center", fontsize=8.5,
                        color="white" if abs(v) > 0.9 else dd.TEXT)
        ax.set_xticks(range(m.shape[1]), [f"{c}" for c in m.columns])
        ax.set_yticks(range(m.shape[0]), [f"{c}d" for c in m.index])
        ax.set_xlabel("entry |z|", color=dd.TEXT_2, fontsize=8.5)
        ax.set_title(f"reversion score >= {th}", loc="left", fontsize=10, color=dd.TEXT, fontweight="bold")
        ax.tick_params(colors=dd.TEXT_2, labelsize=8, length=0)
        for s in ax.spines.values():
            s.set_visible(False)
        if th == 2.5:
            i, j = list(m.index).index(90), list(m.columns).index(1.5)
            ax.add_patch(plt.Rectangle((j - 0.5, i - 0.5), 1, 1, fill=False, ec=dd.TEXT, lw=2))
    axes[0].set_ylabel("z-band window", color=dd.TEXT_2, fontsize=8.5)
    fig.savefig(OUT_DIR / "gr_neighbourhood.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 4. quarter by quarter vs the report
    fig, ax = plt.subplots(figsize=(12, 4.6))
    qp._title(fig, "Quarter returns: rebuilt vs report (main spec)",
              "Bars = quarter NAV return. Numbers = pairs in common between the two lists / "
              "pairs we picked.", top=0.84)
    dd._style(ax, "")
    xx = np.arange(len(cmp_))
    ax.bar(xx - 0.2, cmp_.our_return * 100, 0.38, color=dd.SERIES[0], label="rebuilt", zorder=2)
    ax.bar(xx + 0.2, cmp_.their_return * 100, 0.38, color="#9c9c9c", label="report", zorder=2)
    for xi, o, n in zip(xx, cmp_.overlap, cmp_.ours.str.count("/")):
        ax.text(xi, ax.get_ylim()[0] if False else 0, "", fontsize=7)
    top = max((cmp_.our_return * 100).max(), (cmp_.their_return * 100).max())
    for xi, o, n in zip(xx, cmp_.overlap, cmp_.ours.apply(lambda s: len([p for p in s.split(", ") if p]))):
        ax.text(xi, top * 1.08, f"{o}/{n}", ha="center", fontsize=7.5, color=dd.TEXT_2)
    ax.set_xticks(xx, cmp_.quarter, fontsize=7.5, rotation=45)
    ax.axhline(0, color="#9c9c9c", lw=0.8)
    ax.yaxis.set_major_locator(mticker.AutoLocator())
    ax.yaxis.set_major_formatter(mticker.ScalarFormatter())
    ax.set_ylabel("quarter return, %", color=dd.TEXT_2, fontsize=8.5)
    ax.legend(loc="lower left", frameon=False, fontsize=8, labelcolor=dd.TEXT)
    fig.savefig(OUT_DIR / "gr_quarters.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)


if __name__ == "__main__":
    main()
