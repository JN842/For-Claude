import numpy as np
import pandas as pd
import pytest

import rebalance_flow as rf


def _market(prices, shares=1.0, **columns):
    frame = pd.DataFrame({"price": pd.Series(prices, dtype=float)})
    return frame.assign(shares=shares, **columns)


# 20 equal stocks: 5% each, so nothing is near the cap.
FLAT = {f"S{i:02d}": 100.0 for i in range(20)}


def test_cap_sends_excess_to_the_others_pro_rata():
    value = pd.Series({"BIG": 40.0, **{f"S{i}": 4.0 for i in range(15)}})
    capped = value * rf.cap_factors(value)
    w = capped / capped.sum()
    assert w["BIG"] == pytest.approx(0.10)
    assert w["S0"] == pytest.approx(0.90 / 15)


def test_cap_repeats_when_the_excess_pushes_another_stock_over():
    # B is at 9% before and 12% after A is capped.
    value = pd.Series({"A": 32.0, "B": 9.0, **{f"S{i}": 59 / 20 for i in range(20)}})
    capped = value * rf.cap_factors(value)
    w = capped / capped.sum()
    assert w[["A", "B"]].tolist() == pytest.approx([0.10, 0.10])
    assert w.max() <= 0.10 + 1e-12


def test_cap_needs_enough_stocks():
    with pytest.raises(ValueError, match="cannot all be capped"):
        rf.cap_factors(pd.Series([1.0] * 9))


def test_flow_and_days_of_adv():
    # 20,000 MB of AUM and a new stock at 1% = 200 MB = 2 days of a 100 MB ADV.
    prices = {**{f"S{i:02d}": 99 / 19 for i in range(19)}, "NEW": 1.0, "OLD": 99 / 19}
    market = _market(prices)
    stay = [f"S{i:02d}" for i in range(19)]
    total, by_index = rf.rebalance_flow(
        market, {"SET50": (stay + ["OLD"], stay + ["NEW"])}, {"SET50": 20_000e6},
        last_reset=market, adv=pd.Series({"NEW": 100e6}),
    )
    assert total.loc["NEW", "flow"] == pytest.approx(200e6)
    assert total.loc["NEW", "days"] == pytest.approx(2)
    assert total.loc["OLD", "flow"] == pytest.approx(-0.05 * 20_000e6)
    assert total.loc["NEW", "changes"] == "SET50 IN"
    assert total.loc["S00", "changes"] == ""
    assert np.isnan(total.loc["OLD", "days"])  # no ADV given
    assert total["flow"].sum() == pytest.approx(0, abs=1)
    assert set(by_index["change"]) == {"IN", "OUT", "STAY"}


@pytest.mark.parametrize("move, sign", [(1.5, -1), (0.6, 1)])
def test_capped_stock_trades_back_without_any_member_change(move, sign):
    before = _market({**FLAT, "BIG": 1000.0})
    now = _market({**FLAT, "BIG": 1000.0 * move})
    members = list(before.index)
    out = rf.index_flow(now, members, members, 1e9, last_reset=before)
    drifted = 0.1 * move / (0.9 + 0.1 * move)
    assert out.loc["BIG", "weight_before"] == pytest.approx(drifted)
    assert out.loc["BIG", "weight_after"] == pytest.approx(0.10)
    assert np.sign(out.loc["BIG", "flow"]) == sign
    assert out.loc["BIG", "change"] == "CAP"
    assert out.loc["S00", "change"] == "STAY"


def test_missing_last_reset_warns_that_cap_flow_is_hidden():
    market = _market({**FLAT, "BIG": 1000.0})
    members = list(market.index)
    with pytest.warns(UserWarning, match="10% cap is not included"):
        total, _ = rf.rebalance_flow(market, {"SET50": (members, members)}, {"SET50": 1e9})
    assert total["flow"].abs().max() < 1


