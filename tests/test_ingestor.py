"""Ground segment tests. No request leaves this machine: the match server is
replaced by a local `websockets` server plus an `httpx.MockTransport`."""

from __future__ import annotations

import asyncio
import copy
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import websockets

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ground_segment import config, db, status  # noqa: E402
from ground_segment.client import (  # noqa: E402
    ApiError,
    FlightStandTransportError,
    SpaceRaceClient,
)
from ground_segment.ingestor import Ingestor, import_jsonl  # noqa: E402

TOKEN = "sr-unit-test-token"

# The nine sample packets from the protocol doc (section 5), seq 4411..4419.
SAMPLES = [
    {"seq": 4411, "tick": 813, "kind": "action_receipt", "data": {
        "company_id": "co-a1b2c3", "ok": True,
        "summary": "Launched asm_starter_lifter_1 -> leo_return (azimuth 51.6 deg, transit tr-9f2a)",
        "created_id": "tr-9f2a", "tick": 813}},
    {"seq": 4412, "tick": 813, "kind": "command_queued", "data": {
        "command_id": "cmd-0041", "target_node": "shackleton_rim", "queued_tick": 813,
        "queued_for_pass_tick": 815, "execute_tick": 816}},
    {"seq": 4413, "tick": 813, "kind": "telemetry_pulse", "data": {
        "tick": 813, "cash": 3421850.5, "credit_debt": 0.0, "beamed_power_revenue_usd": 12480.0,
        "orbital_compute_revenue_usd": 0.0, "home_spaceport_id": "earth_kourou",
        "home_weather": {"spaceport_id": "earth_kourou", "wind_shear_ms": 11.4, "cloud_cover": 0.28,
                         "lightning_risk": 0.04, "clearance": "clear", "next_clear_eta_ticks": 0},
        "in_transit_count": 2, "command_queue_len": 1,
        "assemblies": [
            {"assembly_id": "asm-001", "label": "LEO-Shipyard-1", "node_id": "leo_return",
             "in_transit": False, "link_tier": "high_gain_pass", "health": 0.99, "battery_kwh": 420.5,
             "fuel_t": 18.25, "power_ratio": 1.0, "bus_temp_k": 294.3, "has_fault": False},
            {"assembly_id": "asm-002", "label": "Luna-Rig-1", "blueprint_id": "bp-rig",
             "node_id": "shackleton_rim", "in_transit": False, "link_tier": "low_rate_beacon",
             "alive": True, "health_bucket": "nominal", "power_ok": True, "fault_flag": False,
             "next_pass_tick": 815},
            {"assembly_id": "asm-003", "label": "Farside-Miner", "node_id": "farside_relay",
             "in_transit": False, "link_tier": "occluded_blackout", "status": "blackout",
             "next_pass_tick": 821}]}},
    {"seq": 4414, "tick": 813, "kind": "recon_geoscan", "data": {
        "body_id": "moon", "pass_bandwidth_kbps": 148200.0, "cells_count": 25,
        "cells": [{"body_id": "moon", "lat_deg": -89.4, "lon_deg": 122.0, "scanned_tick": 812,
                   "noise_sigma": 0.08,
                   "grades": {"water_ice": 0.062, "regolith": 0.91, "rare_earths": 0.004},
                   "terrain_slope_deg": 6.4, "boulder_hazard": 0.14, "horizon_sun_mask": 0.86,
                   "co2_atm_available": False}]}},
    {"seq": 4415, "tick": 813, "kind": "assay_discovery", "data": {
        "node_id": "shackleton_rim", "survey_level": 2, "direct_survey": True,
        "revealed_deposits": {"water_ice": 0.058, "regolith": 0.92},
        "discovered_quirk": "polar_perpetual_ridge"}},
    {"seq": 4416, "tick": 813, "kind": "flight_playback", "data": {
        "id": "flt-0089", "tick": 813, "company_id": "co-a1b2c3", "company_name": "Acme Aerospace",
        "assembly_id": "asm_starter_lifter_1", "assembly_label": "Starter Lifter Mk-I",
        "body_id": "earth", "from_node": "earth_kourou", "to_node": "leo_return", "phase": "ascent",
        "outcome": "success",
        "diagnostic": "Orbit achieved at T+476.5s: 162.4 x 224.8 km (Max-Q 31.2 kPa, peak 4.1g, Δv 9140 m/s)",
        "flight_time_s": 476.5, "peak_q_pa": 31200.0, "peak_mach": 24.3, "peak_g_load": 4.1,
        "peak_heat_wm2": 8400.0, "achieved_apoapsis_m": 224800.0, "achieved_periapsis_m": 162400.0,
        "booster_recovered": True, "booster_touchdown_ms": 1.9, "booster_pad_error_m": 820.0,
        "delta_v_expended_ms": 9140.0, "propellant_used_t": 491.2, "propellant_remaining_t": 28.8,
        "events": ["T+148.0s Stage 1 separation...", "T+476.5s SECO — Stable orbit achieved!"],
        "telemetry": [{"t": 0.0, "alt_m": 0.0}, {"t": 0.5, "alt_m": 1.2}],
        "booster_telemetry": [{"t": 148.0, "alt_m": 61000.0}]}},
    {"seq": 4417, "tick": 813, "kind": "order_fill", "data": {
        "id": "trd-1024", "tick": 813, "node_id": "llo_depot", "commodity": "lox",
        "buyer_id": "co-a1b2c3", "seller_id": "co-z9y8x7", "price": 1280.0, "quantity": 12.5}},
    {"seq": 4418, "tick": 813, "kind": "event", "data": {
        "tick": 813, "company_id": "co-a1b2c3", "severity": "warning", "category": "thermal_runaway",
        "message": "Assembly asm-004 at leo_return exceeded 395 K (402.1 K); hull damaged."}},
    {"seq": 4419, "tick": 813, "kind": "dm_received", "data": {
        "id": "msg-512", "tick": 813, "sender_id": "co-z9y8x7", "recipient_id": "co-a1b2c3",
        "topic": "llo_lox_supply",
        "body": "Offering 40t LOX at llo_depot for $1,150/t on bilateral contract."}},
]
KIND_TABLE = {
    "telemetry_pulse": "telemetry", "action_receipt": "action_receipts",
    "command_queued": "command_queue", "recon_geoscan": "geoscan_cells",
    "assay_discovery": "assays", "flight_playback": "flight_logs", "order_fill": "order_fills",
    "event": "events", "dm_received": "dms",
}
ALL_TABLES = ["stream_packets", *KIND_TABLE.values()]


