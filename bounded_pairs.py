"""Pairs that fail cointegration but whose z-score stays in a band.

Windows are the pair screen's: training = formation (Nov 2023 - Nov 2025),
test = validation (Dec 2025 - Nov 2026).  The hedge ratio (OLS, dependent
stock from the screen), mean and sd come from training only and are held
fixed in the test window.

* fails cointegration: Engle-Granger p >= 0.05 in both orderings and
  Johansen trace below its 95% value (pair screen results).
* bounded in training: max |z| <= TRAIN_MAX_Z, z crosses zero at least
  MIN_CROSS_TRAIN times, hedge ratio >= MIN_BETA.
* bounded in test (same band as training): |z| <= 3 on at least
  TEST_IN_BAND of days, |mean z| <= TEST_MAX_MEAN, sd of z within
  TEST_SD_RANGE, and at least MIN_CROSS_TEST zero crossings.

Test A: of the pairs bounded in training (chosen without the test data),
how many stay bounded in the test window - compared with cointegrated
pairs (pair screen in-sample pass).
Test B: pairs bounded in both windows, ranked by stability (not by P&L),
with z-score and equity charts (fixed hedge, entry |z| 2, exit 0, stop 4,
costs 0.02% per side per leg + 3% p.a. borrow).

Writes cointegration_output/bounded_<date>.xlsx and bounded_*.png.
"""

import warnings

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import basket_deepdive as dd
import cointegration_set100 as base
import pairs_backtest as pb

warnings.simplefilter("ignore")

pb.COST, pb.BORROW = 0.0002, 0.03          # real costs
TRAIN = base.WINDOWS["formation"]
TEST = base.WINDOWS["validation"]
TRAIN_MAX_Z = 3.0
MIN_CROSS_TRAIN = 20
TEST_IN_BAND = 0.95
TEST_MAX_MEAN = 0.5
TEST_SD_RANGE = (0.7, 1.3)    # same spread of z as in training
MIN_BETA = 0.3                # a real hedge, not one stock on its own
MIN_CROSS_TEST = 6
N_CHARTS = 6
OUT_DIR = base.OUT_DIR


def crossings(z):
    s = np.sign(z)
    s = s[s != 0]
    return int((s[1:] != s[:-1]).sum())


def pair_stats(logp, y, x):
    tr = logp.loc[TRAIN[0]:TRAIN[1], [y, x]].dropna()
    te = logp.loc[TEST[0]:TEST[1], [y, x]].dropna()
    if len(tr) < 400 or len(te) < 200:
        return None
    beta, alpha = np.polyfit(tr[x], tr[y], 1)
    s_tr = tr[y] - beta * tr[x]
    mu, sd = s_tr.mean(), s_tr.std()
    z_tr = ((s_tr - mu) / sd).values
    z_te = ((te[y] - beta * te[x] - mu) / sd).values
    return {
        "Y": y, "X": x, "beta": beta, "mu": mu, "sd": sd,
        "train_max_abs_z": np.abs(z_tr).max(),
        "train_crossings": crossings(z_tr),
        "test_in_band": (np.abs(z_te) <= 3).mean(),
        "test_mean_z": z_te.mean(),
        "test_sd_z": z_te.std(),
        "test_max_abs_z": np.abs(z_te).max(),
        "test_crossings": crossings(z_te),
        "test_end_z": z_te[-1],
    }


def backtest_pair(close, row, start, end):
    prices = close[[row.Y, row.X]].dropna()
    w = np.array([1.0, -row.beta])
    params = pd.DataFrame(index=prices.index, dtype=object)
    params["w"] = [w] * len(prices)
    params["mu"], params["sd"] = row.mu, row.sd
    daily, trades = pb.backtest(prices, params, start, end)
    return daily, trades, pb.metrics(daily, trades)