def test_split_is_not_a_trade():
    before = _market(FLAT)
    now = before.copy()
    now.loc["S00"] = [50.0, 2.0]  # price halves, shares double
    out = rf.index_flow(now, FLAT, FLAT, 1e9, last_reset=before)
    assert out["flow"].abs().max() < 1


def test_cap_can_be_set_before_the_trade_date():
    fixing = _market({**FLAT, "BIG": 1000.0})
    trade = _market({**FLAT, "BIG": 1100.0})
    members = list(fixing.index)
    out = rf.index_flow(trade, members, members, 1e9, last_reset=fixing, cap_date=fixing)
    assert out.loc["BIG", "weight_after"] == pytest.approx(0.11 / 1.01)
    assert out["flow"].abs().max() < 1


def test_free_float_only_matters_for_ff_indices():
    market = _market(FLAT, free_float=0.5)
    market.loc["S00", "free_float"] = 1.0
    total, by_index = rf.rebalance_flow(
        market, {"SET50": (list(FLAT)[1:], list(FLAT))},
        {"SET50": 1e9, "SET50FF": 1e9}, last_reset=market,
    )
    w = by_index.loc[by_index["symbol"].eq("S00")].set_index("index")["weight_after"]
    assert w["SET50"] == pytest.approx(1 / 20)
    assert w["SET50FF"] == pytest.approx(2 / 21)
    assert total.loc["S00", "changes"] == "SET50 IN, SET50FF IN"
    with pytest.raises(ValueError, match="free_float: S0"):
        rf.index_units(market.drop(columns="free_float"), FLAT, free_float=True)


def test_free_float_change_is_a_trade_but_not_a_cap():
    before = _market(FLAT, free_float=0.5)
    now = before.copy()
    now.loc["S00", "free_float"] = 0.6
    out = rf.index_flow(now, FLAT, FLAT, 1e9, free_float=True, last_reset=before)
    assert out.loc["S00", "change"] == "FF"
    assert out.loc["S00", "flow"] == pytest.approx(1e9 * (0.6 / 10.1 - 0.05))
    assert out.loc["S01", "change"] == "STAY"
    full_cap = rf.index_flow(now, FLAT, FLAT, 1e9, last_reset=before)
    assert full_cap["flow"].abs().max() < 1


def test_missing_data_names_the_stock():
    market = _market(FLAT)
    market.loc["S03", "shares"] = np.nan
    with pytest.raises(ValueError, match="S03"):
        rf.index_units(market, FLAT)
    with pytest.raises(ValueError, match="NOPE"):
        rf.index_units(_market(FLAT), [*FLAT, "NOPE"])


def test_tracking_aum():
    funds = pd.DataFrame(
        [("X-SET50", "SET50", "PASSIVE", 100.0), ("KFENSET50", "SET50", "NEAR_INDEX", 10.0),
         ("AIA-ES50", "SET50", "NEAR_INDEX", 100.0), ("UNKNOWN", "SET50", "NEAR_INDEX", 50.0),
         ("X-EQ", "SET50", "ACTIVE", 500.0), ("X-SET", "SET", "PASSIVE", 70.0),
         ("X-S100", "SET100", "PASSIVE", np.nan)],
        columns=["proj_abbr_name", "index", "group", "aum"])
    assert rf.tracking_aum(funds).to_dict() == {"SET50": pytest.approx(100 + 9.5 + 30)}
    assert rf.tracking_aum(funds, {"PASSIVE": 1, "NEAR_INDEX": 0.5}, {}).to_dict() == {
        "SET50": 180}


def test_average_daily_value_stops_before_the_announcement():
    dates = pd.date_range("2026-12-01", periods=15)
    turnover = pd.DataFrame({"symbol": "AAA", "date": dates, "value": range(15)})
    turnover = pd.concat([turnover, pd.DataFrame(
        {"symbol": "NEW", "date": dates[8:10], "value": [4, 6]})])
    adv = rf.average_daily_value(turnover, "2026-12-11", days=5)
    assert adv.to_dict() == {"AAA": 7, "NEW": 5}  # days 5..9; 10+ is after
