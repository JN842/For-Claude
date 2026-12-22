"""Which Thai funds must trade a SET index rebalance, and how large they are.

Funds are sorted into groups as of a given date:

PASSIVE  one benchmark, a SET-family index, and the fund is an index fund
ACTIVE   benchmarked to a SET-family index with no sign of being passive
REVIEW   the signs disagree, or the fund is an "enhanced" index fund
FEEDER   holds another fund; counting it would count the same shares twice
OUT      no SET-family benchmark (bond, foreign equity, ...)

Labels are only a first pass.  ``active_share`` compares actual holdings with
the index and settles the REVIEW cases (and finds "active" index huggers).
"""

import re
from pathlib import Path

import numpy as np
import pandas as pd

import fund_api


# Thai text has no spaces around Latin words, so \b does not work here.
_INDEX = re.compile(
    r"(?<![A-Za-z])(?P<small>s)?SET\s?(?P<kind>50|100|HD|ESG|THSI|WB|CLMV)?"
    r"\s?(?P<ff>FF|[Ff]ree[\s-]?[Ff]loat)?(?=TRI|[^A-Za-z0-9]|$)"
)
_SET_FULL_NAME = re.compile(
    r"ตลาดหลักทรัพย์แห่งประเทศไทย|Stock Exchange of Thailand", re.IGNORECASE
)
_MAI = re.compile(r"(?<![A-Za-z])mai(?![A-Za-z])|เอ็ม\s?เอ\s?ไอ", re.IGNORECASE)
_PASSIVE_NAME = re.compile(
    r"index|(?<![A-Za-z])ETF(?![A-Za-z])|SET\s?(?:50|100|HD)|ดัชนี|อีทีเอฟ|อินเด็กซ์",
    re.IGNORECASE,
)
_ENHANCED_NAME = re.compile(r"enhanced|ENSET|เอ็นแฮนซ์", re.IGNORECASE)

# Assumption: P* = passive in the SEC's management_style codes.  The SEC's
# definition could not be confirmed; check ``style_check`` before relying on it.
PASSIVE_STYLES = ("PM", "PN")


def benchmark_index(text):
    """``"ดัชนีผลตอบแทนรวม SET50 (SET50 TRI)"`` -> ``"SET50"``; None if not SET.

    The most specific name in the text wins, so "SET50FF" is never read as
    "SET50" and "ตลาดหลักทรัพย์ (SET) ... SET50" is read as "SET50".
    """
    text = str(text or "")
    if re.search(r"FTSE|MSCI", text, re.IGNORECASE):
        return None  # e.g. "FTSE SET Large Cap" follows FTSE's own review
    names = []
    for match in _INDEX.finditer(text):
        kind = (match["kind"] or "").upper()
        if match["small"] and not kind:
            names.append("sSET")
        else:
            names.append(f"SET{kind}{'FF' if match['ff'] and kind else ''}")
    if not names and _SET_FULL_NAME.search(text) and not _MAI.search(text):
        return "SET"
    return max(names, key=len) if names else None


def _dates(frame, columns):
    frame = frame.copy()
    for column in columns:
        if column not in frame.columns:
            frame[column] = None
        frame[column] = pd.to_datetime(frame[column], errors="coerce")
    return frame


def benchmarks_as_of(benchmarks, as_of):
    """Benchmark lines in force on ``as_of``, one row per fund.

    A fund whose history starts later than ``as_of`` gets its earliest known
    benchmark with ``benchmark_backfilled`` = True: that is a guess, because
    the fund may have changed benchmark in between (e.g. SET50 -> SET50FF).
    """
    as_of = pd.Timestamp(as_of)
    rows = _dates(benchmarks, ["start_date", "end_date"])
    rows = rows.loc[rows["start_date"].notna()]
    in_force = rows.loc[
        rows["start_date"].le(as_of)
        & (rows["end_date"].isna() | rows["end_date"].ge(as_of))
    ]
    current = in_force.loc[
        in_force["start_date"].eq(
            in_force.groupby("proj_id")["start_date"].transform("max")
        )
    ].assign(benchmark_backfilled=False)
    later = rows.loc[
        ~rows["proj_id"].isin(current["proj_id"]) & rows["start_date"].gt(as_of)
    ]
    later = later.loc[
        later["start_date"].eq(later.groupby("proj_id")["start_date"].transform("min"))
    ].assign(benchmark_backfilled=True)

    out = []
    for proj_id, group in pd.concat([current, later]).groupby("proj_id"):
        lines = list(dict.fromkeys(group["benchmark"].dropna().astype(str)))
        indices = {benchmark_index(line) for line in lines}
        out.append({
            "proj_id": proj_id,
            "benchmark": " | ".join(lines),
            "n_benchmarks": len(lines),
            "index": next(iter(indices)) if len(indices) == 1 else None,
            "has_set_index": any(indices),
            "benchmark_backfilled": bool(group["benchmark_backfilled"].iloc[0]),
        })
    return pd.DataFrame(out, columns=[
        "proj_id", "benchmark", "n_benchmarks", "index", "has_set_index",
        "benchmark_backfilled",
    ])


