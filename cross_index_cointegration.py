"""Cointegration between SET50/SET100 stocks and stocks outside SET100.

Inside  = SET100 for 1 Jul - 31 Dec 2026 (``set100_history.json``), with the
          SET50 members of the same half-year flagged.
Outside = listed SET / mai stocks that are not in that SET100: the
          hand-built sub-industry list of ``expand_universe`` plus
          ``EXTRA_OUTSIDE`` (tickers Yahoo does not know drop out), with
          average traded value >= ``MIN_VALUE`` million THB a day over the
          last year.

Prices are Yahoo adjusted closes (log).  Windows end on the last trading day
in the data (``AS_OF``):

* formation  : 3 years before AS_OF to 1 year before AS_OF (2 years)
* validation : the last year (out of sample)
* recent     : the last 2 years (overlaps formation by one year)

Pairs (every inside x outside combination), same tests as
``cointegration_set100``: Engle-Granger both orderings + Johansen trace +
half-life 2-60 days in formation; ADF on the validation spread built with
the formation hedge ratio; Engle-Granger again on the recent window.

Baskets, Johansen trace on log prices (batched, ``basket_cointegration``):

* 3 stocks, 1 inside vs 2 outside or 2 inside vs 1 outside, every
  combination; the cointegrating vector must put the inside stocks on one
  side and the outside stocks on the other.
* 4 stocks, 2 inside vs 2 outside, only within one sub-industry group of
  ``expand_universe.GROUPS`` (all 4-stock combinations would be ~10^8).

Multiple testing: tens of thousands of pairs and millions of baskets are
tested, so some pass by chance.  Every screen is run a second time with
each outside stock's price path *reversed in time* (same volatility and
trend size, but no real co-movement with the inside stock).  The number
passing on reversed data estimates how many passes are luck; a pass on real
data with no fundamental link should be read with that number in mind.

Short selling outside SET100 depends on the SBL eligible list and lender
supply; this screen does not check it.

Run:  python cross_index_cointegration.py            (downloads, then tests)
      python cross_index_cointegration.py --offline  (reuse cached prices)

Writes cointegration_output/xi_<date>.xlsx and xi_*.png.
"""

import os
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_v, "1")   # one BLAS thread per worker process

import argparse
import itertools
import json
import time
import warnings
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
from statsmodels.tsa.coint_tables import c_sjt

import basket_cointegration as bk
import cointegration_set100 as base
import expand_universe as ex

warnings.simplefilter("ignore")

OUT_DIR = base.OUT_DIR
PRICE_FILE = OUT_DIR / "xi_adjclose.csv"
VALUE_FILE = OUT_DIR / "xi_value_1y.csv"
DOWNLOAD_START = "2023-10-01"
MIN_VALUE = 2.0               # million THB a day, outside stock, last year
MAX_DAILY_MOVE = 0.32         # SET daily limit is +-30%: larger = bad data
ALPHA = base.ALPHA
HALF_LIFE_RANGE = base.HALF_LIFE_RANGE
MIN_LEG_SHARE = bk.MIN_LEG_SHARE
STATIONARY_P = 0.10           # a leg whose own price has ADF p below this
                              # is range-bound and makes any spread look
                              # mean-reverting

SET50_2026H2 = set("""
ADVANC AOT AWC BANPU BBL BCP BDMS BEM BH BJC CCET COM7 CPALL CPF CPN CRC
DELTA EGCO GPSC GULF HMPRO IVL KBANK KKP KTB KTC LH MINT MRDIYT MTC OR OSP
PTT PTTEP PTTGC RATCH SCB SCC SCGP TCAP TFG THAI TIDLOR TISCO TLI TOP TRUE
TTB TU WHA
""".split())

# More SET / mai names beyond the sub-industry list (general knowledge).
EXTRA_OUTSIDE = """
AIT ILM HUMAN FORTH SPA BLC NSL TFMAMA III SABINA ITEL INSET KUN JMART
SISB SJWD JAS BAY SINGER TQM KEX CPAXT BTG AJ PM TPCS SITHAI PTL SMPC
TOG UAC AGE TCC ICC SAMART SAMTEL MFEC GFPT TKS PRG KCG NRF CPW SPI
SCN GPI JCK BRI ESTAR AIMIRT TTCL ETC SKE BEYOND DMT TFG THCOM WHAUP
AMA PATO SNC KISS SAPPE PLUS VRANDA XPG RBF TACC PJW GULF CENTEL
""".split()

