"""Event building: hedged spread returns on any window, the A/X event clocks,
the placebo and the no-look-ahead "expected dividend" design (brief 5.3)."""

import numpy as np
import pandas as pd

EST_LEN, EST_GAP = 120, 5      # beta estimation window ends 5 days before entry
PEER_BUFFER = 5                # peer may not go XD within [entry-5, exit+5]
HEDGES = ("beta", "ew", "mkt")


class Hedger:
    def __init__(self, m):
        self.m = m
        self.xd = {s: m.xd_index(s) for s in m.stocks}
        self.by_sector = {}
        for s, k in m.sector_of.items():
            self.by_sector.setdefault(k, []).append(s)
        self.la = m.la.to_numpy()
        self.ret = m.ret.to_numpy()
        self.col = {s: j for j, s in enumerate(m.stocks)}

    def has_xd(self, s, lo, hi):
        x = self.xd[s]
        return bool(((x >= lo) & (x <= hi)).any())

    def peers(self, s, i0, i1, exclude=None):
        """Same-sector peers with no XD near the window and data at both ends."""
        out = []
        for p in self.by_sector[self.m.sector_of[s]]:
            if p == s:
                continue
            if exclude is not False:
                lo, hi = (i0 - PEER_BUFFER, i1 + PEER_BUFFER) if exclude is None else exclude
                if self.has_xd(p, lo, hi):
                    continue
            j = self.col[p]
            if not (np.isfinite(self.la[i0, j]) and np.isfinite(self.la[i1, j])):
                continue
            est = self.ret[max(i0 - EST_GAP - EST_LEN, 0):i0 - EST_GAP, j]
            if np.isfinite(est).sum() < 60:
                continue
            out.append(p)
        return out

    def beta(self, s, basket_cols, i0):
        lo, hi = max(i0 - EST_GAP - EST_LEN, 1), i0 - EST_GAP
        y = self.ret[lo:hi, self.col[s]]
        x = np.nanmean(self.ret[lo:hi][:, basket_cols], axis=1) if len(basket_cols) else None
        if x is None:
            return np.nan
        ok = np.isfinite(x) & np.isfinite(y)
        if ok.sum() < 60:
            return np.nan
        x, y = x[ok], y[ok]
        v = np.var(x)
        return float(np.cov(x, y, ddof=0)[0, 1] / v) if v > 0 else np.nan

    def spread(self, s, i0, i1, peer_exclude=None):
        """Log total-return spread of s over (close i0, close i1] for each hedge.

        Returns dict with spread_<hedge>, n_peers, beta_peer, beta_mkt, r_stock.
        """
        j = self.col[s]
        r_s = self.la[i1, j] - self.la[i0, j]
        out = {"r_stock": r_s}
        peers = self.peers(s, i0, i1, peer_exclude)
        out["n_peers"] = len(peers)
        out["peers"] = ",".join(peers)
        if peers:
            cols = [self.col[p] for p in peers]
            r_b = np.nanmean(self.la[i1, cols] - self.la[i0, cols])
            b = self.beta(s, cols, i0)
            out["beta_peer"] = b
            out["spread_ew"] = r_s - r_b
            out["spread_beta"] = r_s - b * r_b if np.isfinite(b) else np.nan
        else:
            out.update(beta_peer=np.nan, spread_ew=np.nan, spread_beta=np.nan)
        # fallback: equal-weight universe ex-stock (total return), beta-adjusted
        cols = [c for c in range(self.la.shape[1]) if c != j
                and np.isfinite(self.la[i0, c]) and np.isfinite(self.la[i1, c])]
        r_m = np.nanmean(self.la[i1, cols] - self.la[i0, cols])
        bm = self.beta(s, cols, i0)
        out["beta_mkt"] = bm
        out["spread_mkt"] = r_s - bm * r_m if np.isfinite(bm) else np.nan
        return out

    def path(self, s, i0, i1, anchor):
        """Daily beta-peer-hedged spread for days i0+1..i1, keyed by day - anchor."""
        peers = self.peers(s, i0, i1)
        if not peers:
            return None
        cols = [self.col[p] for p in peers]
        b = self.beta(s, cols, i0)
        if not np.isfinite(b):
            return None
        la_s = self.la[i0:i1 + 1, self.col[s]]
        la_b = np.nanmean(self.la[i0:i1 + 1][:, cols], axis=1)
        d = np.diff(la_s) - b * np.diff(la_b)
        return pd.Series(d, index=np.arange(i0 + 1, i1 + 1) - anchor)


