"""Synchronous Space Race API client with retry rules that cannot double-spend.

- GETs, `ws_ticket()` and `submit_actions()` (which requires an idempotency
  key) retry on 429/502/503/504 and connection errors: 0.35 s, 0.8 s, 1.6 s.
- `flight_stand()` is billed per completed run and is sent exactly once.
- There is deliberately no helper for `/v1/company/state` or
  `/v1/company/telemetry`: over-quota pulls are billed. Read state from the
  ingested database instead.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Callable

import httpx

from . import config

RETRY_STATUSES = frozenset({429, 502, 503, 504})
RETRY_DELAYS_S = (0.35, 0.8, 1.6)
MAX_RETRY_AFTER_S = 10.0
MAX_ACTIONS_PER_BATCH = 256


class ApiError(RuntimeError):
    """The server answered with an error status."""

    def __init__(self, method: str, path: str, status_code: int, body: str):
        self.method = method
        self.path = path
        self.status_code = status_code
        self.body = config.scrub(body)[:2000]
        try:
            self.payload: Any = json.loads(body)
        except ValueError:
            self.payload = None
        super().__init__(f"{method} {path} -> HTTP {status_code}: {self.body}")


class FlightStandTransportError(RuntimeError):
    """The flight stand request failed in transit and was NOT resent.

    The run may or may not have reached the server (and been billed). Check
    cash in the next telemetry pulse before deciding to submit again.
    """


def build_headers(token: str | None) -> dict[str, str]:
    headers = {
        "Accept": "application/json",
        "Accept-Encoding": "gzip",
        "X-Spacerace-Source": "daemon",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


class SpaceRaceClient:
    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        *,
        timeout: float = 15.0,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        catalog_path: str | Path | None = None,
    ):
        self.base_url = (base_url or config.API_URL).rstrip("/")
        self._token = token if token is not None else config.api_token()
        self._sleep = sleep
        self._catalog_path = Path(catalog_path) if catalog_path else config.CATALOG_CACHE_PATH
        self._http = httpx.Client(
            base_url=self.base_url,
            headers=build_headers(self._token),
            timeout=timeout,
            transport=transport,
        )

    def __repr__(self) -> str:  # never show the token
        return f"SpaceRaceClient(base_url={self.base_url!r}, authenticated={bool(self._token)})"

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "SpaceRaceClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ------------------------------------------------------------------ plumbing

    def _require_auth(self) -> None:
        if not self._token:
            config.require_token()  # raises ConfigError with the clear message

    def _request(self, method: str, path: str, *, retry: bool, **kwargs: Any) -> Any:
        attempts = len(RETRY_DELAYS_S) + 1 if retry else 1
        for attempt in range(attempts):
            last = attempt == attempts - 1
            try:
                resp = self._http.request(method, path, **kwargs)
            except httpx.TransportError:
                if last:
                    raise
                self._sleep(RETRY_DELAYS_S[attempt])
                continue
            if resp.status_code in RETRY_STATUSES and not last:
                self._sleep(max(RETRY_DELAYS_S[attempt], self._retry_after(resp)))
                continue
            if resp.status_code >= 400:
                raise ApiError(method, path, resp.status_code, resp.text)
            return resp.json()
        raise AssertionError("unreachable")

    @staticmethod
    def _retry_after(resp: httpx.Response) -> float:
        try:
            return min(MAX_RETRY_AFTER_S, max(0.0, float(resp.headers.get("Retry-After", "0"))))
        except ValueError:
            return 0.0

    # ------------------------------------------------------------------ free reads

    def health(self) -> dict:
        """`GET /v1/health` (public)."""
        return self._request("GET", "/v1/health", retry=True)

    def whoami(self) -> dict:
        """`GET /v1/company/whoami` ($0)."""
        self._require_auth()
        return self._request("GET", "/v1/company/whoami", retry=True)

    def catalog(self, refresh: bool = False) -> dict:
        """`GET /v1/catalog`, cached on disk in `data/catalog.json`."""
        path = self._catalog_path
        if not refresh and path.exists():
            try:
                return json.loads(path.read_text())
            except ValueError:
                pass  # corrupt cache: fetch again
        data = self._request("GET", "/v1/catalog", retry=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data))
        tmp.replace(path)
        return data

    def stream_page(self, after_seq: int = 0, limit: int = 200) -> dict:
        """`GET /v1/company/stream?after_seq=N&limit=1..1000` ($0).

        Only pass an `after_seq` the server gave you (or 0). Observed live: an
        `after_seq` above `latest_seq` makes the server renumber the company's
        whole retained window to start above it.
        """
        self._require_auth()
        limit = max(1, min(1000, int(limit)))
        return self._request(
            "GET", "/v1/company/stream", retry=True,
            params={"after_seq": int(after_seq), "limit": limit},
        )

    def ws_ticket(self) -> str:
        """`POST /v1/company/ws-ticket`: a 60 s single-use ticket. Do not log it."""
        self._require_auth()
        return self._request("POST", "/v1/company/ws-ticket", retry=True)["ticket"]

    # ------------------------------------------------------------------ writes

    def submit_actions(self, actions: list[dict], idempotency_key: str) -> dict:
        """`POST /v1/company/actions`. Returns `{ok, company_id, queued, deduplicated}`.

        The idempotency key is required: without one a retry after a lost
        response could execute the batch twice. HTTP 200 only means "queued";
        the outcome arrives later as an `action_receipt` packet.
        """
        if not isinstance(idempotency_key, str) or not idempotency_key.strip():
            raise ValueError("submit_actions requires a non-empty idempotency_key")
        if not isinstance(actions, list) or not 1 <= len(actions) <= MAX_ACTIONS_PER_BATCH:
            raise ValueError(f"actions must be a list of 1..{MAX_ACTIONS_PER_BATCH} items")
        self._require_auth()
        return self._request(
            "POST", "/v1/company/actions", retry=True,
            json={"idempotency_key": idempotency_key, "actions": actions},
        )

    def flight_stand(self, body: dict, *, timeout: float = 180.0) -> dict:
        """`POST /v1/company/test-stand/flight` ($2,000 per completed run).

        Sent exactly once. Any transport error raises `FlightStandTransportError`
        instead of resending; any error status raises `ApiError` (429 included:
        the caller decides when to try again).
        """
        self._require_auth()
        try:
            return self._request(
                "POST", "/v1/company/test-stand/flight", retry=False, json=body, timeout=timeout
            )
        except httpx.TransportError as exc:
            raise FlightStandTransportError(
                f"flight stand request failed in transit ({type(exc).__name__}); not retried, "
                "the run may have been billed"
            ) from exc
