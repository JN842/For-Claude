"""Equal-trade-count filter test: does a filter make ANY basket lose less?

Idea (from the user): compare a filter with no filter on the SAME number of
trades.  For a basket of pairs, "no filter" = its first N trades from the
start date; "filter" = its first N trades that pass the filter, which takes
longer to collect.  A good filter should make most baskets lose less.

Set-up
* Trades: every eligible point-in-time SET100 linked pair, Jul 2021 - Nov
  2026, beta250 / z20, entry 2, exit 0 (rolling or anchored), max 60 days,
  no gate, costs 0.02% per side per leg + 3% p.a. borrow (from
  ``filter_search.py``).  Overlapping trades of the same pair (a position
  carried into the next quarter while a new one opens) are dropped.
* Filters: the 18 filters of ``filter_search.py`` with the cut-offs fixed on
  Jul 2021 - Dec 2024 trades.  A trade passes when its value on the signal
  day is not in the skipped tercile (missing value = pass).
* Baskets: 1,000 random baskets of 20 pairs (whole history) or 50 pairs (test
  only: fewer months, so a basket needs more pairs to reach 100 filtered
  trades), each starting on a random day (Jul 2021 - Jun 2024, or during
  2025) so the 100 trades come from different months.  N = 100 trades.  Baskets overlap, so the share of baskets is a
  description, not an independent count; the month-clustered t from
  ``filter_search.py`` is the significance test.
* Two start dates: Jul 2021 (whole history; the cut-offs were fitted on most
  of it, so in-sample) and Jan 2025 (test only, out of sample).
* Placebo: drop trades at random with the filter's own pass rate in that
  basket, then take the first N (20 draws).  Because a filter always needs a
  longer period, part of any difference is just "different months"; the
  placebo has the same effect, so filter minus placebo is the filter's skill.

Writes cointegration_output/bf_<date>.xlsx and bf_*.png.
"""

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import basket_deepdive as dd
import cointegration_set100 as base
import quarterly_pipeline as qp

SRC = base.OUT_DIR / f"fsr_{base.AS_OF:%Y%m%d}.xlsx"
N_TRADES = 100
BASKET = {"full (from Jul 2021)": 20, "test (from Jan 2025)": 50}   # pairs per basket
# each basket starts on a random day in this range (so the 100 trades do not
# always come from the same months)
START_RANGE = {"full (from Jul 2021)": ("2021-07-01", "2024-06-30"),
               "test (from Jan 2025)": ("2025-01-01", "2025-12-31")}
N_BASKETS = 1000
N_PLACEBO = 20
STARTS = {"full (from Jul 2021)": pd.Timestamp("2021-07-01"),
          "test (from Jan 2025)": pd.Timestamp("2025-01-01")}
FILTERS = ["mkt_vol", "mkt_trend", "dispersion", "pair_corr", "breadth", "strat_pnl60",
           "strat_hit60", "reversal60", "spread_vr", "mkt_dd", "liquidity", "fx_vol",
           "earnings", "own_corr60", "jump5", "vol_spike", "z_speed", "own_mr60"]
OUT_DIR = base.OUT_DIR


def load():
    t = pd.read_excel(SRC, sheet_name="Trades", parse_dates=["signal", "entry", "exit"])
    r = pd.read_excel(SRC, sheet_name="Filter_rules")
    t = t.sort_values(["variant", "pair", "entry"]).reset_index(drop=True)
    keep = np.ones(len(t), bool)
    for _, g in t.groupby(["variant", "pair"]):
        last_exit = pd.Timestamp.min
        for i, row in g.iterrows():
            if row.entry < last_exit:
                keep[i] = False
            else:
                last_exit = row.exit
    t = t[keep].copy()
    for _, rr in r.iterrows():
        m = t.variant == rr["variant"]
        v = t.loc[m, rr["filter"]]
        skip = (v <= rr["cut_low"]) if rr["skip"] == "low" else (v > rr["cut_high"])
        t.loc[m, f"pass_{rr['filter']}"] = ~skip.fillna(False)
    return t.sort_values("signal").reset_index(drop=True), r, int((~keep).sum())


