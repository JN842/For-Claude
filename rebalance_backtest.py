"""Event study of SET50/SET100 reviews: do prices move with the index flow?

``index_reviews.csv`` holds one row per review and index: announcement date,
AUM of the passive funds and the official lists.  Two dates matter:

    announced   published after the close, so the first reaction is next day
    traded      last session before 1 January / 1 July, when index funds trade

Returns are in excess of the equal-weighted mean of the SET50 stocks that stay.
Sessions are the days in the data: a day the source lacks is skipped, so JUMP
can cover two calendar sessions.
"""

from pathlib import Path

import numpy as np
import pandas as pd

from market_data import market_on
from rebalance_flow import average_daily_value, rebalance_flow


REVIEWS = Path(__file__).with_name("index_reviews.csv")
CAP_START = "2025H2"  # first review with the 10% cap

# (from, to), each an anchor and a number of sessions after it.  RUN starts at
# the close after the announcement: the first price one can trade on it.
WINDOWS = {
    "BEFORE": (("announced", -20), ("announced", 0)),
    "JUMP": (("announced", 0), ("announced", 1)),
    "RUN": (("announced", 1), ("traded", 0)),
    "AFTER_5": (("traded", 0), ("traded", 5)),
    "AFTER_20": (("traded", 0), ("traded", 20)),
    "AFTER_60": (("traded", 0), ("traded", 60)),
}


def load_reviews(path=REVIEWS):
    reviews = pd.read_csv(path, parse_dates=["announced"])
    for column in ("added", "removed", "members"):
        reviews[column] = reviews[column].fillna("").str.split()
    return reviews


def drop_stale_days(market, min_traded=0.5):
    """Remove days on which most stocks show no volume.

    Yahoo repeats the previous close with zero volume on some days (40 of
    them, mostly March to October 2024).
    """
    traded = market["value"].gt(0).groupby(market["date"]).mean()
    return market.loc[market["date"].isin(traded.index[traded.ge(min_traded)])]


def effective_date(period):
    return pd.Timestamp(int(period[:4]), 1 if period.endswith("H1") else 7, 1)


def _anchors(sessions, review):
    """Positions of the announcement and trade dates in ``sessions``.

    None while the date is still ahead: the last session before 1 January is
    only known once there is a session after it.
    """
    traded = effective_date(review.period)
    return {
        "announced": sessions.searchsorted(review.announced, side="right") - 1
        if review.announced <= sessions[-1] else None,
        "traded": sessions.searchsorted(traded) - 1 if traded <= sessions[-1] else None,
    }


def event_returns(market, reviews, windows=WINDOWS):
    """Excess return in % per changed stock and window.

    A window that runs past the last session, or a stock without a price at
    either end, gives NaN.
    """
    prices = market.pivot(index="date", columns="symbol", values="adj_close").sort_index()
    sessions = prices.index
    set50 = reviews.loc[reviews["index"].eq("SET50")].set_index("period")
    rows = []
    for review in reviews.itertuples(index=False):
        anchors = _anchors(sessions, review)
        core = set50.loc[review.period]
        stay = prices.columns.intersection(sorted(set(core["members"]) - set(core["added"])))
        sides = [("IN", s) for s in review.added] + [("OUT", s) for s in review.removed]
        table = pd.DataFrame(sides, columns=["side", "symbol"])
        table.insert(0, "index", review.index)
        table.insert(0, "period", review.period)
        for name, ((a, i), (b, j)) in windows.items():
            table[name] = np.nan
            if anchors[a] is None or anchors[b] is None:
                continue
            first, last = anchors[a] + i, anchors[b] + j
            if first < 0 or last >= len(sessions):
                continue
            change = (prices.iloc[last] / prices.iloc[first] - 1) * 100
            excess = change - change[stay].mean()
            table[name] = excess.reindex(table["symbol"]).to_numpy()
        rows.append(table)
    return pd.concat(rows, ignore_index=True)