# Pairs with a business link are more believable than a pure statistical
# pass; sub-industry and group links come from expand_universe.
GROUP_OF_STOCK = {}
for _g, _m in ex.GROUPS.items():
    for _s in _m.split():
        GROUP_OF_STOCK.setdefault(_s, []).append(_g)


# ---------------------------------------------------------------------------
# Universe and data
# ---------------------------------------------------------------------------

def inside_universe():
    hist = json.loads((OUT_DIR / "set100_history.json").read_text())
    return sorted(hist["2026H2"])


def outside_candidates(inside):
    names = set(ex.universe()) | set(EXTRA_OUTSIDE)
    return sorted(names - set(inside))


def download(symbols):
    import yfinance as yf
    adj, value = [], []
    for i in range(0, len(symbols), 60):
        chunk = [s + ".BK" for s in symbols[i:i + 60]]
        d = yf.download(chunk, start=DOWNLOAD_START, auto_adjust=False,
                        progress=False, threads=False, group_by="column")
        adj.append(d["Adj Close"])
        last_year = d.index >= d.index.max() - pd.Timedelta(days=365)
        value.append((d["Close"] * d["Volume"])[last_year].mean() / 1e6)
    close = pd.concat(adj, axis=1)
    close.columns = [c.removesuffix(".BK") for c in close.columns]
    close.index = pd.to_datetime(close.index).tz_localize(None).normalize()
    close = close.loc[:, close.notna().any()]
    value = pd.concat(value)
    value.index = [c.removesuffix(".BK") for c in value.index]
    close.to_csv(PRICE_FILE)
    value.rename("avg_value_mthb").to_csv(VALUE_FILE)
    return close, value


def load(offline, symbols):
    if offline:
        close = pd.read_csv(PRICE_FILE, index_col=0, parse_dates=True)
        value = pd.read_csv(VALUE_FILE, index_col=0)["avg_value_mthb"]
        return close, value
    return download(symbols)


def make_windows(close):
    as_of = close.index[close.notna().sum(axis=1) > 0.5 * close.shape[1]].max()
    one, three = pd.DateOffset(years=1), pd.DateOffset(years=3)
    return as_of, {
        "formation": (as_of - three + pd.Timedelta(days=1), as_of - one),
        "validation": (as_of - one + pd.Timedelta(days=1), as_of),
        "recent": (as_of - pd.DateOffset(years=2) + pd.Timedelta(days=1), as_of),
    }


def stock_table(close, value, inside, outside, windows):
    span = close.loc[windows["formation"][0]:windows["validation"][1]]
    ret = span.pct_change(fill_method=None)
    rows = []
    for s in inside + outside:
        if s not in close:
            rows.append({"symbol": s, "status": "no Yahoo data"})
            continue
        cov = {n: span.loc[a:b, s].notna().mean() for n, (a, b) in windows.items()}
        p = span[s].dropna()
        rows.append({
            "symbol": s,
            "side": "inside" if s in inside else "outside",
            "set50": s in SET50_2026H2,
            "groups": ", ".join(GROUP_OF_STOCK.get(s, [])),
            "avg_value_mthb": value.get(s, np.nan),
            "max_abs_daily_return": ret[s].abs().max(),
            "max_drawdown": (p / p.cummax() - 1).min() if len(p) else np.nan,
            **{f"coverage_{n}": c for n, c in cov.items()},
        })
    t = pd.DataFrame(rows)
    for n in ("formation", "validation"):
        a, b = windows[n]
        t[f"adf_p_{n}"] = [own_adf(close, s, a, b) for s in t.symbol]
    if "status" not in t:
        t["status"] = ""
    full = t[[f"coverage_{n}" for n in windows]].min(axis=1) >= base.MIN_COVERAGE
    t["status"] = np.select(
        [t["status"].eq("no Yahoo data"),
         ~full,
         t.max_abs_daily_return > MAX_DAILY_MOVE,
         (t.side == "outside") & ~(t.avg_value_mthb >= MIN_VALUE),
         t.symbol.isin(base.EXCLUDE)],
        ["no Yahoo data", "short history", "daily move > 32% (data)",
         f"illiquid < {MIN_VALUE:g}M THB/day", "excluded by hand"],
        "tested")
    return t