def samples():
    return copy.deepcopy(SAMPLES)


def count(conn, table):
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "gs.db")
    yield c
    c.close()


# --------------------------------------------------------------------------- mock match server

class MockApi:
    """HTTP side of the match server: ws-ticket + cursor-paged stream."""

    def __init__(self, packets=None, epoch=0, page_cap=1000, min_available=None):
        self.packets = packets if packets is not None else samples()
        self.epoch = epoch
        self.page_cap = page_cap
        self.min_available = min_available
        self.tickets = 0
        self.stream_calls = []  # after_seq of each page request
        self.auth_headers = []

    def meta(self, after=0):
        seqs = [p["seq"] for p in self.packets]
        min_avail = self.min_available if self.min_available is not None else (min(seqs) if seqs else 1)
        return {
            "company_id": "co-a1b2c3", "current_tick": 813, "stream_epoch": self.epoch,
            "retention_window_ticks": 32, "min_available_seq": min_avail,
            "latest_seq": max(seqs) if seqs else 0,
            "buffer_evicted_before_seq": min_avail if after < min_avail - 1 else None,
            "buffer_evicted_before_tick": 800 if after < min_avail - 1 else None,
        }

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.auth_headers.append(request.headers.get("authorization"))
        if request.method == "POST" and request.url.path == "/v1/company/ws-ticket":
            self.tickets += 1
            return httpx.Response(200, json={"ok": True, "ticket": f"wst-secret-{self.tickets}",
                                             "expires_in_seconds": 60, "scope": "team:co-a1b2c3"})
        if request.method == "GET" and request.url.path == "/v1/company/stream":
            after = int(request.url.params.get("after_seq", 0))
            limit = min(int(request.url.params.get("limit", 200)), self.page_cap)
            self.stream_calls.append(after)
            rest = [p for p in self.packets if p["seq"] > after]
            page = dict(self.meta(after), has_more=len(rest) > limit, packets=rest[:limit])
            return httpx.Response(200, json=page)
        return httpx.Response(404, json={"error": "not_found", "path": request.url.path})

    def transport(self):
        return httpx.MockTransport(self.handler)


class Logs:
    def __init__(self):
        self.lines = []

    def __call__(self, event, **fields):
        self.lines.append({"event": event, **fields})

    def events(self, name):
        return [l for l in self.lines if l["event"] == name]

    def text(self):
        return json.dumps(self.lines, default=str)


