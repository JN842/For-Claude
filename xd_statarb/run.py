"""Run the whole study and write output/.

    python run.py                    # Yahoo prices, A = latest legal announcement day (rule)
    python run.py --api api.csv      # A from the internal API (announceDate/boardDate)
    python run.py --download         # refresh the Yahoo cache first

``api.csv`` is ``dividend_api.fetch_dividends(symbols, token)[0].to_csv(...)``
for the symbols in sect2.json (run on the office network).
"""

import argparse
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from data import Market, yahoo_events, announce_from_api, download_prices
from events import build, add_surprise, placebo, expected_design, event_paths
from stats import table, fmt, net, t_cluster

warnings.filterwarnings("ignore", category=RuntimeWarning)
OUT = Path(__file__).resolve().parent / "output"
MAIN = "trade_spread_beta"
Y3, Y4 = 0.03, 0.04


def md(df):
    return fmt(df).to_markdown()


def section(title, body):
    return f"\n### {title}\n\n{body}\n"


def capacity(S, share):
    """THB that fits per XD season if each trade is `share` of the long leg's ADV."""
    c = S.assign(size=S.adv_thb * share, yr=S.X.dt.year)
    by = c.groupby(["yr", "season"]).agg(n=("size", "size"), total_mthb=("size", lambda x: x.sum() / 1e6),
                                         median_trade_mthb=("size", lambda x: x.median() / 1e6))
    return by


