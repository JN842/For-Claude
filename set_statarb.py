"""SET100 vs SET50 statistical arbitrage: hedged spread, z-score and backtest.

Spread
------
SET100 contains SET50, so the pair moves together; what is left after hedging
is the SET51-100 (mid-cap) block versus the large caps.  We build it from
returns so the spread *is* the P&L of the hedged position:

    beta_t   = rolling OLS of r100 on r50 (``beta_window`` days, known at t)
    r_spread = r100_t - beta_{t-1} * r50_t
    S_t      = cumulative sum of r_spread            (log points)
    z_t      = (S_t - mean(S, L)) / std(S, L)        (rolling window L)

``S`` itself trends (mid caps out/under-perform for months), so a z-score
against a fixed mean leaves the band for long stretches and trades rarely.
The rolling mean/std window ``L`` is what keeps z inside a band: L must be
long enough to hold a few half-lives of the short-term noise, short enough
that the mean follows the trend.

Trading rule
------------
* z >  entry  -> short spread (short SET100, long beta x SET50)
* z < -entry  -> long spread
* exit when z crosses back through ``+/-exit``, or |z| > ``stop``,
  or after ``max_hold`` days
* the signal is taken at close t and filled at close t+``lag`` (default 1),
  so close-to-close bounce in the data cannot be traded on
* cost is ``cost_bps`` per unit of notional traded on each leg

Returns are in % of the SET100-leg notional (no compounding), which is what a
futures position of fixed size earns.
"""

from dataclasses import dataclass, asdict
import json
from pathlib import Path

import numpy as np
import pandas as pd
import requests


YAHOO = "https://query2.finance.yahoo.com/v8/finance/chart/{ticker}"
# Yahoo does not serve daily history for ^SET50.BK / ^SET100.BK, so the
# ETFs that track them are the default source.
DEFAULT_TICKERS = {"set100": "BSET100.BK", "set50": "TDEX.BK"}


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------

def fetch_yahoo(ticker, start="2017-01-01", end=None, timeout=30):
    """Daily OHLCV and cash dividends, indexed by Bangkok date.

    Returns ``(prices, dividends)``.  Yahoo's ``adjclose`` is not used: for
    TDEX it applies most dividends twice (two ex-dates four days apart),
    which would add a fake ~3% jump to SET50 every year.
    """
    end = pd.Timestamp(end or pd.Timestamp.today()) + pd.Timedelta(days=1)
    response = requests.get(
        YAHOO.format(ticker=ticker),
        params={
            "period1": int(pd.Timestamp(start).timestamp()),
            "period2": int(end.timestamp()),
            "interval": "1d",
            "events": "div",
        },
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=timeout,
    )
    response.raise_for_status()
    result = response.json()["chart"]["result"][0]

    def bangkok_dates(seconds):
        return (pd.to_datetime(seconds, unit="s")
                + pd.Timedelta(hours=7)).normalize()

    quote = result["indicators"]["quote"][0]
    prices = pd.DataFrame(
        {k: quote[k] for k in ("open", "high", "low", "close", "volume")},
        index=bangkok_dates(result["timestamp"]),
    ).dropna(subset=["close"])
    prices = prices[~prices.index.duplicated(keep="last")]
    events = result.get("events", {}).get("dividends", {})
    dividends = pd.Series(
        [e["amount"] for e in events.values()],
        index=bangkok_dates([int(k) for k in events]),
        dtype=float,
    ).sort_index()
    return prices, dividends


def _place_dividends(dividends, relative_return, window=5, cluster_days=10):
    """Drop duplicate dividend records and move each to its real ex-date.

    Records of the same amount within ``cluster_days`` are one dividend.  The
    ex-date is the day within +/-``window`` sessions where this ETF lost
    most against the other one (the price drop the dividend causes).
    """
    placed = {}
    last = None
    for date, amount in dividends.items():
        if last is not None and (date - last[0]).days <= cluster_days \
                and np.isclose(amount, last[1]):
            continue
        last = (date, amount)
        if not relative_return.index[1] <= date <= relative_return.index[-1]:
            continue                      # paid outside the price history
        position = relative_return.index.searchsorted(date)
        lo, hi = max(position - window, 1), position + window + 1
        nearby = relative_return.iloc[lo:hi]
        if nearby.empty:
            continue
        placed[nearby.idxmin()] = placed.get(nearby.idxmin(), 0.0) + amount
    return pd.Series(placed, dtype=float).sort_index()


def _remove_spikes(close, jump=0.04, revert=0.03):
    """Blank one-day bad prints (e.g. BSET100 2019-10-25 closing at +8%).

    A day is a spike when the two legs diverge by more than ``jump`` and the
    divergence reverses by more than ``revert`` the next day; the leg whose
    own move reverses is blanked and forward-filled.
    """
    close = close.copy()
    returns = np.log(close).diff()
    relative = returns.iloc[:, 0] - returns.iloc[:, 1]
    spikes = (relative.abs() > jump) & (relative.shift(-1) * relative < 0) \
        & (relative.shift(-1).abs() > revert)
    for date in relative.index[spikes]:
        i = returns.index.get_loc(date)
        if i + 1 >= len(returns):
            continue
        reversal = (returns.iloc[i] + returns.iloc[i + 1]).abs() \
            / returns.iloc[i].abs()
        close.loc[date, reversal.idxmin()] = np.nan
    return close.ffill(), list(relative.index[spikes])


