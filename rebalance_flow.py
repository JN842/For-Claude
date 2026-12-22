"""Baht flow per stock when SET50/SET100 index funds rebalance.

    flow = AUM x (weight after - weight before), both at the trade-date price

Two things move the weights: the member list (January and July) and the 10%
cap (every quarter).  Between resets the cap factor is frozen, so a capped
stock drifts away from 10% with its price and is traded back at the next
reset.  A rebalance without any member change therefore still has flow.

Input is one DataFrame per date, indexed by symbol, with columns ``price``,
``shares`` (listed shares) and, for the FF indices, ``free_float`` (0-1).
"""

import warnings

import numpy as np
import pandas as pd


CAP = 0.10
# Only the FF indices are weighted by free float.  SET50 and SET100 use full
# market capitalisation (SET Ground Rules, March 2026, 4.1.3).
FREE_FLOAT_INDEX = {"SET50": False, "SET50FF": True, "SET100": False, "SET100FF": True}

# Share of the index trade each group does.  Near-index funds differ too much
# for one number, so they count only if listed by name.  Measured from the
# quarter-end holdings around the member changes of July 2024 to July 2026 (five
# rounds, mean).  The AIA funds ranged from -0.1 to 0.6, so treat them as rough.
PARTICIPATION = {"PASSIVE": 1.0}
FUND_PARTICIPATION = {
    "KFENSET50": 0.95, "KKP SET50 FUND": 0.85, "AIA-ES50": 0.3, "AIA-TEQ": 0.2,
    "AIA-THDIS": 0.2, "1AMSET50": 0.1,
}


def cap_factors(value, cap=CAP):
    """Factor per stock that brings every weight down to at most ``cap``.

    The excess goes to the uncapped stocks in proportion to their weight.
    That can push another stock over the cap, so repeat until none is left.
    """
    value = value.astype(float)
    if len(value) * cap < 1:
        raise ValueError(f"{len(value)} stocks cannot all be capped at {cap:.0%}")
    capped = pd.Series(False, index=value.index)
    while True:
        free = value.where(~capped, 0.0).sum()
        # Capped stocks hold cap each; the others share the rest pro rata.
        total = free / (1 - cap * capped.sum())
        over = ~capped & value.gt(cap * total * (1 + 1e-12))
        if not over.any():
            return (cap * total / value).where(capped, 1.0)
        capped |= over


def index_units(market, members, free_float=False, cap=CAP):
    """Shares x free float x cap factor: what the index holds until the next reset.

    ``market`` is taken at the date whose closing prices set the cap.
    """
    members = list(dict.fromkeys(members))
    columns = ["price", "shares"] + (["free_float"] if free_float else [])
    data = market.reindex(index=members, columns=columns).astype(float)
    bad = data.index[~(data.notna() & data.gt(0)).all(axis=1)]
    if len(bad):
        raise ValueError(f"Missing or zero {'/'.join(columns)}: {', '.join(bad)}")
    units = data["shares"] * (data["free_float"] if free_float else 1.0)
    return units * cap_factors(units * data["price"], cap)


def weights(units, price):
    value = units * price.reindex(units.index).astype(float)
    if value.isna().any():
        raise ValueError(f"Missing price: {', '.join(value.index[value.isna()])}")
    return value / value.sum()