def make_ingestor(conn, api, **kw):
    logs = Logs()
    kw.setdefault("ws_url", "ws://127.0.0.1:9")

    async def no_sleep(_delay):
        await asyncio.sleep(0)

    kw.setdefault("sleep", no_sleep)
    ing = Ingestor(conn, api_url="http://mock.test", token=TOKEN, transport=api.transport(), log=logs, **kw)
    return ing, logs


def run(coro):
    return asyncio.run(coro)


# --------------------------------------------------------------------------- store

def test_double_insert_is_idempotent(conn):
    first = [db.persist_packet(conn, 0, p) for p in samples()]
    before = {t: count(conn, t) for t in ALL_TABLES}
    second = [db.persist_packet(conn, 0, p) for p in samples()]
    assert all(first) and not any(second)
    assert {t: count(conn, t) for t in ALL_TABLES} == before
    assert before["stream_packets"] == 9
    assert db.cursor(conn) == (0, 4419)
    # same seq under another epoch is a different packet
    assert db.persist_packet(conn, 1, samples()[0], advance_cursor=False) is True
    assert count(conn, "stream_packets") == 10


@pytest.mark.parametrize("pkt", SAMPLES, ids=[p["kind"] for p in SAMPLES])
def test_each_kind_lands_in_its_table(conn, pkt):
    assert db.persist_packet(conn, 0, copy.deepcopy(pkt)) is True
    raw = conn.execute("SELECT kind, tick, payload_json FROM stream_packets WHERE seq = ?", (pkt["seq"],)).fetchone()
    assert raw["kind"] == pkt["kind"] and raw["tick"] == 813
    assert json.loads(raw["payload_json"]) == pkt["data"]
    for kind, table in KIND_TABLE.items():
        assert count(conn, table) == (1 if kind == pkt["kind"] else 0), table


def test_convenience_columns_and_query_helpers(conn):
    for p in samples():
        db.persist_packet(conn, 0, p)

    t = db.latest_telemetry(conn)
    assert (t["tick"], t["cash"], t["credit_debt"]) == (813, 3421850.5, 0.0)
    assert (t["weather_clearance"], t["wind_shear_ms"]) == ("clear", 11.4)
    assert (t["in_transit_count"], t["command_queue_len"], t["assembly_count"]) == (2, 1, 3)
    assert t["data"]["assemblies"][1]["assembly_id"] == "asm-002"

    receipts = db.receipts_since(813, conn)
    assert len(receipts) == 1 and receipts[0]["ok"] is True and receipts[0]["created_id"] == "tr-9f2a"
    assert db.receipts_since(814, conn) == []
    assert db.receipt_for("tr-9f2a", conn=conn)["seq"] == 4411
    assert db.receipt_for("Launched asm_starter_lifter_1", conn=conn)["created_id"] == "tr-9f2a"
    assert db.receipt_for("no-such-thing", conn=conn) is None
    assert db.receipt_for("tr-9f2a", since_tick=900, conn=conn) is None

    f = db.latest_flight("asm_starter_lifter_1", conn)
    assert (f["flight_id"], f["phase"], f["outcome"]) == ("flt-0089", "ascent", "success")
    assert (f["achieved_apoapsis_m"], f["achieved_periapsis_m"]) == (224800.0, 162400.0)
    assert len(f["data"]["telemetry"]) == 2 and f["data"]["booster_telemetry"]
    assert db.latest_flight(conn=conn)["flight_id"] == "flt-0089"
    assert db.latest_flight("asm-nope", conn) is None

    ev = conn.execute("SELECT severity, category FROM events").fetchone()
    assert tuple(ev) == ("warning", "thermal_runaway")
    assert db.cursor(conn) == (0, 4419)


def test_deferred_receipt_keeps_command_id(conn):
    pkt = samples()[0]
    pkt["data"].update(ok=True, command_id="cmd-0041", target_node="shackleton_rim",
                       queued_for_pass_tick=815, execute_tick=816, created_id=None)
    db.persist_packet(conn, 0, pkt)
    r = db.receipt_for("cmd-0041", conn=conn)
    assert r["command_id"] == "cmd-0041" and r["execute_tick"] == 816


