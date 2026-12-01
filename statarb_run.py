"""Run the SET100/SET50 stat-arb study and write charts + tables.

    python statarb_run.py                     # ETF proxies from Yahoo
    python statarb_run.py --csv my_index.csv  # your own index closes
                                              # (columns: date,set100,set50)

Outputs go to ``statarb_output/``.
"""

import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm
import numpy as np
import pandas as pd

import set_statarb as sa


OUT = Path("statarb_output")
IN_SAMPLE = ("2017-01-01", "2022-12-31")
OUT_OF_SAMPLE = ("2023-01-01", None)

LOOKBACKS = [10, 20, 30, 40, 60, 90, 120]
ENTRIES = [1.0, 1.25, 1.5, 1.75, 2.0]
MIN_TRADES_PA = 10

# chart palette (validated reference palette, light mode)
INK, INK_2, GRID = "#191919", "#666666", "#e5e5e5"
BLUE, ORANGE, GRAY = "#257de0", "#f47230", "#8c8c8c"
DIVERGING = LinearSegmentedColormap.from_list(
    "div", ["#dc3c3d", "#efefef", "#1b64be"])
SEQUENTIAL = LinearSegmentedColormap.from_list("seq", ["#cce3fd", "#0e3d7e"])

plt.rcParams.update({
    "font.family": ["Loma", "DejaVu Sans"],
    "font.size": 10, "axes.edgecolor": GRID, "axes.labelcolor": INK_2,
    "xtick.color": INK_2, "ytick.color": INK_2, "axes.grid": True,
    "grid.color": GRID, "grid.linewidth": 0.6, "axes.spines.top": False,
    "axes.spines.right": False, "axes.titlesize": 12,
    "axes.titleweight": "bold", "axes.titlecolor": INK, "axes.titlelocation": "left",
    "figure.facecolor": "white", "savefig.dpi": 160,
})


def robust_choice(grid, exit_level):
    """Setting whose 3x3 neighbourhood has the best mean Sharpe, among
    settings that trade at least MIN_TRADES_PA a year.  A single best cell
    of a noisy grid is mostly luck; a good neighbourhood is less so."""
    sub = grid[grid["exit"] == exit_level]
    sharpe = sub.pivot(index="lookback", columns="entry", values="sharpe")
    trades = sub.pivot(index="lookback", columns="entry", values="trades_pa")
    smooth = sharpe.copy()
    for i in range(len(sharpe)):
        for j in range(sharpe.shape[1]):
            smooth.iloc[i, j] = np.nanmean(
                sharpe.iloc[max(i - 1, 0):i + 2, max(j - 1, 0):j + 2].values)
    smooth = smooth.where(trades >= MIN_TRADES_PA)
    lookback, entry = smooth.stack().idxmax()
    return int(lookback), float(entry), smooth


