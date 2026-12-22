"""Fetch Thai mutual fund data from the SEC Open API (V2, api.sec.or.th).

Every endpoint returns pages of at most 100 rows plus a ``next_cursor``;
``SecClient.fetch`` follows the cursor and returns one DataFrame.

The subscription key is free: sign up at https://secopendata.sec.or.th,
then Profile > Subscriptions > Subscribe.  Pass it as ``api_key`` or put it
in the environment variable ``SEC_API_KEY``.  Never commit it.
"""

import os
import time

import pandas as pd
import requests


BASE_URL = "https://api.sec.or.th"
PROFILES = "/v2/fund/general-info/profiles"
BENCHMARKS = "/v2/fund/factsheet/benchmarks"
NAV = "/v2/fund/daily-info/nav"
PORTFOLIO = "/v2/fund/outstanding/portfolio"

# The API signals its rate limit (5,000 calls / 300 s) with 421, not only 429.
RETRY_STATUS = {421, 429, 500, 502, 503, 504}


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
        self._last_call = 0.0

    def _get(self, path, params):
        for attempt in range(self.max_retries + 1):
            wait = self._last_call + self.min_interval - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            error = None
            try:
                response = self.session.get(
                    self.base_url + path, params=params, timeout=self.timeout
                )
            except (requests.ConnectionError, requests.Timeout) as exc:
                error, response = exc, None
            self._last_call = time.monotonic()

            if response is not None and response.status_code not in RETRY_STATUS:
                response.raise_for_status()
                # 204 = the query is valid but has no rows.
                return {} if response.status_code == 204 else response.json()
            if attempt == self.max_retries:
                if error is not None:
                    raise error
                response.raise_for_status()
            retry_after = "" if response is None else response.headers.get(
                "Retry-After", ""
            )
            time.sleep(
                float(retry_after) if retry_after.isdigit() else 2 ** attempt
            )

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
    return client.fetch(PROFILES)


def fetch_benchmarks(client):
    """Benchmark history of every fund (``start_date``/``end_date`` per row)."""
    return client.fetch(BENCHMARKS)


def fetch_nav(client, proj_id, start, end):
    """Daily NAV per fund class; ``net_asset`` is in THB."""
    return client.fetch(
        NAV, proj_id=proj_id,
        start_nav_date=f"{pd.Timestamp(start):%Y-%m-%d}",
        end_nav_date=f"{pd.Timestamp(end):%Y-%m-%d}",
    )


def fetch_portfolio(client, proj_id, start, end):
    """Security-level holdings per reporting quarter."""
    return client.fetch(
        PORTFOLIO, proj_id=proj_id,
        start_period=f"{pd.Timestamp(start):%Y%m}",
        end_period=f"{pd.Timestamp(end):%Y%m}",
    )


def fetch_each(fetch_one, client, proj_ids, start, end):
    """Run ``fetch_nav``/``fetch_portfolio`` for many funds.

    One failure does not stop the others.  Returns ``(data, fetch_log)``
    with ``fetch_log.status`` OK, EMPTY or ERROR.
    """
    frames, log = [], []
    for proj_id in dict.fromkeys(proj_ids):
        try:
            frame = fetch_one(client, proj_id, start, end)
            if not frame.empty:
                frames.append(frame)
            log.append({"proj_id": proj_id, "rows": len(frame), "error": None,
                        "status": "EMPTY" if frame.empty else "OK"})
        except Exception as exc:  # keep going; the log reports it
            log.append({"proj_id": proj_id, "rows": 0, "error": repr(exc),
                        "status": "ERROR"})
    data = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    return data, pd.DataFrame(log, columns=["proj_id", "status", "rows", "error"])
