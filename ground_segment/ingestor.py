"""Persistent stream ingestor: `python -m ground_segment.ingestor`.

Saves every packet of `/ws/company/stream` into SQLite before the server's
32-tick window drops it. One JSON line per event goes to stdout.

    python -m ground_segment.ingestor                       # run until stopped
    python -m ground_segment.ingestor --db /tmp/x.db        # other database
    python -m ground_segment.ingestor --import-jsonl FILE   # load captured packets, then exit
    python -m ground_segment.ingestor --import-jsonl FILE --run   # load, then run

State machine per connection: mint a fresh ticket, connect with
`after_seq=<last persisted>`, read `hello`, then persist data frames.
`hello`/page with a changed `stream_epoch` or `latest_seq < cursor` resets the
cursor to 0 and backfills over HTTP; `stream_lagged` and any jump in `seq`
trigger an HTTP backfill; a dropped socket reconnects with backoff 0.5 s -> 5 s.
After repeated WebSocket failures it polls `GET /v1/company/stream` every 2 s
and tries the WebSocket again every 30 s.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import signal
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable
from urllib.parse import quote

import httpx
import websockets

from . import config, db
from .client import build_headers

BACKOFF_MIN_S = 0.5
BACKOFF_MAX_S = 5.0
POLL_INTERVAL_S = 2.0
WS_FAILURES_BEFORE_POLL = 3
WS_RETRY_EVERY_S = 30.0
PAGE_LIMIT = 1000
MAX_BACKFILL_PAGES = 500
SPARSE_SEQ_STRIKES = 3


def log_event(event: str, **fields: Any) -> None:
    """One JSON line on stdout. String values are scrubbed of tokens and tickets."""
    line: dict[str, Any] = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "event": event,
    }
    for key, value in fields.items():
        line[key] = config.scrub(value) if isinstance(value, str) else value
    print(json.dumps(line, default=str), flush=True)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _describe(exc: BaseException) -> str:
    return config.scrub(f"{type(exc).__name__}: {exc}")[:300]


class Ingestor:
    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        api_url: str,
        token: str,
        ws_url: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        log: Callable[..., None] = log_event,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        poll_interval: float = POLL_INTERVAL_S,
        ws_failures_before_poll: int = WS_FAILURES_BEFORE_POLL,
        ws_retry_every: float = WS_RETRY_EVERY_S,
        page_limit: int = PAGE_LIMIT,
    ):
        self.conn = conn
        self.api_url = api_url.rstrip("/")
        self.ws_base = (ws_url or config.ws_url(self.api_url)).rstrip("/")
        self.http = httpx.AsyncClient(
            base_url=self.api_url, headers=build_headers(token), timeout=20.0, transport=transport
        )
        self.log = log
        self._sleep = sleep
        self.poll_interval = poll_interval
        self.ws_failures_before_poll = ws_failures_before_poll
        self.ws_retry_every = ws_retry_every
        self.page_limit = max(1, min(1000, page_limit))
        self.epoch, self.last_seq = db.cursor(conn)
        self.min_available: int | None = None
        self.stop = asyncio.Event()
        self.tickets_minted = 0
        self.mode = "starting"
        self._hello_seen = False
        self._logged_gaps: set[tuple[int, int, int]] = set()
        self._gap_backfill = True
        self._sparse_strikes = 0

    async def aclose(self) -> None:
        await self.http.aclose()

    # ------------------------------------------------------------------ cursor rules

    def _check_meta(self, meta: dict, source: str) -> bool:
        """Apply the epoch-reset and eviction rules to a `hello` frame or a stream page.

        Returns True when the cursor was reset to 0 (caller must refetch from 0).
        A missing or null `stream_epoch` means "same epoch as stored" (0 on a
        fresh store).
        """
        srv_epoch = meta.get("stream_epoch")
        latest = meta.get("latest_seq")
        epoch_changed = _is_int(srv_epoch) and srv_epoch != self.epoch
        regressed = _is_int(latest) and latest < self.last_seq
        if epoch_changed and self.last_seq == 0:
            # Never ingested live: this is the first epoch number we learn, not a restart.
            relabelled = db.adopt_epoch(self.conn, srv_epoch)
            self.log("epoch_adopted", source=source, old_epoch=self.epoch, new_epoch=srv_epoch,
                     imported_rows_relabelled=relabelled)
            self.epoch = srv_epoch
        elif epoch_changed or regressed:
            new_epoch = srv_epoch if _is_int(srv_epoch) else self.epoch
            reason = "stream_epoch changed" if epoch_changed else "latest_seq < cursor"
            archived = db.reset_epoch(self.conn, new_epoch, reason=reason)
            self.log(
                "epoch_reset", source=source, reason=reason, old_epoch=self.epoch,
                old_seq=self.last_seq, new_epoch=new_epoch, server_latest_seq=latest,
                archived_old_rows_as_epoch=archived,
            )
            self.epoch, self.last_seq = new_epoch, 0
            self.min_available = None
            self._logged_gaps.clear()
            return True

        if _is_int(meta.get("min_available_seq")):
            self.min_available = meta["min_available_seq"]
        evicted = meta.get("buffer_evicted_before_seq")
        if _is_int(evicted) and evicted - 1 >= self.last_seq + 1:
            self._log_gap(self.last_seq + 1, evicted - 1, source, meta.get("buffer_evicted_before_tick"))
        return False

    def _log_gap(self, lost_from: int, lost_to: int, source: str, before_tick: Any = None) -> None:
        key = (self.epoch, lost_from, lost_to)
        if key in self._logged_gaps:
            return
        self._logged_gaps.add(key)
        have = self.conn.execute(
            "SELECT COUNT(*) FROM stream_packets WHERE stream_epoch = ? AND seq BETWEEN ? AND ?",
            (self.epoch, lost_from, lost_to),
        ).fetchone()[0]
        missing = (lost_to - lost_from + 1) - have
        detail = {"source": source, "evicted_before_tick": before_tick, "already_stored": have,
                  "missing": missing, "before_first_connect": self.last_seq == 0}
        db.record_gap(self.conn, self.epoch, "evicted", lost_from, lost_to, detail)
        self.log("gap", epoch=self.epoch, lost_from_seq=lost_from, lost_to_seq=lost_to, **detail)

    # ------------------------------------------------------------------ persistence

    def _persist(self, pkt: Any, source: str, *, advance_cursor: bool = True) -> bool:
        """Store one packet and log it. Returns False (and files it under bad_frames) if malformed."""
        try:
            inserted = db.persist_packet(self.conn, self.epoch, pkt, advance_cursor=advance_cursor)
        except ValueError as exc:
            self._bad_frame(str(exc), json.dumps(pkt, default=str), source)
            return False
        seq = pkt["seq"]
        if advance_cursor:
            self.last_seq = max(self.last_seq, seq)
        self.log(
            "packet", kind=pkt.get("kind"), seq=seq, tick=pkt.get("tick"), epoch=self.epoch,
            source=source, duplicate=not inserted,
        )
        return True

    def _bad_frame(self, reason: str, raw: Any, source: str) -> None:
        try:
            db.record_bad_frame(self.conn, reason, raw)
        except sqlite3.Error:
            pass
        self.log("bad_frame", reason=reason, source=source, bytes=len(raw) if hasattr(raw, "__len__") else None)

    # ------------------------------------------------------------------ HTTP backfill

    async def backfill(self, reason: str) -> int:
        """Page `GET /v1/company/stream` from the cursor while `has_more`. Returns packets seen."""
        after = self.last_seq
        if self.min_available is not None:
            after = max(after, self.min_available - 1)
        seen = 0
        pages = 0
        while pages < MAX_BACKFILL_PAGES:
            pages += 1
            resp = await self.http.get(
                "/v1/company/stream", params={"after_seq": after, "limit": self.page_limit}
            )
            resp.raise_for_status()
            page = resp.json()
            if not isinstance(page, dict):
                raise ValueError("stream page is not a JSON object")
            if self._check_meta(page, "http"):
                after = 0  # new epoch: this page answered a stale cursor, start over
                continue
            packets = page.get("packets")
            for pkt in packets if isinstance(packets, list) else []:
                if self._persist(pkt, "http"):
                    seen += 1
            new_after = max(after, self.last_seq)
            if not page.get("has_more"):
                break
            if new_after <= after:
                floor = (self.min_available or 0) - 1
                if floor > after:
                    new_after = floor
                else:
                    self.log("backfill_stalled", after_seq=after, reason=reason)
                    break
            after = new_after
        if reason != "poll" or seen:
            self.log("backfill_done", reason=reason, packets=seen, pages=pages,
                     epoch=self.epoch, last_seq=self.last_seq)
        return seen

    # ------------------------------------------------------------------ frames

    async def handle_frame(self, raw: Any) -> None:
        """Handle one WebSocket frame. Malformed frames are logged and stored, never raised.

        Network errors from a backfill do propagate: the caller reconnects and
        the server replays everything after the persisted cursor.
        """
        if isinstance(raw, (bytes, bytearray)):
            try:
                raw = bytes(raw).decode("utf-8")
            except UnicodeDecodeError:
                self._bad_frame("not_utf8", repr(raw[:200]), "ws")
                return
        try:
            msg = json.loads(raw)
        except (ValueError, TypeError):
            self._bad_frame("invalid_json", raw, "ws")
            return
        if not isinstance(msg, dict):
            self._bad_frame("not_an_object", raw, "ws")
            return

        kind = msg.get("kind")
        if kind == "hello":
            self._hello_seen = True
            self.log(
                "hello", company_id=msg.get("company_id"), current_tick=msg.get("current_tick"),
                stream_epoch=msg.get("stream_epoch"), latest_seq=msg.get("latest_seq"),
                min_available_seq=msg.get("min_available_seq"),
                buffer_evicted_before_seq=msg.get("buffer_evicted_before_seq"),
                retention_window_ticks=msg.get("retention_window_ticks"), cursor=self.last_seq,
            )
            if self._check_meta(msg, "hello"):
                await self.backfill("epoch_reset")
        elif kind == "stream_lagged":
            self.log("stream_lagged", skipped=msg.get("skipped"), latest_seq=msg.get("latest_seq"),
                     min_available_seq=msg.get("min_available_seq"), cursor=self.last_seq)
            if _is_int(msg.get("min_available_seq")):
                self.min_available = msg["min_available_seq"]
            await self.backfill("stream_lagged")
        elif "seq" in msg:
            await self._on_data(msg, raw)
        else:
            self._bad_frame(f"unknown_frame:{kind}", raw, "ws")

    async def _on_data(self, msg: dict, raw: Any) -> None:
        seq = msg.get("seq")
        if not _is_int(seq) or seq < 0:
            self._bad_frame("packet has no integer seq", raw, "ws")
            return
        floor = max(self.last_seq, (self.min_available or 1) - 1)
        if seq > floor + 1 and self._gap_backfill:
            # The socket skipped something without telling us: fetch it before moving the cursor.
            self.log("seq_jump", expected=floor + 1, got=seq, epoch=self.epoch)
            try:
                await self.backfill("seq_jump")
            except Exception:
                # Keep the packet in hand, leave the cursor before the hole, and reconnect.
                self._persist(msg, "ws", advance_cursor=False)
                raise
            if self.last_seq < seq - 1:
                self._sparse_strikes += 1
                self._log_gap(max(self.last_seq, floor) + 1, seq - 1, "seq_jump")
                if self._sparse_strikes >= SPARSE_SEQ_STRIKES:
                    self._gap_backfill = False
                    self.log("seq_jump_backfill_disabled",
                             reason="backfill never fills the jumps; treating seq as non-contiguous")
            else:
                self._sparse_strikes = 0
        self._persist(msg, "ws")

    # ------------------------------------------------------------------ WebSocket

    async def mint_ticket(self) -> str:
        resp = await self.http.post("/v1/company/ws-ticket")
        resp.raise_for_status()
        ticket = resp.json()["ticket"]
        self.tickets_minted += 1
        return ticket

    async def run_ws_once(self) -> None:
        """One connection: fresh ticket, connect at the cursor, read until the socket ends."""
        self._hello_seen = False
        ticket = await self.mint_ticket()
        url = f"{self.ws_base}/ws/company/stream?ticket={quote(str(ticket), safe='')}&after_seq={self.last_seq}"
        self.log("ws_connecting", after_seq=self.last_seq, epoch=self.epoch)
        async with websockets.connect(
            url, max_size=None, ping_interval=20, ping_timeout=20, open_timeout=15, close_timeout=3
        ) as ws:
            self.mode = "websocket"
            self.log("ws_connected", after_seq=self.last_seq)
            async for raw in ws:
                await self.handle_frame(raw)
                if self.stop.is_set():
                    break
        self.log("ws_closed", last_seq=self.last_seq, epoch=self.epoch)

    # ------------------------------------------------------------------ polling fallback

    async def poll_for(self, duration: float) -> None:
        """Poll the HTTP stream every `poll_interval` seconds for `duration` seconds."""
        self.mode = "polling"
        self.log("poll_fallback_start", every_s=self.poll_interval, for_s=duration, cursor=self.last_seq)
        deadline = time.monotonic() + duration
        backoff = BACKOFF_MIN_S
        while not self.stop.is_set() and time.monotonic() < deadline:
            try:
                await self.backfill("poll")
                backoff = BACKOFF_MIN_S
                await self._sleep(self.poll_interval)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.log("poll_error", error=_describe(exc), retry_in_s=backoff)
                await self._sleep(backoff)
                backoff = min(BACKOFF_MAX_S, backoff * 2)
        self.log("poll_fallback_end", cursor=self.last_seq)

    # ------------------------------------------------------------------ main loop

    async def run(self) -> None:
        self.log("ingestor_start", api_url=self.api_url, epoch=self.epoch, last_seq=self.last_seq)
        backoff = BACKOFF_MIN_S
        failures = 0
        try:
            while not self.stop.is_set():
                try:
                    await self.run_ws_once()
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    fields: dict[str, Any] = {"error": _describe(exc)}
                    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in (401, 403):
                        fields["hint"] = "token rejected: check SPACERACE_API_TOKEN in .env"
                    self.log("ws_error", **fields)
                if self.stop.is_set():
                    break
                if self._hello_seen:
                    failures, backoff = 0, BACKOFF_MIN_S
                else:
                    failures += 1
                if failures >= self.ws_failures_before_poll:
                    await self.poll_for(self.ws_retry_every)
                    continue
                self.log("reconnecting", in_s=backoff, consecutive_failures=failures)
                await self._sleep(backoff)
                backoff = min(BACKOFF_MAX_S, backoff * 2)
        finally:
            self.log("ingestor_stop", epoch=self.epoch, last_seq=self.last_seq)
            await self.aclose()


# --------------------------------------------------------------------------- JSONL import

def import_jsonl(conn: sqlite3.Connection, path: str | Path, log: Callable[..., None] = log_event) -> dict:
    """Load packets captured elsewhere (one JSON object per line: epoch, seq, tick, kind, data).

    Idempotent: lines already in the store are skipped. A null or missing
    `epoch` means "the store's current epoch" (0 on a fresh store; the ingestor
    relabels those rows when it first learns the server's epoch). The cursor is
    NOT advanced, so the live ingestor still asks the server for everything it
    retains and duplicates are simply ignored.
    """
    stats = {"lines": 0, "inserted": 0, "duplicates": 0, "bad": 0}
    current_epoch, _ = db.cursor(conn)
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            stats["lines"] += 1
            try:
                obj = json.loads(line)
                epoch = obj.get("epoch", obj.get("stream_epoch"))
                epoch = epoch if _is_int(epoch) else current_epoch
                if db.persist_packet(conn, epoch, obj, advance_cursor=False):
                    stats["inserted"] += 1
                else:
                    stats["duplicates"] += 1
            except (ValueError, AttributeError, TypeError) as exc:
                stats["bad"] += 1
                db.record_bad_frame(conn, f"import_jsonl:{type(exc).__name__}", line)
    log("import_jsonl", path=str(path), **stats)
    return stats


# --------------------------------------------------------------------------- entry point

async def _amain(conn: sqlite3.Connection, token: str) -> None:
    ingestor = Ingestor(conn, api_url=config.API_URL, token=token)
    task = asyncio.current_task()
    loop = asyncio.get_running_loop()

    def _stop() -> None:
        ingestor.stop.set()
        if task is not None:
            task.cancel()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _stop)
        except NotImplementedError:
            pass
    try:
        await ingestor.run()
    except asyncio.CancelledError:
        pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ground_segment.ingestor", description=__doc__.split("\n")[0])
    parser.add_argument("--db", default=None, help=f"SQLite path (default {config.DB_PATH})")
    parser.add_argument("--import-jsonl", metavar="PATH", default=None,
                        help="load captured packets (epoch, seq, tick, kind, data per line), then exit")
    parser.add_argument("--run", action="store_true", help="with --import-jsonl: keep running afterwards")
    args = parser.parse_args(argv)

    if args.import_jsonl:
        if not Path(args.import_jsonl).is_file():
            print(f"ground_segment.ingestor: no such file: {args.import_jsonl}", file=sys.stderr)
            return 2
        conn = db.connect(args.db)
        import_jsonl(conn, args.import_jsonl)
        if not args.run:
            conn.close()
            return 0
        conn.close()

    try:
        token = config.require_token()
    except config.ConfigError as exc:
        print(f"ground_segment.ingestor: {exc}", file=sys.stderr)
        return 2

    conn = db.connect(args.db)
    try:
        asyncio.run(_amain(conn, token))
    except KeyboardInterrupt:
        pass
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
