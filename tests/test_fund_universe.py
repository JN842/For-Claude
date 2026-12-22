import time

import pandas as pd
import pytest
import requests

import fund_api
import fund_universe as fu


# --- fund_api ---------------------------------------------------------------

class _Response:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code, self._body, self.headers = status, body, headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))

    def json(self):
        return self._body


def _client(monkeypatch, responses):
    client = fund_api.SecClient("key", min_interval=0, max_retries=2)
    calls, sleeps = [], []

    def get(url, params, timeout):
        calls.append(dict(params))
        item = responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(client.session, "get", get)
    monkeypatch.setattr(fund_api.time, "sleep", sleeps.append)
    return client, calls, sleeps


def test_fetch_follows_cursor(monkeypatch):
    client, calls, _ = _client(monkeypatch, [
        _Response(body={"items": [{"a": 1}], "next_cursor": "c2"}),
        _Response(body={"items": [{"a": 2}], "next_cursor": ""}),
    ])
    assert client.fetch("/x", proj_id="P", other=None)["a"].tolist() == [1, 2]
    assert calls == [
        {"proj_id": "P", "page_size": 100},
        {"proj_id": "P", "page_size": 100, "next_cursor": "c2"},
    ]


def test_repeated_cursor_does_not_loop(monkeypatch):
    page = {"items": [{"a": 1}], "next_cursor": "same"}
    client, _, _ = _client(monkeypatch, [_Response(body=page)] * 3)
    with pytest.raises(RuntimeError, match="same cursor"):
        client.fetch("/x")


def test_network_error_is_retried_and_204_is_empty(monkeypatch):
    client, _, sleeps = _client(monkeypatch, [
        requests.ConnectionError("reset"), _Response(503), _Response(204)])
    assert client.fetch("/x").empty
    assert sleeps == [1, 2]


def test_rate_limit_holds_back_every_thread(monkeypatch):
    client, calls, _ = _client(monkeypatch, (
        [_Response(421, headers={"Retry-After": "7"})] + [_Response(429)] * 11
        + [_Response(204)]))
    pauses = []
    monkeypatch.setattr(client, "_pause_all", pauses.append)
    assert client.fetch("/x").empty  # outlasts the 300 s quota window
    assert pauses == [7] + [30] * 11 and sum(pauses) > 300
    monkeypatch.undo()
    client._pause_all(0.05)
    start = time.monotonic()
    client._wait_turn()
    assert time.monotonic() - start >= 0.04


def test_rate_limit_gives_up_in_the_end(monkeypatch):
    client, _, _ = _client(monkeypatch, [_Response(429)] * 13)
    monkeypatch.setattr(client, "_pause_all", lambda seconds: None)
    with pytest.raises(requests.HTTPError):
        client.fetch("/x")


def test_calls_are_spaced_across_threads(monkeypatch):
    client = fund_api.SecClient("key", min_interval=0.02)
    monkeypatch.setattr(client.session, "get", lambda *a, **k: _Response(204))
    start = time.monotonic()
    fund_api.fetch_each(lambda c, p, s, e: c.fetch("/x"), client, range(6))
    assert time.monotonic() - start >= 0.09


def test_profiles_cover_every_status(monkeypatch):
    client = fund_api.SecClient("key")
    monkeypatch.setattr(client, "fetch", lambda path, fund_status: pd.DataFrame(
        {"fund_status": [fund_status]}))
    assert set(fund_api.fetch_profiles(client)["fund_status"]) == {
        "IPO", "Registered", "Expired", "Canceled", "Liquidated"}


def test_bad_key_is_not_retried(monkeypatch):
    client, calls, _ = _client(monkeypatch, [_Response(401)])
    with pytest.raises(requests.HTTPError):
        client.fetch("/x")
    assert len(calls) == 1


def test_key_is_required(monkeypatch):
    monkeypatch.delenv("SEC_API_KEY", raising=False)
    with pytest.raises(ValueError, match="SEC_API_KEY"):
        fund_api.SecClient()


def test_fetch_each_logs_failures():
    def fetch_one(client, proj_id, start, end):
        time.sleep(0.02 if proj_id == "A" else 0)  # order must not depend on speed
        if proj_id == "BAD":
            raise requests.HTTPError("500")
        return pd.DataFrame([{"proj_id": proj_id}] if proj_id == "A" else [])

    data, log = fund_api.fetch_each(fetch_one, None, ["A", "BAD", "E", "A"], 0, 0)
    assert data["proj_id"].tolist() == ["A"]
    assert log["proj_id"].tolist() == ["A", "BAD", "E"]
    assert dict(zip(log["proj_id"], log["status"])) == {
        "A": "OK", "BAD": "ERROR", "E": "EMPTY"}