def plot_pair(close, row, res_tr, res_te, path):
    logp = np.log(close[[row.Y, row.X]].dropna())
    s = logp[row.Y] - row.beta * logp[row.X]
    z = ((s - row.mu) / row.sd).loc[TRAIN[0]:TEST[1]]
    fig, axes = plt.subplots(2, 1, figsize=(11, 7.5), sharex=True,
                             gridspec_kw={"hspace": 0.4,
                                          "height_ratios": [1.2, 1]})
    fig.patch.set_facecolor(dd.SURFACE)
    fig.subplots_adjust(top=0.85)
    m_tr, m_te = res_tr[2], res_te[2]
    fig.suptitle(f"{row.Y} / {row.X}  (hedge {row.beta:.2f})", x=0.06,
                 y=0.985, va="top", ha="left", fontsize=15, color=dd.TEXT,
                 fontweight="bold")
    fig.text(0.06, 0.935, va="top", fontsize=9.5, color=dd.TEXT_2, s=(
        f"Not cointegrated in training (EG p {row.eg_p_a_on_b:.2f} / "
        f"{row.eg_p_b_on_a:.2f}, Johansen fail).  Test window: "
        f"|z|≤3 on {row.test_in_band:.0%} of days, mean z {row.test_mean_z:+.2f}, "
        f"sd z {row.test_sd_z:.2f}, "
        f"{row.test_crossings} zero crossings."))

    ax = axes[0]
    dd._style(ax, "z-score with fixed training hedge, mean and sd")
    ax.axvspan(TEST[0], TEST[1], color=dd.OOS_FILL, zorder=0, lw=0)
    for lv, ls in [(2, "--"), (-2, "--"), (3, ":"), (-3, ":")]:
        ax.axhline(lv, color="#9c9c9c", lw=0.9, ls=ls)
    ax.axhline(0, color="#bdbdbd", lw=0.8)
    ax.plot(z.index, z.clip(-5, 5), color="#4d4d4d", lw=1.0)
    for res, label_done in [(res_tr, False), (res_te, True)]:
        tr = res[1]
        if not len(tr):
            continue
        for side, color, marker in [("long spread", dd.SERIES[0], "^"),
                                    ("short spread", dd.SERIES[1], "v")]:
            t = tr[tr.side == side]
            x = pd.to_datetime(t.entry_date)
            ax.scatter(x, z.reindex(x).clip(-5, 5), marker=marker, s=55,
                       color=color, edgecolor="white", linewidth=1.2,
                       zorder=4, label=None if label_done else f"enter {side}")
    ax.set_ylim(-5, 5)
    ax.legend(loc="upper left", frameon=False, fontsize=8.5, ncol=2,
              labelcolor=dd.TEXT)
    ax.text(0.995, 0.03, "grey band = test window · dashed ±2 entry · "
            "dotted ±3 band", transform=ax.transAxes, ha="right",
            fontsize=8, color=dd.TEXT_2,
            bbox=dict(facecolor=dd.SURFACE, edgecolor="none", pad=1.5))

    ax = axes[1]
    dd._style(ax, "Cumulative net P&L, % of gross notional")
    ax.axvspan(TEST[0], TEST[1], color=dd.OOS_FILL, zorder=0, lw=0)
    eq_tr = res_tr[0].equity * 100
    eq_te = res_te[0].equity * 100
    ax.plot(eq_tr.index, eq_tr, color=dd.SERIES[1], lw=1.6,
            label=f"training, in-sample fit ({m_tr['total_net']:+.1%}, "
                  f"{pb._n(m_tr['trades'])})")
    ax.plot(eq_te.index, eq_te, color=dd.SERIES[0], lw=1.8,
            label=f"test, out-of-sample ({m_te['total_net']:+.1%}, "
                  f"{pb._n(m_te['trades'])}, max DD "
                  f"{m_te['max_drawdown']:.1%})")
    ax.axhline(0, color="#bdbdbd", lw=0.8)
    ax.legend(loc="upper left", frameon=False, fontsize=8.5,
              labelcolor=dd.TEXT)
    for a in axes:
        a.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 4, 7, 10]))
        a.xaxis.set_major_formatter(mdates.DateFormatter("%b %y"))
    axes[-1].set_xlim(TRAIN[0], TEST[1] + pd.Timedelta(days=20))
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor=dd.SURFACE)
    plt.close(fig)


