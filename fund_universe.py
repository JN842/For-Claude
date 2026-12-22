"""Which Thai funds must trade a SET index rebalance, and how large they are.

Funds are sorted into groups as of a given date:

PASSIVE     replicates a SET-family index
NEAR_INDEX  stays close to the index without replicating it
ACTIVE      benchmarked to a SET-family index but holds something else
REVIEW      labels disagree and there are no holdings to settle it
FEEDER      holds another fund; counting it would count the same shares twice
OUT         no SET-family benchmark (bond, foreign equity, ...)

``classify_funds`` sorts by label (benchmark, name, management style).
``settle_groups`` then overrides the label with what the fund actually holds,
because labels miss both ways: some "passive" funds are equal-weighted and
some large "active" funds hug the index.
"""

import re
import warnings
from concurrent.futures import ThreadPoolExecutor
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
_INDEX_IN_NAME = re.compile(r"SET\s?(?:50|100|HD)")
_ENHANCED_NAME = re.compile(r"enhanced|ENSET|เอ็นแฮนซ์", re.IGNORECASE)

# P* = passive.  Not documented, but clear in the data (December 2026): funds
# whose holdings replicate SET50 are all PM.  IM is inverse, LM leveraged.
PASSIVE_STYLES = ("PM", "PN")

# Active share against funds that replicate the index.  Full replicators sit
# below 1%, sampling ones below 5%, and the nearest "active" funds near 10%.
REPLICATE_MAX = 0.05
NEAR_INDEX_MAX = 0.15

HOLDINGS_START = pd.Timestamp("2023-12-31")  # first quarter in the API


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
    funds = funds.loc[funds["regis_date"].notna()]  # else it was never launched
    # Whichever is earlier: a few registration dates are typos (year 2045).
    started = funds[["init_date", "regis_date"]].min(axis=1)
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
    # New funds, and funds closed before mid-2022, have no benchmark on record.
    guess = name.str.extract(f"({_INDEX_IN_NAME.pattern})")[0].str.replace(" ", "")
    funds["index_from_name"] = funds["benchmark"].isna() & guess.notna()
    funds["index"] = funds["index"].where(~funds["index_from_name"], guess)
    funds["n_benchmarks"] = funds["n_benchmarks"].where(~funds["index_from_name"], 1)
    funds["passive_name"] = name.str.contains(_PASSIVE_NAME)
    funds["passive_style"] = funds["management_style"].isin(passive_styles)
    enhanced = name.str.contains(_ENHANCED_NAME)
    has_set = funds["has_set_index"].eq(True) | funds["index_from_name"]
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
        "index_from_name", "management_style", "passive_name", "passive_style",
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


def _stocks(portfolio):
    stocks = portfolio.loc[
        _filled(portfolio["assetliab_desc"]).eq("หุ้นสามัญ")
        & _filled(portfolio["issue_code"]).ne("")
    ]
    return stocks.assign(symbol=_filled(stocks["issue_code"]).str.upper())


def _stock_weights(portfolio):
    """Weight of each stock within a fund's stocks: (proj_id, period, symbol)."""
    value = _stocks(portfolio).groupby(["proj_id", "period", "symbol"])[
        "assetliab_value"
    ].sum()
    return value / value.groupby(["proj_id", "period"]).transform("sum")


def active_share(portfolio, weights):
    """Distance between a fund's stock holdings and the index, per quarter.

    0 = full replication, 1 = no overlap.  ``weights`` is a Series symbol ->
    index weight for the same date.  Holdings are rescaled to 100% stocks, and
    ``stock_pct_nav`` shows how much of the fund that is (an index fund that
    holds futures instead of stocks trades fewer shares).
    """
    weights = weights / weights.sum()
    pct_nav = _stocks(portfolio).groupby(["proj_id", "period"])["percent_nav"].sum()
    rows = []
    for key, held in _stock_weights(portfolio).groupby(["proj_id", "period"]):
        gap = held.droplevel(["proj_id", "period"]).sub(weights, fill_value=0.0)
        rows.append({
            "proj_id": key[0], "period": key[1],
            "active_share": gap.abs().sum() / 2,
            "stock_pct_nav": pct_nav[key], "n_stocks": len(held),
        })
    return pd.DataFrame(rows, columns=[
        "proj_id", "period", "active_share", "stock_pct_nav", "n_stocks",
    ])


def index_proxy(portfolio, proj_ids):
    """Index weights read off the funds that replicate it (median per stock).

    Saves having to source historical index weights.  The median ignores a
    single odd fund, e.g. an equal-weighted one labelled as an index fund.
    """
    held = _stock_weights(portfolio.loc[portfolio["proj_id"].isin(proj_ids)])
    if held.empty:
        return pd.Series(dtype=float)
    weights = held.unstack("symbol", fill_value=0.0).median()
    weights = weights.loc[weights.gt(0)]
    return weights / weights.sum()