# --- classification ---------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("ดัชนีผลตอบแทนรวม SET50 (SET50 TRI)", "SET50"),
    ("ดัชนีSET 50", "SET50"),
    ("SET50FF TRI", "SET50FF"),
    ("SET50 Free Float Index", "SET50FF"),
    ("ดัชนีผลตอบแทนรวมตลาดหลักทรัพย์แห่งประเทศไทย (SET TRI)", "SET"),
    ("ตลาดหลักทรัพย์ (SET) ดัชนี SET100", "SET100"),
    ("SETHD TRI", "SETHD"),
    ("SET50TRI", "SET50"),
    ("SET50FFTRI", "SET50FF"),
    ("ผลตอบแทนรวมของดัชนีตลาดหลักทรัพย์แห่งประเทศไทย", "SET"),
    ("ดัชนีตลาดหลักทรัพย์แห่งประเทศไทย เอ็ม เอ ไอ (mai)", None),
    ("a set of bonds", None),
    ("sSET TRI", "sSET"),
    ("FTSE SET Large Cap", None),
    ("MSCI ACWI Net Total Return", None),
    ("Asset Index", None),
    (None, None),
])
def test_benchmark_index(text, expected):
    assert fu.benchmark_index(text) == expected


def _profile(proj_id, abbr, style, **extra):
    return {"init_date": None, "proj_id": proj_id, "proj_abbr_name": abbr, "proj_name_th": "",
            "proj_name_en": "", "management_style": style,
            "regis_date": "2015-01-01", "cancel_date": None, **extra}


def _benchmark(proj_id, text, start="2015-01-01", end=None):
    return {"proj_id": proj_id, "benchmark": text, "start_date": start,
            "end_date": end}


def test_groups():
    profiles = pd.DataFrame([
        _profile("idx", "X-SET50", "PN"),
        _profile("idx", "X-SET50", "PN", fund_class_name="X-SET50-SSF"),
        _profile("act", "X-EQUITY", "AN"),
        _profile("enh", "XENSET50", "PN"),
        _profile("odd", "X-GROWTH", "PN"),
        _profile("fed", "X-SET50RMF", "PN", feederfund_master_fund="X-SET50"),
        _profile("bond", "X-BOND", "AN"),
        _profile("mix", "X-SET50MIX", "PN"),
        _profile("dead", "Y-SET50", "PN", cancel_date="2020-06-30"),
        _profile("new", "Z-SET50", "PN", regis_date="2026-06-01"),
        _profile("nob", "X-NONE", "AN"),
        _profile("typo", "X-VALUE", "AN", regis_date="2045-11-03", init_date="2002-11-03"),
    ])
    benchmarks = pd.DataFrame(
        [_benchmark(p, "SET50 TRI") for p in ["idx", "enh", "odd", "fed", "dead", "new", "typo"]]
        + [_benchmark("act", "SET TRI"), _benchmark("bond", "ThaiBMA 1Y"),
           _benchmark("mix", "SET50 TRI"), _benchmark("mix", "ThaiBMA 1Y")]
    )
    funds = fu.classify_funds(profiles, benchmarks, "2026-01-05").set_index("proj_id")
    assert funds["group"].to_dict() == {
        "idx": "PASSIVE", "act": "ACTIVE", "enh": "REVIEW", "odd": "REVIEW",
        "fed": "FEEDER", "bond": "OUT", "mix": "REVIEW", "nob": "OUT",
        "typo": "ACTIVE",
    }
    # A fund closed since then is still counted on the earlier date.
    then = fu.classify_funds(profiles, benchmarks, "2020-01-05").set_index("proj_id")
    assert then.loc["dead", "group"] == "PASSIVE"


def test_missing_benchmark_falls_back_to_the_name():
    profiles = pd.DataFrame([
        _profile("new", "LHSET100RMF", "PM"),
        _profile("other", "X-EQUITY", "AM"),
        _profile("never", "Q-SET50", "PM", regis_date=None, init_date="2015-01-01"),
        _profile("known", "Z-SET50", "PM"),
    ])
    benchmarks = pd.DataFrame([_benchmark("known", "ThaiBMA 1Y")])
    funds = fu.classify_funds(profiles, benchmarks, "2026-12-15").set_index("proj_id")
    assert funds["group"].to_dict() == {
        "new": "PASSIVE", "other": "OUT", "known": "OUT"}
    assert funds.loc["new", "index"] == "SET100"
    assert funds["index_from_name"].to_dict() == {
        "new": True, "other": False, "known": False}


