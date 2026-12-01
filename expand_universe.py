"""Extend the linked-pair scan beyond SET100 (SET / mai, as far as data allows).

The official sSET list is behind a login, so the universe is a hand-built
list of listed Thai companies grouped by sub-industry (from general
knowledge; tickers Yahoo does not know simply drop out).  Pairs = two
stocks in the same sub-industry, or a parent / subsidiary / same-group
link.  Liquidity: weaker leg >= MIN_VALUE million THB a day (last year).

Same tests as for SET100:
* rolling beta120 / z20 base rule vs the market-volatility filter
  (beta250, enter only when equal-weight SET100 20-day vol >= 1.25x its
  1-year median), year by year, 0.02% per side per leg + 3% p.a. borrow;
* windows 2022-24 and 2025-26;
* results split into SET100-only pairs and pairs with a non-SET100 leg.
  The filter was found on SET100 pairs, so the non-SET100 pairs are a
  fresh universe for it.
* candidate tiers from persistent traits (market-adjusted correlation in
  both windows, >= 1 trade a year, positive hedge ratio, liquidity).

Short selling outside SET100 depends on the SBL eligible list and lender
supply; this scan does not check it.

Writes cointegration_output/expand_<date>.xlsx and expand_*.png.
"""

import itertools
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
import family_walk_forward as fam
import filter_study as fs
import stop_rules as sr

warnings.simplefilter("ignore")

GROUPS = {
    "banks": "BBL KBANK KTB SCB TTB KKP TISCO TCAP BAY LHFG CIMBT",
    "consumer finance": "KTC MTC SAWAD AEONTS TIDLOR ASK THANI TK NCAP GL "
                        "SINGER SAK KCAR MICRO AMANAH",
    "debt collection": "JMT BAM CHAYO",
    "brokers": "KGI ASP CGH MST TNITY BYD",
    "insurance": "BLA TLI THREL TQM TIPH BKIH",
    "power producers": "GPSC RATCH EGCO BGRIM BCPG GUNKUL EA GULF CKP TPIPP "
                       "SPCG SSP BPP ACE TSE WHAUP BBGI",
    "water utilities": "TTW EASTW",
    "refiners": "TOP BCP SPRC IRPC",
    "oil marketing": "OR PTG BCP SUSCO",
    "petrochemicals": "PTTGC IVL IRPC VNT GGC",
    "upstream / gas": "PTT PTTEP",
    "cement / materials": "SCC SCCC TPIPL TASCO TOA DRT Q-CON SCP",
    "steel": "TSTH MILL GJS TMT",
    "contractors": "CK STECON ITD UNIQ SEAFCO PYLON NWR SYNTEC PREB SRICHA",
    "hospitals": "BDMS BH BCH CHG PR9 RAM VIBHA THG EKH VIH KDH WPH PHG NEW "
                 "SKR LPH RJH NTV AHC",
    "aesthetic clinics": "KLINIQ MASTER",
    "hotels": "MINT CENTEL ERW AWC SHR DUSIT ROH OHTL LRH GRAND VRANDA "
              "ASIA MANRIN",
    "aviation": "AOT AAV BA THAI",
    "retail": "CPALL CRC BJC CPAXT",
    "home improvement": "HMPRO GLOBAL DOHOME",
    "IT retail / distribution": "COM7 JMART SPVI SYNEX SIS IT",
    "restaurants": "M ZEN AU SNP",
    "beverages": "CBG OSP ICHI SAPPE HTC TIPCO",
    "snacks / branded food": "SNNP TKN MALEE PB TACC",
    "protein / seafood": "CPF GFPT TFG BTG TU ASIAN ITC CHOTI SFP",
    "sugar": "KSL KTIS BRR KBS",
    "rubber": "STA STGT TEGH NER TRUBB",
    "palm oil": "UVAN LST TVO UPOIC",
    "residential property": "AP LH QH SIRI SPALI PSH ORI SC NOBLE ANAN LPN "
                            "PF ASW PRIN MJD SENA LALIN",
    "industrial estates": "AMATA WHA ROJNA",
    "commercial property": "CPN AWC MBK SF FPT",
    "electronics": "DELTA HANA KCE CCET SVI SMT",
    "IT services": "BBIK BE8 DITTO",
    "telecom / satellite": "ADVANC TRUE JAS THCOM",
    "media / entertainment": "PLANB VGI BEC ONEE MCOT MONO WORK GRAMMY "
                             "MAJOR RS",
    "transport infrastructure": "BEM BTS",
    "shipping": "PRM RCL PSL TTA",
    "logistics": "SJWD KEX NYT WICE LEO",
    "auto parts": "AH SAT STANLY PCSGH EASON",
    "packaging": "SCGP SFLEX TPAC BGC",
    "education": "SISB",
}
EXTRA_LINKS = {
    "group: TU / ITC": ("TU", "ITC"),
    "group: BANPU / BPP": ("BANPU", "BPP"),
    "group: LH / LHFG": ("LH", "LHFG"),
    "group: LH / QH": ("LH", "QH"),
    "group: TPIPL / TPIPP": ("TPIPL", "TPIPP"),
    "group: PTTGC / GGC": ("PTTGC", "GGC"),
    "group: BCP / BBGI": ("BCP", "BBGI"),
    "group: CK / CKP": ("CK", "CKP"),
    "group: CK / TTW": ("CK", "TTW"),
    "group: BEM / TTW": ("BEM", "TTW"),
    "group: CPALL / CPAXT": ("CPALL", "CPAXT"),
    "group: CPF / CPALL": ("CPF", "CPALL"),
    "group: JMART / SINGER": ("JMART", "SINGER"),
    "group: MBK / THANI": ("MBK", "THANI"),
    "group: GULF / ADVANC": ("GULF", "ADVANC"),
    "group: Central CPN / CRC": ("CPN", "CRC"),
    "group: Central CPN / CENTEL": ("CPN", "CENTEL"),
    "group: Central CRC / CENTEL": ("CRC", "CENTEL"),
    "group: BTS / KEX": ("BTS", "KEX"),
}
MIN_VALUE = 10                # million THB a day, weaker leg
TIER_CORR = 0.30
SET100 = set(base.SET100)
WINDOWS = fs.WINDOWS
FILTER_RULE = ({**fs.BASE, "bwin": 250}, 1.25)
OUT_DIR = base.OUT_DIR
PRICE_FILE = OUT_DIR / "prices_ext_6y.csv"
VALUE_FILE = OUT_DIR / "value_ext_1y.csv"