def heatmaps(grid, exit_level, chosen, path):
    sub = grid[grid["exit"] == exit_level]
    sharpe = sub.pivot(index="lookback", columns="entry", values="sharpe")
    trades = sub.pivot(index="lookback", columns="entry", values="trades_pa")
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6))
    limit = max(0.5, np.nanmax(np.abs(sharpe.values)))
    panels = [
        (axes[0], sharpe, DIVERGING, TwoSlopeNorm(0, -limit, limit),
         "Sharpe (in-sample 2017–2022)", "{:+.2f}"),
        (axes[1], trades, SEQUENTIAL, None, "เทรดต่อปี (in-sample)", "{:.0f}"),
    ]
    for ax, data, cmap, norm, title, fmt in panels:
        image = ax.imshow(data.values, cmap=cmap, norm=norm, aspect="auto")
        ax.set_xticks(range(data.shape[1]), [f"{e:g}" for e in data.columns])
        ax.set_yticks(range(data.shape[0]), data.index)
        ax.set_xlabel("entry |z|")
        ax.set_ylabel("lookback L (วัน)")
        ax.grid(False)
        ax.set_title(title)
        for (i, j), value in np.ndenumerate(data.values):
            rgba = image.cmap(image.norm(value))
            light = 0.299 * rgba[0] + 0.587 * rgba[1] + 0.114 * rgba[2] > 0.55
            ax.text(j, i, fmt.format(value), ha="center", va="center",
                    fontsize=9, color=INK if light else "white")
        i = list(data.index).index(chosen[0])
        j = list(data.columns).index(chosen[1])
        ax.add_patch(plt.Rectangle((j - 0.5, i - 0.5), 1, 1, fill=False,
                                   edgecolor=INK, linewidth=2))
    fig.suptitle(f"ยิ่ง entry ต่ำ/lookback สั้น ยิ่งเทรดบ่อย — แต่ edge ต่อเทรดลดลง"
                 f"  (exit = {exit_level:g}, กรอบ = ค่าที่เลือก)",
                 x=0.01, ha="left", color=INK_2, fontsize=10)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def spread_chart(frame, params, path):
    spread = frame["spread"] * 100
    mean = spread.rolling(params.lookback).mean()
    std = spread.rolling(params.lookback).std()
    fig, (top, bottom) = plt.subplots(
        2, 1, figsize=(11, 6.4), sharex=True,
        gridspec_kw={"height_ratios": [1.1, 1]})
    top.fill_between(spread.index, mean - params.entry * std,
                     mean + params.entry * std, color=BLUE, alpha=0.12,
                     linewidth=0, label=f"mean ± {params.entry:g}σ")
    top.plot(spread.index, spread, color=INK, linewidth=1, label="spread")
    top.plot(mean.index, mean, color=BLUE, linewidth=1.5,
             label=f"rolling mean {params.lookback}d")
    top.set_title("Spread = Σ(r_SET100 − β·r_SET50)  [% สะสม]")
    top.legend(loc="lower left", frameon=False, ncol=3)

    z = frame["z"]
    bottom.plot(z.index, z, color=INK, linewidth=0.8)
    for level, style in [(params.entry, "--"), (-params.entry, "--"),
                         (params.stop, ":"), (-params.stop, ":")]:
        bottom.axhline(level, color=ORANGE if style == "--" else GRAY,
                       linewidth=1.2, linestyle=style)
    bottom.axhline(0, color=INK_2, linewidth=0.8)
    outside = (z.abs() > params.entry).mean() * 100
    bottom.set_title(
        f"z-score (L={params.lookback})  — อยู่นอก ±{params.entry:g} "
        f"{outside:.0f}% ของเวลา, เส้นจุด = stop ±{params.stop:g}")
    bottom.set_ylim(-4.5, 4.5)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def equity_chart(curves, path, oos_start):
    fig, ax = plt.subplots(figsize=(11, 5.2))
    ax.axvspan(pd.Timestamp(oos_start), max(c.index[-1] for c, *_ in curves),
               color=GRAY, alpha=0.08, linewidth=0)
    ax.text(pd.Timestamp(oos_start), 1.0, "  out-of-sample",
            transform=ax.get_xaxis_transform(), va="top", color=INK_2)
    for equity, label, color, style in curves:
        ax.plot(equity.index, equity * 100, color=color, linewidth=2,
                linestyle=style)
        ax.annotate(f"{label}  {equity.iloc[-1] * 100:+.0f}%",
                    (equity.index[-1], equity.iloc[-1] * 100),
                    xytext=(6, 0), textcoords="offset points", va="center",
                    color=INK, fontsize=9)
    ax.axhline(0, color=INK_2, linewidth=0.8)
    ax.set_ylabel("กำไรสะสม (% ของ notional ขา SET100)")
    ax.set_title("Equity curve (หลังต้นทุน, ไม่ทบต้น)")
    ax.margins(x=0.02)
    fig.subplots_adjust(right=0.72)
    fig.savefig(path)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv")
    parser.add_argument("--cost-bps", type=float, default=2.0)
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)

    if args.csv:
        prices, clean_log = sa.load_csv(args.csv), {}
        source = args.csv
    else:
        prices, clean_log = sa.load_pair(cache=OUT / "prices.csv")
        source = "Yahoo ETF proxies " + str(sa.DEFAULT_TICKERS)
    base = sa.Params(cost_bps=args.cost_bps, max_hold=30)
    spread_frame = sa.build_spread(prices, base.beta_window)

    diagnostics = sa.spread_diagnostics(spread_frame, LOOKBACKS)
    diagnostics.to_csv(OUT / "diagnostics.csv")

    grid = sa.grid_search(prices, LOOKBACKS, ENTRIES, exits=(0.0, 0.5),
                          base=base, start=IN_SAMPLE[0], end=IN_SAMPLE[1])
    grid.to_csv(OUT / "grid_in_sample.csv", index=False)

    best = None
    for exit_level in (0.0, 0.5):
        lookback, entry, smooth = robust_choice(grid, exit_level)
        score = smooth.loc[lookback, entry]
        if best is None or score > best[0]:
            best = (score, lookback, entry, exit_level)
    _, lookback, entry, exit_level = best
    chosen = sa.Params(**{**base.__dict__, "lookback": lookback,
                          "entry": entry, "exit": exit_level})
    frequent = sa.Params(**{**base.__dict__, "lookback": 20, "entry": 1.0})
    same_close = sa.Params(**{**frequent.__dict__, "lag": 0})

    runs = {
        f"เลือก: L={lookback}, z±{entry:g}, exit {exit_level:g}": chosen,
        "เทรดบ่อย: L=20, z±1": frequent,
        "เทรดบ่อย แต่เข้าที่ราคาปิดเดียวกับสัญญาณ (ทำจริงไม่ได้)": same_close,
    }
    rows, curves = [], []
    styles = [(BLUE, "-"), (ORANGE, "-"), (GRAY, "--")]
    for (name, params), (color, style) in zip(runs.items(), styles):
        frame, trades = sa.backtest(prices, params, spread_frame)
        for period, (start, end) in [("in-sample", IN_SAMPLE),
                                     ("out-of-sample", OUT_OF_SAMPLE),
                                     ("all", (None, None))]:
            rows.append({"strategy": name, "period": period,
                         **sa.performance(frame, trades, start, end)})
        curves.append((frame["equity"], name.split(":")[0].split(" แต่")[0]
                       if "ทำจริงไม่ได้" not in name else "lag 0 (ทำจริงไม่ได้)",
                       color, style))
        if params is chosen:
            spread_chart(frame, params, OUT / "1_spread_zscore.png")
            trades.to_csv(OUT / "trades_chosen.csv", index=False)
            frame.to_csv(OUT / "daily_chosen.csv")
    summary = pd.DataFrame(rows)
    summary.to_csv(OUT / "summary.csv", index=False)
    heatmaps(grid, exit_level, (lookback, entry), OUT / "2_grid.png")
    equity_chart(curves, OUT / "3_equity.png", OUT_OF_SAMPLE[0])

    pd.set_option("display.width", 200)
    pd.set_option("display.max_columns", 20)
    print("source:", source)
    print("cleaning:", clean_log)
    print(diagnostics.round(3).to_string())
    print(summary.round(2).to_string())


if __name__ == "__main__":
    main()