def window(m, h, s, entry, exit_, peer_exclude=None):
    """Spread from close(entry) to close(exit_), moving each end to a live day
    (entry later, exit earlier) so no stale print is traded."""
    if entry is None or exit_ is None or entry < EST_LEN + EST_GAP + 2 or exit_ >= len(m.days):
        return None
    e = m.live_on_or_after(s, entry)
    x = m.live_on_or_before(s, exit_)
    if e is None or x is None or x <= e:
        return None
    out = h.spread(s, e, x, peer_exclude)
    out["entry_date"], out["exit_date"], out["hold"] = m.days[e], m.days[x], x - e
    return out


WINDOWS = {
    # name: (entry, exit) as functions of (i_a, i_x)
    "trade": lambda a, x: (a, x - 1),        # A close -> X-1 close  (main test)
    "post":  lambda a, x: (x, x + 5),        # X close -> X+5 close
    "pre_a": lambda a, x: (a - 21, a - 1),   # before announcement (only with real A)
    "react": lambda a, x: (a - 1, a),        # announcement reaction (only with real A)
    "x21":   lambda a, x: (x - 21, x - 1),   # round-1 windows, for replication
    "x11":   lambda a, x: (x - 11, x - 1),
    "x6":    lambda a, x: (x - 6, x - 1),
}


def build(m, ev, a_col, windows=WINDOWS):
    """Event table with yield at A, gap, surprise, ADV and all window spreads."""
    h = Hedger(m)
    rows = []
    for e in ev.itertuples(index=False):
        i_a, i_x = getattr(e, a_col), e.i_x
        if not np.isfinite(i_a):
            continue
        i_a = int(i_a)
        if i_a >= i_x:          # announced on/after XD: nothing to trade
            continue
        r = e._asdict()
        r["i_a"] = i_a
        r["A"] = m.days[i_a]
        r["gap"] = i_x - i_a
        pa = m.close[e.sym].iat[i_a] if m.live[e.sym].iat[i_a] else m.close[e.sym].iloc[:i_a + 1].dropna().iloc[-1]
        r["px_A"] = pa
        r["yield_A"] = e.dps / pa
        r["yield_X1"] = e.dps / m.close[e.sym].iat[i_x - 1]
        val = m.value[e.sym].iloc[max(i_a - 60, 0):i_a]
        r["adv_thb"] = val.median()
        for w, f in windows.items():
            i0, i1 = f(i_a, i_x)
            if w == "trade" and i1 - i0 < 1:
                continue
            out = window(m, h, e.sym, i0, i1)
            if out is None:
                continue
            for k, v in out.items():
                r[f"{w}_{k}"] = v
        rows.append(r)
    E = pd.DataFrame(rows)
    E["season"] = np.where(E.X.dt.month.isin([3, 4, 5]), "final(Mar-May)", "interim/other")
    E["period"] = np.where(E.X.dt.year <= 2020, "2015-20", "2021-26")
    E["ym"] = E.X.dt.to_period("M").astype(str)
    return E


def add_surprise(E):
    """DPS vs the same slot a year earlier (events 320-410 days before)."""
    E = E.sort_values(["sym", "X"]).copy()
    prev = []
    for e in E.itertuples():
        g = E[(E.sym == e.sym) & (E.X >= e.X - pd.Timedelta(days=410))
              & (E.X <= e.X - pd.Timedelta(days=320))]
        prev.append(g.dps.sum() if len(g) else np.nan)
    E["dps_prev"] = prev
    E["surprise"] = E.dps / E.dps_prev - 1
    return E


def placebo(m, E, shifts=(-60, 60)):
    """Same stocks, same gap, fake X shifted +/-60 trading days; no real XD of
    the stock may fall within [fake entry - 5, fake X + 10]."""
    h = Hedger(m)
    rows = []
    for e in E.itertuples():
        for sh in shifts:
            fx = e.i_x + sh
            fa = fx - e.gap
            if fa < EST_LEN + EST_GAP + 2 or fx + 10 >= len(m.days):
                continue
            if h.has_xd(e.sym, fa - 5, fx + 10):
                continue
            out = window(m, h, e.sym, fa, fx - 1)
            if out is None:
                continue
            post = window(m, h, e.sym, fx, fx + 5)
            rows.append({"sym": e.sym, "sector": e.sector, "shift": sh, "X": m.days[fx],
                         "yield_A": e.yield_A, "gap": e.gap, "period": e.period,
                         "ym": m.days[fx].strftime("%Y-%m"),
                         **{f"trade_{k}": v for k, v in out.items()},
                         **({f"post_{k}": v for k, v in post.items()} if post else {})})
    return pd.DataFrame(rows)