def event_flows(market, reviews):
    """Passive flow against liquidity, as known on the announcement date.

    ``days`` = |flow| / 20-day average value, ``sigma`` = daily volatility in %
    over 60 sessions, ``impact`` = sigma x sqrt(days) with the sign of the flow:
    the square-root law with a coefficient of 1.

    Members without a price are left out of the index, which overstates the
    flow of the others by their weight.  AUM of the FF index is included in
    SET50/SET100, so free float is ignored.
    """
    prices = market.pivot(index="date", columns="symbol", values="adj_close").sort_index()
    rows = []
    for review in reviews.itertuples(index=False):
        table = market_on(market, review.announced).dropna()
        after = [s for s in review.members if s in table.index]
        changed = set(review.added)
        before = [s for s in after if s not in changed] + [
            s for s in review.removed if s in table.index]
        cap = 0.10 if review.period >= CAP_START else 1.0
        # last_reset=table: only the member change matters here, not the cap.
        total, _ = rebalance_flow(
            table, {review.index: (before, after)},
            {review.index: review.passive_aum_mb * 1e6}, last_reset=table,
            adv=average_daily_value(market, review.announced), cap=cap,
        )
        past = prices.loc[:review.announced].tail(61).pct_change(fill_method=None)
        frame = total.reindex(review.added + review.removed)[["flow", "adv", "days"]]
        frame["sigma"] = past.std().reindex(frame.index) * 100
        frame["impact"] = np.sign(frame["flow"]) * frame["sigma"] * np.sqrt(frame["days"])
        rows.append(frame.rename_axis("symbol").reset_index().assign(
            period=review.period, index=review.index))
    return pd.concat(rows, ignore_index=True)


def long_short(returns, windows=WINDOWS):
    """Mean of IN minus mean of OUT per review: one number per event."""
    side = returns.groupby(["index", "period", "side"])[list(windows)].mean().unstack("side")
    return pd.DataFrame({w: side[w]["IN"] - side[w]["OUT"] for w in windows})


def t_stat(values):
    """Mean, t and share above zero.  Pass one value per review, not per stock:
    stocks in one review move together."""
    values = pd.Series(values).dropna()
    n = len(values)
    error = values.std(ddof=1) / np.sqrt(n) if n > 1 else np.nan
    return pd.Series({"mean": values.mean(), "t": values.mean() / error if error else np.nan,
                      "positive": values.gt(0).mean(), "reviews": n})


def summary(returns, windows=WINDOWS):
    """Per index and window: IN, OUT and IN minus OUT, each averaged by review."""
    by_review = returns.groupby(["index", "side", "period"])[list(windows)].mean()
    spread = long_short(returns, windows)
    rows = {}
    for index in returns["index"].unique():
        for window in windows:
            for side in ("IN", "OUT"):
                rows[index, window, side] = t_stat(by_review.loc[(index, side), window])
            rows[index, window, "IN-OUT"] = t_stat(spread.loc[index, window])
    return pd.DataFrame(rows).T.rename_axis(["index", "window", "side"])


def impact_fit(returns, flows, window):
    """Does a bigger flow move the price more?  Stocks on the same side only.

    Both the excess return (in the direction of the flow) and |impact| are taken
    relative to the other stocks added, or removed, in the same review.  Without
    that, the slope would only say that additions rise and deletions fall.
    1 is the square-root law as is, 0 is no relation; t is clustered by review.
    """
    data = returns.merge(flows, on=["period", "index", "symbol"])
    data = data[["period", "index", "side", window, "impact"]].dropna()
    group = [data["period"], data["index"], data["side"]]
    y = data[window] * np.where(data["side"].eq("IN"), 1, -1)
    x = data["impact"].abs()
    y, x = y - y.groupby(group).transform("mean"), x - x.groupby(group).transform("mean")
    slope = (x * y).sum() / (x * x).sum()
    score = (x * (y - slope * x)).groupby(data["period"]).sum()
    groups = len(score)
    error = np.sqrt((score ** 2).sum() * groups / (groups - 1)) / (x * x).sum()
    return pd.Series({"slope": slope, "t": slope / error, "stocks": len(data)})


def run_backtest(market, reviews=None, exclude=(), output=None):
    """Everything above in one call; ``output`` is an optional Excel path.

    ``exclude``: stocks left out of ``impact_fit`` because their share count or
    volume is wrong in the source (BANPU and EA on Yahoo).
    """
    reviews = load_reviews() if reviews is None else reviews
    market = drop_stale_days(market)
    returns = event_returns(market, reviews)
    flows = event_flows(market, reviews)
    clean = flows.loc[~flows["symbol"].isin(exclude)]
    result = {
        "summary": summary(returns),
        "by_review": long_short(returns),
        "by_stock": returns.merge(flows, on=["period", "index", "symbol"], how="left"),
        "flow_size": pd.DataFrame({
            (index, window): impact_fit(returns.loc[returns["index"].eq(index)], clean, window)
            for index in reviews["index"].unique() for window in WINDOWS
        }).T.rename_axis(["index", "window"]),
    }
    if output is not None:
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        with pd.ExcelWriter(output) as writer:
            for name, table in result.items():
                table = table if name == "by_stock" else table.reset_index()
                table.to_excel(writer, sheet_name=name, index=False, float_format="%.2f")
    return result
