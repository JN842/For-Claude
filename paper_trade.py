"""Paper trading of the frozen SET100 quarterly adaptive pairs spec (v1).

Run once a day after the SET close (17:30 Bangkok or later):

    python3 paper_trade.py            # download prices, update the book, write the report
    python3 paper_trade.py --no-download

What it does
  1  downloads daily open/close (dividend adjusted) and raw close from Yahoo
     for every SET100 name since 2018; a bar for today is dropped before 17:30
     Bangkok time, because it is not final
  2  picks the quarter's pairs once, from data before the quarter starts, and
     stores them in paper/quarters/<quarter>.json; later runs never re-pick
  3  re-runs the quarter for those pairs with the frozen rules and reads off
     the position of each pair and the order for the next session's close
  4  appends new orders, entries and exits to paper/orders.csv and
     paper/ledger.csv (never rewritten), the daily book to paper/nav.csv,
     and writes paper/REPORT.md

The spec and the risk limits are in paper/SPEC.md. Any change to them is a
new version and restarts the paper record.
"""

import argparse
import datetime as dt
import hashlib
import json
import warnings
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

import gpt_replica as g

warnings.simplefilter("ignore")
ROOT = Path(__file__).resolve().parent
PAPER = ROOT / "paper"
DATA = PAPER / "data"
QDIR = PAPER / "quarters"
BKK = ZoneInfo("Asia/Bangkok")

SPEC = {
    "version": "v1",
    "rearm": 1.25, "cw": 90, "entry": 1.5, "min_rev": 2.5,
    "fit": 250, "stop": 4.0, "target": 0.5, "hold": 20, "fold": 126, "min_trades": 2,
    "cost": 0.001, "borrow": 0.03, "band": "frozen",
    "slot_gross": 0.10, "max_slots": 10, "max_per_stock": 2, "max_per_sector": 3,
    "exclude": ["BCPG", "EA", "PRM"],
}
RISK = {"warn_dd": -0.025, "halt_dd": -0.04, "pair_flag": -0.005}
PAPER_START = pd.Timestamp("2026-12-08")      # the book is opened at this close
SPEC_HASH = hashlib.sha256(json.dumps([SPEC, RISK, str(PAPER_START)], sort_keys=True).encode()).hexdigest()[:12]


def cfg():
    keys = ("fit", "cw", "entry", "stop", "target", "hold", "fold", "min_trades", "cost", "borrow", "band", "rearm")
    return {k: SPEC[k] for k in keys}


# ---------------------------------------------------------------------------
# calendar and data
# ---------------------------------------------------------------------------
def holidays():
    f = PAPER / "set_holidays.csv"
    return set(pd.to_datetime(pd.read_csv(f).date)) if f.exists() else set()


def sessions_between(a, b):
    """SET sessions from a to b inclusive (weekdays minus the holiday file)."""
    hol = holidays()
    return [d for d in pd.bdate_range(a, b) if d not in hol]