def evaluate(t, rng):
    rows, examples = [], {}
    for vk in ("rolling", "anchored"):
        tv = t[t.variant == vk]
        for wname, s in STARTS.items():
            tw = tv[tv.signal >= s]
            pairs = tw.pair.unique()
            lo, hi = (pd.Timestamp(x).value for x in START_RANGE[wname])
            starts = pd.to_datetime(rng.integers(lo, hi, N_BASKETS))
            baskets = [rng.choice(pairs, min(BASKET[wname], len(pairs)), replace=False)
                       for _ in range(N_BASKETS)]
            seqs = [tw[tw.pair.isin(b) & (tw.signal >= st)] for b, st in zip(baskets, starts)]
            for f in FILTERS:
                diffs, plac, ends_u, ends_f, n_ok, beats_p = [], [], [], [], 0, []
                for bi, seq in enumerate(seqs):
                    ok = seq[f"pass_{f}"].values
                    fseq = seq[ok]
                    if len(seq) < N_TRADES or len(fseq) < N_TRADES:
                        continue
                    n_ok += 1
                    u = seq.net.values[:N_TRADES].sum()
                    fv = fseq.net.values[:N_TRADES].sum()
                    rate = ok.mean()
                    ps = []
                    for _ in range(N_PLACEBO):
                        m = rng.random(len(seq)) < rate
                        if m.sum() >= N_TRADES:
                            ps.append(seq.net.values[m][:N_TRADES].sum())
                    p = np.mean(ps) if ps else np.nan
                    diffs.append(fv - u)
                    plac.append(fv - p)
                    ends_u.append(seq.signal.iloc[N_TRADES - 1])
                    ends_f.append(fseq.signal.iloc[N_TRADES - 1])
                    if vk == "rolling" and bi == 0:
                        examples[(wname, f)] = (seq, fseq, rate)
                d, pl = np.array(diffs), np.array(plac)
                rows.append({
                    "variant": vk, "window": wname, "filter": f,
                    "baskets_with_100": n_ok,
                    "pass_rate_%": tw[f"pass_{f}"].mean() * 100,
                    "no_filter_100_sum_%": np.nan,
                    "filter_minus_none_%": d.mean() * 100 if n_ok else np.nan,
                    "share_filter_loses_less": (d > 1e-12).mean() if n_ok else np.nan,
                    "share_identical": (np.abs(d) <= 1e-12).mean() if n_ok else np.nan,
                    "filter_minus_placebo_%": np.nanmean(pl) * 100 if n_ok else np.nan,
                    "share_beats_placebo": np.nanmean(pl > 0) if n_ok else np.nan,
                    "median_end_none": pd.Series(ends_u).median() if n_ok else pd.NaT,
                    "median_end_filter": pd.Series(ends_f).median() if n_ok else pd.NaT})
            u_all = [seq.net.values[:N_TRADES].sum() for seq in seqs if len(seq) >= N_TRADES]
            for r_ in rows:
                if r_["variant"] == vk and r_["window"] == wname:
                    r_["no_filter_100_sum_%"] = np.mean(u_all) * 100 if u_all else np.nan
    return pd.DataFrame(rows), examples


def main():
    rng = np.random.default_rng(11)
    t, rules, dropped = load()
    res, examples = evaluate(t, rng)
    res = res.merge(rules[["variant", "filter", "skip", "learn_t", "test_t"]],
                    on=["variant", "filter"], how="left")
    plots(res, examples)
    path = OUT_DIR / f"bf_{base.AS_OF:%Y%m%d}.xlsx"
    with pd.ExcelWriter(path) as xl:
        res.round(4).to_excel(xl, sheet_name="Results", index=False)
        pd.DataFrame([
            ("source trades", str(SRC.name)),
            ("overlapping trades dropped", dropped),
            ("trades per comparison", N_TRADES), ("pairs per basket", str(BASKET)),
            ("baskets", N_BASKETS), ("placebo draws per basket", N_PLACEBO),
            ("filter cut-offs", "fixed on Jul 2021 - Dec 2024 trades (filter_search.py)"),
            ("costs", "0.02% per side per leg + 3% p.a. borrow"),
        ], columns=["item", "value"]).to_excel(xl, sheet_name="Config", index=False)
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    print("overlapping trades dropped:", dropped)
    cols = ["variant", "window", "filter", "baskets_with_100", "pass_rate_%",
            "no_filter_100_sum_%", "filter_minus_none_%", "share_filter_loses_less",
            "filter_minus_placebo_%", "share_beats_placebo", "median_end_none",
            "median_end_filter"]
    print(res[cols].round(3).to_string(index=False))
    print(f"Written: {path}")