def test_benchmark_is_point_in_time():
    benchmarks = pd.DataFrame([
        _benchmark("a", "SET50 TRI", "2020-01-01", "2024-12-31"),
        _benchmark("a", "SET50FF TRI", "2025-01-01"),
    ])
    def at(date):
        return fu.benchmarks_as_of(benchmarks, date).iloc[0]
    assert (at("2022-01-01")["index"], at("2022-01-01")["benchmark_backfilled"]) == ("SET50", False)
    assert at("2025-06-01")["index"] == "SET50FF"
    assert (at("2019-01-01")["index"], at("2019-01-01")["benchmark_backfilled"]) == ("SET50", True)


# --- AUM and holdings -------------------------------------------------------

def test_fund_aum():
    def nav(proj_id, cls, date, value):
        return {"proj_id": proj_id, "fund_class_name": cls, "nav_date": date,
                "net_asset": value}
    out = fu.fund_aum(pd.DataFrame([
        nav("a", "A", "2026-01-02", 90), nav("a", "A", "2026-01-05", 100),
        nav("a", "B", "2026-01-05", 50),
        nav("a", "A", "2026-01-06", 999),           # after as_of
        nav("rep", "A", "2026-01-05", 70), nav("rep", "B", "2026-01-05", 70),
        nav("old", "A", "2025-06-01", 10),          # stale
    ]), "2026-01-05").set_index("proj_id")
    assert out["aum"].to_dict() == {"a": 150, "rep": 70}
    assert out["repeated_total"].to_dict() == {"a": False, "rep": True}


def test_active_share():
    def hold(proj_id, symbol, value, desc="หุ้นสามัญ"):
        return {"proj_id": proj_id, "period": 202512, "issue_code": symbol,
                "assetliab_desc": desc, "assetliab_value": value, "percent_nav": value}
    weights = pd.Series({"PTT": 0.6, "AOT": 0.4})
    out = fu.active_share(pd.DataFrame([
        hold("idx", "PTT", 57), hold("idx", "AOT", 38), hold("idx", "", 5, "เงินฝากธนาคาร"),
        hold("off", "XYZ", 100),
    ]), weights).set_index("proj_id")
    assert out.loc["idx", "active_share"] == pytest.approx(0)
    assert out.loc["idx", "stock_pct_nav"] == 95
    assert out.loc["off", "active_share"] == pytest.approx(1)


def _hold(proj_id, weights, period=202512):
    return [{"proj_id": proj_id, "period": period, "issue_code": symbol,
             "assetliab_desc": "หุ้นสามัญ", "assetliab_value": value,
             "percent_nav": value} for symbol, value in weights.items()]


def test_settle_groups_uses_holdings_over_labels():
    index = {"AAA": 50, "BBB": 30, "CCC": 20}
    funds = pd.DataFrame(
        [(p, g, "SET50", True, 1) for p, g in [
            ("idx1", "PASSIVE"), ("idx2", "PASSIVE"), ("idx3", "PASSIVE"),
            ("equal", "PASSIVE"), ("hugger", "ACTIVE"), ("odd", "REVIEW"),
            ("stale", "REVIEW")]]
        + [("fed", "FEEDER", "SET50", True, 1), ("mix", "ACTIVE", None, False, 2)],
        columns=["proj_id", "group", "index", "passive_style", "n_benchmarks"])
    funds["regis_date"] = pd.Timestamp("2015-01-01")
    funds.loc[len(funds)] = ["young", "PASSIVE", "SET50", True, 1, pd.Timestamp("2025-12-15")]
    portfolio = pd.DataFrame(
        _hold("idx1", index) + _hold("idx2", index) + _hold("idx3", index)
        + _hold("equal", {"AAA": 1, "BBB": 1, "CCC": 1})
        + _hold("hugger", {"AAA": 60, "BBB": 25, "CCC": 15})
        + _hold("young", {"AAA": 1})
        + _hold("odd", {"XXX": 1}, 202509) + _hold("odd", index)
    )
    out = fu.settle_groups(funds, portfolio).set_index("proj_id")
    assert out["group"].to_dict() == {
        "idx1": "PASSIVE", "idx2": "PASSIVE", "idx3": "PASSIVE",
        "equal": "ACTIVE",       # labelled passive, holds something else
        "hugger": "NEAR_INDEX",  # labelled active, 10% away from the index
        "odd": "PASSIVE",        # judged on its latest quarter
        "stale": "REVIEW",       # no holdings: label stays
        "young": "PASSIVE",      # launched this quarter, still buying: label stays
        "fed": "FEEDER", "mix": "ACTIVE",
    }
    assert out.loc["hugger", "active_share"] == pytest.approx(0.10)
    assert out.loc["equal", "label_group"] == "PASSIVE"


