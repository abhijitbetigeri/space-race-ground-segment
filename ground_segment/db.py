"""SQLite store for the ground segment.

`persist_packet` writes the raw packet, its convenience-table row and the
cursor in one transaction. Everything is keyed so a replayed packet is a no-op.

The query helpers at the bottom take an optional `conn`; without one they use
a per-thread connection to `config.DB_PATH`. They only look at the current
stream epoch (the one in `stream_cursor`).
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from . import config

SCHEMA_PATH = Path(__file__).with_name("schema.sql")

# Tables that carry a stream_epoch column (moved together when an epoch is archived).
EPOCH_TABLES = (
    "stream_packets",
    "telemetry",
    "action_receipts",
    "command_queue",
    "geoscan_cells",
    "assays",
    "flight_logs",
    "order_fills",
    "events",
    "dms",
    "stream_gaps",
)

_local = threading.local()


# --------------------------------------------------------------------------- connections

def connect(path: str | Path | None = None) -> sqlite3.Connection:
    """Open (and create if needed) the store in WAL mode with the schema applied."""
    db_path = Path(path) if path is not None else config.DB_PATH
    if str(db_path) != ":memory:":
        db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=10000")
    conn.executescript(SCHEMA_PATH.read_text())
    conn.execute(
        "INSERT OR IGNORE INTO stream_cursor (id, stream_epoch, last_seq, updated_at) VALUES (1, 0, 0, ?)",
        (time.time(),),
    )
    conn.commit()
    return conn


def connect_readonly(path: str | Path | None = None) -> sqlite3.Connection | None:
    """Read-only connection, or None when the database file does not exist yet."""
    db_path = Path(path) if path is not None else config.DB_PATH
    if not db_path.exists():
        return None
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5.0)
    conn.row_factory = sqlite3.Row
    return conn


def _default_conn() -> sqlite3.Connection:
    conn = getattr(_local, "conn", None)
    if conn is None:
        conn = connect()
        _local.conn = conn
    return conn


def _c(conn: sqlite3.Connection | None) -> sqlite3.Connection:
    return conn if conn is not None else _default_conn()


# --------------------------------------------------------------------------- writes

def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _b(value: Any) -> int | None:
    return None if value is None else int(bool(value))


def _dumps(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), sort_keys=False)


def _p_telemetry(conn, epoch, seq, tick, d, now):
    weather = d.get("home_weather") if isinstance(d.get("home_weather"), dict) else {}
    assemblies = d.get("assemblies") if isinstance(d.get("assemblies"), list) else []
    conn.execute(
        """INSERT OR REPLACE INTO telemetry
           (stream_epoch, tick, seq, cash, credit_debt, beamed_power_revenue_usd,
            orbital_compute_revenue_usd, home_spaceport_id, weather_clearance, wind_shear_ms,
            cloud_cover, lightning_risk, next_clear_eta_ticks, in_transit_count,
            command_queue_len, assembly_count, raw_json, received_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            epoch, d.get("tick") if _is_int(d.get("tick")) else tick, seq,
            d.get("cash"), d.get("credit_debt"), d.get("beamed_power_revenue_usd"),
            d.get("orbital_compute_revenue_usd"),
            d.get("home_spaceport_id") or weather.get("spaceport_id"),
            weather.get("clearance"), weather.get("wind_shear_ms"), weather.get("cloud_cover"),
            weather.get("lightning_risk"), weather.get("next_clear_eta_ticks"),
            d.get("in_transit_count"), d.get("command_queue_len"), len(assemblies),
            _dumps(d), now,
        ),
    )


