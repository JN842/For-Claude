import pandas as pd
import pytest

import market_data as md


def _stamp(day, hour=3):  # 10:00 in Bangkok
    return int(pd.Timestamp(day, tz="UTC").timestamp()) + hour * 3600


def _yahoo(monkeypatch, shares=True):
    days = ["2026-03-02", "2026-03-03", "2026-03-04"]
    chart = {"chart": {"result": [{
        "meta": {"exchangeTimezoneName": "Asia/Bangkok"},
        "timestamp": [_stamp(d) for d in days],
        "indicators": {"quote": [{"close": [10.0, None, 12.0], "volume": [100, None, 50]}],
                       "adjclose": [{"adjclose": [9.0, None, 12.0]}]},
        "events": {"splits": {"x": {"date": _stamp("2026-03-04"), "numerator": 10,
                                    "denominator": 1}}},
    }]}}
    counts = {"timeseries": {"result": [{
        "timestamp": [_stamp("2025-12-01"), _stamp("2026-03-04")], "shares_out": [7, 70],
    }] if shares else []}}
    monkeypatch.setattr(md, "_yahoo_get",
                        lambda url, params, timeout: counts if "timeseries" in url else chart)


def test_yahoo_share_count_is_on_the_split_adjusted_basis(monkeypatch):
    _yahoo(monkeypatch)
    out = md.yahoo_daily("AAA", "2026-03-01", "2026-03-31")
    assert out["date"].dt.day.tolist() == [2, 4]  # the day without a price is dropped
    assert out["shares"].tolist() == [70, 70]  # 7 before the 10-for-1 split
    assert out["value"].tolist() == [1000, 600]
    assert out["adj_close"].tolist() == [9, 12]


def test_yahoo_end_date_does_not_hide_later_splits(monkeypatch):
    _yahoo(monkeypatch)
    out = md.yahoo_daily("AAA", "2026-03-01", "2026-03-02")
    assert out["shares"].tolist() == [70]


def test_yahoo_without_share_counts(monkeypatch):
    _yahoo(monkeypatch, shares=False)
    assert md.yahoo_daily("AAA", "2026-03-01", "2026-03-31")["shares"].isna().all()


class _Response:
    def __init__(self, payload, ok=True):
        self.payload, self.ok = payload, ok

    def raise_for_status(self):
        pass

    def json(self):
        if self.payload is None:
            raise ValueError("not JSON")
        return self.payload


def test_internal_daily_maps_fields_and_dates(monkeypatch):
    seen = {}

    def fake_get(url, params, headers, timeout):
        seen.update(url=url, params=params, headers=headers)
        return _Response({"data": [
            {"tradeDate": "2026-03-03T17:00:00Z", "closePrice": 5, "totalValue": 1e6, "Vol": 9},
            {"tradeDate": "2026-03-02", "closePrice": "4", "totalValue": 2e6, "Vol": 9},
            {"tradeDate": "2026-04-02", "closePrice": 6, "totalValue": 2e6, "Vol": 9},
        ]})

    monkeypatch.setattr(md.requests, "get", fake_get)
    out = md.internal_daily("PTT", "2026-03-01", "2026-03-31", "Bearer tok",
                            url="http://host/api/price/{symbol}",
                            params={"beginDate": "{start}", "endDate": "{end}"})
    assert seen["url"] == "http://host/api/price/PTT"
    assert seen["params"] == {"beginDate": "2026-03-01", "endDate": "2026-03-31"}
    assert seen["headers"] == {"Authorization": "Bearer tok"}
    # 17:00 UTC on the 3rd is the 4th in Bangkok; April is outside the range.
    assert out["date"].dt.day.tolist() == [2, 4]
    assert out["close"].tolist() == [4, 5]
    assert out["shares"].isna().all()
    assert list(out.columns) == md.COLUMNS


def test_internal_daily_names_the_fields_it_got(monkeypatch):
    monkeypatch.setattr(md.requests, "get", lambda *a, **k: _Response(
        [{"date": "2026-03-02", "px": 4, "totalValue": 1}]))
    with pytest.raises(KeyError, match="close.*px"):
        md.internal_daily("PTT", "2026-03-01", "2026-03-31", "tok", url="http://host/{symbol}")
    out = md.internal_daily("PTT", "2026-03-01", "2026-03-31", "tok",
                            url="http://host/{symbol}", fields={"close": "px"})
    assert out["close"].tolist() == [4]


def test_internal_endpoints_reads_the_api_documentation(monkeypatch):
    docs = {"paths": {"/api/price/{symbol}": {"get": {
        "summary": "Daily price", "parameters": [{"name": "symbol"}]}},
        "/api/other": {"get": {}}}}
    monkeypatch.setattr(md.requests, "get", lambda url, **k: _Response(
        docs if url.endswith("/openapi.json") else None, ok=url.endswith("/openapi.json")))
    out = md.internal_endpoints("tok", contains="PRICE")
    assert out.to_dict("records") == [{"path": "/api/price/{symbol}", "method": "GET",
                                       "summary": "Daily price", "parameters": "symbol"}]
    monkeypatch.setattr(md.requests, "get", lambda url, **k: _Response(None))
    with pytest.raises(RuntimeError, match="No API documentation"):
        md.internal_endpoints("tok")


def test_fetch_market_logs_failures_and_market_on_skips_dead_stocks():
    def source(symbol, start, end):
        if symbol == "BAD":
            raise ValueError("404")
        last = "2026-03-04" if symbol == "AAA" else "2026-01-05"
        return pd.DataFrame([(symbol, pd.Timestamp(last), 10.0, 10.0, 1e6, 5.0)],
                            columns=md.COLUMNS)

    market, log = md.fetch_market(["aaa", "BAD", "OLD", "AAA"], "2026-01-01", "2026-03-31",
                                  fetch_one=source)
    assert log.set_index("symbol")["status"].to_dict() == {
        "AAA": "OK", "BAD": "ERROR", "OLD": "OK"}
    table = md.market_on(market, "2026-03-06")
    assert table.to_dict("index") == {"AAA": {"price": 10.0, "shares": 5.0}}
