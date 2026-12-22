"""Fetch Thai mutual fund data from the SEC Open API (V2, api.sec.or.th).

Every endpoint returns pages of at most 100 rows plus a ``next_cursor``;
``SecClient.fetch`` follows the cursor and returns one DataFrame.

The subscription key is free: sign up at https://secopendata.sec.or.th,
then Profile > Subscriptions > Subscribe.  Pass it as ``api_key`` or put it
in the environment variable ``SEC_API_KEY``.  Never commit it.
"""

import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests


BASE_URL = "https://api.sec.or.th"
PROFILES = "/v2/fund/general-info/profiles"
BENCHMARKS = "/v2/fund/factsheet/benchmarks"
NAV = "/v2/fund/daily-info/nav"
PORTFOLIO = "/v2/fund/outstanding/portfolio"

RETRY_STATUS = {500, 502, 503, 504}
# Quota: 5,000 calls per 300 s, shared by everything that uses the key.  Two
# full downloads back to back exceed it, so wait long enough to outlast it.
RATE_LIMIT_STATUS = {421, 429}
RATE_LIMIT_PAUSE = 30
RATE_LIMIT_RETRIES = 12
FUND_STATUSES = ["Registered", "Liquidated", "Expired", "Canceled", "IPO"]


class SecClient:
    def __init__(self, api_key=None, base_url=BASE_URL, timeout=30,
                 min_interval=0.06, max_retries=5):
        api_key = str(api_key or os.environ.get("SEC_API_KEY", "")).strip()
        if not api_key:
            raise ValueError("No SEC API key: pass api_key or set SEC_API_KEY")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.min_interval = min_interval
        self.max_retries = max_retries
        self.session = requests.Session()
        self.session.headers["Ocp-Apim-Subscription-Key"] = api_key
        self.session.mount("https://", requests.adapters.HTTPAdapter(pool_maxsize=32))
        self._lock = threading.Lock()
        self._next_call = 0.0

    def _wait_turn(self):
        """Space calls ``min_interval`` apart across all threads."""
        with self._lock:
            now = time.monotonic()
            turn = max(now, self._next_call)
            self._next_call = turn + self.min_interval
        if turn > now:
            time.sleep(turn - now)

    def _pause_all(self, seconds):
        """Hold back every thread, not only the one that hit the limit."""
        with self._lock:
            self._next_call = max(self._next_call, time.monotonic() + seconds)

    def _get(self, path, params):
        attempt = limited = 0
        while True:
            self._wait_turn()
            error = None
            try:
                response = self.session.get(
                    self.base_url + path, params=params, timeout=self.timeout
                )
            except (requests.ConnectionError, requests.Timeout) as exc:
                error, response = exc, None

            status = None if response is None else response.status_code
            if status in RATE_LIMIT_STATUS and limited < RATE_LIMIT_RETRIES:
                limited += 1
                retry_after = response.headers.get("Retry-After", "")
                self._pause_all(
                    int(retry_after) if retry_after.isdigit() else RATE_LIMIT_PAUSE
                )
                continue
            if (error is not None or status in RETRY_STATUS) and attempt < self.max_retries:
                time.sleep(2 ** attempt)
                attempt += 1
                continue
            if error is not None:
                raise error
            response.raise_for_status()
            # 204 = the query is valid but has no rows.
            return {} if status == 204 else response.json()

    def fetch(self, path, **params):
        """All rows of one endpoint.  Parameters that are None are dropped."""
        params = {k: v for k, v in params.items() if v is not None}
        params["page_size"] = 100
        rows, seen = [], set()
        while True:
            page = self._get(path, params)
            rows.extend(page.get("items") or [])
            cursor = page.get("next_cursor")
            if not cursor:
                return pd.DataFrame(rows)
            if cursor in seen:  # would otherwise loop forever
                raise RuntimeError(f"{path} returned the same cursor twice")
            seen.add(cursor)
            params["next_cursor"] = cursor


def fetch_profiles(client):
    """Every fund class ever registered, closed funds included.

    Closed funds are kept on purpose: a backtest that starts from today's
    funds would miss the AUM of funds that have since been liquidated.
    """
    # Pages can only be read one after another, so read each status in parallel.
    with ThreadPoolExecutor(len(FUND_STATUSES)) as pool:
        frames = list(pool.map(
            lambda status: client.fetch(PROFILES, fund_status=status), FUND_STATUSES
        ))
    return pd.concat(frames, ignore_index=True)


def fetch_latest_benchmarks(client):
    """Last known benchmark of every fund, closed funds included.

    The full history has one row per fund per month, so it is fetched only
    for the funds that matter (``fetch_benchmark_history``).
    """
    return client.fetch(BENCHMARKS, latest="true")


def fetch_benchmark_history(client, proj_id, start=None, end=None):
    """Monthly benchmark rows of one fund.  The API starts in mid-2022.

    ``start``/``end`` are ignored: the API's own date filter drops the row
    that is still in force.
    """
    return client.fetch(BENCHMARKS, proj_id=proj_id)


def fetch_nav(client, proj_id, start, end):
    """Daily NAV per fund class; ``net_asset`` is in THB.  From late 2020."""
    return client.fetch(
        NAV, proj_id=proj_id,
        start_nav_date=f"{pd.Timestamp(start):%Y-%m-%d}",
        end_nav_date=f"{pd.Timestamp(end):%Y-%m-%d}",
    )


def fetch_portfolio(client, proj_id, start, end):
    """Security-level holdings per reporting quarter.  From December 2023."""
    return client.fetch(
        PORTFOLIO, proj_id=proj_id,
        start_period=f"{pd.Timestamp(start):%Y%m}",
        end_period=f"{pd.Timestamp(end):%Y%m}",
    )


def fetch_each(fetch_one, client, proj_ids, start=None, end=None, workers=8):
    """Run ``fetch_nav``/``fetch_portfolio``/... for many funds in parallel.

    One failure does not stop the others.  Returns ``(data, fetch_log)``
    with ``fetch_log.status`` OK, EMPTY or ERROR.
    """
    def attempt(proj_id):
        try:
            return fetch_one(client, proj_id, start, end), None
        except Exception as exc:  # keep going; the log reports it
            return pd.DataFrame(), repr(exc)

    proj_ids = list(dict.fromkeys(proj_ids))
    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(attempt, proj_ids))
    frames, log = [], []
    for proj_id, (frame, error) in zip(proj_ids, results):
        if not frame.empty:
            frames.append(frame)
        status = "ERROR" if error else "EMPTY" if frame.empty else "OK"
        log.append({"proj_id": proj_id, "status": status, "rows": len(frame),
                    "error": error})
    data = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    return data, pd.DataFrame(log, columns=["proj_id", "status", "rows", "error"])
