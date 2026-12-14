"""Data loading for the XD stat-arb study.

Prices and cash dividends come from Yahoo (cached in ``data/yahoo_px.pkl``).
Announcement dates come from one of two sources:

* ``api``  -- the internal corporate-action API (``dividend_api.fetch_dividends``),
  which carries ``announceDate`` / ``boardDate``.  Only reachable from the
  office network; pass the frame it returns (or a CSV of it) to
  ``announce_from_api``.
* ``rule`` -- the SET disclosure rule: a listed company must notify SET of the
  record date at least 14 days before that date.  So the dividend is public no
  later than ``record date - 14 calendar days``.  This gives the *latest possible*
  announcement date and needs no outside data.  Under T+2 the record date is the
  business day after XD (we use that for every year, which is conservative for
  the T+3 years).
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
PX_PATH = HERE / "data" / "yahoo_px.pkl"
SECT_PATH = HERE / "sect2.json"

MIN_YIELD, MAX_YIELD = 0.003, 0.25   # same sanity filter as round 1


def download_prices(path=PX_PATH, start="2014-01-01", end=None):
    import yfinance as yf

    sectors = json.loads(SECT_PATH.read_text())
    tickers = [s + ".BK" for names in sectors.values() for s in names]
    frame = yf.download(tickers, start=start, end=end, auto_adjust=False,
                        actions=True, group_by="column", progress=False)
    path.parent.mkdir(exist_ok=True)
    frame.to_pickle(path)
    return frame


class Market:
    """Masked price panel on one trading calendar.

    A stock-day with volume 0 is treated as missing (Yahoo carries a stale
    price on those days, ~18% of 2024).  ``la`` is log total-return price
    (Adj Close), forward-filled so a window across a stale day still works;
    ``live`` says whether that day had a real print.
    """

    def __init__(self, path=PX_PATH):
        raw = pd.read_pickle(path)
        self.sector_of = {
            s: k for k, v in json.loads(SECT_PATH.read_text()).items() for s in v
        }
        cols = [s + ".BK" for s in self.sector_of if s + ".BK" in raw["Close"].columns]
        close = raw["Close"][cols].dropna(how="all")
        self.days = close.index
        get = lambda f: raw[f][cols].reindex(self.days).rename(columns=lambda c: c[:-3])
        vol = get("Volume")
        self.live = vol.gt(0) & get("Close").notna()
        self.close = get("Close").where(self.live)
        self.open = get("Open").where(self.live)
        self.la = np.log(get("Adj Close").where(self.live)).ffill(limit=10)
        self.ret = self.la.diff().where(self.live)          # daily log TR, live days only
        self.value = (vol * get("Close")).where(self.live)  # THB traded
        self.div = get("Dividends").fillna(0.0)
        self.stocks = list(self.close.columns)
        self.sector_of = {s: self.sector_of[s] for s in self.stocks}
        self.idx = {d: i for i, d in enumerate(self.days)}

    # --- calendar helpers -------------------------------------------------
    def first_on_or_after(self, date):
        return int(self.days.searchsorted(pd.Timestamp(date), side="left"))

    def first_after(self, date):
        return int(self.days.searchsorted(pd.Timestamp(date), side="right"))

    def live_on_or_after(self, s, i, limit=5):
        for j in range(i, min(i + limit + 1, len(self.days))):
            if self.live[s].iat[j]:
                return j
        return None

    def live_on_or_before(self, s, i, limit=5):
        for j in range(i, max(i - limit - 1, -1), -1):
            if self.live[s].iat[j]:
                return j
        return None

    def xd_index(self, s):
        """Trading-day indices of the stock's ex-dates."""
        return np.flatnonzero(self.div[s].to_numpy() > 0)


def yahoo_events(m: Market):
    """One row per (stock, ex-date) with DPS and the rule-based announcement day."""
    rows = []
    for s in m.stocks:
        for i in m.xd_index(s):
            if i < 1 or i + 1 >= len(m.days):
                continue
            p = m.close[s].iat[i - 1]
            dps = m.div[s].iat[i]
            if not np.isfinite(p) or p <= 0:
                continue
            if not MIN_YIELD <= dps / p <= MAX_YIELD:
                continue
            record = m.days[i + 1]                       # T+2: record = X + 1 business day
            latest_notice = record - pd.Timedelta(days=14)
            a_rule = m.first_after(latest_notice)        # info surely known at this open
            rows.append({"sym": s, "sector": m.sector_of[s], "i_x": i,
                         "X": m.days[i], "dps": dps, "record": record,
                         "i_a_rule": a_rule})
    return pd.DataFrame(rows)


def announce_from_api(api_frame, m: Market, events):
    """Attach the real announcement day from the internal API, if supplied.

    ``A`` = first trading day whose *open* already knows the dividend:
    announced before 09:30 -> same day; during or after the session, or with no
    time stamp -> next trading day.  Falls back to ``boardDate``.
    """
    api = api_frame.copy()
    sym_col = "symbol" if "symbol" in api else "requested_symbol"
    api["sym"] = api[sym_col].str.upper().str.strip()
    api["X"] = pd.to_datetime(api["xDate"]).dt.normalize()
    ann = pd.to_datetime(api.get("announceDate"))
    if "boardDate" in api:
        ann = ann.fillna(pd.to_datetime(api["boardDate"]))
    api["ann"] = ann
    keep = ["sym", "X", "ann"] + [c for c in ("dividendType", "sourceOfDividend",
                                              "endOperationPeriod") if c in api]
    out = events.merge(api[keep].drop_duplicates(["sym", "X"]), on=["sym", "X"], how="left")

    def to_index(ts):
        if pd.isna(ts):
            return np.nan
        t = ts.time()
        pre_open = (t.hour, t.minute) < (9, 30) and not (t.hour == 0 and t.minute == 0)
        return m.first_on_or_after(ts.normalize()) if pre_open else m.first_after(ts.normalize())

    out["i_a_api"] = out["ann"].map(to_index)
    return out