def plots(res, examples):
    # 1. filter minus no filter and minus placebo, per window (rolling and anchored)
    for vk in ("rolling", "anchored"):
        fig, axes = plt.subplots(1, 2, figsize=(14, 7), gridspec_kw={"wspace": 0.55})
        qp._title(fig, f"Same 100 trades: P&L with the filter minus without ({vk} exit)",
                  f"Mean over random baskets (20 pairs whole history, 50 test only; random start day), sum of net over 100 trades (% of "
                  "one trade's gross). Grey = vs no filter; blue = vs a placebo that drops trades "
                  "at random at the same rate. Label = share of baskets the filter beats the placebo.",
                  top=0.84)
        for ax, w in zip(axes, STARTS):
            d = res[(res.variant == vk) & (res.window == w)].set_index("filter").reindex(FILTERS[::-1])
            yy = np.arange(len(d))
            ax.barh(yy + 0.2, d["filter_minus_none_%"], height=0.38, color="#b5b5b5",
                    label="filter − no filter", zorder=2)
            ax.barh(yy - 0.2, d["filter_minus_placebo_%"], height=0.38, color=dd.SERIES[0],
                    label="filter − placebo", zorder=2)
            for y_, (v, s, n) in enumerate(zip(d["filter_minus_placebo_%"], d["share_beats_placebo"],
                                               d["baskets_with_100"])):
                if np.isfinite(v):
                    ax.annotate(f"{s:.0%}  (n={n})", (max(v, 0), y_ - 0.2), xytext=(4, 0),
                                textcoords="offset points", va="center", fontsize=7,
                                color=dd.TEXT_2)
                else:
                    ax.annotate("too few trades", (0, y_), xytext=(4, 0), textcoords="offset points",
                                va="center", fontsize=7, color=dd.TEXT_2)
            ax.set_yticks(yy, d.index)
            ax.axvline(0, color="#9c9c9c", lw=0.8)
            base_ = res[(res.variant == vk) & (res.window == w)]["no_filter_100_sum_%"].iloc[0]
            ax.set_title(f"{w}\nno filter, first 100 trades: {base_:+.1f}% (mean)", loc="left",
                         fontsize=10.5, color=dd.TEXT, fontweight="bold")
            ax.set_facecolor(dd.SURFACE)
            ax.grid(axis="x", color=dd.GRID, lw=0.8, zorder=0)
            for s_ in ("top", "right", "left"):
                ax.spines[s_].set_visible(False)
            ax.tick_params(colors=dd.TEXT_2, labelsize=8.5, length=0)
            ax.legend(loc="lower left", bbox_to_anchor=(0, -0.13), ncol=2, frameon=False,
                      fontsize=8, labelcolor=dd.TEXT)
        fig.savefig(OUT_DIR / f"bf_bars_{vk}.png", dpi=200, bbox_inches="tight",
                    facecolor=dd.SURFACE)
        plt.close(fig)

    # 2. share of baskets beating no filter vs beating placebo
    fig, ax = plt.subplots(figsize=(11, 6.5))
    qp._title(fig, "How often does a filter help a basket?",
              "Each dot = one filter, exit rule and window. x = share of baskets losing less than "
              "no filter; y = share beating the random-drop placebo. A real filter sits top-right "
              "in BOTH windows.", top=0.85)
    dd._style(ax, "")
    ax.xaxis.set_major_locator(matplotlib.ticker.AutoLocator())
    ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    sty = {("rolling", 0): ("o", dd.SERIES[0]), ("rolling", 1): ("o", dd.SERIES[1]),
           ("anchored", 0): ("s", dd.SERIES[0]), ("anchored", 1): ("s", dd.SERIES[1])}
    for (vk, wi), (mk, col) in sty.items():
        w = list(STARTS)[wi]
        d = res[(res.variant == vk) & (res.window == w)].dropna(subset=["share_beats_placebo"])
        ax.scatter(d.share_filter_loses_less, d.share_beats_placebo, marker=mk, s=45, color=col,
                   edgecolor="white", zorder=3, label=f"{vk} · {w}")
        for _, r_ in d.iterrows():
            if r_.share_beats_placebo >= 0.7 or r_.share_beats_placebo <= 0.3:
                ax.annotate(r_["filter"], (r_.share_filter_loses_less, r_.share_beats_placebo),
                            xytext=(4, 3), textcoords="offset points", fontsize=7, color=dd.TEXT_2)
    ax.axhline(0.5, color="#9c9c9c", lw=0.8)
    ax.axvline(0.5, color="#9c9c9c", lw=0.8)
    ax.set_xlim(-0.02, 1.02)
    ax.set_ylim(-0.02, 1.02)
    ax.set_xlabel("share of baskets: filter loses less than no filter", color=dd.TEXT_2, fontsize=9)
    ax.set_ylabel("share of baskets: filter beats placebo", color=dd.TEXT_2, fontsize=9)
    ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1), frameon=False, fontsize=8,
              labelcolor=dd.TEXT)
    fig.savefig(OUT_DIR / "bf_share.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)

    # 3. example basket: cumulative P&L by trade number
    best = res[(res.variant == "rolling") & (res.window == list(STARTS)[1])] \
        .sort_values("filter_minus_placebo_%", ascending=False)["filter"].head(3).tolist()
    fig, axes = plt.subplots(2, 3, figsize=(14, 7.6), gridspec_kw={"hspace": 0.5, "wspace": 0.25})
    qp._title(fig, "One random basket: cumulative net by trade number (rolling exit)",
              "x = trade count, not time. Black = first 100 trades, no filter; blue = first 100 that "
              "pass the filter; band = 5–95% of 50 random-drop placebos. Top row: whole history, "
              "bottom: test only. Filters = best three in the test.", top=0.86)
    rng = np.random.default_rng(3)
    for row, w in enumerate(STARTS):
        for ax, f in zip(axes[row], best):
            if (w, f) not in examples:
                ax.axis("off")
                continue
            seq, fseq, rate = examples[(w, f)]
            dd._style(ax, f"{f}  ·  {w.split(' ')[0]}")
            ax.xaxis.set_major_locator(matplotlib.ticker.AutoLocator())
            ax.xaxis.set_major_formatter(matplotlib.ticker.ScalarFormatter())
            sims = []
            for _ in range(50):
                m = rng.random(len(seq)) < rate
                if m.sum() >= N_TRADES:
                    sims.append(np.cumsum(seq.net.values[m][:N_TRADES]) * 100)
            if sims:
                sims = np.array(sims)
                ax.fill_between(np.arange(1, N_TRADES + 1), np.percentile(sims, 5, axis=0),
                                np.percentile(sims, 95, axis=0), color="#dfe9f7", lw=0)
            u = np.cumsum(seq.net.values[:N_TRADES]) * 100
            fv = np.cumsum(fseq.net.values[:N_TRADES]) * 100
            ax.plot(np.arange(1, N_TRADES + 1), u, color=dd.TEXT, lw=1.6,
                    label=f"no filter ({u[-1]:+.0f}%, to {seq.signal.iloc[N_TRADES - 1]:%b %y})")
            ax.plot(np.arange(1, N_TRADES + 1), fv, color=dd.SERIES[0], lw=1.8,
                    label=f"filter ({fv[-1]:+.0f}%, to {fseq.signal.iloc[N_TRADES - 1]:%b %y})")
            ax.axhline(0, color="#bdbdbd", lw=0.8)
            ax.legend(loc="lower left", frameon=False, fontsize=7.5, labelcolor=dd.TEXT)
    fig.savefig(OUT_DIR / "bf_example.png", dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)


import matplotlib.ticker  # noqa: E402

if __name__ == "__main__":
    main()