def test_packet_with_unexpected_shape_is_still_stored(conn):
    odd = {"seq": 7, "tick": 2, "kind": "telemetry_pulse", "data": {"home_weather": "storm", "assemblies": 5}}
    assert db.persist_packet(conn, 0, odd) is True
    assert db.persist_packet(conn, 0, {"seq": 8, "kind": "brand_new_kind", "data": [1, 2]}) is True
    assert db.persist_packet(conn, 0, {"seq": 9, "tick": 3, "kind": "recon_geoscan", "data": {"cells": [{}]}}) is True
    assert count(conn, "stream_packets") == 3
    with pytest.raises(ValueError):
        db.persist_packet(conn, 0, {"tick": 1, "kind": "event", "data": {}})


# --------------------------------------------------------------------------- ingestor rules

def test_epoch_reset_on_hello_resets_cursor_and_backfills(conn):
    for p in samples():
        db.persist_packet(conn, 0, p)
    new_epoch_packets = [
        {"seq": 1, "tick": 1, "kind": "telemetry_pulse", "data": {"tick": 1, "cash": 5_000_000.0}},
        {"seq": 2, "tick": 1, "kind": "event", "data": {"tick": 1, "severity": "info", "category": "boot", "message": "x"}},
    ]
    api = MockApi(packets=new_epoch_packets, epoch=1)
    ing, logs = make_ingestor(conn, api)
    assert (ing.epoch, ing.last_seq) == (0, 4419)

    hello = {"kind": "hello", "company_id": "co-a1b2c3", "current_tick": 1, "stream_epoch": 1,
             "latest_seq": 2, "min_available_seq": 1, "retention_window_ticks": 32,
             "buffer_evicted_before_seq": None, "buffer_evicted_before_tick": None}
    run(ing.handle_frame(json.dumps(hello)))

    assert api.stream_calls[0] == 0  # backfill restarted from after_seq=0
    assert db.cursor(conn) == (1, 2) and (ing.epoch, ing.last_seq) == (1, 2)
    assert conn.execute("SELECT COUNT(*) FROM stream_packets WHERE stream_epoch = 0").fetchone()[0] == 9
    assert conn.execute("SELECT COUNT(*) FROM stream_packets WHERE stream_epoch = 1").fetchone()[0] == 2
    assert db.latest_telemetry(conn)["cash"] == 5_000_000.0  # helpers follow the new epoch
    assert len(logs.events("epoch_reset")) == 1
    assert conn.execute("SELECT COUNT(*) FROM stream_gaps WHERE kind = 'epoch_reset'").fetchone()[0] == 1


def test_latest_seq_below_cursor_resets_even_without_epoch_field(conn):
    for p in samples():
        db.persist_packet(conn, 0, p)
    restarted = [{"seq": 1, "tick": 1, "kind": "telemetry_pulse", "data": {"tick": 1, "cash": 1.0}}]
    api = MockApi(packets=restarted, epoch=None)  # live server reports stream_epoch: null
    ing, logs = make_ingestor(conn, api)

    hello = {"kind": "hello", "latest_seq": 1, "min_available_seq": 1, "buffer_evicted_before_seq": None}
    run(ing.handle_frame(json.dumps(hello)))

    assert db.cursor(conn) == (0, 1)
    # the old run was moved aside so the new seq 1 could not collide with it
    assert conn.execute("SELECT COUNT(*) FROM stream_packets WHERE stream_epoch = -1").fetchone()[0] == 9
    assert conn.execute("SELECT COUNT(*) FROM telemetry WHERE stream_epoch = -1").fetchone()[0] == 1
    assert conn.execute("SELECT seq FROM stream_packets WHERE stream_epoch = 0").fetchall()[0][0] == 1
    assert logs.events("epoch_reset")[0]["archived_old_rows_as_epoch"] == -1


def test_null_epoch_is_not_a_reset(conn):
    api = MockApi(epoch=None)
    ing, logs = make_ingestor(conn, api)
    run(ing.backfill("test"))
    run(ing.backfill("test"))
    assert db.cursor(conn) == (0, 4419) and logs.events("epoch_reset") == []


def test_hello_eviction_gap_is_logged(conn):
    db.persist_packet(conn, 0, {"seq": 100, "tick": 700, "kind": "event", "data": {}})
    api = MockApi()
    ing, logs = make_ingestor(conn, api)
    hello = {"kind": "hello", "stream_epoch": 0, "latest_seq": 4419, "min_available_seq": 4411,
             "buffer_evicted_before_seq": 4411, "buffer_evicted_before_tick": 812}
    run(ing.handle_frame(json.dumps(hello)))
    gap = logs.events("gap")[0]
    assert (gap["lost_from_seq"], gap["lost_to_seq"], gap["missing"]) == (101, 4410, 4310)
    row = conn.execute("SELECT from_seq, to_seq FROM stream_gaps WHERE kind = 'evicted'").fetchone()
    assert tuple(row) == (101, 4410)
    assert logs.events("epoch_reset") == []


