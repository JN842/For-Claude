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


def test_rate_limit_waits_as_told_and_204_is_empty(monkeypatch):
    client, _, sleeps = _client(monkeypatch, [
        _Response(421, headers={"Retry-After": "7"}),
        requests.ConnectionError("reset"),
        _Response(204),
    ])
    assert client.fetch("/x").empty
    assert sleeps == [7.0, 2]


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
        if proj_id == "BAD":
            raise requests.HTTPError("500")
        return pd.DataFrame([{"proj_id": proj_id}] if proj_id == "A" else [])

    data, log = fund_api.fetch_each(fetch_one, None, ["A", "BAD", "E", "A"], 0, 0)
    assert data["proj_id"].tolist() == ["A"]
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
    return {"proj_id": proj_id, "proj_abbr_name": abbr, "proj_name_th": "",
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
    ])
    benchmarks = pd.DataFrame(
        [_benchmark(p, "SET50 TRI") for p in ["idx", "enh", "odd", "fed", "dead", "new"]]
        + [_benchmark("act", "SET TRI"), _benchmark("bond", "ThaiBMA 1Y"),
           _benchmark("mix", "SET50 TRI"), _benchmark("mix", "ThaiBMA 1Y")]
    )
    funds = fu.classify_funds(profiles, benchmarks, "2026-01-05").set_index("proj_id")
    assert funds["group"].to_dict() == {
        "idx": "PASSIVE", "act": "ACTIVE", "enh": "REVIEW", "odd": "REVIEW",
        "fed": "FEEDER", "bond": "OUT", "mix": "REVIEW", "nob": "OUT",
    }
    # A fund closed since then is still counted on the earlier date.
    then = fu.classify_funds(profiles, benchmarks, "2020-01-05").set_index("proj_id")
    assert then.loc["dead", "group"] == "PASSIVE"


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


def test_run_universe_writes_workbook(monkeypatch, tmp_path):
    monkeypatch.setattr(fund_api, "fetch_profiles", lambda c: pd.DataFrame([
        _profile("idx", "X-SET50", "PN"), _profile("act", "X-EQ", "AN")]))
    monkeypatch.setattr(fund_api, "fetch_benchmarks", lambda c: pd.DataFrame([
        _benchmark("idx", "SET50 TRI"), _benchmark("act", "SET TRI")]))
    monkeypatch.setattr(fund_api, "fetch_nav", lambda c, p, s, e: pd.DataFrame(
        [{"proj_id": p, "fund_class_name": p, "nav_date": "2026-01-05",
          "net_asset": 2e6}] if p == "idx" else []))
    result = fu.run_universe(None, "2026-01-05", tmp_path)
    summary = result["summary"].set_index("index")
    assert summary.loc["SET50", "aum_mb"] == 2
    assert summary.loc["SET", "aum_missing"] == 1
    sheets = pd.read_excel(result["path"], sheet_name=None)
    assert sheets["PASSIVE"]["proj_abbr_name"].tolist() == ["X-SET50"]


def test_out_benchmarks_lists_what_was_left_out():
    funds = pd.DataFrame({
        "group": ["OUT", "OUT", "OUT", "PASSIVE"],
        "benchmark": ["ThaiBMA 1Y", "ThaiBMA 1Y", None, "SET50 TRI"],
    })
    assert fu.out_benchmarks(funds).values.tolist() == [
        ["ThaiBMA 1Y", 2], ["(no benchmark)", 1]]