def chart(paths_by_group, title, xlabel, path, vline_label):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    colors = {"yield ≥3%": "#257de0", "yield <3%": "#f47230", "placebo (yield ≥3%)": "#8c8c8c"}
    fig, ax = plt.subplots(figsize=(8, 4.5), dpi=150)
    for name, P in paths_by_group.items():
        if P.empty:
            continue
        mean = P.mean(axis=1).sort_index()
        cum = 100 * mean.cumsum()
        ax.plot(cum.index, cum.values, lw=2, color=colors.get(name, "#257de0"),
                label=f"{name} (n={P.shape[1]})")
        ax.annotate(f"{cum.iloc[-1]:+.1f}%", (cum.index[-1], cum.iloc[-1]),
                    xytext=(4, 0), textcoords="offset points", va="center", fontsize=8, color="#191919")
    ax.axvline(0, color="#666666", lw=1, ls="--")
    ax.text(0.3, ax.get_ylim()[1], vline_label, va="top", fontsize=8, color="#666666")
    ax.axhline(0, color="#cccccc", lw=1)
    ax.set_xlabel(xlabel)
    ax.set_ylabel("cumulative beta-hedged spread (%)")
    ax.set_title(title, fontsize=10, loc="left")
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.grid(axis="y", color="#eeeeee")
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def verdict(S, P, label):
    """Pre-registered criteria of brief 5.6 on the net spread."""
    S = S.assign(net=net(S, MAIN, "trade_hold", beta_col="trade_beta_peer"))
    S = S[S.net.notna()]
    rows = []
    a = table(S, "net").iloc[0]
    rows.append(("mean after costs > 0", f"{a['mean%']:+.2f}%", a["mean%"] > 0))
    rows.append(("t (month cluster) ≥ 2, after costs", f"{a['t_cl']:.2f}", a["t_cl"] >= 2))
    g = table(S, MAIN).iloc[0]
    rows.append(("(info) t cluster before costs", f"{g['t_cl']:.2f}", g["t_cl"] >= 2))
    per = table(S, "net", "period")
    rows.append(("same sign 2015-20 and 2021-26 (net)",
                 " / ".join(f"{p}: {v:+.2f}% (t_cl {t:.1f})" for p, v, t in zip(per.index, per["mean%"], per["t_cl"])),
                 bool((per["mean%"] > 0).all())))
    x = table(S[S.sector != "PROP"], "net").iloc[0]
    rows.append(("positive ex-property (net)", f"{x['mean%']:+.2f}% (t_cl {x['t_cl']:.2f})", x["mean%"] > 0))
    p = table(P[P.yield_A >= Y3], MAIN).iloc[0]
    rows.append(("placebo shows nothing (|t_cl| < 2, gross)", f"{p['mean%']:+.2f}% (t_cl {p['t_cl']:.2f})", abs(p["t_cl"]) < 2))
    V = pd.DataFrame(rows, columns=["criterion", "value", "pass"])
    V["pass"] = V["pass"].map({True: "✅", False: "❌"})
    return f"**{label}**\n\n" + V.to_markdown(index=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", help="CSV from dividend_api.fetch_dividends")
    ap.add_argument("--download", action="store_true")
    args = ap.parse_args()
    OUT.mkdir(exist_ok=True)
    if args.download:
        download_prices()

    m = Market()
    ev = yahoo_events(m)
    a_col, tag = "i_a_rule", "rule"
    if args.api:
        ev = announce_from_api(pd.read_csv(args.api), m, ev)
        a_col, tag = "i_a_api", "api"
    E = add_surprise(build(m, ev, a_col))
    E["exp_yield_A"] = E.dps_prev / E.px_A
    E = E.sort_values(["X", "sym"])
    E.drop(columns=[c for c in E if c.startswith("i_")]).to_csv(OUT / f"events_{tag}.csv", index=False)
    P = placebo(m, E)
    D = expected_design(m)
    D.to_csv(OUT / "expected_trades.csv", index=False)

    S3, S4, L3 = E[E.yield_A >= Y3], E[E.yield_A >= Y4], E[E.yield_A < Y3]
    rep = [f"# XD stat-arb results (A source: `{tag}`)\n",
           f"Events with price data: {len(E)}  |  yield@A ≥3%: {len(S3)}  |  ≥4%: {len(S4)}\n"]

    rep.append(section("Gap X − A (trading days)", md(E.gap.describe().to_frame().T)))
    rep.append(section("Hedge diagnostics (trade window, yield ≥3%)",
                       md(S3[["trade_n_peers", "trade_beta_peer", "trade_beta_mkt", "trade_hold"]].describe().T)))

    # all windows x hedges x selection
    blocks = []
    for w in ["pre_a", "react", "trade", "post", "x21", "x11", "x6"]:
        for hd in ["beta", "ew", "mkt"]:
            c = f"{w}_spread_{hd}"
            if c not in E:
                continue
            for name, sub in [("y≥3%", S3), ("y≥4%", S4), ("y<3%", L3)]:
                r = table(sub, c).iloc[0]
                blocks.append({"window": w, "hedge": hd, "select": name, **r})
    rep.append(section("All windows × hedge × selection (gross, log spread)",
                       md(pd.DataFrame(blocks).set_index(["window", "hedge", "select"]))))

    S3n = S3.assign(net=net(S3, MAIN, "trade_hold", beta_col="trade_beta_peer"))
    rep.append(section("Main test by period (gross)", md(table(S3, MAIN, "period"))))
    rep.append(section("Main test by period (net of 0.4% + SBL 3% p.a.)", md(table(S3n, "net", "period"))))
    rep.append(section("Main test ex-property (gross / net)",
                       md(pd.concat([table(S3[S3.sector != "PROP"], MAIN).rename(index={"all": "gross"}),
                                     table(S3n[S3n.sector != "PROP"], "net").rename(index={"all": "net"})]))))
    rep.append(section("Main test by season (proxy for final vs interim)", md(table(S3, MAIN, "season"))))
    S3s = S3.assign(surp=pd.cut(S3.surprise, [-np.inf, -0.001, 0.001, np.inf], labels=["DPS down", "same", "DPS up"]))
    rep.append(section("Main test by dividend surprise vs same slot last year", md(table(S3s, MAIN, "surp"))))
    rep.append(section("Main test by sector", md(table(S3, MAIN, "sector"))))
    if "dividendType" in E:
        rep.append(section("Main test by dividend type (API)", md(table(S3, MAIN, "dividendType"))))

    sens = []
    for cost in [0.0, 0.002, 0.004, 0.006, 0.008, 0.010]:
        x = S3.assign(n=net(S3, MAIN, "trade_hold", cost=cost, beta_col="trade_beta_peer"))
        r = table(x, "n").iloc[0]
        sens.append({"round-trip cost %": 100 * cost, "mean%": r["mean%"], "t": r["t"], "t_cl": r["t_cl"]})
    rep.append(section("Cost sensitivity (main test, SBL 3% p.a. always on)", md(pd.DataFrame(sens).set_index("round-trip cost %"))))

    P3 = P[P.yield_A >= Y3]
    rep.append(section("Placebo (fake X ±60 trading days, same stocks & gap, yield ≥3%)",
                       md(pd.concat([table(P3, MAIN).rename(index={"all": "trade window"}),
                                     table(P3, "post_spread_beta").rename(index={"all": "post window"}),
                                     table(P3, MAIN, "shift")]))))

    for th in [Y3, Y4]:
        Q = D[D.exp_yield >= th]
        Qn = Q.assign(net=net(Q, MAIN, "trade_hold", beta_col="trade_beta_peer"))
        rep.append(section(f"5.3 Expected-dividend design, expected yield ≥{int(th*100)}% (enter X̂−20, last year's calendar)",
                           md(pd.concat([table(Q, MAIN).rename(index={"all": "gross"}),
                                         table(Qn, "net").rename(index={"all": "net"}),
                                         table(Q, MAIN, "period"),
                                         table(Qn[Qn.sector != "PROP"], "net").rename(index={"all": "net ex-PROP"}),
                                         table(Q, MAIN, "showed_up").rename(index={True: "dividend came", False: "no dividend in window"})]))))
    rep.append(section("5.3 calendar accuracy", md(D[["xd_error_days"]].describe().T) +
                       f"\n\nShare of projected slots where a dividend arrived: {100*D.showed_up.mean():.1f}%"))

    for share in [0.05, 0.10]:
        cap = capacity(S3, share)
        rep.append(section(f"Capacity at {int(share*100)}% of long-leg ADV per trade (yield ≥3%, MTHB)",
                           md(cap)))

    rep.append("\n## Pre-registered verdict (brief 5.6)\n")
    rep.append(verdict(S3, P, f"Main: [A close, X−1 close], yield@A ≥3%, beta-hedged peers, A = {tag}"))
    (OUT / f"results_{tag}.md").write_text("\n".join(rep))

    # charts
    pa = {"yield ≥3%": event_paths(m, S3, "A", 20, 30), "yield <3%": event_paths(m, L3, "A", 20, 30)}
    chart(pa, f"Cumulative spread, anchored at A ({tag}); each event stops at X−1",
          "trading days from A", OUT / f"chart_anchor_A_{tag}.png", "A")
    px = {"yield ≥3%": event_paths(m, S3, "X", 30, 10), "yield <3%": event_paths(m, L3, "X", 30, 10)}
    chart(px, "Cumulative spread, anchored at XD day", "trading days from X",
          OUT / f"chart_anchor_X_{tag}.png", "X (ex-date)")
    print((OUT / f"results_{tag}.md").read_text())


if __name__ == "__main__":
    main()