def test_stream_lagged_backfills_while_has_more(conn):
    api = MockApi(page_cap=2)  # 9 packets, 2 per page -> 5 pages
    ing, logs = make_ingestor(conn, api)
    db.persist_packet(conn, 0, samples()[0])
    ing.epoch, ing.last_seq = db.cursor(conn)

    lagged = {"kind": "stream_lagged", "skipped": 42, "latest_seq": 4419, "min_available_seq": 4411,
              "hint": "Consumer lagged; poll GET /v1/company/stream?after_seq=N within 32 ticks to recover."}
    run(ing.handle_frame(json.dumps(lagged)))

    assert api.stream_calls == [4411, 4413, 4415, 4417]
    assert count(conn, "stream_packets") == 9 and db.cursor(conn) == (0, 4419)
    done = logs.events("backfill_done")[0]
    assert (done["packets"], done["pages"]) == (8, 4)


def test_seq_jump_on_socket_triggers_backfill(conn):
    api = MockApi()
    ing, logs = make_ingestor(conn, api)
    run(ing.handle_frame(json.dumps(dict(api.meta(4410), kind="hello"))))
    run(ing.handle_frame(json.dumps(samples()[0])))          # 4411 = min_available: no jump
    assert logs.events("seq_jump") == []
    run(ing.handle_frame(json.dumps(samples()[5])))          # 4416 arrives, 4412..4415 skipped
    assert [l["got"] for l in logs.events("seq_jump")] == [4416]
    assert count(conn, "stream_packets") == 9                # backfill fetched everything retained
    assert db.cursor(conn) == (0, 4419)


def test_malformed_frames_never_crash(conn):
    api = MockApi()
    ing, logs = make_ingestor(conn, api)
    frames = ["not json at all", "[1, 2, 3]", "null", '{"kind": "mystery"}', b"\xff\xfe\x00",
              '{"seq": "abc", "kind": "event", "data": {}}', '{"seq": 5}', "{\"kind\": \"hello\"}",
              json.dumps(samples()[0])]
    for frame in frames:
        run(ing.handle_frame(frame))
    kinds = [r[0] for r in conn.execute("SELECT kind FROM stream_packets ORDER BY seq").fetchall()]
    assert "action_receipt" in kinds
    assert len(logs.events("bad_frame")) == 6
    assert count(conn, "bad_frames") == 6


# --------------------------------------------------------------------------- end to end over a real socket