def _filled(series):
    return series.fillna("").astype(str).str.strip()


def classify_funds(profiles, benchmarks, as_of, passive_styles=PASSIVE_STYLES):
    """One row per fund alive on ``as_of`` with ``index`` and ``group``."""
    as_of = pd.Timestamp(as_of)
    funds = _dates(profiles, ["init_date", "regis_date", "cancel_date"])
    funds = funds.drop_duplicates("proj_id")  # one row per class in the API
    started = funds["regis_date"].fillna(funds["init_date"])
    funds = funds.loc[
        started.le(as_of)
        & (funds["cancel_date"].isna() | funds["cancel_date"].gt(as_of))
    ]
    funds = funds.merge(benchmarks_as_of(benchmarks, as_of), on="proj_id", how="left")

    text = ["proj_abbr_name", "proj_name_th", "proj_name_en", "management_style",
            "feederfund_master_fund"]
    for column in text:
        funds[column] = _filled(funds[column]) if column in funds else ""
    name = funds["proj_abbr_name"] + " " + funds["proj_name_th"] + " " + funds["proj_name_en"]
    funds["passive_name"] = name.str.contains(_PASSIVE_NAME)
    funds["passive_style"] = funds["management_style"].isin(passive_styles)
    enhanced = name.str.contains(_ENHANCED_NAME)
    has_set = funds["has_set_index"].eq(True)
    both = funds["passive_name"] & funds["passive_style"]
    either = funds["passive_name"] | funds["passive_style"]

    funds["group"] = np.select(
        [
            ~has_set,
            funds["feederfund_master_fund"].ne(""),
            either & enhanced,
            both & funds["n_benchmarks"].eq(1),
            either,
        ],
        ["OUT", "FEEDER", "REVIEW", "PASSIVE", "REVIEW"],
        default="ACTIVE",
    )
    columns = [
        "proj_id", "proj_abbr_name", "proj_name_th", "comp_name_en", "group",
        "index", "benchmark", "n_benchmarks", "benchmark_backfilled",
        "management_style", "passive_name", "passive_style",
        "feederfund_master_fund", "fund_status", "regis_date", "cancel_date",
    ]
    return (
        funds.reindex(columns=columns)
        .sort_values(["group", "index", "proj_abbr_name"])
        .reset_index(drop=True)
    )


def style_check(funds):
    """management_style x index-fund name, SET-benchmarked funds only.

    If P* really means passive, nearly all P* funds have an index-fund name
    and nearly no A* fund does.
    """
    funds = funds.loc[funds["group"].ne("OUT")]
    return pd.crosstab(funds["management_style"], funds["passive_name"])


def out_benchmarks(funds):
    """Benchmarks of the OUT funds, most common first.

    Scan this list once: a SET index written in a way ``benchmark_index``
    does not know ends up here, and its funds would silently be left out.
    """
    out = funds.loc[funds["group"].eq("OUT")]
    return (
        out["benchmark"].fillna("(no benchmark)").value_counts()
        .rename_axis("benchmark").reset_index(name="funds")
    )


