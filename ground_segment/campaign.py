"""Launch campaign runner: one campaign = build -> gate -> launch -> deploy.

Each campaign is a small state machine persisted in SQLite, advanced only by
receipts and events the ingestor has saved from the server stream. Every
action batch carries an idempotency key derived from (campaign id, step), so
a restart resumes at the right step and never buys or launches twice.

    python -m ground_segment.campaign c3 c4 c5
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import sys
import time

from . import db
from .client import SpaceRaceClient

ROOT = pathlib.Path(__file__).resolve().parent.parent
ASCENT = ROOT / "flight_sw" / "ascent_v1.py"
QUALIFIED = ROOT / "data" / "qualified.json"

ROCKET_BP = "bp_starter_lifter_mk1"
KIT_BP = "beam_sat_mk1"
DEST = "leo_freeflyer"
AZIMUTH = 61.6
FDIR = "site_fdir_v2"
ASCENT_PROGRAM = "ascent_v1"
EST_COST = 525_000.0
FUEL_BUY = {"lox": 414.1, "lch4": 90.25, "lh2": 15.75}
FUEL_LOAD = {"lox_tonnes": 414.07, "lch4_tonnes": 90.2, "lh2_tonnes": 15.73}


def log(event: str, **kw) -> None:
    print(json.dumps({"ts": time.strftime("%H:%M:%S"), "event": event, **kw}), flush=True)


def _conn():
    conn = db.connect()
    conn.execute(
        """CREATE TABLE IF NOT EXISTS campaigns (
            id TEXT PRIMARY KEY, state TEXT NOT NULL, kit_id TEXT, rocket_id TEXT,
            station_id TEXT, step_tick INTEGER, detail TEXT,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP)"""
    )
    conn.commit()
    return conn


def _get(conn, cid):
    row = conn.execute(
        "SELECT id, state, kit_id, rocket_id, station_id, step_tick, detail FROM campaigns WHERE id=?", (cid,)
    ).fetchone()
    if row is None:
        conn.execute("INSERT INTO campaigns (id, state) VALUES (?, 'PLANNED')", (cid,))
        conn.commit()
        return {"id": cid, "state": "PLANNED", "kit_id": None, "rocket_id": None, "station_id": None,
                "step_tick": None, "detail": None}
    return dict(zip(("id", "state", "kit_id", "rocket_id", "station_id", "step_tick", "detail"), row))


def _set(conn, c, **kw):
    c.update(kw)
    conn.execute(
        "UPDATE campaigns SET state=?, kit_id=?, rocket_id=?, station_id=?, step_tick=?, detail=?, "
        "updated_at=CURRENT_TIMESTAMP WHERE id=?",
        (c["state"], c["kit_id"], c["rocket_id"], c["station_id"], c["step_tick"], c["detail"], c["id"]),
    )
    conn.commit()
    log("state", campaign=c["id"], state=c["state"], kit=c["kit_id"], rocket=c["rocket_id"],
        station=c["station_id"], detail=c["detail"])


def _tick() -> int:
    t = db.latest_telemetry()
    return int(t["tick"]) if t else 0


def _wait_receipts(since_tick: int, needles: list[str], timeout: float = 60.0):
    """Wait until a receipt containing each needle has arrived. Returns {needle: receipt}."""
    end = time.time() + timeout
    found: dict[str, dict] = {}
    while time.time() < end:
        for r in db.receipts_since(since_tick):
            s = str(r.get("summary") or "")
            for n in needles:
                if n not in found and n in s:
                    found[n] = r
        if len(found) == len(needles):
            return found
        time.sleep(1.2)
    return found


def launch_gate(cash_floor: float = 0.0) -> tuple[bool, str]:
    """The one rule the runner may not break before a launch."""
    if not QUALIFIED.exists():
        return False, "no qualified flight script on record"
    q = json.loads(QUALIFIED.read_text())
    if hashlib.sha256(ASCENT.read_bytes()).hexdigest() != q.get("sha256"):
        return False, "flight script differs from the one that passed the stand"
    t = db.latest_telemetry()
    if not t:
        return False, "no telemetry"
    data = t.get("data") or {}
    wx = data.get("home_weather") or {}
    if wx.get("clearance") != "clear":
        return False, f"weather {wx.get('clearance')}"
    if (data.get("cash") or 0.0) < cash_floor:
        return False, "cash below reserve"
    return True, "ok"


def run(cid: str, client: SpaceRaceClient, reserve: float) -> bool:
    conn = _conn()
    c = _get(conn, cid)
    kit_label, rocket_label = f"beam_{cid}", f"lifter_{cid}"

    if c["state"] == "PLANNED":
        cash = ((db.latest_telemetry() or {}).get("data") or {}).get("cash") or 0.0
        if cash - EST_COST < reserve:
            _set(conn, c, state="SKIPPED", detail=f"cash {cash:.0f} would fall below reserve {reserve:.0f}")
            return False
        t0 = _tick()
        acts = [
            {"kind": "build_assembly", "blueprint_id": KIT_BP, "node_id": "earth", "packed": True, "label": kit_label},
            {"kind": "build_assembly", "blueprint_id": ROCKET_BP, "node_id": "earth", "label": rocket_label},
        ]
        acts += [{"kind": "spot_trade", "node_id": "earth", "commodity": k, "delta_tonnes": v} for k, v in FUEL_BUY.items()]
        acts += [
            {"kind": "refuel_assembly", "assembly_id": rocket_label, **FUEL_LOAD},
            {"kind": "bind_flight_software", "assembly_id": rocket_label, "phase": "ascent", "program_id": ASCENT_PROGRAM},
        ]
        client.submit_actions(acts, idempotency_key=f"{cid}-build")
        got = _wait_receipts(t0, [f"'{kit_label}'", f"'{rocket_label}'", "refueled", "bound Ascent"])
        bad = [n for n, r in got.items() if not r.get("ok")]
        if len(got) < 4 or bad:
            _set(conn, c, state="FAILED", step_tick=t0,
                 detail="build: " + "; ".join(str(r.get("summary"))[:160] for r in got.values() if not r.get("ok")) or "missing receipts")
            return False
        _set(conn, c, state="BUILT", step_tick=t0, kit_id=got[f"'{kit_label}'"].get("created_id"),
             rocket_id=got[f"'{rocket_label}'"].get("created_id"))

    if c["state"] == "BUILT":
        for _ in range(240):
            ok, why = launch_gate(cash_floor=0.0)
            if ok:
                break
            log("gate_hold", campaign=cid, reason=why)
            time.sleep(5)
        else:
            _set(conn, c, state="HELD", detail=why)
            return False
        t0 = _tick()
        client.submit_actions(
            [{"kind": "launch_transit", "assembly_id": c["rocket_id"], "destination_node": DEST,
              "launch_azimuth_deg": AZIMUTH, "kits": [c["kit_id"]]}],
            idempotency_key=f"{cid}-launch",
        )
        got = _wait_receipts(t0, ["flt-"], timeout=90)
        r = got.get("flt-")
        if not r or not r.get("ok"):
            _set(conn, c, state="FAILED", step_tick=t0, detail="launch: " + str((r or {}).get("summary"))[:300])
            return False
        _set(conn, c, state="LAUNCHED", step_tick=t0, detail=str(r.get("summary"))[:160])

    if c["state"] == "LAUNCHED":
        end = time.time() + 180
        arrived = False
        while time.time() < end and not arrived:
            for e in db.events_since(c["step_tick"] or 0):
                if c["rocket_id"] in str(e) and "arrived" in str(e):
                    arrived = True
            if not arrived:
                time.sleep(1.5)
        if not arrived:
            _set(conn, c, state="HELD", detail="no arrival event yet")
            return False
        _set(conn, c, state="ARRIVED")

    if c["state"] == "ARRIVED":
        t0 = _tick()
        client.submit_actions(
            [{"kind": "deploy_kit", "kit_id": c["kit_id"], "label": kit_label},
             {"kind": "bind_site_autonomy", "assembly_id": kit_label, "program_id": FDIR},
             # A spent upper stage left in orbit decays into a wreck and sheds debris: scrap it at once.
             {"kind": "scrap_assembly", "assembly_id": c["rocket_id"]}],
            idempotency_key=f"{cid}-deploy",
        )
        got = _wait_receipts(t0, [f"deployed kit {c['kit_id']}", "bound Edge Site Autonomy"])
        r = got.get(f"deployed kit {c['kit_id']}")
        if not r or not r.get("ok") or len(got) < 2:
            _set(conn, c, state="FAILED", step_tick=t0, detail="deploy: " + str((r or {}).get("summary"))[:300])
            return False
        m = re.search(r"\((asm-\d+)\)", str(r.get("summary")))
        _set(conn, c, state="DEPLOYED", step_tick=t0, station_id=m.group(1) if m else r.get("created_id"), detail=None)

    return c["state"] == "DEPLOYED"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("ids", nargs="+")
    ap.add_argument("--reserve", type=float, default=500_000.0)
    a = ap.parse_args(argv)
    client = SpaceRaceClient()
    ok_all = True
    for cid in a.ids:
        try:
            ok = run(cid, client, a.reserve)
        except Exception as exc:  # keep going; state is on disk
            log("error", campaign=cid, error=f"{type(exc).__name__}: {exc}"[:300])
            ok = False
        ok_all = ok_all and ok
        if not ok:
            log("stopping", campaign=cid, reason="campaign did not reach DEPLOYED; not starting the next one")
            break
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