def test_websocket_end_to_end_reconnects_with_fresh_ticket_and_cursor(conn):
    api = MockApi()
    seen = []  # (ticket, after_seq) per connection

    async def scenario():
        ing, logs = make_ingestor(conn, api)

        def stop_on_last(event, **fields):
            logs(event, **fields)
            if event == "packet" and fields.get("seq") == 4419:
                ing.stop.set()

        ing.log = stop_on_last

        async def serve(ws):
            query = parse_qs(urlparse(ws.request.path).query)
            after = int(query["after_seq"][0])
            seen.append((query["ticket"][0], after))
            await ws.send(json.dumps(dict(api.meta(after), kind="hello", home_spaceport_id="earth_kourou")))
            replay = [p for p in api.packets if p["seq"] > after]
            if len(seen) == 1:
                for p in replay[:5]:
                    await ws.send(json.dumps(p))
                await ws.send("garbage frame {{{")
                await ws.close()            # drop the socket mid-stream
            else:
                for p in replay:
                    await ws.send(json.dumps(p))
                await ws.wait_closed()

        async with websockets.serve(serve, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            ing.ws_base = f"ws://127.0.0.1:{port}"
            await asyncio.wait_for(ing.run(), timeout=20)
        return ing, logs

    ing, logs = run(scenario())

    assert seen == [("wst-secret-1", 0), ("wst-secret-2", 4415)]   # fresh ticket, resumed at cursor
    assert api.tickets == 2
    assert count(conn, "stream_packets") == 9
    for table in KIND_TABLE.values():
        assert count(conn, table) == 1, table
    assert db.cursor(conn) == (0, 4419)
    assert len(logs.events("bad_frame")) == 1
    packet_lines = logs.events("packet")
    assert {(l["kind"], l["seq"], l["tick"]) for l in packet_lines} == {(p["kind"], p["seq"], 813) for p in SAMPLES}
    assert logs.events("gap")[0]["lost_to_seq"] == 4410       # history before our first connect
    text = logs.text()
    assert "wst-secret" not in text and TOKEN not in text      # no ticket or token in logs
    assert set(api.auth_headers) == {f"Bearer {TOKEN}"}


def test_falls_back_to_polling_when_websocket_keeps_failing(conn):
    api = MockApi()
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    dead_port = sock.getsockname()[1]
    sock.close()
    delays = []

    async def scenario():
        ing, logs = make_ingestor(conn, api, ws_url=f"ws://127.0.0.1:{dead_port}",
                                  ws_failures_before_poll=3, poll_interval=2.0)

        async def sleep(delay):
            delays.append(delay)
            if delay == 2.0:        # first sleep between polls: one poll has completed
                ing.stop.set()
            await asyncio.sleep(0)

        ing._sleep = sleep
        await asyncio.wait_for(ing.run(), timeout=30)
        return ing, logs

    ing, logs = run(scenario())
    assert delays == [0.5, 1.0, 2.0]                            # backoff, then poll cadence
    assert len(logs.events("ws_error")) == 3 and api.tickets == 3
    assert logs.events("poll_fallback_start")
    assert count(conn, "stream_packets") == 9 and db.cursor(conn) == (0, 4419)
    assert {l["source"] for l in logs.events("packet")} == {"http"}


def test_backoff_is_capped_at_five_seconds(conn):
    api = MockApi()
    api.handler = lambda request: httpx.Response(503, json={"error": "down"})
    delays = []

    async def scenario():
        ing, logs = make_ingestor(conn, api, ws_failures_before_poll=10**6)

        async def sleep(delay):
            delays.append(delay)
            if len(delays) == 7:
                ing.stop.set()
            await asyncio.sleep(0)

        ing._sleep = sleep
        await asyncio.wait_for(ing.run(), timeout=10)

    run(scenario())
    assert delays == [0.5, 1.0, 2.0, 4.0, 5.0, 5.0, 5.0]


def test_import_jsonl_is_idempotent(conn, tmp_path):
    path = tmp_path / "bootstrap.jsonl"
    lines = [json.dumps({"epoch": None, **p}) for p in samples()[:3]]
    lines += [json.dumps({"epoch": 0, **samples()[3]}), "", "{broken", json.dumps([1])]
    path.write_text("\n".join(lines) + "\n")
    logs = Logs()
    first = import_jsonl(conn, path, log=logs)
    second = import_jsonl(conn, path, log=logs)
    assert (first["inserted"], first["duplicates"], first["bad"]) == (4, 0, 2)
    assert (second["inserted"], second["duplicates"]) == (0, 4)
    assert count(conn, "stream_packets") == 4 and count(conn, "telemetry") == 1
    assert db.cursor(conn) == (0, 0)   # the live ingestor still replays from the server


def test_first_hello_adopts_epoch_and_relabels_imported_rows(conn, tmp_path):
    path = tmp_path / "bootstrap.jsonl"
    path.write_text("\n".join(json.dumps({"epoch": None, **p}) for p in samples()[:4]) + "\n")
    import_jsonl(conn, path, log=Logs())
    api = MockApi(epoch=9)
    ing, logs = make_ingestor(conn, api)
    run(ing.handle_frame(json.dumps(dict(api.meta(0), kind="hello"))))
    assert logs.events("epoch_reset") == [] and api.stream_calls == []
    assert logs.events("epoch_adopted")[0]["imported_rows_relabelled"] == 4
    assert db.cursor(conn) == (9, 0)
    for p in samples():                       # live replay: first four are duplicates now
        run(ing.handle_frame(json.dumps(p)))
    assert count(conn, "stream_packets") == 9 and db.cursor(conn) == (9, 4419)
    assert conn.execute("SELECT COUNT(*) FROM stream_packets WHERE stream_epoch != 9").fetchone()[0] == 0
    assert sum(l["duplicate"] for l in logs.events("packet")) == 4
    gap = logs.events("gap")[0]
    assert gap["before_first_connect"] is True
    again = import_jsonl(conn, path, log=Logs())   # later import lands in the live epoch
    assert (again["inserted"], again["duplicates"]) == (0, 4)
    # HTTP pages carry no stream_epoch on the live server: that must not undo the adoption
    api.epoch = None
    run(ing.backfill("test"))
    assert db.cursor(conn) == (9, 4419) and logs.events("epoch_reset") == []


# --------------------------------------------------------------------------- client

def make_client(handler, tmp_path=None):
    sleeps = []
    client = SpaceRaceClient(
        base_url="http://mock.test", token=TOKEN, transport=httpx.MockTransport(handler),
        sleep=sleeps.append, catalog_path=(tmp_path / "catalog.json") if tmp_path else None,
    )
    return client, sleeps


def test_submit_actions_refuses_without_idempotency_key():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"ok": True, "queued": 1, "deduplicated": False})

    client, _ = make_client(handler)
    actions = [{"kind": "set_peering_policy", "max_auto_relay_fee": 500}]
    with pytest.raises(TypeError):
        client.submit_actions(actions)  # type: ignore[call-arg]
    for bad in ("", "   ", None, 123):
        with pytest.raises(ValueError):
            client.submit_actions(actions, bad)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        client.submit_actions([], "key-1")
    assert calls == []