def expected_design(m, lead=20, horizon=40):
    """Brief 5.3: trade decided with last year's calendar only.

    For every past event (stock s, ex-date X0, DPS0) project next year's ex-date
    X^ = trading day nearest X0 + 364 days.  Entry = X^ - lead (close).
    Expected yield = DPS0 / close(entry).  Exit = close of the day before the
    actual next ex-date if it falls in (entry+1, X^+horizon]; otherwise (cut or
    delay) exit at X^ - 1.  Skip if the stock already went XD in [X^-60, entry]
    (known at entry: this year's slot already paid).
    Same-slot events within 30 days are merged first (DPS summed).
    """
    h = Hedger(m)
    rows = []
    for s in m.stocks:
        xs = h.xd[s]
        if len(xs) == 0:
            continue
        # merge events within ~20 trading days
        groups, cur = [], [xs[0]]
        for x in xs[1:]:
            if x - cur[-1] <= 20:
                cur.append(x)
            else:
                groups.append(cur)
                cur = [x]
        groups.append(cur)
        for g in groups:
            x0 = g[-1]
            dps0 = m.div[s].iloc[g].sum()
            p0 = m.close[s].iat[x0 - 1] if x0 >= 1 else np.nan
            if not (np.isfinite(p0) and MIN_Y <= dps0 / p0 <= MAX_Y):
                continue
            xhat = m.first_on_or_after(m.days[x0] + pd.Timedelta(days=364))
            entry = xhat - lead
            if xhat + horizon >= len(m.days) and xhat >= len(m.days) - 1:
                continue
            if entry <= x0 or entry >= len(m.days) - 2:
                continue
            if h.has_xd(s, xhat - 60, entry):
                continue
            nxt = xs[(xs > entry + 1) & (xs <= xhat + horizon)]
            if len(nxt):
                exit_, show = nxt[0] - 1, True
                x_act = nxt[0]
            else:
                if xhat - 1 >= len(m.days):
                    continue
                exit_, show, x_act = xhat - 1, False, None
            if exit_ >= len(m.days):
                continue
            out = window(m, h, s, entry, exit_)
            if out is None:
                continue
            pe = m.close[s].iloc[:entry + 1].dropna()
            if pe.empty:
                continue
            r = {"sym": s, "sector": m.sector_of[s], "X_prev": m.days[x0], "X_hat": m.days[min(xhat, len(m.days) - 1)],
                 "X_actual": m.days[x_act] if x_act is not None else pd.NaT,
                 "dps_prev": dps0, "dps_actual": m.div[s].iat[x_act] if x_act is not None else 0.0,
                 "exp_yield": dps0 / pe.iloc[-1], "showed_up": show,
                 "xd_error_days": (x_act - xhat) if x_act is not None else np.nan,
                 "adv_thb": m.value[s].iloc[max(entry - 60, 0):entry].median()}
            r.update({f"trade_{k}": v for k, v in out.items()})
            if x_act is not None and x_act + 5 < len(m.days):
                post = window(m, h, s, x_act, x_act + 5)
                if post:
                    r.update({f"post_{k}": v for k, v in post.items()})
            rows.append(r)
    D = pd.DataFrame(rows)
    D["X"] = D.X_actual.fillna(D.X_hat)
    D["period"] = np.where(D.X.dt.year <= 2020, "2015-20", "2021-26")
    D["ym"] = D.X.dt.to_period("M").astype(str)
    return D


MIN_Y, MAX_Y = 0.003, 0.25


def event_paths(m, E, anchor="A", before=20, after=30):
    """Mean daily beta-hedged spread by event day, for the cumulative charts.
    Anchor A: from A-before to min(A+after, X-1).  Anchor X: X-before .. X+after."""
    h = Hedger(m)
    paths = []
    for e in E.itertuples():
        a = int(e.i_a) if anchor == "A" else e.i_x
        i0 = a - before - 1
        i1 = min(a + after, e.i_x - 1) if anchor == "A" else a + after
        if i0 < EST_LEN + EST_GAP + 2 or i1 >= len(m.days) or i1 <= a:
            continue
        p = h.path(e.sym, i0, i1, a)
        if p is not None:
            paths.append(p.rename(e.Index))
    return pd.concat(paths, axis=1) if paths else pd.DataFrame()