def universe():
    names = set()
    for v in GROUPS.values():
        names |= set(v.split())
    for a, b in EXTRA_LINKS.values():
        names |= {a, b}
    return sorted(names)


def download(names):
    import yfinance as yf
    closes, values = [], []
    for i in range(0, len(names), 80):
        chunk = [n + ".BK" for n in names[i:i + 80]]
        d = yf.download(chunk, start="2020-09-01", end="2026-11-28",
                        auto_adjust=True, progress=False, threads=True)
        raw = yf.download(chunk, start="2025-11-28", end="2026-11-28",
                          auto_adjust=False, progress=False, threads=True)
        closes.append(d["Close"])
        values.append((raw["Close"] * raw["Volume"]).mean() / 1e6)
    close = pd.concat(closes, axis=1)
    close.columns = [c.removesuffix(".BK") for c in close.columns]
    close.index = pd.to_datetime(close.index).tz_localize(None)
    value = pd.concat(values)
    value.index = [c.removesuffix(".BK") for c in value.index]
    close.to_csv(PRICE_FILE)
    value.rename("avg_value_mthb").to_csv(VALUE_FILE)
    return close, value


def links(names):
    out = {}
    for g, members in GROUPS.items():
        m = [s for s in members.split() if s in names]
        for a, b in itertools.combinations(m, 2):
            out.setdefault(tuple(sorted((a, b))), set()).add(g)
    for g, (a, b) in EXTRA_LINKS.items():
        if a in names and b in names:
            out.setdefault(tuple(sorted((a, b))), set()).add(g)
    for key, g in fam.GROUP_OF.items():
        if key <= set(names):
            out.setdefault(tuple(sorted(key)), set()).add(g)
    return {k: " + ".join(sorted(v)) for k, v in out.items()}