def _p_receipt(conn, epoch, seq, tick, d, now):
    conn.execute(
        """INSERT OR REPLACE INTO action_receipts
           (stream_epoch, seq, tick, ok, summary, created_id, command_id, target_node,
            queued_for_pass_tick, execute_tick, raw_json, received_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            epoch, seq, d.get("tick") if _is_int(d.get("tick")) else tick, _b(d.get("ok")),
            d.get("summary"), d.get("created_id"), d.get("command_id"), d.get("target_node"),
            d.get("queued_for_pass_tick"), d.get("execute_tick"), _dumps(d), now,
        ),
    )


def _p_command(conn, epoch, seq, tick, d, now):
    conn.execute(
        """INSERT OR REPLACE INTO command_queue
           (stream_epoch, seq, tick, command_id, target_node, queued_tick,
            queued_for_pass_tick, execute_tick, raw_json, received_at)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (
            epoch, seq, tick, d.get("command_id"), d.get("target_node"), d.get("queued_tick"),
            d.get("queued_for_pass_tick"), d.get("execute_tick"), _dumps(d), now,
        ),
    )


def _p_geoscan(conn, epoch, seq, tick, d, now):
    for cell in d.get("cells") or []:
        if not isinstance(cell, dict):
            continue
        conn.execute(
            """INSERT OR REPLACE INTO geoscan_cells
               (stream_epoch, body_id, lat_deg, lon_deg, scanned_tick, seq, noise_sigma,
                grades_json, terrain_slope_deg, boulder_hazard, horizon_sun_mask,
                co2_atm_available, raw_json)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                epoch, cell.get("body_id") or d.get("body_id") or "", cell.get("lat_deg", 0.0),
                cell.get("lon_deg", 0.0),
                cell.get("scanned_tick") if _is_int(cell.get("scanned_tick")) else tick, seq,
                cell.get("noise_sigma"), _dumps(cell.get("grades") or {}),
                cell.get("terrain_slope_deg"), cell.get("boulder_hazard"),
                cell.get("horizon_sun_mask"), _b(cell.get("co2_atm_available")), _dumps(cell),
            ),
        )


def _p_assay(conn, epoch, seq, tick, d, now):
    conn.execute(
        """INSERT OR REPLACE INTO assays
           (stream_epoch, seq, tick, node_id, survey_level, direct_survey, deposits_json,
            discovered_quirk, raw_json, received_at)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (
            epoch, seq, tick, d.get("node_id"), d.get("survey_level"), _b(d.get("direct_survey")),
            _dumps(d.get("revealed_deposits") or {}), d.get("discovered_quirk"), _dumps(d), now,
        ),
    )


def _p_flight(conn, epoch, seq, tick, d, now):
    conn.execute(
        """INSERT OR REPLACE INTO flight_logs
           (stream_epoch, flight_id, seq, tick, assembly_id, phase, outcome, diagnostic,
            achieved_apoapsis_m, achieved_periapsis_m, raw_json, received_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            epoch, str(d.get("id") or f"seq-{seq}"), seq,
            d.get("tick") if _is_int(d.get("tick")) else tick, d.get("assembly_id"),
            d.get("phase"), d.get("outcome"), d.get("diagnostic"),
            d.get("achieved_apoapsis_m"), d.get("achieved_periapsis_m"), _dumps(d), now,
        ),
    )


def _p_fill(conn, epoch, seq, tick, d, now):
    conn.execute(
        """INSERT OR REPLACE INTO order_fills
           (stream_epoch, seq, tick, trade_id, node_id, commodity, buyer_id, seller_id,
            price, quantity, raw_json, received_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            epoch, seq, tick, d.get("id"), d.get("node_id"), d.get("commodity"),
            d.get("buyer_id"), d.get("seller_id"), d.get("price"), d.get("quantity"),
            _dumps(d), now,
        ),
    )


def _p_event(conn, epoch, seq, tick, d, now):
    conn.execute(
        """INSERT OR REPLACE INTO events
           (stream_epoch, seq, tick, severity, category, message, raw_json, received_at)
           VALUES (?,?,?,?,?,?,?,?)""",
        (epoch, seq, tick, d.get("severity"), d.get("category"), d.get("message"), _dumps(d), now),
    )