def settle_groups(funds, portfolio):
    """Replace the label group with what the latest holdings show.

    ``portfolio`` may hold several quarters; each fund is judged on the latest
    one.  ``label_group`` keeps the first-pass group.
    """
    funds = funds.assign(label_group=funds["group"])
    latest = portfolio.loc[
        portfolio["period"].eq(portfolio.groupby("proj_id")["period"].transform("max"))
    ]
    single = funds["index"].notna() & ~funds["group"].isin(["OUT", "FEEDER"])
    shares = []
    for index, members in funds.loc[single].groupby("index"):
        source = members.loc[members["group"].eq("PASSIVE"), "proj_id"]
        if source.empty:
            source = members.loc[
                members["passive_style"] & members["n_benchmarks"].eq(1), "proj_id"
            ]
        weights = index_proxy(latest, source)
        if not weights.empty:
            held = latest.loc[latest["proj_id"].isin(members["proj_id"])]
            shares.append(active_share(held, weights))
    columns = ["proj_id", "period", "active_share", "stock_pct_nav", "n_stocks"]
    share = pd.concat(shares) if shares else pd.DataFrame(columns=columns)
    funds = funds.merge(
        share.rename(columns={"period": "holdings_period"}), on="proj_id", how="left"
    )
    # A fund launched within the quarter may still be buying its first basket.
    quarter_start = (
        pd.to_datetime(funds["holdings_period"].astype("Int64").astype("string"),
                       format="%Y%m") - pd.DateOffset(months=2)
    )
    funds["group"] = np.select(
        [
            funds["active_share"].isna() | funds["regis_date"].ge(quarter_start),
            funds["active_share"].le(REPLICATE_MAX),
            funds["active_share"].le(NEAR_INDEX_MAX),
        ],
        [funds["group"], "PASSIVE", "NEAR_INDEX"],
        default="ACTIVE",
    )
    return funds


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
    """Download, classify, attach AUM and write ``fund_universe_<date>.xlsx``.

    Takes a few minutes.  NAV starts in late 2020, benchmarks in mid-2022
    (earlier dates use the first known one, flagged) and holdings in December
    2023 (earlier dates are judged on that quarter; see ``holdings_period``).
    """
    as_of = pd.Timestamp(as_of).normalize()
    with ThreadPoolExecutor(2) as pool:
        profiles = pool.submit(fund_api.fetch_profiles, client)
        latest = pool.submit(fund_api.fetch_latest_benchmarks, client)
        profiles, latest = profiles.result(), latest.result()
    first = classify_funds(profiles, latest, as_of)
    scope = first.loc[first["group"].ne("OUT"), "proj_id"]

    quarter = max(as_of, HOLDINGS_START)
    with ThreadPoolExecutor(3) as pool:
        jobs = [
            pool.submit(fund_api.fetch_each, *job) for job in [
                (fund_api.fetch_benchmark_history, client, scope),
                (fund_api.fetch_nav, client, scope,
                 as_of - pd.Timedelta(days=10), as_of),
                (fund_api.fetch_portfolio, client, scope,
                 quarter - pd.DateOffset(months=5), quarter),
            ]
        ]
        (history, log_benchmark), (nav, log_nav), (portfolio, log_portfolio) = [
            job.result() for job in jobs
        ]
    if nav.empty:
        raise RuntimeError(f"No NAV on {as_of:%Y-%m-%d}: the API starts in late 2020")
    if not history.empty:
        rest = latest.loc[~latest["proj_id"].isin(history["proj_id"])]
        latest = pd.concat([history, rest], ignore_index=True)
    funds = classify_funds(profiles, latest, as_of)

    if not portfolio.empty:
        funds = settle_groups(funds, portfolio)
    funds = funds.merge(fund_aum(nav, as_of), on="proj_id", how="left")

    log = pd.concat([
        log_benchmark.assign(step="benchmark"), log_nav.assign(step="nav"),
        log_portfolio.assign(step="portfolio"),
    ], ignore_index=True)
    failed = int(log["status"].eq("ERROR").sum())
    if failed:
        warnings.warn(f"{failed} downloads failed, so AUM is incomplete; see fetch_log")
    result = {
        "funds": funds, "summary": aum_summary(funds),
        "style_check": style_check(funds),
        "out_benchmarks": out_benchmarks(funds),
        "portfolio": portfolio, "fetch_log": log,
    }
    path = Path(output_dir) / f"fund_universe_{as_of:%Y%m%d}.xlsx"
    path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(path) as writer:
        result["summary"].to_excel(writer, sheet_name="Summary", index=False)
        for group in ["PASSIVE", "NEAR_INDEX", "REVIEW", "ACTIVE", "FEEDER"]:
            funds.loc[funds["group"].eq(group)].to_excel(
                writer, sheet_name=group, index=False
            )
        result["style_check"].to_excel(writer, sheet_name="Style_Check")
        result["out_benchmarks"].to_excel(writer, sheet_name="Out_Benchmarks", index=False)
        log.to_excel(writer, sheet_name="Fetch_Log", index=False)
    return {**result, "path": path}