def own_adf(close, s, a, b):
    """ADF p-value of one stock's own log price: low = range-bound alone."""
    if s not in close:
        return np.nan
    p = np.log(close.loc[a:b, s].dropna())
    if len(p) <= 100 or p.nunique() < 10:     # suspended / no trading
        return np.nan
    return bk.exact_adf(p.to_numpy())


def flag_results(pairs, baskets, stocks):
    """Business link / range-bound leg / liquidity flags on both result sets."""
    info = stocks.set_index("symbol")
    range_bound = set(info.index[info.adf_p_formation < STATIONARY_P])
    pairs["range_bound_leg"] = (pairs.inside.isin(range_bound)
                                | pairs.outside.isin(range_bound))
    pairs["negative_beta"] = pairs.beta < 0
    pairs["clean"] = (pairs.pass_all & ~pairs.range_bound_leg
                      & ~pairs.negative_beta)
    if len(baskets):
        legs = baskets.stocks.str.split()
        baskets["range_bound_leg"] = [bool(set(l) & range_bound) for l in legs]
        baskets["linked"] = [bool(set.intersection(
            *[set(GROUP_OF_STOCK.get(s, [])) for s in l])) for l in legs]
        baskets["min_value_mthb"] = [min(info.avg_value_mthb.get(s, np.nan)
                                         for s in l) for l in legs]
        baskets["clean"] = baskets.stable & ~baskets.range_bound_leg
    return pairs, baskets


def frames_for(close, windows, stocks):
    out = {}
    for n, (a, b) in windows.items():
        out[n] = np.log(close.loc[a:b, stocks]).dropna()
    return out


def reverse_outside(close, outside, windows):
    """Each outside stock's path played backwards over the test span."""
    rev = close.loc[windows["formation"][0]:windows["validation"][1]].copy()
    for s in outside:
        rev[s] = rev[s].to_numpy()[::-1]
    return rev


# ---------------------------------------------------------------------------
# Pairs
# ---------------------------------------------------------------------------

def run_pairs(frames, inside, outside, workers=None):
    to_dict = lambda f: {c: f[c].to_numpy() for c in f.columns}
    form, valid, recent = (to_dict(frames[n]) for n in
                           ("formation", "validation", "recent"))
    jobs = [(a, b, form, valid, recent) for a in inside for b in outside]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(base.test_pair, jobs, chunksize=100))
    r = pd.DataFrame(rows).rename(columns={"stock_a": "inside",
                                           "stock_b": "outside"})
    lo, hi = HALF_LIFE_RANGE
    r["pass_insample"] = ((r.eg_p_max < ALPHA) & r.johansen_pass
                          & r.half_life_days.between(lo, hi))
    r["pass_oos"] = r.oos_adf_p < ALPHA
    r["recent_pass"] = r.recent_eg_p_min < ALPHA
    r["robust"] = r.pass_insample & r.pass_oos
    r["pass_all"] = r.robust & r.recent_pass
    return r


def annotate_pairs(r, stocks, link_map):
    r["inside_set50"] = r.inside.isin(SET50_2026H2)
    r["outside_value_mthb"] = r.outside.map(stocks.set_index("symbol").avg_value_mthb)
    r["inside_value_mthb"] = r.inside.map(stocks.set_index("symbol").avg_value_mthb)
    r["link"] = [link_map.get(tuple(sorted((a, b))), "")
                 for a, b in zip(r.inside, r.outside)]
    # beta on log prices: 1% move in the independent leg -> beta% in the
    # dependent leg, so value hedge = beta x value of the dependent leg.
    r["independent"] = np.where(r.dependent == r.inside, r.outside, r.inside)
    return r.sort_values(["pass_all", "robust", "pass_insample", "oos_adf_p"],
                         ascending=[False, False, False, True])


# ---------------------------------------------------------------------------
# Baskets
# ---------------------------------------------------------------------------