def index_flow(market, before, after, aum, *, free_float=False, last_reset=None,
               cap_date=None, cap=CAP):
    """Weights and flow of one index, one row per stock in either list.

    ``market``      prices and shares on the trade date
    ``last_reset``  the same table at the previous cap reset.  Without it the
                    old weights are taken as freshly capped, which hides all
                    flow that comes from the cap.
    ``cap_date``    the table whose prices set the new cap.  SET does not publish
                    the day; closes two sessions before the last session of the
                    quarter reproduce the DELTA weight of SET50 funds within
                    0.1 point in all six quarters to September 2026.
                    Default: ``market``.
    """
    old_table = market if last_reset is None else last_reset
    new_table = market if cap_date is None else cap_date

    def is_capped(units, table):
        full = table["shares"].astype(float) * (
            table["free_float"].astype(float) if free_float else 1.0
        )
        return units.lt(full.reindex(units.index) * (1 - 1e-9))

    old = index_units(old_table, before, free_float, cap)
    new = index_units(new_table, after, free_float, cap)
    old_capped, new_capped = is_capped(old, old_table), is_capped(new, new_table)
    if last_reset is not None:
        # Splits and new shares since the reset change the units, not the factor.
        ratio = market["shares"].astype(float) / last_reset["shares"].astype(float)
        old = old * ratio.reindex(old.index)
    if cap_date is not None:
        ratio = market["shares"].astype(float) / cap_date["shares"].astype(float)
        new = new * ratio.reindex(new.index)

    out = pd.DataFrame({
        "weight_before": weights(old, market["price"]),
        "weight_after": weights(new, market["price"]),
    })
    was, now = out["weight_before"].notna(), out["weight_after"].notna()
    capped = old_capped.reindex(out.index, fill_value=False) | new_capped.reindex(
        out.index, fill_value=False)
    refloat = pd.Series(False, index=out.index)
    if free_float:
        refloat = old_table["free_float"].reindex(out.index).ne(
            new_table["free_float"].reindex(out.index))
    # STAY = trades only to make room for the others.
    out["change"] = np.select(
        [~was, ~now, capped, refloat], ["IN", "OUT", "CAP", "FF"], "STAY")
    out = out.fillna({"weight_before": 0.0, "weight_after": 0.0})
    out["flow"] = aum * (out["weight_after"] - out["weight_before"])
    out.index.name = "symbol"
    return out


def tracking_aum(funds, participation=None, by_fund=None):
    """AUM per index that trades the rebalance, from ``fund_universe`` output.

    AUM x participation, looked up by fund name first and then by group.
    Groups in neither table count as zero.
    """
    participation = PARTICIPATION if participation is None else participation
    by_fund = FUND_PARTICIPATION if by_fund is None else by_fund
    funds = funds.loc[funds["index"].isin(FREE_FLOAT_INDEX)]
    rate = (
        funds["proj_abbr_name"].map(by_fund)
        .fillna(funds["group"].map(participation)).fillna(0.0).astype(float)
    )
    aum = (funds["aum"].fillna(0.0) * rate).groupby(funds["index"]).sum()
    return aum.loc[aum.gt(0)]


def average_daily_value(turnover, announced, days=20):
    """Mean baht traded per day over the ``days`` sessions before ``announced``.

    ``turnover`` has columns symbol, date, value.  It stops the day before the
    announcement because the event itself inflates later volume.  A stock with
    fewer sessions (new listing) is averaged over the ones it has.
    """
    turnover = turnover.assign(date=pd.to_datetime(turnover["date"]))
    daily = turnover.loc[turnover["date"].lt(pd.Timestamp(announced))].pivot_table(
        index="date", columns="symbol", values="value", aggfunc="sum"
    ).sort_index().tail(days)
    return daily.mean().rename("adv")


def rebalance_flow(market, members, aum, *, last_reset=None, cap_date=None,
                   adv=None, cap=CAP):
    """Flow per stock over all indices.

    ``members``  ``{"SET50": (before, after), "SET100": (before, after)}``.
                 The FF indices use the same lists.
    ``aum``      THB per index (``tracking_aum``)
    ``adv``      THB per day (``average_daily_value``)

    Returns ``(total, by_index)``.  ``total.days`` = |flow| / adv.
    """
    if last_reset is None:
        warnings.warn("No last_reset: flow from the 10% cap is not included")
    frames = []
    for index, amount in pd.Series(aum, dtype=float).items():
        before, after = members[index.removesuffix("FF")]
        frames.append(index_flow(
            market, before, after, amount, free_float=FREE_FLOAT_INDEX[index],
            last_reset=last_reset, cap_date=cap_date, cap=cap,
        ).assign(index=index).reset_index())
    by_index = pd.concat(frames, ignore_index=True)[
        ["index", "symbol", "change", "weight_before", "weight_after", "flow"]
    ]
    total = by_index.groupby("symbol").agg(
        flow=("flow", "sum"),
        changes=("change", lambda x: ", ".join(
            f"{i} {c}" for i, c in zip(by_index.loc[x.index, "index"], x) if c != "STAY"
        )),
    )
    if adv is not None:
        total["adv"] = adv.reindex(total.index)
        total["days"] = total["flow"].abs() / total["adv"].where(total["adv"].gt(0))
    order = total["flow"].abs().sort_values(ascending=False).index
    return total.loc[order], by_index
