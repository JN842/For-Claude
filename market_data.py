"""Daily close, traded value and listed shares, from Yahoo or the internal API.

Both sources return the same columns, so the backtest does not care which one
is used:

    symbol, date, close, adj_close, value, shares

``close`` and ``shares`` are on today's share basis (splits removed from the
whole history), so close x shares is the market cap of that day.  ``adj_close``
also includes dividends and is what returns are computed from.
"""

from concurrent.futures import ThreadPoolExecutor
import time

import pandas as pd
import requests

from dividend_api import _bearer


COLUMNS = ["symbol", "date", "close", "adj_close", "value", "shares"]


# ---------------------------------------------------------------------------
# Yahoo Finance
# ---------------------------------------------------------------------------

YAHOO_CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{}"
YAHOO_SHARES = (
    "https://query2.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/{}"
)


def _yahoo_get(url, params, timeout, retries=5):
    for attempt in range(retries + 1):
        error = None
        try:
            response = requests.get(
                url, params=params, timeout=timeout, headers={"User-Agent": "Mozilla/5.0"}
            )
        except (requests.ConnectionError, requests.Timeout) as exc:
            error = exc
        else:
            if response.status_code != 429 and response.status_code < 500:
                response.raise_for_status()
                return response.json()
        if attempt == retries:
            if error is not None:
                raise error
            response.raise_for_status()
        time.sleep(2 ** attempt)


def _local_dates(timestamps, timezone):
    return (
        pd.to_datetime(pd.Series(timestamps, dtype="int64"), unit="s", utc=True)
        .dt.tz_convert(timezone).dt.tz_localize(None).dt.normalize()
    )


def _split_factor(dates, splits):
    """Shares today per share on each date: product of the later splits."""
    factor = pd.Series(1.0, index=dates.index)
    for date, ratio in splits:
        factor = factor.where(dates.ge(date), factor * ratio)
    return factor


def yahoo_daily(symbol, start, end, timeout=30, suffix=".BK"):
    """One SET stock from Yahoo.

    ``value`` is close x volume because Yahoo has no traded value.  Stocks
    that have been delisted are usually missing (HTTP 404).
    """
    ticker = f"{symbol}{suffix}"
    # Ask up to today whatever ``end`` is: Yahoo prices are adjusted for every
    # split so far, so the share counts need the splits after ``end`` too.
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    now = pd.Timestamp.now(tz="UTC")

    def period(first):
        return {"period1": int(first.tz_localize("UTC").timestamp()),
                "period2": int(now.timestamp())}

    chart = _yahoo_get(
        YAHOO_CHART.format(ticker),
        {**period(start), "interval": "1d", "events": "div,split"}, timeout,
    )["chart"]["result"][0]
    if not chart.get("timestamp"):
        return pd.DataFrame(columns=COLUMNS)
    timezone = chart["meta"]["exchangeTimezoneName"]
    quote = chart["indicators"]["quote"][0]
    frame = pd.DataFrame({
        "symbol": symbol,
        "date": _local_dates(chart["timestamp"], timezone),
        "close": pd.Series(quote["close"], dtype=float),
        "adj_close": pd.Series(chart["indicators"]["adjclose"][0]["adjclose"], dtype=float),
        "volume": pd.Series(quote["volume"], dtype=float),
    })
    frame = frame.dropna(subset=["close"]).drop_duplicates("date", keep="last")
    frame["value"] = frame["close"] * frame["volume"]

    series = _yahoo_get(
        YAHOO_SHARES.format(ticker),
        {"symbol": ticker, **period(start - pd.Timedelta(days=400))}, timeout,
    )
    series = (series["timeseries"]["result"] or [{}])[0]
    frame["shares"] = float("nan")
    if series.get("timestamp"):
        shares = pd.DataFrame({
            "date": _local_dates(series["timestamp"], timezone),
            "shares": pd.Series(series["shares_out"], dtype=float),
        }).drop_duplicates("date", keep="last").sort_values("date")
        splits = [
            (_local_dates([s["date"]], timezone).iloc[0], s["numerator"] / s["denominator"])
            for s in chart.get("events", {}).get("splits", {}).values()
        ]
        shares["shares"] *= _split_factor(shares["date"], splits)
        frame = pd.merge_asof(
            frame.drop(columns="shares").sort_values("date"), shares, on="date"
        )
        # Days before the first count use the first one.
        frame["shares"] = frame["shares"].bfill()
    frame = frame.loc[frame["date"].between(start, end)]
    return frame[COLUMNS].reset_index(drop=True)


# ---------------------------------------------------------------------------
# Internal API
# ---------------------------------------------------------------------------

INTERNAL_BASE = "http://172.16.8.98"
OPENAPI_PATHS = ["/swagger/v1/swagger.json", "/openapi.json", "/swagger.json",
                 "/swagger/docs/v1"]
# Field names to look for, first match wins, case ignored.  Pass ``fields`` to
# ``internal_daily`` for anything else.
INTERNAL_FIELDS = {
    "date": ["date", "tradeDate", "tradingDate", "asOfDate"],
    "close": ["close", "closePrice", "last", "lastPrice"],
    "adj_close": ["adjClose", "adjustedClose", "adjClosePrice", "adjustedClosePrice"],
    "value": ["totalValue", "value", "tradeValue", "turnover", "totalTradeValue"],
    "shares": ["listedShare", "listedShares", "sharesOutstanding", "issuedShares"],
}