def test_run_universe_writes_workbook(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(fund_api, "fetch_profiles", lambda c: pd.DataFrame([
        _profile("idx", "X-SET50", "PM"), _profile("act", "X-EQ", "AM"),
        _profile("bond", "X-BOND", "AM")]))
    monkeypatch.setattr(fund_api, "fetch_latest_benchmarks", lambda c: pd.DataFrame([
        _benchmark("idx", "SET50FF TRI", "2026-06-01"), _benchmark("act", "SET TRI"),
        _benchmark("bond", "ThaiBMA 1Y")]))
    # The fund tracked SET50 before it moved to SET50FF.
    monkeypatch.setattr(fund_api, "fetch_benchmark_history", lambda c, p, s, e: pd.DataFrame(
        [_benchmark(p, "SET50 TRI", "2022-06-30", "2026-05-31"),
         _benchmark(p, "SET50FF TRI", "2026-06-01")] if p == "idx" else []))
    monkeypatch.setattr(fund_api, "fetch_nav", lambda c, p, s, e: pd.DataFrame(
        [{"proj_id": p, "fund_class_name": "main", "nav_date": "2026-01-05",
          "net_asset": 2e6}] if p == "idx" else []))

    def portfolio(client, proj_id, start, end):
        seen[proj_id] = (start, end)
        return pd.DataFrame(_hold(proj_id, {"AAA": 1.0}) if proj_id == "idx" else [])

    monkeypatch.setattr(fund_api, "fetch_portfolio", portfolio)
    result = fu.run_universe(None, "2026-01-05", tmp_path)
    assert set(seen) == {"idx", "act"}  # nothing is downloaded for OUT funds
    summary = result["summary"].set_index("index")
    assert summary.loc["SET50", ["group", "aum_mb"]].tolist() == ["PASSIVE", 2]
    assert summary.loc["SET", "aum_missing"] == 1
    sheets = pd.read_excel(result["path"], sheet_name=None)
    assert sheets["PASSIVE"]["proj_abbr_name"].tolist() == ["X-SET50"]
    assert set(sheets["Fetch_Log"]["step"]) == {"benchmark", "nav", "portfolio"}


def test_failed_download_is_announced(monkeypatch, tmp_path):
    def broken(client, proj_id, start, end):
        raise requests.HTTPError("429")
    monkeypatch.setattr(fund_api, "fetch_profiles", lambda c: pd.DataFrame([
        _profile("idx", "X-SET50", "PM")]))
    monkeypatch.setattr(fund_api, "fetch_latest_benchmarks", lambda c: pd.DataFrame([
        _benchmark("idx", "SET50 TRI")]))
    monkeypatch.setattr(fund_api, "fetch_benchmark_history", broken)
    monkeypatch.setattr(fund_api, "fetch_portfolio", broken)
    monkeypatch.setattr(fund_api, "fetch_nav", lambda c, p, s, e: pd.DataFrame(
        [{"proj_id": p, "fund_class_name": "main", "nav_date": "2026-01-05",
          "net_asset": 2e6}]))
    with pytest.warns(UserWarning, match="2 downloads failed"):
        result = fu.run_universe(None, "2026-01-05", tmp_path)
    assert result["funds"]["group"].tolist() == ["PASSIVE"]  # label still works


def test_out_benchmarks_lists_what_was_left_out():
    funds = pd.DataFrame({
        "group": ["OUT", "OUT", "OUT", "PASSIVE"],
        "benchmark": ["ThaiBMA 1Y", "ThaiBMA 1Y", None, "SET50 TRI"],
    })
    assert fu.out_benchmarks(funds).values.tolist() == [
        ["ThaiBMA 1Y", 2], ["(no benchmark)", 1]]