def _p_dm(conn, epoch, seq, tick, d, now):
    conn.execute(
        """INSERT OR REPLACE INTO dms
           (stream_epoch, seq, tick, message_id, sender_id, recipient_id, topic, body,
            raw_json, received_at)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (
            epoch, seq, tick, d.get("id"), d.get("sender_id"), d.get("recipient_id"),
            d.get("topic"), d.get("body"), _dumps(d), now,
        ),
    )


# packet kind -> (convenience table, projector)
PROJECTIONS = {
    "telemetry_pulse": ("telemetry", _p_telemetry),
    "action_receipt": ("action_receipts", _p_receipt),
    "command_queued": ("command_queue", _p_command),
    "recon_geoscan": ("geoscan_cells", _p_geoscan),
    "assay_discovery": ("assays", _p_assay),
    "flight_playback": ("flight_logs", _p_flight),
    "order_fill": ("order_fills", _p_fill),
    "event": ("events", _p_event),
    "dm_received": ("dms", _p_dm),
}


def persist_packet(
    conn: sqlite3.Connection,
    epoch: int,
    pkt: dict,
    *,
    advance_cursor: bool = True,
    received_at: float | None = None,
) -> bool:
    """Store one `CompanyStreamPacket`. Returns True if it was new, False if a duplicate.

    Raises ValueError when the envelope has no usable integer `seq`. A packet
    whose convenience-table row cannot be built is still stored raw (and noted
    in `bad_frames`). With `advance_cursor` the cursor moves to
    `max(last_seq, seq)` in the same transaction.
    """
    if not isinstance(pkt, dict):
        raise ValueError("packet is not a JSON object")
    seq = pkt.get("seq")
    if not _is_int(seq) or seq < 0:
        raise ValueError("packet has no integer seq")
    epoch = int(epoch or 0)
    kind = str(pkt.get("kind") or "unknown")
    data = pkt.get("data")
    if isinstance(data, dict):
        payload: Any = data
    elif data is None:
        payload = {k: v for k, v in pkt.items() if k not in ("seq", "tick", "kind", "epoch")}
    else:
        payload = data
    tick = pkt.get("tick")
    if not _is_int(tick):
        tick = data.get("tick") if isinstance(data, dict) and _is_int(data.get("tick")) else -1
    now = time.time() if received_at is None else received_at

    with conn:
        cur = conn.execute(
            "INSERT OR IGNORE INTO stream_packets (stream_epoch, seq, tick, kind, payload_json, received_at)"
            " VALUES (?,?,?,?,?,?)",
            (epoch, seq, tick, kind, _dumps(payload), now),
        )
        inserted = cur.rowcount == 1
        projection = PROJECTIONS.get(kind)
        if inserted and projection and isinstance(data, dict):
            conn.execute("SAVEPOINT projection")
            try:
                projection[1](conn, epoch, seq, tick, data, now)
            except Exception as exc:  # keep the raw packet, note the failure
                conn.execute("ROLLBACK TO projection")
                conn.execute(
                    "INSERT INTO bad_frames (reason, raw, received_at) VALUES (?,?,?)",
                    (f"projection_failed:{kind}:{type(exc).__name__}", _dumps(pkt)[:200000], now),
                )
            finally:
                conn.execute("RELEASE projection")
        if advance_cursor:
            conn.execute(
                """UPDATE stream_cursor SET
                     last_seq = CASE WHEN stream_epoch = ? THEN MAX(last_seq, ?) ELSE ? END,
                     stream_epoch = ?, updated_at = ?, last_packet_at = ?
                   WHERE id = 1""",
                (epoch, seq, seq, epoch, now, now),
            )
    return inserted


def record_bad_frame(conn: sqlite3.Connection, reason: str, raw: Any) -> None:
    text = raw if isinstance(raw, str) else repr(raw)
    with conn:
        conn.execute(
            "INSERT INTO bad_frames (reason, raw, received_at) VALUES (?,?,?)",
            (reason, text[:200000], time.time()),
        )


def record_gap(
    conn: sqlite3.Connection,
    epoch: int,
    kind: str,
    from_seq: int | None,
    to_seq: int | None,
    detail: dict | None = None,
) -> None:
    with conn:
        conn.execute(
            "INSERT INTO stream_gaps (stream_epoch, kind, from_seq, to_seq, detail_json, recorded_at)"
            " VALUES (?,?,?,?,?,?)",
            (epoch, kind, from_seq, to_seq, _dumps(detail or {}), time.time()),
        )


def set_cursor(conn: sqlite3.Connection, epoch: int, last_seq: int) -> None:
    with conn:
        conn.execute(
            "UPDATE stream_cursor SET stream_epoch = ?, last_seq = ?, updated_at = ? WHERE id = 1",
            (epoch, last_seq, time.time()),
        )


def adopt_epoch(conn: sqlite3.Connection, new_epoch: int) -> int:
    """Take the server's epoch number on a store that has never ingested live
    (cursor seq 0). Rows already present under the placeholder epoch can only
    come from `import_jsonl` captures with an unknown epoch, so they are
    relabelled to `new_epoch` and deduplicate against the live replay.
    Returns the number of raw packets relabelled."""
    old_epoch, _ = cursor(conn)
    moved = 0
    with conn:
        if old_epoch != new_epoch:
            for table in EPOCH_TABLES:
                cur = conn.execute(
                    f"UPDATE OR IGNORE {table} SET stream_epoch = ? WHERE stream_epoch = ?",
                    (new_epoch, old_epoch),
                )
                if table == "stream_packets":
                    moved = cur.rowcount
        conn.execute(
            "UPDATE stream_cursor SET stream_epoch = ?, updated_at = ? WHERE id = 1",
            (new_epoch, time.time()),
        )
    return moved


def reset_epoch(conn: sqlite3.Connection, new_epoch: int, *, reason: str = "") -> int | None:
    """Point the cursor at `(new_epoch, 0)`.

    If rows already exist under `new_epoch` (the server restarted without
    changing its epoch number, so seq starts again from 1), they are moved to a
    fresh negative epoch first so the new packets cannot collide with them.
    Returns that archive epoch, or None when nothing had to move.
    """
    old_epoch, old_seq = cursor(conn)
    archived_as: int | None = None
    with conn:
        clash = conn.execute(
            "SELECT 1 FROM stream_packets WHERE stream_epoch = ? LIMIT 1", (new_epoch,)
        ).fetchone()
        if clash:
            lowest = conn.execute("SELECT MIN(stream_epoch) FROM stream_packets").fetchone()[0]
            archived_as = min(lowest if lowest is not None else 0, 0) - 1
            for table in EPOCH_TABLES:
                conn.execute(
                    f"UPDATE {table} SET stream_epoch = ? WHERE stream_epoch = ?",
                    (archived_as, new_epoch),
                )
        conn.execute(
            "UPDATE stream_cursor SET stream_epoch = ?, last_seq = 0, updated_at = ? WHERE id = 1",
            (new_epoch, time.time()),
        )
        conn.execute(
            "INSERT INTO stream_gaps (stream_epoch, kind, from_seq, to_seq, detail_json, recorded_at)"
            " VALUES (?,?,?,?,?,?)",
            (
                new_epoch, "epoch_reset", None, None,
                _dumps({"old_epoch": old_epoch, "old_last_seq": old_seq,
                        "archived_as": archived_as, "reason": reason}),
                time.time(),
            ),
        )
    return archived_as


# --------------------------------------------------------------------------- queries

def _row(row: sqlite3.Row | None, json_col: str = "raw_json") -> dict | None:
    if row is None:
        return None
    out = dict(row)
    raw = out.pop(json_col, None)
    if raw is not None:
        try:
            out["data"] = json.loads(raw)
        except ValueError:
            out["data"] = None
    if "ok" in out and out["ok"] is not None:
        out["ok"] = bool(out["ok"])
    return out


def cursor(conn: sqlite3.Connection | None = None) -> tuple[int, int]:
    """`(stream_epoch, last_seq)` of the last persisted packet; `(0, 0)` on a fresh store."""
    row = _c(conn).execute("SELECT stream_epoch, last_seq FROM stream_cursor WHERE id = 1").fetchone()
    return (int(row[0]), int(row[1])) if row else (0, 0)


def latest_telemetry(conn: sqlite3.Connection | None = None) -> dict | None:
    """Newest `telemetry_pulse` row of the current epoch (columns + parsed `data`), or None."""
    c = _c(conn)
    epoch, _ = cursor(c)
    row = c.execute(
        "SELECT * FROM telemetry WHERE stream_epoch = ? ORDER BY tick DESC, seq DESC LIMIT 1", (epoch,)
    ).fetchone()
    return _row(row)


def receipts_since(tick: int, conn: sqlite3.Connection | None = None) -> list[dict]:
    """Action receipts of the current epoch with `tick >= tick`, oldest first."""
    c = _c(conn)
    epoch, _ = cursor(c)
    rows = c.execute(
        "SELECT * FROM action_receipts WHERE stream_epoch = ? AND tick >= ? ORDER BY seq ASC",
        (epoch, tick),
    ).fetchall()
    return [_row(r) for r in rows]


def receipt_for(
    needle: str, since_tick: int | None = None, conn: sqlite3.Connection | None = None
) -> dict | None:
    """Newest receipt whose `created_id` or `command_id` equals `needle`, or whose
    summary contains it. `since_tick` limits the search to `tick >= since_tick`."""
    c = _c(conn)
    epoch, _ = cursor(c)
    sql = (
        "SELECT * FROM action_receipts WHERE stream_epoch = ?"
        " AND (created_id = ? OR command_id = ? OR instr(COALESCE(summary, ''), ?) > 0)"
    )
    args: list[Any] = [epoch, needle, needle, needle]
    if since_tick is not None:
        sql += " AND tick >= ?"
        args.append(since_tick)
    sql += " ORDER BY seq DESC LIMIT 1"
    return _row(c.execute(sql, args).fetchone())


def latest_flight(assembly_id: str | None = None, conn: sqlite3.Connection | None = None) -> dict | None:
    """Newest flight log of the current epoch (optionally for one assembly).
    `data` is the full `flight_playback` payload including the trace."""
    c = _c(conn)
    epoch, _ = cursor(c)
    if assembly_id is None:
        row = c.execute(
            "SELECT * FROM flight_logs WHERE stream_epoch = ? ORDER BY seq DESC LIMIT 1", (epoch,)
        ).fetchone()
    else:
        row = c.execute(
            "SELECT * FROM flight_logs WHERE stream_epoch = ? AND assembly_id = ? ORDER BY seq DESC LIMIT 1",
            (epoch, assembly_id),
        ).fetchone()
    return _row(row)


def events_since(tick: int, conn: sqlite3.Connection | None = None) -> list[dict]:
    """Events of the current epoch with `tick >= tick`, oldest first."""
    c = _c(conn)
    epoch, _ = cursor(c)
    rows = c.execute(
        "SELECT * FROM events WHERE stream_epoch = ? AND tick >= ? ORDER BY seq ASC", (epoch, tick)
    ).fetchall()
    return [_row(r) for r in rows]


def packets_by_kind(conn: sqlite3.Connection | None = None) -> dict[str, int]:
    """Packet counts per kind for the current epoch."""
    c = _c(conn)
    epoch, _ = cursor(c)
    rows = c.execute(
        "SELECT kind, COUNT(*) FROM stream_packets WHERE stream_epoch = ? GROUP BY kind ORDER BY kind",
        (epoch,),
    ).fetchall()
    return {r[0]: r[1] for r in rows}