def fund_aum(nav, as_of, max_age_days=10):
    """Latest net asset value on or before ``as_of`` per fund, in THB.

    Classes are summed.  If every class reports the same non-zero figure it is
    taken as the fund total repeated per class, counted once and flagged.
    """
    as_of = pd.Timestamp(as_of)
    rows = _dates(nav, ["nav_date"])
    rows["fund_class_name"] = _filled(rows["fund_class_name"])
    rows["net_asset"] = pd.to_numeric(rows["net_asset"], errors="coerce")
    rows = rows.loc[
        rows["net_asset"].notna()
        & rows["nav_date"].between(as_of - pd.Timedelta(days=max_age_days), as_of)
    ]
    rows = rows.sort_values("nav_date").drop_duplicates(
        ["proj_id", "fund_class_name"], keep="last"
    )
    out = rows.groupby("proj_id").agg(
        aum=("net_asset", "sum"), nav_date=("nav_date", "max"),
        n_classes=("net_asset", "size"), distinct=("net_asset", "nunique"),
        single=("net_asset", "max"),
    )
    out["repeated_total"] = (
        out["n_classes"].gt(1) & out["distinct"].eq(1) & out["single"].gt(0)
    )
    out["aum"] = out["aum"].where(~out["repeated_total"], out["single"])
    return out.drop(columns=["distinct", "single"]).reset_index()


def active_share(portfolio, weights):
    """Distance between a fund's stock holdings and the index, per quarter.

    0 = full replication, 1 = no overlap.  ``weights`` is a Series symbol ->
    index weight for the same date.  Holdings are rescaled to 100% stocks, and
    ``stock_pct_nav`` shows how much of the fund that is (an index fund that
    holds futures instead of stocks trades fewer shares).
    """
    weights = weights / weights.sum()
    stocks = portfolio.loc[
        _filled(portfolio["assetliab_desc"]).str.contains("หุ้นสามัญ|common stock", case=False)
        & _filled(portfolio["issue_code"]).ne("")
    ].copy()
    stocks["symbol"] = _filled(stocks["issue_code"]).str.upper()
    rows = []
    for (proj_id, period), group in stocks.groupby(["proj_id", "period"]):
        held = group.groupby("symbol")["assetliab_value"].sum()
        gap = (held / held.sum()).sub(weights, fill_value=0.0)
        rows.append({
            "proj_id": proj_id, "period": period,
            "active_share": gap.abs().sum() / 2,
            "stock_pct_nav": group["percent_nav"].sum(),
            "n_stocks": len(held),
        })
    return pd.DataFrame(rows, columns=[
        "proj_id", "period", "active_share", "stock_pct_nav", "n_stocks",
    ])


def aum_summary(funds):
    """Number of funds and AUM (THB million) per index and group."""
    known = funds.loc[funds["group"].ne("OUT")]
    return (
        known.assign(index=known["index"].fillna("MIXED"))
        .groupby(["index", "group"])
        .agg(funds=("proj_id", "size"), aum_mb=("aum", lambda x: x.sum() / 1e6),
             aum_missing=("aum", lambda x: int(x.isna().sum())))
        .reset_index()
    )


def run_universe(client, as_of, output_dir="fund_universe_output"):
    """Download, classify, attach AUM and write ``fund_universe_<date>.xlsx``."""
    as_of = pd.Timestamp(as_of).normalize()
    funds = classify_funds(
        fund_api.fetch_profiles(client), fund_api.fetch_benchmarks(client), as_of
    )
    wanted = funds.loc[funds["group"].ne("OUT"), "proj_id"]
    nav, log = fund_api.fetch_each(
        fund_api.fetch_nav, client, wanted, as_of - pd.Timedelta(days=10), as_of
    )
    if nav.empty:
        raise RuntimeError(f"No NAV for any fund on {as_of:%Y-%m-%d}; see SEC API status")
    funds = funds.merge(fund_aum(nav, as_of), on="proj_id", how="left")
    result = {
        "funds": funds, "summary": aum_summary(funds),
        "style_check": style_check(funds),
        "out_benchmarks": out_benchmarks(funds), "fetch_log": log,
    }
    path = Path(output_dir) / f"fund_universe_{as_of:%Y%m%d}.xlsx"
    path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(path) as writer:
        result["summary"].to_excel(writer, sheet_name="Summary", index=False)
        for group in ["PASSIVE", "REVIEW", "ACTIVE", "FEEDER"]:
            funds.loc[funds["group"].eq(group)].to_excel(
                writer, sheet_name=group, index=False
            )
        result["style_check"].to_excel(writer, sheet_name="Style_Check")
        result["out_benchmarks"].to_excel(writer, sheet_name="Out_Benchmarks", index=False)
        log.to_excel(writer, sheet_name="Fetch_Log", index=False)
    return {**result, "path": path}