def run_pair(args):
    warnings.simplefilter("ignore")
    y, x, close, resid, mkt_vol, link = args
    row = {"Y": y, "X": x, "link": link,
           "in_set100": (y in SET100) + (x in SET100)}
    trades = {}
    for name, (prm, thr) in {"base": (fs.BASE, None),
                             "filter": FILTER_RULE}.items():
        a = fs.arrays(close, resid, mkt_vol, y, x, prm["bwin"], 20)
        gate = None if thr is None else fs.make_gate(a, [("mkt_vol", thr, 99)])
        idx = a["index"]
        tr = []
        for year in range(2022, 2027):
            s, e = pd.Timestamp(year, 1, 1), min(pd.Timestamp(year, 12, 31), base.AS_OF)
            sl = np.flatnonzero((idx >= s) & (idx <= e) & np.isfinite(a["beta"])
                                & np.isfinite(a["py"]) & np.isfinite(a["px"]))
            if len(sl) < (180 if year < 2026 else 150):
                row[f"{name}_trades_{year}"] = np.nan
                continue
            _, t_ = fs.trade(a, sl[0], sl[-1], prm, gate)
            row[f"{name}_trades_{year}"] = len(t_)
            row[f"{name}_net_{year}"] = sum(t["net"] for t in t_)
            tr += [{**t, "year": year} for t in t_]
        trades[name] = tr
        if name == "base":
            b = pd.Series(a["b120"], idx)
            for w, (y0, y1) in WINDOWS.items():
                sl = (idx >= pd.Timestamp(y0, 1, 1)) & (idx <= pd.Timestamp(y1, 12, 31))
                bb = b[sl].dropna()
                row[f"beta_pos {w}"] = (bb > 0).mean() if len(bb) else np.nan
                r = resid[[y, x]].loc[f"{y0}":f"{y1}"].dropna()
                row[f"corr {w}"] = r[y].corr(r[x]) if len(r) > 120 else np.nan
    for name, tr in trades.items():
        t = pd.DataFrame(tr)
        for w, (y0, y1) in WINDOWS.items():
            tw = t[(t.year >= y0) & (t.year <= y1)] if len(t) else t
            row[f"{name} trades {w}"] = len(tw)
            row[f"{name} avg % {w}"] = tw.net.mean() * 100 if len(tw) else np.nan
    return row, trades


def plot_pair(close, resid, mkt_vol, r, path):
    prm, thr = FILTER_RULE
    a = fs.arrays(close, resid, mkt_vol, r.Y, r.X, prm["bwin"], 20)
    gate = fs.make_gate(a, [("mkt_vol", thr, 99)])
    a0 = fs.arrays(close, resid, mkt_vol, r.Y, r.X, 120, 20)
    idx = a["index"]
    z = pd.Series([fs.z_at(a, t, a["beta"][t]) if a["beta"][t] > 0 else np.nan
                   for t in range(len(idx))], idx).loc["2022":]
    curves = {}
    for label, arr, g, p in [("β120 · no filter", a0, None, fs.BASE),
                             ("β250 · mkt vol ≥ 1.25", a, gate, prm)]:
        legs = []
        for year in range(2022, 2027):
            s, e = pd.Timestamp(year, 1, 1), min(pd.Timestamp(year, 12, 31), base.AS_OF)
            sl = np.flatnonzero((idx >= s) & (idx <= e) & np.isfinite(arr["beta"]))
            if len(sl) < 100:
                continue
            pnl, _ = fs.trade(arr, sl[0], sl[-1], p, g)
            legs.append(pd.Series(pnl, idx[sl[0]:sl[-1] + 1]))
        curves[label] = pd.concat(legs).cumsum() * 100
    fig, axes = plt.subplots(2, 1, figsize=(11, 7.5), sharex=True,
                             gridspec_kw={"hspace": 0.4, "height_ratios": [1.1, 1]})
    fig.patch.set_facecolor(dd.SURFACE)
    fig.subplots_adjust(top=0.85)
    fig.suptitle(f"{r.Y} / {r.X}  ·  {r.link}", x=0.06, y=0.985, va="top",
                 ha="left", fontsize=15, color=dd.TEXT, fontweight="bold")
    fig.text(0.06, 0.935, va="top", fontsize=9.5, color=dd.TEXT_2, s=(
        f"Market-adjusted corr {r['corr 2022-24']:.2f} / {r['corr 2025-26']:.2f} "
        f"(2022–24 / 2025–26). Weaker leg trades {r.min_value:.0f} M THB/day. "
        f"Peach bands = market vol ≥ 1.25× (filter open)."))
    hv = pd.Series(a["mkt_vol"], idx).loc["2022":] >= 1.25
    for ax in axes:
        on = hv.astype(int).diff().fillna(0)
        for s, e in zip(hv.index[on == 1], list(hv.index[on == -1]) + [hv.index[-1]]):
            ax.axvspan(s, e, color="#fde7d9", lw=0, zorder=0)
    ax = axes[0]
    dd._style(ax, "z-score (β 250-day, z 20-day)")
    for lv in (2, -2):
        ax.axhline(lv, color="#9c9c9c", lw=0.9, ls="--")
    ax.axhline(0, color="#bdbdbd", lw=0.8)
    ax.plot(z.index, z.clip(-5, 5), color="#4d4d4d", lw=0.8)
    ax.set_ylim(-5, 5)
    ax = axes[1]
    dd._style(ax, "Cumulative net P&L, % of gross notional (1 unit per trade)")
    for (label, c), color, ls in zip(curves.items(), ["#9c9c9c", dd.SERIES[0]],
                                     ["--", "-"]):
        ax.plot(c.index, c, color=color, lw=1.7, ls=ls,
                label=f"{label} ({c.iloc[-1]:+.1f}%)")
    ax.axhline(0, color="#bdbdbd", lw=0.8)
    ax.legend(loc="upper left", frameon=False, fontsize=8.5, labelcolor=dd.TEXT)
    for a_ in axes:
        a_.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 7]))
        a_.xaxis.set_major_formatter(mdates.DateFormatter("%b %y"))
    axes[-1].set_xlim(pd.Timestamp("2022-01-01"), base.AS_OF + pd.Timedelta(days=20))
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)