def quarter_of(d):
    return pd.Timestamp(d.year, 3 * ((d.month - 1) // 3) + 1, 1)


def last_session(q):
    end = q + pd.offsets.QuarterEnd(startingMonth=3)
    return sessions_between(q, end)[-1]


def next_session(d):
    return sessions_between(d + pd.Timedelta(days=1), d + pd.Timedelta(days=15))[0]


def tickers():
    hist = json.load(open(g.OUT_DIR / "set100_history.json"))
    names = set().union(*hist.values()) | set(g.CLOSE.columns)
    return sorted(names - set(SPEC["exclude"]))


def download():
    import yfinance as yf
    names = tickers()
    end = (dt.datetime.now(BKK) + dt.timedelta(days=1)).strftime("%Y-%m-%d")
    parts = {"close": [], "open": [], "raw_close": []}
    for i in range(0, len(names), 50):
        chunk = [n + ".BK" for n in names[i:i + 50]]
        adj = yf.download(chunk, start="2018-01-01", end=end, auto_adjust=True, progress=False, threads=True)
        raw = yf.download(chunk, start="2018-01-01", end=end, auto_adjust=False, progress=False, threads=True)
        parts["close"].append(adj["Close"])
        parts["open"].append(adj["Open"])
        parts["raw_close"].append(raw["Close"])
    now = dt.datetime.now(BKK)
    cutoff = pd.Timestamp(now.date()) if now.time() < dt.time(17, 30) else pd.Timestamp(now.date()) + pd.Timedelta(days=1)
    DATA.mkdir(parents=True, exist_ok=True)
    for k, v in parts.items():
        d = pd.concat(v, axis=1)
        d.columns = [c.removesuffix(".BK") for c in d.columns]
        d.index = pd.to_datetime(d.index).tz_localize(None)
        d = d.loc[d.index < cutoff].dropna(how="all")
        d.to_csv(DATA / f"{k}.csv")


def load():
    rd = lambda k: pd.read_csv(DATA / f"{k}.csv", index_col=0, parse_dates=True)
    return rd("close"), rd("open"), rd("raw_close")


# ---------------------------------------------------------------------------
# quarter selection (once per quarter, frozen)
# ---------------------------------------------------------------------------
def roster_for(q, notes):
    p = f"{q.year}H{1 if q.month <= 6 else 2}"
    if p not in g.HIST:
        last = sorted(g.HIST)[-1]
        notes.append(f"SET100 roster for {p} is not on file; using {last}. Add the official list to "
                     f"set100_history.json and delete paper/quarters/{q.year}Q{q.quarter}.json before the "
                     "quarter's first session to re-pick.")
        g.HIST[p] = g.HIST[last]


def pick_quarter(q, notes):
    f = QDIR / f"{q.year}Q{q.quarter}.json"
    if f.exists():
        return json.load(open(f))
    roster_for(q, notes)
    i0, _ = g.quarter_bounds(q)
    g.MAX_SLOTS = SPEC["max_slots"]
    _, _, _, n_names, res = g.run_quarter((q, cfg()))
    ch = g.select(res, min_stat=SPEC["min_rev"], max_stock=SPEC["max_per_stock"], max_sector=SPEC["max_per_sector"])
    out = {"quarter": f"{q.year}Q{q.quarter}", "data_through": str(g.IDX[i0 - 1].date()),
           "picked_at": dt.datetime.now(BKK).isoformat(timespec="minutes"), "spec": SPEC_HASH,
           "universe": n_names, "candidates": len(res),
           "passed_screens": sum(1 for r in res if np.isfinite(r["reversion"]) and r["reversion"] >= SPEC["min_rev"]
                                 and r["fold_pass"]),
           "pairs": [{"pair": r["pair"], "a": r["a"], "b": r["b"], "sector": r["sector"],
                      "beta": round(float(r["beta"]), 4), "reversion_t": round(float(r["reversion"]), 2),
                      "fold_score": round(float(r["score"]), 3)} for r in ch]}
    QDIR.mkdir(parents=True, exist_ok=True)
    json.dump(out, open(f, "w"), indent=1)
    return out


# ---------------------------------------------------------------------------
# the book
# ---------------------------------------------------------------------------
def run_pairs(q, sel, raw, notes):
    i0, i1 = g.quarter_bounds(q)
    last = g.IDX[i1]
    qend = last == last_session(q)
    nxt = next_session(last)
    rows, events, pnl_q = [], [], np.zeros(i1 - i0 + 1)
    for p in sel["pairs"]:
        a, b = p["a"], p["b"]
        beta, s, mu, sd, bet = g.band(a, b, i0, cfg(), i0, i1)
        st = {"quarter_end": qend}
        pnl, deals = g.simulate(a, b, i0, i1, s, mu, sd, bet, cfg(), "close", st)
        pnl_q += SPEC["slot_gross"] * pnl
        z = st["z"]
        # deals closed in the quarter, and the open position
        for e, x, net, why in deals:
            events.append({"session": g.IDX[e], "pair": p["pair"], "event": "entry", "side": None, "reason": ""})
            events.append({"session": g.IDX[x], "pair": p["pair"], "event": "exit", "reason": why,
                           "net_pct_nav": 100 * SPEC["slot_gross"] * net})
        pos = st["pos"]
        side = {1: f"long {a} / short {b}", -1: f"short {a} / long {b}", 0: "flat"}[int(np.sign(pos))]
        held = None
        if pos != 0:
            e = i0 + st["entry_k"]
            held = len(g.IDX[e:i1 + 1]) - 1
            events.append({"session": g.IDX[e], "pair": p["pair"], "event": "entry", "side": side, "reason": ""})
        order = ""
        if st["pend"] is not None:
            kind, d = st["pend"]
            if kind == "in":
                order = (f"ENTER {'long ' + a + ' / short ' + b if d > 0 else 'short ' + a + ' / long ' + b}"
                         if nxt != last_session(q) else "entry signal, but next session is the quarter's last: no entry")
            else:
                order = f"EXIT ({d})"
        elif pos != 0 and nxt == last_session(q):
            order = "EXIT (quarter end)"
        lo, hi = mu[-1] + SPEC["entry"] * sd[-1], mu[-1] - SPEC["entry"] * sd[-1]
        rows.append({"pair": p["pair"], "sector": p["sector"], "beta": round(beta, 3),
                     "z": round(float(z), 2) if np.isfinite(z) else None,
                     "armed": "-" if pos else ("yes" if st["armed"] else "no (waits for |z| <= 1.25)"),
                     "position": side, "sessions_held": held,
                     "open_pnl_pct_nav": round(100 * SPEC["slot_gross"] * st["net_open"], 3) if pos else 0.0,
                     "order_next_close": order,
                     f"close {a}": round(float(raw[a].iloc[-1]), 2), f"close {b}": round(float(raw[b].iloc[-1]), 2),
                     "deals_this_quarter": len(deals)})
        if pos != 0 and SPEC["slot_gross"] * st["net_open"] <= RISK["pair_flag"]:
            notes.append(f"{p['pair']}: open loss {100 * SPEC['slot_gross'] * st['net_open']:.2f}% of NAV "
                         f"(flag at {100 * RISK['pair_flag']:.1f}%).")
    # quarter NAV path as in the backtest (gross set on quarter-start NAV)
    nav = 1 + np.concatenate([[0], np.cumsum(pnl_q)])
    ret = pd.Series(pnl_q / nav[:-1], g.IDX[i0:i1 + 1])
    return rows, events, ret, last, nxt, qend


def append_csv(path, df, keys):
    if df.empty:
        return df
    if path.exists():
        old = pd.read_csv(path, dtype=str)
        have = set(map(tuple, old[keys].astype(str).values))
        df = df[[tuple(map(str, r)) not in have for r in df[keys].values]]
        if not df.empty:
            df.to_csv(path, mode="a", header=False, index=False)
    else:
        df.to_csv(path, index=False)
    return df


def update_nav(ret, raw):
    f = PAPER / "nav.csv"
    ret = ret[ret.index > PAPER_START]
    old = pd.read_csv(f, index_col=0, parse_dates=True)["ret"] if f.exists() else pd.Series(dtype=float)
    revised = [d for d in ret.index if d in old.index and abs(old[d] - ret[d]) > 1e-6]
    allr = pd.concat([old[~old.index.isin(ret.index)], ret]).sort_index()
    nav = (1 + allr).cumprod()
    out = pd.DataFrame({"ret": allr, "nav": nav, "drawdown": nav / nav.cummax().clip(lower=1) - 1})
    out.index.name = "date"
    out.to_csv(f)
    return out, revised


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-download", action="store_true")
    args = ap.parse_args()
    if not args.no_download:
        download()
    close, open_, raw = load()
    g.load_prices(close, open_)
    g.EXCLUDE = set(SPEC["exclude"])
    g.AS_OF = g.IDX[-1]
    notes = []
    stale = [c for c in raw.columns if raw[c].iloc[-5:].isna().all()]
    q = quarter_of(g.IDX[-1])
    sel = pick_quarter(q, notes)
    rows, events, ret, last, nxt, qend = run_pairs(q, sel, raw, notes)
    run_at = dt.datetime.now(BKK).isoformat(timespec="minutes")

    # orders issued today for the next session (logged before the fact)
    orders = pd.DataFrame([{"issued_after_close": str(last.date()), "for_session_close": str(nxt.date()),
                            "pair": r["pair"], "order": r["order_next_close"], "z": r["z"], "run_at": run_at,
                            "spec": SPEC_HASH} for r in rows if r["order_next_close"]])
    append_csv(PAPER / "orders.csv", orders, ["issued_after_close", "pair"])
    # fills: entries / exits that happened after the book opened
    ev = pd.DataFrame(events)
    if not ev.empty:
        # positions still open that were entered on or before the start close join the book there
        inh = (ev.event == "entry") & ev.side.notna() & (ev.session <= PAPER_START)
        ev.loc[inh, "event"] = "opening book"
        ev.loc[inh, "session"] = PAPER_START
        ev = ev[(ev.session > PAPER_START) | inh].drop_duplicates(["session", "pair", "event"])
        ev["session"] = ev.session.dt.date.astype(str)
        ev["px_a_raw"] = [raw[p.split("/")[0]].get(pd.Timestamp(s)) for p, s in zip(ev.pair, ev.session)]
        ev["px_b_raw"] = [raw[p.split("/")[1]].get(pd.Timestamp(s)) for p, s in zip(ev.pair, ev.session)]
        ev["logged_at"] = run_at
        ev["spec"] = SPEC_HASH
        cols = ["session", "pair", "event", "side", "reason", "net_pct_nav", "px_a_raw", "px_b_raw", "logged_at", "spec"]
        ev = ev.reindex(columns=cols)
        append_csv(PAPER / "ledger.csv", ev, ["session", "pair", "event"])
    nav, revised = update_nav(ret, raw)
    if revised:
        notes.append(f"recomputed returns differ from logged ones on {len(revised)} day(s) "
                     f"(first {revised[0].date()}): price data were revised.")
    if stale:
        notes.append(f"no price in the last 5 sessions for: {', '.join(stale[:12])}")
    dd = float(nav.drawdown.iloc[-1]) if len(nav) else 0.0
    status = "HALT new entries (review)" if dd <= RISK["halt_dd"] else "WARN" if dd <= RISK["warn_dd"] else "OK"
    write_report(rows, sel, nav, last, nxt, qend, notes, status, run_at, q)
    print((PAPER / "REPORT.md").read_text())


def md_table(df):
    head = "| " + " | ".join(map(str, df.columns)) + " |"
    sep = "|" + "|".join("---" for _ in df.columns) + "|"
    body = ["| " + " | ".join(str(v) for v in r) + " |" for r in df.values]
    return "\n".join([head, sep] + body)


def write_report(rows, sel, nav, last, nxt, qend, notes, status, run_at, q):
    t = pd.DataFrame(rows)
    pnl = (nav.nav.iloc[-1] - 1) * 100 if len(nav) else 0.0
    dd = nav.drawdown.min() * 100 if len(nav) else 0.0
    lines = [f"# Paper book, SET100 quarterly adaptive pairs ({SPEC['version']}, spec {SPEC_HASH})", "",
             f"- data through the close of **{last.date()}**; run at {run_at} Bangkok",
             f"- next session: **{nxt.date()}** (orders below are for its closing auction)",
             f"- quarter {sel['quarter']}: last session {last_session(q).date()}"
             + (" (today: all positions closed at this close)" if qend else ""),
             f"- pairs picked from data through {sel['data_through']}: {len(sel['pairs'])} of "
             f"{sel['passed_screens']} that passed the screens ({sel['candidates']} candidate pairs, "
             f"{sel['universe']} stocks)",
             f"- paper P&L since the {PAPER_START.date()} close: **{pnl:+.2f}% of NAV**, worst drawdown {dd:.2f}%, "
             f"risk status **{status}**", "",
             "## Pairs this quarter", ""]
    if len(t):
        cols = ["pair", "sector", "z", "position", "sessions_held", "open_pnl_pct_nav", "armed", "order_next_close"]
        lines.append(md_table(t[cols].fillna("")))
    else:
        lines.append("No pair passed the screens this quarter: the book is in cash.")
    lines += ["", f"Entry when 1.5 <= |z| < 4 and the pair is armed; exit when z is back inside +-0.5, "
                  f"at |z| >= 4, or 20 sessions after entry. 10% of NAV gross per pair, half on each leg.", ""]
    if notes:
        lines += ["## Notes", ""] + [f"- {n}" for n in notes] + [""]
    (PAPER / "REPORT.md").write_text("\n".join(lines))


if __name__ == "__main__":
    main()