def basket_combos(n_in, n_out, k, groups=None):
    """Index arrays (inside indices first, then outside indices + n_in)."""
    if k == 3:
        a = np.array([(i, n_in + j, n_in + l) for i in range(n_in)
                      for j, l in itertools.combinations(range(n_out), 2)])
        b = np.array([(i, l, n_in + j) for i, l in
                      itertools.combinations(range(n_in), 2)
                      for j in range(n_out)])
        return np.vstack([a, b]).astype(np.int32)
    out = set()
    for gin, gout in groups:
        for p in itertools.combinations(sorted(gin), 2):
            for q in itertools.combinations(sorted(gout), 2):
                out.add(p + tuple(n_in + x for x in q))
    return np.array(sorted(out), dtype=np.int32).reshape(-1, 4)


def screen_baskets(frames, n_in, idx):
    """In-sample filters, then OOS ADF and recent Johansen.  idx (B, k)."""
    k = idx.shape[1]
    moms = {n: bk.Moments(f.values) for n, f in frames.items()}
    crit = c_sjt(k, 0)[1]
    keep = []
    for s in range(0, len(idx), bk.CHUNK):
        ii = idx[s:s + bk.CHUNK]
        trace, vec = bk.johansen_batch(moms["formation"], ii)
        ok = trace > crit
        ii, trace, w = ii[ok], trace[ok], bk.normalise(vec[ok])
        inside_leg = ii < n_in
        sign = np.sign(w)
        # inside legs share one sign, outside legs the other
        s_in = np.where(inside_leg, sign, 0).sum(axis=1)
        s_out = np.where(~inside_leg, sign, 0).sum(axis=1)
        cross = ((np.abs(s_in) == inside_leg.sum(axis=1))
                 & (np.abs(s_out) == (~inside_leg).sum(axis=1))
                 & (np.sign(s_in) == -np.sign(s_out)))
        share = np.abs(w) / np.abs(w).sum(axis=1, keepdims=True)
        ok = cross & (share.min(axis=1) >= MIN_LEG_SHARE)
        ii, trace, w = ii[ok], trace[ok], w[ok]
        hl = bk.half_life_batch(moms["formation"], ii, w)
        ok = (hl >= HALF_LIFE_RANGE[0]) & (hl <= HALF_LIFE_RANGE[1])
        keep.append((ii[ok], trace[ok], w[ok], hl[ok]))
    ii = np.concatenate([x[0] for x in keep])
    trace = np.concatenate([x[1] for x in keep])
    w = np.concatenate([x[2] for x in keep])
    hl = np.concatenate([x[3] for x in keep])
    val = bk.validate(k, ii, w, frames, moms) if len(ii) else None
    return ii, trace, w, hl, val


def describe_baskets(names, k, ii, trace, w, hl, val, n_in):
    if not len(ii):
        return pd.DataFrame()
    sym = np.array(names)[ii]
    out = pd.DataFrame({
        "k": k,
        "inside": [" + ".join(f"{s}({abs(x):.2f})" for s, x, j in zip(r, ww, jj)
                              if j < n_in) for r, ww, jj in zip(sym, w, ii)],
        "outside": [" + ".join(f"{s}({abs(x):.2f})" for s, x, j in zip(r, ww, jj)
                               if j >= n_in) for r, ww, jj in zip(sym, w, ii)],
        "inside_side": np.where((w * (ii < n_in)).sum(axis=1) > 0,
                                "long inside / short outside",
                                "short inside / long outside"),
        "johansen_trace": trace,
        "half_life_days": hl,
        "oos_adf_p": val["oos_p"],
        "oos_zscore_last": val["oos_z"],
        "recent_trace": val["recent_trace"],
        "recent_pass": val["recent_pass"],
        "weight_cos": val["weight_cos"],
        "hl_recent": val["hl_recent"],
        "z_recent": val["z_recent"],
        "weights_recent": [" ".join(f"{s}:{x:.2f}" for s, x in zip(r, ww))
                           for r, ww in zip(sym, val["w_recent"])],
        "stocks": [" ".join(r) for r in sym],
        "any_set50": [any(s in SET50_2026H2 for s in r) for r in sym],
        "groups": [" | ".join(sorted({g for s in r
                                      for g in GROUP_OF_STOCK.get(s, ["?"])}))
                   for r in sym],
    })
    out["weights"] = [" ".join(f"{s}:{x:.3f}" for s, x in zip(r, ww))
                      for r, ww in zip(sym, w)]
    out["pass_oos"] = out.oos_adf_p < ALPHA
    out["pass_all"] = out.pass_oos & out.recent_pass
    # Same as the SET100 basket shortlist: weights stable between windows,
    # still fast in the recent window.
    out["stable"] = out.pass_all & (out.weight_cos >= 0.9) & (out.hl_recent <= 20)
    return out