def test_submit_actions_retries_safely_and_returns_parsed_result():
    attempts = []

    def handler(request):
        attempts.append(json.loads(request.content))
        n = len(attempts)
        if n == 1:
            return httpx.Response(503, json={"error": "busy"})
        if n == 2:
            raise httpx.ConnectError("connection reset", request=request)
        if n == 3:
            return httpx.Response(429, headers={"Retry-After": "1"}, json={"error": "rate_limited"})
        return httpx.Response(200, json={"ok": True, "company_id": "co-a1b2c3", "queued": 0, "deduplicated": True})

    client, sleeps = make_client(handler)
    out = client.submit_actions([{"kind": "noop"}], "mission-1:fuel:813")
    assert out == {"ok": True, "company_id": "co-a1b2c3", "queued": 0, "deduplicated": True}
    assert sleeps == [0.35, 0.8, 1.6]
    assert len(attempts) == 4 and all(a["idempotency_key"] == "mission-1:fuel:813" for a in attempts)


def test_submit_actions_does_not_retry_a_400_and_gives_up_after_three_retries():
    calls = []

    def bad_request(request):
        calls.append(1)
        return httpx.Response(400, json={"error": "unknown field"})

    client, sleeps = make_client(bad_request)
    with pytest.raises(ApiError) as err:
        client.submit_actions([{"kind": "noop"}], "k")
    assert err.value.status_code == 400 and len(calls) == 1 and sleeps == []

    calls.clear()

    def always_down(request):
        calls.append(1)
        return httpx.Response(502)

    client, sleeps = make_client(always_down)
    with pytest.raises(ApiError):
        client.submit_actions([{"kind": "noop"}], "k")
    assert len(calls) == 4 and sleeps == [0.35, 0.8, 1.6]


def test_flight_stand_never_retries():
    calls = []

    def reset(request):
        calls.append(request.url.path)
        raise httpx.ReadError("connection reset by peer", request=request)

    client, sleeps = make_client(reset)
    with pytest.raises(FlightStandTransportError):
        client.flight_stand({"blueprint_id": "bp-1", "phase": "ascent", "script": "def step(telem, mem):\n    return {}"})
    assert calls == ["/v1/company/test-stand/flight"] and sleeps == []

    for code in (429, 502, 503, 504):
        calls.clear()

        def failing(request, code=code):
            calls.append(request.url.path)
            return httpx.Response(code, json={"error": "x"})

        client, sleeps = make_client(failing)
        with pytest.raises(ApiError) as err:
            client.flight_stand({"blueprint_id": "bp-1", "phase": "ascent"})
        assert err.value.status_code == code and len(calls) == 1 and sleeps == []

    def timeout(request):
        calls.append("t")
        raise httpx.ReadTimeout("timed out", request=request)

    calls.clear()
    client, _ = make_client(timeout)
    with pytest.raises(FlightStandTransportError):
        client.flight_stand({"blueprint_id": "bp-1", "phase": "ascent"})
    assert calls == ["t"]