def load_pair(tickers=None, start="2017-01-01", end=None, cache=None):
    """Aligned total-return closes ``[set100, set50]`` plus a cleaning log.

    Total return because a futures position earns roughly the index total
    return minus financing, and the two ETFs go ex-dividend on different
    days, which would otherwise put fake jumps in the spread.
    ``cache`` is a CSV path reused if it exists.
    """
    if cache and Path(cache).exists():
        return pd.read_csv(cache, index_col=0, parse_dates=True), {}
    tickers = tickers or DEFAULT_TICKERS
    raw = {name: fetch_yahoo(t, start, end) for name, t in tickers.items()}
    close = pd.concat({n: raw[n][0]["close"] for n in tickers}, axis=1,
                      sort=True).dropna()
    close, spikes = _remove_spikes(close)

    returns = np.log(close).diff()
    names = list(tickers)
    log = {"spikes_removed": [d.date() for d in spikes], "dividends": {}}
    total = {}
    for name, other in zip(names, names[::-1]):
        dividends = _place_dividends(raw[name][1],
                                     returns[name] - returns[other])
        cash = dividends.reindex(close.index).fillna(0.0)
        gross = (close[name] + cash) / close[name].shift(1)
        total[name] = gross.fillna(1.0).cumprod()
        log["dividends"][name] = {d.date(): a for d, a in dividends.items()}
    prices = pd.DataFrame(total)
    if cache:
        Path(cache).parent.mkdir(parents=True, exist_ok=True)
        prices.to_csv(cache)
    return prices, log


def load_csv(path, set100="set100", set50="set50", date="date"):
    """Your own index closes (e.g. SET100 / SET50 from an internal feed)."""
    frame = pd.read_csv(path, parse_dates=[date]).set_index(date).sort_index()
    return frame[[set100, set50]].rename(
        columns={set100: "set100", set50: "set50"}
    ).dropna()


# ---------------------------------------------------------------------------
# Spread and z-score
# ---------------------------------------------------------------------------

def build_spread(prices, beta_window=250, min_beta_obs=60):
    """Daily hedged return, cumulative spread and the hedge ratio used."""
    returns = np.log(prices).diff()
    r100, r50 = returns["set100"], returns["set50"]
    cov = r100.rolling(beta_window, min_periods=min_beta_obs).cov(r50)
    var = r50.rolling(beta_window, min_periods=min_beta_obs).var()
    beta = (cov / var).shift(1)          # only data up to t-1 hedges day t
    r_spread = r100 - beta * r50
    frame = pd.DataFrame(
        {"r100": r100, "r50": r50, "beta": beta, "r_spread": r_spread}
    ).dropna()
    frame["spread"] = frame["r_spread"].cumsum()
    return frame


def zscore(spread, lookback, smooth=1):
    """z of the spread vs its rolling mean/std over ``lookback`` days.

    ``smooth`` > 1 first takes an EMA of that span, which filters the
    day-to-day noise in the closes (ETF closing prints swing around NAV).
    """
    if smooth > 1:
        spread = spread.ewm(span=smooth, adjust=False).mean()
    mean = spread.rolling(lookback).mean()
    std = spread.rolling(lookback).std()
    return (spread - mean) / std


def half_life(series):
    """Half-life (days) of an AR(1) fitted to ``series``: dx = a + b x."""
    x = series.dropna()
    lagged, delta = x.shift(1).iloc[1:], x.diff().iloc[1:]
    b = np.polyfit(lagged.values, delta.values, 1)[0]
    return np.inf if b >= 0 else -np.log(2) / np.log(1 + b)


def adf_pvalue(series):
    try:
        from statsmodels.tsa.stattools import adfuller
    except ImportError:
        return np.nan
    return adfuller(series.dropna(), autolag="AIC", result_object=False)[1]


def spread_diagnostics(spread_frame, lookbacks=(10, 20, 30, 40, 60, 90, 120)):
    """How each z-score window behaves: stationarity, half-life, band use."""
    spread = spread_frame["spread"]
    rows = [{
        "series": "spread (raw)",
        "adf_p": adf_pvalue(spread),
        "half_life": half_life(spread),
    }]
    for lookback in lookbacks:
        deviation = spread - spread.rolling(lookback).mean()
        z = zscore(spread, lookback).dropna()
        rows.append({
            "series": f"z L={lookback}",
            "adf_p": adf_pvalue(deviation),
            "half_life": half_life(deviation),
            "z_std": z.std(),
            "pct_abs_z_gt_1": (z.abs() > 1).mean(),
            "pct_abs_z_gt_2": (z.abs() > 2).mean(),
            "pct_abs_z_gt_3": (z.abs() > 3).mean(),
        })
    return pd.DataFrame(rows).set_index("series")


# ---------------------------------------------------------------------------
# Backtest
# ---------------------------------------------------------------------------