def group_index_sets(inside, outside):
    pos_in = {s: i for i, s in enumerate(inside)}
    pos_out = {s: i for i, s in enumerate(outside)}
    sets = []
    for members in ex.GROUPS.values():
        m = members.split()
        gin = {pos_in[s] for s in m if s in pos_in}
        gout = {pos_out[s] for s in m if s in pos_out}
        if len(gin) >= 2 and len(gout) >= 2:
            sets.append((gin, gout))
    return sets


def run_baskets(close, windows, inside, outside):
    names = inside + outside
    frames = frames_for(close, windows, names)
    n_in = len(inside)
    results, counts = [], {}
    for k in (3, 4):
        idx = basket_combos(n_in, len(outside), k,
                            group_index_sets(inside, outside))
        ii, trace, w, hl, val = screen_baskets(frames, n_in, idx)
        res = describe_baskets(names, k, ii, trace, w, hl, val, n_in)
        counts[k] = {"tested": len(idx), "insample": len(res),
                     "oos": int(res.pass_oos.sum()) if len(res) else 0,
                     "pass_all": int(res.pass_all.sum()) if len(res) else 0,
                     "stable": int(res.stable.sum()) if len(res) else 0}
        results.append(res)
    res = pd.concat(results, ignore_index=True)
    if len(res):
        res = res.sort_values(["stable", "pass_all", "oos_adf_p"],
                              ascending=[False, False, True])
    return res, counts


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

PAIR_COLS = ["inside", "outside", "inside_set50", "link", "dependent",
             "independent", "beta", "half_life_days", "return_corr",
             "eg_p_a_on_b", "eg_p_b_on_a", "johansen_trace", "johansen_crit95",
             "oos_adf_p", "oos_zscore_last", "recent_eg_p_min",
             "inside_value_mthb", "outside_value_mthb",
             "pass_insample", "pass_oos", "robust", "recent_pass", "pass_all",
             "range_bound_leg", "negative_beta", "clean"]
BASKET_COLS = ["k", "inside", "outside", "inside_side", "groups", "any_set50",
               "johansen_trace", "half_life_days", "oos_adf_p",
               "oos_zscore_last", "recent_trace", "recent_pass", "weight_cos",
               "hl_recent", "z_recent", "weights", "weights_recent", "pass_oos",
               "pass_all", "stable", "linked", "min_value_mthb",
               "range_bound_leg", "clean", "stocks"]


def write_excel(path, summary, pairs, baskets, stocks, run_info):
    with pd.ExcelWriter(path) as xl:
        summary.to_excel(xl, sheet_name="Summary", index=False)
        pairs.loc[pairs.pass_all, PAIR_COLS].to_excel(
            xl, sheet_name="Pairs_Pass_All", index=False)
        pairs.loc[pairs.robust, PAIR_COLS].to_excel(
            xl, sheet_name="Pairs_Robust", index=False)
        pairs.loc[pairs.link.ne(""), PAIR_COLS].sort_values("oos_adf_p").to_excel(
            xl, sheet_name="Pairs_Linked", index=False)
        if len(baskets):
            clean = baskets[baskets.clean].sort_values(
                ["linked", "oos_adf_p"], ascending=[False, True])
            clean[BASKET_COLS].to_excel(xl, sheet_name="Baskets_Clean",
                                        index=False)
            baskets.loc[baskets.pass_all, BASKET_COLS].head(50_000).to_excel(
                xl, sheet_name="Baskets_Pass_All", index=False)
        stocks.to_excel(xl, sheet_name="Stocks", index=False)
        run_info.to_excel(xl, sheet_name="Run_Info", index=False)