def test_client_headers_reads_and_catalog_cache(tmp_path):
    seen = []

    def handler(request):
        seen.append(request)
        path = request.url.path
        if path == "/v1/company/whoami":
            return httpx.Response(200, json={"company_id": "co-a1b2c3", "tick": 813})
        if path == "/v1/health":
            return httpx.Response(200, json={"status": "ok", "tick": 813})
        if path == "/v1/catalog":
            return httpx.Response(200, json={"modules": [1, 2, 3]})
        if path == "/v1/company/stream":
            return httpx.Response(200, json={"packets": [], "has_more": False, "latest_seq": 0})
        return httpx.Response(404)

    client, _ = make_client(handler, tmp_path)
    assert client.whoami()["company_id"] == "co-a1b2c3"
    assert client.health()["status"] == "ok"
    assert client.stream_page(after_seq=7, limit=5000)["has_more"] is False
    assert client.catalog() == {"modules": [1, 2, 3]} and client.catalog() == {"modules": [1, 2, 3]}
    assert (tmp_path / "catalog.json").exists()
    assert [r.url.path for r in seen].count("/v1/catalog") == 1   # second call came from disk

    head = seen[0].headers
    assert head["authorization"] == f"Bearer {TOKEN}"
    assert head["accept-encoding"] == "gzip" and head["x-spacerace-source"] == "daemon"
    stream = [r for r in seen if r.url.path == "/v1/company/stream"][0]
    assert dict(stream.url.params) == {"after_seq": "7", "limit": "1000"}
    assert TOKEN not in repr(client)
    assert not hasattr(client, "state") and not hasattr(client, "telemetry")


def test_authenticated_calls_need_a_token(monkeypatch):
    monkeypatch.setenv("SPACERACE_API_TOKEN", "")
    client = SpaceRaceClient(base_url="http://mock.test", token="",
                             transport=httpx.MockTransport(lambda r: httpx.Response(200, json={})))
    with pytest.raises(config.ConfigError):
        client.whoami()
    with pytest.raises(config.ConfigError):
        client.submit_actions([{"kind": "noop"}], "k")
    assert client.health() == {}


# --------------------------------------------------------------------------- config / CLI / status

def test_require_token_and_scrub(monkeypatch):
    monkeypatch.setenv("SPACERACE_API_TOKEN", "")
    with pytest.raises(config.ConfigError, match="SPACERACE_API_TOKEN is empty"):
        config.require_token()
    monkeypatch.setenv("SPACERACE_API_TOKEN", "sr-abc123")
    assert config.require_token() == "sr-abc123"
    dirty = "GET wss://h/ws/company/stream?ticket=wst-9f8e7d&after_seq=4 failed, Bearer sr-abc123"
    clean = config.scrub(dirty)
    assert "wst-9f8e7d" not in clean and "sr-abc123" not in clean and "after_seq=4" in clean


def test_ingestor_cli_fails_fast_with_empty_token(tmp_path):
    env = dict(os.environ, SPACERACE_API_TOKEN="", GROUND_SEGMENT_DB=str(tmp_path / "x.db"))
    proc = subprocess.run([sys.executable, "-m", "ground_segment.ingestor"], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=30)
    assert proc.returncode == 2
    assert "SPACERACE_API_TOKEN is empty" in proc.stderr
    assert "Traceback" not in proc.stderr and proc.stdout == ""
    assert not (tmp_path / "x.db").exists()


def test_status_payload_and_http_endpoint(conn, tmp_path):
    path = tmp_path / "gs.db"
    assert status.build_status(tmp_path / "missing.db")["healthy"] is False

    for p in samples():
        db.persist_packet(conn, 0, p)
    s = status.build_status(path)
    assert set(s) >= {"healthy", "stream_epoch", "last_seq", "last_tick", "seconds_since_last_packet",
                      "packets_by_kind", "cash", "last_receipt", "last_flight_outcome"}
    assert s["healthy"] is True and s["seconds_since_last_packet"] < 15
    assert (s["stream_epoch"], s["last_seq"], s["last_tick"], s["cash"]) == (0, 4419, 813, 3421850.5)
    assert s["packets_by_kind"] == {p["kind"]: 1 for p in SAMPLES}
    assert s["last_receipt"]["created_id"] == "tr-9f2a" and s["last_receipt"]["ok"] is True
    assert s["last_flight_outcome"] == "success"

    stale = status.build_status(path, now=time.time() + 16)
    assert stale["healthy"] is False and stale["seconds_since_last_packet"] >= 15

    server = status.make_server(path, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/status", timeout=5) as resp:
            body = json.loads(resp.read())
            assert resp.status == 200 and resp.headers["Content-Type"] == "application/json"
        assert body["last_seq"] == 4419 and body["healthy"] is True
        with pytest.raises(urllib.error.HTTPError) as err:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/nope", timeout=5)
        assert err.value.code == 404
    finally:
        server.shutdown()
        server.server_close()