def main():
    close = pd.read_csv(OUT_DIR / "set100_close_6y.csv", index_col=0,
                        parse_dates=True).drop(columns=["^SET"],
                                               errors="ignore").ffill(limit=5)
    logp = np.log(close)
    screen = pd.read_csv(OUT_DIR / f"cointegration_set100_{base.AS_OF:%Y%m%d}.csv")
    screen = screen[screen.stock_a.isin(close.columns)
                    & screen.stock_b.isin(close.columns)]

    rows = []
    for r in screen.itertuples():
        y = r.dependent
        x = r.stock_b if y == r.stock_a else r.stock_a
        st = pair_stats(logp, y, x)
        if st is None:
            continue
        st.update(stock_a=r.stock_a, stock_b=r.stock_b,
                  eg_p_a_on_b=r.eg_p_a_on_b, eg_p_b_on_a=r.eg_p_b_on_a,
                  johansen_pass=r.johansen_pass,
                  cointegrated=bool(r.pass_insample),
                  not_cointegrated=bool((r.eg_p_min >= 0.05)
                                        and not r.johansen_pass),
                  same_sector=r.sector_a == r.sector_b,
                  sector=f"{r.sector_a} | {r.sector_b}")
        rows.append(st)
    df = pd.DataFrame(rows)
    df["bounded_train"] = ((df.train_max_abs_z <= TRAIN_MAX_Z)
                           & (df.train_crossings >= MIN_CROSS_TRAIN)
                           & (df.beta >= MIN_BETA))
    df["bounded_test"] = ((df.test_in_band >= TEST_IN_BAND)
                          & (df.test_mean_z.abs() <= TEST_MAX_MEAN)
                          & df.test_sd_z.between(*TEST_SD_RANGE)
                          & (df.test_crossings >= MIN_CROSS_TEST))

    # Test A: does "bounded in training" predict "bounded in test"?
    groups = {
        "all pairs": df,
        "cointegrated (screen pass)": df[df.cointegrated],
        "not cointegrated": df[df.not_cointegrated],
        "not cointegrated & bounded in training": df[df.not_cointegrated & df.bounded_train],
        "cointegrated & bounded in training": df[df.cointegrated & df.bounded_train],
    }
    test_a = pd.DataFrame([{
        "group": g, "pairs": len(d),
        "bounded_in_test": int(d.bounded_test.sum()),
        "rate": d.bounded_test.mean() if len(d) else np.nan,
        "median_test_in_band": d.test_in_band.median(),
        "median_abs_test_mean_z": d.test_mean_z.abs().median(),
    } for g, d in groups.items()])

    # Test B: bounded in both, not cointegrated; backtests
    both = df[df.not_cointegrated & df.bounded_train & df.bounded_test].copy()
    both["stability"] = -(both.test_mean_z.abs() + (both.test_sd_z - 1).abs()
                          + (1 - both.test_in_band) * 5)
    both = both.sort_values("stability", ascending=False)
    bt = []
    for r in both.itertuples():
        res_te = backtest_pair(close, r, TEST[0], TEST[1])
        res_tr = backtest_pair(close, r, TRAIN[0], TRAIN[1])
        bt.append({"Y": r.Y, "X": r.X,
                   "test_net": res_te[2]["total_net"],
                   "test_trades": res_te[2]["trades"],
                   "test_win": res_te[2]["win_rate"],
                   "test_max_dd": res_te[2]["max_drawdown"],
                   "test_sharpe": res_te[2]["sharpe"],
                   "train_net_insample": res_tr[2]["total_net"],
                   "train_trades": res_tr[2]["trades"]})
    both = both.merge(pd.DataFrame(bt), on=["Y", "X"])

    # Same backtest for every "bounded in training" non-cointegrated pair,
    # chosen without test data: the honest number.
    honest = []
    for r in df[df.not_cointegrated & df.bounded_train].itertuples():
        m = backtest_pair(close, r, TEST[0], TEST[1])[2]
        honest.append({"Y": r.Y, "X": r.X, "test_net": m["total_net"],
                       "test_trades": m["trades"],
                       "bounded_test": r.bounded_test})
    honest = pd.DataFrame(honest)

    # charts: the most stable pairs, plus any same-sector pair and any pair
    # inside the ERW-AWC-CRC triangle (chosen by rule, not by P&L)
    triangle = {"ERW", "AWC", "CRC"}
    extra = both[both.same_sector
                 | (both.Y.isin(triangle) & both.X.isin(triangle))]
    to_chart = pd.concat([both.head(N_CHARTS), extra]).drop_duplicates(["Y", "X"])
    charts = []
    for i, r in enumerate(to_chart.itertuples(), start=1):
        res_te = backtest_pair(close, r, TEST[0], TEST[1])
        res_tr = backtest_pair(close, r, TRAIN[0], TRAIN[1])
        path = OUT_DIR / f"bounded_{i}_{r.Y}_{r.X}.png"
        plot_pair(close, r, res_tr, res_te, path)
        charts.append(path.name)

    out = OUT_DIR / f"bounded_{base.AS_OF:%Y%m%d}.xlsx"
    cols = ["Y", "X", "sector", "same_sector", "beta", "eg_p_a_on_b",
            "eg_p_b_on_a", "train_max_abs_z", "train_crossings",
            "test_in_band", "test_mean_z", "test_sd_z", "test_max_abs_z",
            "test_crossings", "test_end_z"]
    with pd.ExcelWriter(out) as xl:
        test_a.round(3).to_excel(xl, sheet_name="Train_predicts_test", index=False)
        both[cols + ["test_net", "test_trades", "test_win", "test_max_dd",
                     "test_sharpe", "train_net_insample", "train_trades"]] \
            .round(4).to_excel(xl, sheet_name="Bounded_both", index=False)
        honest.round(4).to_excel(xl, sheet_name="Bounded_train_backtest", index=False)
        df[cols + ["cointegrated", "not_cointegrated", "bounded_train",
                   "bounded_test"]].round(4).to_excel(xl, sheet_name="All_pairs",
                                                      index=False)

    pd.set_option("display.width", 250)
    print(test_a.round(3).to_string(index=False))
    print("\nHonest: not cointegrated & bounded in training, test backtest:")
    print(f"  pairs {len(honest)}, median net {honest.test_net.median():.2%}, "
          f"mean {honest.test_net.mean():.2%}, share>0 {(honest.test_net > 0).mean():.0%}")
    print(f"  of which bounded in test: {honest.bounded_test.sum()}, their median "
          f"net {honest[honest.bounded_test].test_net.median():.2%}; others "
          f"{honest[~honest.bounded_test].test_net.median():.2%}")
    show = both[["Y", "X", "sector", "beta", "test_sd_z", "train_max_abs_z",
                 "train_crossings", "test_in_band", "test_mean_z",
                 "test_crossings", "test_end_z", "test_net", "test_trades",
                 "test_win", "test_max_dd", "train_net_insample"]]
    print(f"\nBounded in both & not cointegrated: {len(both)}")
    print(show.head(20).round(3).to_string(index=False))
    print("charts:", charts)
    print(f"Written: {out}")


if __name__ == "__main__":
    main()
