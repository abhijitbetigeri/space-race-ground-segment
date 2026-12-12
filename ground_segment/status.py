"""Read-only status endpoint: `python -m ground_segment.status` -> GET /status on port 8080.

Reads the ingestor's SQLite store with a read-only connection per request.
It never talks to the match server and holds no credentials.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import config, db

STALE_AFTER_S = 15.0


def build_status(db_path: str | Path | None = None, now: float | None = None) -> dict:
    now = time.time() if now is None else now
    status: dict = {
        "healthy": False,
        "stream_epoch": None,
        "last_seq": None,
        "last_tick": None,
        "seconds_since_last_packet": None,
        "packets_by_kind": {},
        "cash": None,
        "last_receipt": None,
        "last_flight_outcome": None,
    }
    try:
        conn = db.connect_readonly(db_path)
    except sqlite3.Error as exc:
        status["error"] = f"cannot open database: {exc}"
        return status
    if conn is None:
        status["error"] = "database not created yet (ingestor has not run)"
        return status
    try:
        row = conn.execute(
            "SELECT stream_epoch, last_seq, last_packet_at FROM stream_cursor WHERE id = 1"
        ).fetchone()
        if row is None:
            status["error"] = "no cursor yet"
            return status
        epoch, last_seq, last_packet_at = row[0], row[1], row[2]
        status["stream_epoch"] = epoch
        status["last_seq"] = last_seq
        if last_packet_at is not None:
            age = max(0.0, now - last_packet_at)
            status["seconds_since_last_packet"] = round(age, 2)
            status["healthy"] = age <= STALE_AFTER_S
        tick = conn.execute(
            "SELECT MAX(tick) FROM stream_packets WHERE stream_epoch = ?", (epoch,)
        ).fetchone()[0]
        status["last_tick"] = tick
        status["packets_by_kind"] = db.packets_by_kind(conn)
        telemetry = db.latest_telemetry(conn)
        if telemetry:
            status["cash"] = telemetry["cash"]
        receipts = conn.execute(
            "SELECT ok, summary, created_id, tick, command_id FROM action_receipts"
            " WHERE stream_epoch = ? ORDER BY seq DESC LIMIT 1",
            (epoch,),
        ).fetchone()
        if receipts:
            status["last_receipt"] = {
                "ok": None if receipts["ok"] is None else bool(receipts["ok"]),
                "summary": receipts["summary"],
                "created_id": receipts["created_id"],
                "tick": receipts["tick"],
                "command_id": receipts["command_id"],
            }
        flight = conn.execute(
            "SELECT outcome FROM flight_logs WHERE stream_epoch = ? ORDER BY seq DESC LIMIT 1", (epoch,)
        ).fetchone()
        if flight:
            status["last_flight_outcome"] = flight["outcome"]
    except sqlite3.Error as exc:
        status["healthy"] = False
        status["error"] = f"database error: {exc}"
    finally:
        conn.close()
    return status


def make_server(db_path: str | Path | None = None, host: str = "127.0.0.1", port: int | None = None) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 (stdlib name)
            path = self.path.split("?", 1)[0].rstrip("/")
            if path != "/status":
                self._send(404, {"error": "not_found", "hint": "GET /status"})
                return
            self._send(200, build_status(db_path))

        def _send(self, code: int, body: dict) -> None:
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args: object) -> None:  # keep stdout/stderr quiet
            pass

    return ThreadingHTTPServer((host, config.STATUS_PORT if port is None else port), Handler)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ground_segment.status", description=__doc__.split("\n")[0])
    parser.add_argument("--db", default=None, help=f"SQLite path (default {config.DB_PATH})")
    parser.add_argument("--host", default="127.0.0.1", help="bind address (use 0.0.0.0 to expose it)")
    parser.add_argument("--port", type=int, default=config.STATUS_PORT)
    args = parser.parse_args(argv)
    server = make_server(args.db, args.host, args.port)
    print(json.dumps({"event": "status_server_start", "url": f"http://{args.host}:{args.port}/status"}), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