def internal_endpoints(token, contains="", base=INTERNAL_BASE, timeout=20):
    """Paths in the API's own documentation, to find the daily price one."""
    for path in OPENAPI_PATHS:
        response = requests.get(
            base + path, headers={"Authorization": _bearer(token)}, timeout=timeout
        )
        try:
            paths = response.json()["paths"] if response.ok else None
        except (ValueError, KeyError, TypeError):
            paths = None
        if paths:
            return pd.DataFrame(
                [(p, m.upper(), d.get("summary", ""),
                  ", ".join(x.get("name", "") for x in d.get("parameters", [])))
                 for p, methods in paths.items() for m, d in methods.items()
                 if isinstance(d, dict) and contains.lower() in p.lower()],
                columns=["path", "method", "summary", "parameters"],
            )
    raise RuntimeError(f"No API documentation at {base} ({', '.join(OPENAPI_PATHS)})")


def internal_daily(symbol, start, end, token, url, params=None, fields=None, timeout=20):
    """One stock from the internal API.

    ``url`` and the values in ``params`` may contain ``{symbol}``, ``{start}``
    and ``{end}``, e.g. ``url="http://172.16.8.98/api/<path>/{symbol}"``,
    ``params={"beginDate": "{start}", "endDate": "{end}"}``.
    ``adj_close`` and ``shares`` are left empty if the endpoint lacks them.
    """
    slots = {"symbol": symbol, "start": f"{pd.Timestamp(start):%Y-%m-%d}",
             "end": f"{pd.Timestamp(end):%Y-%m-%d}"}
    response = requests.get(
        url.format(**slots),
        params={k: str(v).format(**slots) for k, v in (params or {}).items()},
        headers={"Authorization": _bearer(token)}, timeout=timeout,
    )
    response.raise_for_status()
    rows = response.json()
    if isinstance(rows, dict):  # {"data": [...]} and the like
        rows = next((v for v in rows.values() if isinstance(v, list)), [rows])
    raw = pd.DataFrame(rows)
    if raw.empty:
        return pd.DataFrame(columns=COLUMNS)

    found = {str(c).lower(): c for c in raw.columns}
    names = {**INTERNAL_FIELDS, **{k: [v] for k, v in (fields or {}).items()}}
    source = {
        column: next((found[n.lower()] for n in options if n.lower() in found), None)
        for column, options in names.items()
    }
    missing = [c for c in ("date", "close", "value") if source[c] is None]
    if missing:
        raise KeyError(f"No field for {', '.join(missing)}; the API returned "
                       f"{', '.join(map(str, raw.columns))}. Pass fields={{...}}")
    frame = pd.DataFrame({"symbol": symbol, "date": _bangkok_dates(raw[source["date"]])})
    for column in ("close", "adj_close", "value", "shares"):
        frame[column] = (
            pd.to_numeric(raw[source[column]], errors="coerce")
            if source[column] is not None else float("nan")
        )
    frame = frame.loc[frame["date"].between(pd.Timestamp(start), pd.Timestamp(end))]
    return (
        frame.dropna(subset=["date", "close"]).drop_duplicates("date", keep="last")
        .sort_values("date").reset_index(drop=True)[COLUMNS]
    )


def _bangkok_dates(values):
    """Timestamps with a zone become Bangkok dates; plain dates stay as they are."""
    def one(value):
        stamp = pd.to_datetime(value, errors="coerce")
        if stamp is not pd.NaT and stamp.tzinfo is not None:
            stamp = stamp.tz_convert("Asia/Bangkok").tz_localize(None)
        return stamp.normalize() if stamp is not pd.NaT else stamp
    return pd.to_datetime(values.map(one))


# ---------------------------------------------------------------------------
# Either source
# ---------------------------------------------------------------------------

def fetch_market(symbols, start, end, fetch_one=yahoo_daily, workers=4, **options):
    """Every symbol from one source; a failure does not stop the others.

    Returns ``(market, log)`` with ``log.status`` OK, EMPTY or ERROR.
    ``options`` go to ``fetch_one``.
    """
    symbols = list(dict.fromkeys(str(s).strip().upper() for s in symbols))

    def one(symbol):
        try:
            frame = fetch_one(symbol, start, end, **options)
            return frame, (symbol, "EMPTY" if frame.empty else "OK", len(frame), None)
        except Exception as exc:  # keep going; the log reports it
            return None, (symbol, "ERROR", 0, repr(exc))

    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(one, symbols))
    frames = [frame for frame, _ in results if frame is not None and not frame.empty]
    market = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=COLUMNS)
    log = pd.DataFrame([row for _, row in results],
                       columns=["symbol", "status", "rows", "error"])
    return market, log


def market_on(market, date, max_age_days=10):
    """``price`` and ``shares`` per symbol on ``date``, for ``rebalance_flow``.

    Uses the last session on or before ``date``; a stock that has not traded
    for ``max_age_days`` is left out.
    """
    date = pd.Timestamp(date)
    rows = market.loc[
        market["date"].le(date) & market["date"].gt(date - pd.Timedelta(days=max_age_days))
    ]
    last = rows.sort_values("date").groupby("symbol").tail(1).set_index("symbol")
    return last[["close", "shares"]].rename(columns={"close": "price"})
