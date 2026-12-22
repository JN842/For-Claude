import numpy as np
import pandas as pd
import pytest

import rebalance_backtest as rb


STAY = [f"S{i:02d}" for i in range(20)]
DAYS = pd.bdate_range("2026-04-01", "2026-10-30")


def _market(moves=(), value=100e6, last=DAYS[-1]):
    """Flat prices; ``moves`` are (symbol, date, % change from that day on)."""
    prices = pd.DataFrame(100.0, index=DAYS, columns=STAY + ["NEW", "OLD"])
    for symbol, date, change in moves:
        prices.loc[pd.Timestamp(date):, symbol] *= 1 + change / 100
    frame = prices.loc[:last].rename_axis("date").reset_index().melt(
        "date", var_name="symbol", value_name="close")
    return frame.assign(adj_close=frame["close"], value=value, shares=1e6)


def _reviews():
    return pd.DataFrame([{
        "period": "2026H2", "index": "SET50", "announced": pd.Timestamp("2026-06-17"),
        "passive_aum_mb": 1000.0, "added": ["NEW"], "removed": ["OLD"],
        "members": STAY + ["NEW"]}])


def test_each_move_lands_in_its_own_window():
    market = _market([("NEW", "2026-06-10", 1), ("NEW", "2026-06-18", 2),
                      ("NEW", "2026-06-24", 3), ("NEW", "2026-07-02", -4),
                      ("OLD", "2026-07-20", 5)])
    out = rb.event_returns(market, _reviews()).set_index("symbol")
    assert out.loc["NEW", ["BEFORE", "JUMP", "RUN", "AFTER_5"]].tolist() == pytest.approx(
        [1, 2, 3, -4])
    assert out.loc["OLD", ["AFTER_5", "AFTER_20"]].tolist() == pytest.approx([0, 5])
    spread = rb.long_short(out.reset_index()).loc[("SET50", "2026H2")]
    assert spread["AFTER_20"] == pytest.approx(-9)


def test_returns_are_in_excess_of_the_stocks_that_stay():
    market = _market([(s, "2026-06-24", 10) for s in STAY])
    out = rb.event_returns(market, _reviews()).set_index("symbol")
    assert out["RUN"].tolist() == pytest.approx([-10, -10])


def test_windows_after_a_trade_date_still_ahead_are_empty():
    out = rb.event_returns(_market(last="2026-06-24"), _reviews())
    assert out[["BEFORE", "JUMP"]].notna().all().all()
    assert out[["RUN", "AFTER_5", "AFTER_20", "AFTER_60"]].isna().all().all()


def test_event_flows():
    market = _market([(s, d, c) for s in STAY + ["NEW", "OLD"]
                      for d, c in (("2026-06-01", 1), ("2026-06-02", -1))])
    out = rb.event_flows(market, _reviews()).set_index("symbol")
    assert out.loc["NEW", "flow"] == pytest.approx(1000e6 / 21)
    assert out.loc["NEW", "days"] == pytest.approx(1000 / 21 / 100)
    assert out.loc["OLD", "impact"] == pytest.approx(
        -out.loc["OLD", "sigma"] * np.sqrt(out.loc["OLD", "days"]))


def test_stale_days_are_dropped():
    market = _market()
    stale = market["date"].eq("2026-06-18")
    market.loc[stale, "value"] = 0.0
    market.loc[market["symbol"].eq("S00"), "value"] = 0.0  # one dead stock is fine
    out = rb.drop_stale_days(market)
    assert set(market["date"]) - set(out["date"]) == {pd.Timestamp("2026-06-18")}


def test_impact_fit_ignores_the_gap_between_additions_and_deletions():
    rng = np.random.default_rng(0)
    rows = [(f"{y}H1", "SET50", side, f"{side}{i}", rng.uniform(1, 5))
            for y in range(2010, 2030) for side in ("IN", "OUT") for i in range(4)]
    data = pd.DataFrame(rows, columns=["period", "index", "side", "symbol", "size"])
    sign = np.where(data["side"].eq("IN"), 1, -1)
    flows = data.assign(impact=sign * data["size"])[["period", "index", "symbol", "impact"]]
    noise = rng.normal(0, 0.1, len(data))
    linked = data.assign(RUN=sign * (3 + 0.7 * data["size"]) + noise).drop(columns="size")
    unlinked = data.assign(RUN=sign * 3 + noise).drop(columns="size")
    assert rb.impact_fit(linked, flows, "RUN")["slope"] == pytest.approx(0.7, abs=0.05)
    assert rb.impact_fit(unlinked, flows, "RUN")["slope"] == pytest.approx(0, abs=0.05)


def test_run_backtest_writes_the_workbook(tmp_path):
    reviews = pd.concat([_reviews(), _reviews().assign(
        period="2026H1", announced=pd.Timestamp("2026-04-20"))], ignore_index=True)
    path = tmp_path / "out" / "backtest.xlsx"
    with np.errstate(all="ignore"):
        rb.run_backtest(_market(), reviews, output=path)
    assert list(pd.read_excel(path, sheet_name=None)) == [
        "summary", "by_review", "by_stock", "flow_size"]


def test_review_table_is_consistent():
    reviews = rb.load_reviews()
    size = reviews["index"].map({"SET50": 50, "SET100": 100})
    assert reviews["members"].map(lambda m: len(set(m))).eq(size).all()
    for review in reviews.itertuples():
        assert set(review.added) <= set(review.members)
        assert not set(review.removed) & set(review.members)
        assert review.announced < rb.effective_date(review.period)
    lists = reviews.set_index(["index", "period"])["members"].map(set)
    for period in reviews.loc[reviews["index"].eq("SET100"), "period"]:
        assert lists["SET50", period] <= lists["SET100", period]