def main(download_data=True):
    names = universe()
    if download_data or not PRICE_FILE.exists():
        close, value = download(names)
    else:
        close = pd.read_csv(PRICE_FILE, index_col=0, parse_dates=True)
        value = pd.read_csv(VALUE_FILE, index_col=0).iloc[:, 0]
    close = close.ffill(limit=5)
    found = [n for n in names if n in close and close[n].notna().sum() > 0]
    cov = close.loc["2021-07-01":].notna().mean()
    usable = [n for n in found if cov[n] >= 0.75]
    liquid = [n for n in usable if value.get(n, 0) >= MIN_VALUE]

    # market factor stays the equal-weight SET100 return (as before)
    set100_close = pd.read_csv(OUT_DIR / "set100_close_6y.csv", index_col=0,
                               parse_dates=True).drop(columns=["^SET"],
                                                      errors="ignore").ffill(limit=5)
    mkt_univ = [c for c in set100_close if set100_close[c].loc["2021":].notna().mean() >= 0.95]
    mret = np.log(set100_close[mkt_univ]).diff().mean(axis=1)
    rets = np.log(close[liquid]).diff()
    beta = rets.rolling(250).cov(mret).div(mret.rolling(250).var(), axis=0)
    resid = rets - beta.mul(mret, axis=0)
    vol20 = mret.rolling(20).std()
    mkt_vol = vol20 / vol20.rolling(245).median()

    pairs = links(set(liquid))
    jobs = [(a, b, close[[a, b]], resid[[a, b]], mkt_vol, l)
            for (a, b), l in pairs.items()]
    with ProcessPoolExecutor() as pool:
        out = list(pool.map(run_pair, jobs, chunksize=4))
    df = pd.DataFrame([o[0] for o in out])
    df["min_value"] = [min(value.get(y, 0), value.get(x, 0)) for y, x in zip(df.Y, df.X)]
    df["scope"] = np.where(df.in_set100 == 2, "both in SET100", "≥1 leg outside SET100")

    # pooled: does the filter also work outside SET100?
    pooled = []
    for scope in ["both in SET100", "≥1 leg outside SET100"]:
        keys = {(r.Y, r.X) for r in df[df.scope == scope].itertuples()}
        for rule in ["base", "filter"]:
            for w, (y0, y1) in WINDOWS.items():
                nets = [t["net"] for (row, tr) in out if (row["Y"], row["X"]) in keys
                        for t in tr[rule] if y0 <= t["year"] <= y1]
                nets = np.array(nets)
                pooled.append({"scope": scope, "rule": "β120 no filter" if rule == "base"
                               else "β250 + mkt vol ≥ 1.25", "window": w,
                               "pairs": len(keys), "trades": len(nets),
                               "avg %": nets.mean() * 100 if len(nets) else np.nan,
                               "t": nets.mean() / nets.std() * np.sqrt(len(nets))
                               if len(nets) > 1 else np.nan,
                               "win": (nets > 0).mean() if len(nets) else np.nan})
    pooled = pd.DataFrame(pooled)

    # pre-select by 2022-24 correlation (known before 2025) and score 2025-26
    pre = []
    for scope in ["both in SET100", "≥1 leg outside SET100"]:
        for thr in [None, 0.1, 0.2, 0.3]:
            s_ = df[df.scope == scope]
            if thr is not None:
                s_ = s_[s_["corr 2022-24"] >= thr]
            for rule in ["base", "filter"]:
                n = s_[f"{rule} trades 2025-26"]
                avg = (n * s_[f"{rule} avg % 2025-26"]).sum() / n.sum() if n.sum() else np.nan
                pre.append({"scope": scope,
                            "corr 2022-24 >=": "any" if thr is None else thr,
                            "rule": "β120 no filter" if rule == "base"
                            else "β250 + mkt vol ≥ 1.25",
                            "pairs": len(s_), "trades 2025-26": int(n.sum()),
                            "avg % 2025-26": avg})
    pre = pd.DataFrame(pre)

    # tiers among pairs with a non-SET100 leg
    corr_min = df[["corr 2022-24", "corr 2025-26"]].min(axis=1)
    beta_min = df[["beta_pos 2022-24", "beta_pos 2025-26"]].min(axis=1)
    yrs = [f"base_trades_{y}" for y in range(2022, 2027)]
    min_tr = df[yrs].min(axis=1)
    ok = (corr_min >= TIER_CORR) & (min_tr >= 1) & (beta_min >= 0.8)
    df["tier"] = None
    df.loc[ok & (beta_min >= 0.9) & (df.min_value >= 100), "tier"] = "A"
    df.loc[ok & df.tier.isna() & (df.min_value >= 50), "tier"] = "B"
    df.loc[ok & df.tier.isna(), "tier"] = "C (thin)"
    df["corr_min"] = corr_min
    new = df[(df.scope != "both in SET100") & df.tier.notna()] \
        .sort_values(["tier", "corr_min"], ascending=[True, False])

    for old in OUT_DIR.glob("expand_pair_*.png"):
        old.unlink()
    charts = []
    for i, (_, r) in enumerate(new.head(12).iterrows(), 1):
        p = OUT_DIR / f"expand_pair_{i}_{r.Y}_{r.X}.png"
        plot_pair(close, resid, mkt_vol, r, p)
        charts.append(p.name)

    uni = pd.DataFrame({"ticker": names,
                        "found_on_yahoo": [n in found for n in names],
                        "history_from_mid2021": [n in usable for n in names],
                        "liquid_>=10M": [n in liquid for n in names],
                        "in_set100": [n in SET100 for n in names],
                        "avg_value_mthb": [value.get(n, np.nan) for n in names]})
    cols = ["tier", "Y", "X", "link", "scope", "min_value", "corr 2022-24",
            "corr 2025-26", "beta_pos 2022-24", "beta_pos 2025-26",
            "base trades 2022-24", "base avg % 2022-24", "base trades 2025-26",
            "base avg % 2025-26", "filter trades 2022-24", "filter avg % 2022-24",
            "filter trades 2025-26", "filter avg % 2025-26",
            *[f"base_net_{y}" for y in range(2022, 2027)]]
    path = OUT_DIR / f"expand_{base.AS_OF:%Y%m%d}.xlsx"
    with pd.ExcelWriter(path) as xl:
        pooled.round(3).to_excel(xl, sheet_name="Filter_outside_SET100", index=False)
        pre.round(3).to_excel(xl, sheet_name="Preselect_by_corr", index=False)
        new[cols].round(3).to_excel(xl, sheet_name="New_candidates", index=False)
        df.sort_values("corr_min", ascending=False)[[c for c in cols if c in df] + ["corr_min"]] \
            .round(3).to_excel(xl, sheet_name="All_pairs", index=False)
        uni.round(1).to_excel(xl, sheet_name="Universe", index=False)
    pd.set_option("display.width", 260)
    pd.set_option("display.max_rows", 200)
    print(f"tickers listed {len(names)}, on Yahoo {len(found)}, history {len(usable)}, "
          f"liquid {len(liquid)} (of which outside SET100 "
          f"{len([n for n in liquid if n not in SET100])})")
    print("not found:", [n for n in names if n not in found])
    print(f"pairs: {len(df)}  ({(df.scope != 'both in SET100').sum()} with a non-SET100 leg)")
    print(pooled.round(2).to_string(index=False))
    print(pre.round(2).to_string(index=False))
    show = new[["tier", "Y", "X", "link", "min_value", "corr 2022-24", "corr 2025-26",
                "base trades 2022-24", "base trades 2025-26", "base avg % 2022-24",
                "base avg % 2025-26", "filter trades 2022-24", "filter avg % 2022-24",
                "filter trades 2025-26", "filter avg % 2025-26"]]
    print(show.round(2).to_string(index=False))
    print("charts:", charts)
    print(f"Written: {path}")


if __name__ == "__main__":
    import sys
    main(download_data="--offline" not in sys.argv)