@dataclass
class Params:
    lookback: int = 20
    entry: float = 1.5
    exit: float = 0.0
    stop: float = 4.0
    max_hold: int = 20
    lag: int = 1
    cost_bps: float = 2.0
    beta_window: int = 250
    smooth: int = 1


def signals(z, entry, exit, stop, max_hold):
    """Target position (+1 long spread, -1 short, 0 flat) at each close."""
    z_values = z.to_numpy()
    position = np.zeros(len(z_values))
    current, held = 0, 0
    for i, value in enumerate(z_values):
        if np.isnan(value):
            current, held = 0, 0
        elif current == 0:
            if entry < value < stop:
                current, held = -1, 0
            elif -stop < value < -entry:
                current, held = 1, 0
        else:
            held += 1
            reverted = value * current >= -exit      # crossed back to +/-exit
            stopped = abs(value) >= stop
            if reverted or stopped or held >= max_hold:
                current, held = 0, 0
        position[i] = current
    return pd.Series(position, index=z.index)


def backtest(prices, params=Params(), spread_frame=None):
    """Daily P&L frame and a trade list."""
    frame = (spread_frame if spread_frame is not None
             else build_spread(prices, params.beta_window)).copy()
    frame["z"] = zscore(frame["spread"], params.lookback, params.smooth)
    frame["signal"] = signals(frame["z"], params.entry, params.exit,
                              params.stop, params.max_hold)
    # signal at close t -> filled at close t+lag -> earns from t+lag+1
    frame["position"] = frame["signal"].shift(params.lag).fillna(0)
    held = frame["position"].shift(1).fillna(0)
    leg100 = frame["position"]
    leg50 = -frame["position"] * frame["beta"]
    turnover = leg100.diff().abs().fillna(leg100.abs()) + \
        leg50.diff().abs().fillna(leg50.abs())
    frame["gross"] = held * frame["r_spread"]
    frame["cost"] = turnover * params.cost_bps / 1e4
    frame["pnl"] = frame["gross"] - frame["cost"]
    frame["equity"] = frame["pnl"].cumsum()
    return frame, trade_list(frame)


def trade_list(frame):
    position = frame["position"]
    starts = position.ne(0) & position.ne(position.shift(1).fillna(0))
    trades = []
    for start in frame.index[starts]:
        side = position.loc[start]
        after = position.loc[start:]
        closed = after.ne(side)
        end = after.index[closed.argmax()] if closed.any() else frame.index[-1]
        window = frame.loc[start:end]
        trades.append({
            "entry_fill": start, "exit_fill": end, "side": int(side),
            "days": len(window) - 1,
            "pnl": window["pnl"].iloc[1:].sum() - window["cost"].iloc[0],
            "z_at_signal": frame["z"].shift(1).loc[start],
        })
    return pd.DataFrame(trades)


def performance(frame, trades, start=None, end=None):
    pnl = frame["pnl"].loc[start:end]
    equity = pnl.cumsum()
    years = len(pnl) / 252
    if len(trades):
        mask = trades["entry_fill"].between(pnl.index[0], pnl.index[-1])
        trades = trades.loc[mask]
    vol = pnl.std() * np.sqrt(252)
    return {
        "return_pa_%": pnl.mean() * 252 * 100,
        "vol_pa_%": vol * 100,
        "sharpe": pnl.mean() * 252 / vol if vol else np.nan,
        "max_dd_%": (equity - equity.cummax()).min() * 100,
        "trades": len(trades),
        "trades_pa": len(trades) / years if years else np.nan,
        "win_rate_%": (trades["pnl"] > 0).mean() * 100 if len(trades) else np.nan,
        "avg_trade_bps": trades["pnl"].mean() * 1e4 if len(trades) else np.nan,
        "avg_days": trades["days"].mean() if len(trades) else np.nan,
        "time_in_mkt_%": frame["position"].loc[start:end].ne(0).mean() * 100,
    }


def grid_search(prices, lookbacks, entries, exits=(0.0,), base=Params(),
                start=None, end=None, smooths=None):
    spread_frame = build_spread(prices, base.beta_window)
    rows = []
    for smooth in smooths or (base.smooth,):
      for lookback in lookbacks:
        for entry in entries:
            for exit_level in exits:
                params = Params(**{**asdict(base), "lookback": lookback,
                                   "entry": entry, "exit": exit_level,
                                   "smooth": smooth})
                frame, trades = backtest(prices, params, spread_frame)
                rows.append({"smooth": smooth, "lookback": lookback,
                             "entry": entry, "exit": exit_level,
                             **performance(frame, trades, start, end)})
    return pd.DataFrame(rows)


def pick(grid, min_trades_pa=12, max_dd_floor=None):
    """Best Sharpe among settings that trade at least ``min_trades_pa``."""
    ok = grid["trades_pa"] >= min_trades_pa
    if max_dd_floor is not None:
        ok &= grid["max_dd_%"] >= max_dd_floor
    return grid.loc[ok].sort_values("sharpe", ascending=False)


def save_json(obj, path):
    Path(path).write_text(json.dumps(obj, indent=2, default=str))