def plot_spreads(close, windows, spreads, title, path):
    """spreads: list of (label, {symbol: weight on log price}, intercept)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import basket_deepdive as dd

    n = len(spreads)
    if not n:
        return
    rows = int(np.ceil(n / 2))
    height = 2.6 * rows + 0.9
    fig, axes = plt.subplots(rows, 2, figsize=(12, height), squeeze=False,
                             sharex=True)
    fig.patch.set_facecolor(dd.SURFACE)
    fig.suptitle(title, x=0.06, ha="left", fontsize=14, color=dd.TEXT,
                 fontweight="bold")
    fig.text(0.06, 1 - 0.55 / height, ha="left", va="top", fontsize=9,
             color=dd.TEXT_2,
             s="z-score of the spread with formation weights, scaled by the "
               "formation mean and SD. Grey band = validation year (out of "
               "sample). Dashed = ±2.")
    f0, f1 = windows["formation"]
    v0, v1 = windows["validation"]
    for ax, (label, weights, icpt) in zip(axes.flat, spreads):
        lp = np.log(close.loc[f0:v1, list(weights)]).dropna()
        sp = sum(w * lp[k] for k, w in weights.items()) - icpt
        z = (sp - sp.loc[:f1].mean()) / sp.loc[:f1].std()
        dd._style(ax, label)
        ax.title.set_fontsize(9)
        ax.axvspan(v0, v1, color=dd.OOS_FILL, lw=0, zorder=0)
        for lv in (2, -2):
            ax.axhline(lv, color="#9c9c9c", lw=0.8, ls="--")
        ax.axhline(0, color="#bdbdbd", lw=0.8)
        ax.plot(z.index, z, color=dd.SERIES[0], lw=1.0)
    for ax in list(axes.flat)[n:]:
        ax.axis("off")
    fig.tight_layout(rect=(0, 0, 1, 1 - 0.9 / height))
    fig.savefig(path, dpi=130, facecolor=fig.get_facecolor())
    plt.close(fig)


def plot_pairs(close, windows, top, path):
    spreads = [(f"{r.dependent} − {r.beta:.2f}×{r.independent} · "
                f"HL {r.half_life_days:.0f}d · OOS p {r.oos_adf_p:.3f}",
                {r.dependent: 1.0, r.independent: -r.beta}, r.intercept)
               for _, r in top.iterrows()]
    plot_spreads(close, windows, spreads, "Inside × outside pairs that pass "
                 "all tests", path)


def plot_baskets(close, windows, top, path):
    spreads = []
    for _, r in top.iterrows():
        w = {k: float(v) for k, v in (x.split(":") for x in r.weights.split())}
        spreads.append((f"{r.inside} vs {r.outside} · HL "
                        f"{r.half_life_days:.0f}d · OOS p {r.oos_adf_p:.3f}",
                        w, 0.0))
    plot_spreads(close, windows, spreads, "Cleanest 3-stock baskets "
                 "(SET100 vs outside)", path)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--no-baskets", action="store_true")
    parser.add_argument("--workers", type=int, default=None)
    args = parser.parse_args()
    t0 = time.time()

    inside_all = inside_universe()
    outside_all = outside_candidates(inside_all)
    raw, value = load(args.offline, inside_all + outside_all)
    close = base.clean_prices(raw)
    as_of, windows = make_windows(close)
    stocks = stock_table(close, value, inside_all, outside_all, windows)
    tested = stocks[stocks.status == "tested"]
    inside = tested[tested.side == "inside"].symbol.tolist()
    outside = tested[tested.side == "outside"].symbol.tolist()
    print(f"as of {as_of.date()}: {len(inside)} inside, {len(outside)} outside "
          f"({time.time() - t0:.0f}s)")

    link_map = ex.links(set(inside + outside))
    runs = {}
    for label, px in (("real", close),
                      ("reversed", reverse_outside(close, outside, windows))):
        frames = frames_for(px, windows, inside + outside)
        pairs = annotate_pairs(run_pairs(frames, inside, outside, args.workers),
                               stocks, link_map)
        print(f"{label}: pairs pass_all {int(pairs.pass_all.sum())} "
              f"({time.time() - t0:.0f}s)", flush=True)
        if args.no_baskets:
            baskets, bcounts = pd.DataFrame(), {}
        else:
            baskets, bcounts = run_baskets(px, windows, inside, outside)
            print(f"{label}: baskets {bcounts} ({time.time() - t0:.0f}s)")
        pairs, baskets = flag_results(pairs, baskets, stocks)
        runs[label] = (pairs, baskets, bcounts)

    pairs, baskets, bcounts = runs["real"]
    null_pairs, _, null_counts = runs["reversed"]
    summary = [
        ("Inside stocks tested (SET100 2026H2)", len(inside)),
        ("  of which SET50", sum(s in SET50_2026H2 for s in inside)),
        ("Outside stocks tested", len(outside)),
        ("Pairs tested", len(pairs)),
    ]
    for name in ("pass_insample", "robust", "pass_all"):
        summary.append((f"Pairs {name}: real / reversed-time null",
                        f"{int(pairs[name].sum())} / {int(null_pairs[name].sum())}"))
    summary.append(("Pairs clean (pass_all, no range-bound leg, beta > 0): "
                    "real / reversed-time null",
                    f"{int(pairs.clean.sum())} / {int(null_pairs.clean.sum())}"))
    summary.append(("Pairs pass_all with a business link",
                    int((pairs.pass_all & pairs.link.ne('')).sum())))
    summary.append(("Pairs pass_all with a SET50 inside leg",
                    int((pairs.pass_all & pairs.inside_set50).sum())))
    for k, c in bcounts.items():
        nc = null_counts.get(k, {})
        for name in ("tested", "insample", "oos", "pass_all", "stable"):
            summary.append((f"{k}-stock baskets {name}: real / reversed-time null",
                            f"{c[name]} / {nc.get(name, '')}"))
    null_b = runs["reversed"][1]
    if len(baskets):
        summary.append(("3-stock baskets clean (stable, no range-bound leg): "
                        "real / reversed-time null",
                        f"{int(baskets.clean.sum())} / {int(null_b.clean.sum())}"))
        summary.append(("3-stock baskets clean and all legs in one sub-industry: "
                        "real / reversed-time null",
                        f"{int((baskets.clean & baskets.linked).sum())} / "
                        f"{int((null_b.clean & null_b.linked).sum())}"))
    summary.append(("Range-bound stocks (own ADF p < "
                     f"{STATIONARY_P:g} in formation)",
                    ", ".join(stocks.loc[(stocks.status == "tested")
                                         & (stocks.adf_p_formation < STATIONARY_P),
                                         "symbol"])))
    summary = pd.DataFrame(summary, columns=["item", "value"])
    run_info = pd.DataFrame([
        ("as_of", as_of.date()),
        *[(f"{n}_window", f"{a.date()} to {b.date()}")
          for n, (a, b) in windows.items()],
        ("price", "Yahoo Finance adjusted close, log"),
        ("inside", "SET100 1 Jul - 31 Dec 2026"),
        ("outside", "expand_universe list + EXTRA_OUTSIDE, minus SET100"),
        ("min_value_outside_mthb", MIN_VALUE),
        ("alpha", ALPHA), ("half_life_range_days", str(HALF_LIFE_RANGE)),
        ("min_leg_share (baskets)", MIN_LEG_SHARE),
        ("null", "outside stock price path reversed in time"),
        ("short selling", "SBL eligibility not checked"),
    ], columns=["item", "value"])

    path = OUT_DIR / f"xi_{as_of:%Y%m%d}.xlsx"
    write_excel(path, summary, pairs, baskets, stocks, run_info)
    pairs.to_csv(OUT_DIR / f"xi_pairs_{as_of:%Y%m%d}.csv", index=False)
    if len(baskets):
        baskets.to_csv(OUT_DIR / f"xi_baskets_{as_of:%Y%m%d}.csv.gz", index=False)
    top = pairs[pairs.pass_all].sort_values("oos_adf_p").head(12)
    plot_baskets(close, windows, baskets[baskets.clean].sort_values(
        ["linked", "oos_adf_p"], ascending=[False, True]).head(8),
        OUT_DIR / "xi_top_baskets.png")
    plot_pairs(close, windows, top, OUT_DIR / "xi_top_pairs.png")
    print(summary.to_string(index=False))
    print(f"Written: {path} ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()
