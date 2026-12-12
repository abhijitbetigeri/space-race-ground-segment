"""Reinvestment loop for geostationary power stations.

A station reaches geo_ring in two legs: direct ascent to leo_equatorial, then a
Lambert transfer that needs more propellant than the upper stage has left.
The extra propellant is staged at leo_equatorial, either from a tanker's tanks
(ship-to-ship transfer) or from propellant a tanker carried as cargo.

Mission types
  single: one carrier, topped up from propellant already staged at the node
  pair:   one carrier plus one tanker; the tanker's cargo stays staged for later singles

Every step is confirmed from stream receipts or events before the next one is
sent. Any failed step stops the loop; nothing is retried blindly.

    python -m ground_segment.geo_reinvest --start 4
"""
from __future__ import annotations

import argparse
import json
import sys
import time

import httpx

from . import config
from .client import SpaceRaceClient

ROCKET_BP, KIT_BP = "bp_starter_lifter_mk1", "beam_sat_lite"
STAGING, TARGET, AZIMUTH, TOF_HOURS = "leo_equatorial", "geo_ring", 90.0, 5.27
ASCENT, STATION_FDIR = "ascent_v1", "site_fdir_v2"
FUEL_LOAD = {"lox_tonnes": 414.07, "lch4_tonnes": 90.2, "lh2_tonnes": 15.73}
MIN_DEPART_FUEL_T = 30.5          # transfer used 28.8-32.1 t in flight
TOPUP = {"lox_tonnes": 10.4, "lh2_tonnes": 1.75}
TANKER_CARGO = {"lox": 11.3, "lh2": 2.2}
SINGLE_COST, PAIR_COST = 600_000.0, 1_020_000.0

c = SpaceRaceClient()


def log(event, **kw):
    print(json.dumps({"ts": time.strftime("%H:%M:%S"), "event": event, **kw}), flush=True)


def page():
    return c.stream_page(after_seq=0, limit=1000)


def last_seq():
    return page().get("latest_seq") or 0


def since(seq):
    return [p for p in page().get("packets", []) if p["seq"] > seq]


def do(key, acts, timeout=60):
    s0 = last_seq()
    c.submit_actions(acts, idempotency_key=key)
    end, rs = time.time() + timeout, []
    while time.time() < end:
        rs = [p["data"] for p in since(s0) if p["kind"] == "action_receipt"]
        if len(rs) >= len(acts):
            break
        time.sleep(2)
    ok = len(rs) >= len(acts) and all(r.get("ok") for r in rs)
    log("batch", key=key, ok=ok, receipts=[str(r.get("summary"))[:140] for r in rs if not r.get("ok")] or len(rs))
    return ok, rs


def created(rs, label):
    for r in rs:
        if f"'{label}'" in str(r.get("summary")) and r.get("ok"):
            return r.get("created_id")
    return None


def wait_event(seq, *needles, timeout=90):
    end = time.time() + timeout
    while time.time() < end:
        for p in since(seq):
            if p["kind"] == "event" and all(n in str(p["data"].get("message")) for n in needles):
                return True
        time.sleep(2)
    return False


def pulse():
    ps = [p for p in page()["packets"] if p["kind"] == "telemetry_pulse"]
    return ps[-1]["data"] if ps else {}


def fuel_of(assembly_id):
    for a in pulse().get("assemblies", []):
        if a.get("assembly_id") == assembly_id:
            return a.get("fuel_t") or 0.0
    return 0.0


def staged():
    r = httpx.get(config.API_URL + "/v1/company/state",
                  headers={"Authorization": "Bearer " + config.require_token(), "Accept-Encoding": "gzip"}, timeout=30)
    inv = (r.json().get("inventories") or {}).get(STAGING, {})
    return inv.get("lox") or 0.0, inv.get("lh2") or 0.0


def payout_per_station():
    ps = [p["data"] for p in page()["packets"] if p["kind"] == "telemetry_pulse"]
    if len(ps) < 8:
        return None, 0
    n = sum(1 for a in ps[-1].get("assemblies", []) if a.get("node_id") == TARGET and not a.get("in_transit"))
    deltas = sorted(b["beamed_power_revenue_usd"] - a["beamed_power_revenue_usd"] for a, b in zip(ps, ps[1:]))
    return (deltas[int(0.75 * (len(deltas) - 1))] / n if n else None), n


def fuel_actions(n_rockets, extra):
    acts = [{"kind": "spot_trade", "node_id": "earth", "commodity": "lox", "delta_tonnes": 414.1} for _ in range(n_rockets)]
    if extra.get("lox"):
        acts.append({"kind": "spot_trade", "node_id": "earth", "commodity": "lox", "delta_tonnes": extra["lox"] + 0.2})
    acts.append({"kind": "spot_trade", "node_id": "earth", "commodity": "lch4", "delta_tonnes": 90.25 * n_rockets})
    acts.append({"kind": "spot_trade", "node_id": "earth", "commodity": "lh2", "delta_tonnes": 15.75 * n_rockets + (extra.get("lh2") or 0) + (0.1 if extra else 0)})
    return acts


def mission(n: int, pair: bool) -> bool:
    m, kit_l, car_l, tank_l = f"geo{n}", f"geo{n}", f"lifter_g{n}", f"lifter_t{n}"
    acts = [{"kind": "build_assembly", "blueprint_id": KIT_BP, "node_id": "earth", "packed": True, "label": kit_l},
            {"kind": "build_assembly", "blueprint_id": ROCKET_BP, "node_id": "earth", "label": car_l}]
    if pair:
        acts.append({"kind": "build_assembly", "blueprint_id": ROCKET_BP, "node_id": "earth", "label": tank_l})
    acts += fuel_actions(2 if pair else 1, TANKER_CARGO if pair else {})
    for label in ([car_l, tank_l] if pair else [car_l]):
        acts.append({"kind": "refuel_assembly", "assembly_id": label, **FUEL_LOAD})
        acts.append({"kind": "bind_flight_software", "assembly_id": label, "phase": "ascent", "program_id": ASCENT})
    ok, rs = do(f"{m}-build", acts)
    if not ok:
        return False
    kit, car, tank = created(rs, kit_l), created(rs, car_l), created(rs, tank_l) if pair else None
    if c.whoami()["home_spaceport"]["weather"]["clearance"] != "clear":
        for _ in range(120):
            time.sleep(5)
            if c.whoami()["home_spaceport"]["weather"]["clearance"] == "clear":
                break
        else:
            log("held", mission=m, reason="weather")
            return False
    s0 = last_seq()
    launches = [{"kind": "launch_transit", "assembly_id": car, "destination_node": STAGING, "launch_azimuth_deg": AZIMUTH, "kits": [kit]}]
    if pair:
        launches.append({"kind": "launch_transit", "assembly_id": tank, "destination_node": STAGING,
                         "launch_azimuth_deg": AZIMUTH, "cargo": TANKER_CARGO})
    ok, _ = do(f"{m}-launch", launches)
    if not ok or not wait_event(s0, car, "arrived") or (pair and not wait_event(s0, tank, "arrived")):
        log("stuck", mission=m, step="ascent")
        return False
    if pair:
        tf = fuel_of(tank)
        ok, _ = do(f"{m}-transfer", [{"kind": "transfer_propellant", "from_assembly_id": tank, "to_assembly_id": car,
                                      "lox_tonnes": round(tf * 0.857 - 0.7, 2), "lh2_tonnes": round(tf * 0.143 - 0.15, 2)}], timeout=40)
    else:
        ok, _ = do(f"{m}-topup", [{"kind": "refuel_assembly", "assembly_id": car, **TOPUP}], timeout=40)
    fuel = fuel_of(car)
    log("loaded", mission=m, carrier_fuel_t=fuel)
    if not ok or fuel < MIN_DEPART_FUEL_T:
        log("stuck", mission=m, step="propellant", carrier=car, fuel_t=fuel)
        return False
    s1 = last_seq()
    ok, _ = do(f"{m}-depart", [{"kind": "launch_transit", "assembly_id": car, "destination_node": TARGET,
                                "tof_hours": TOF_HOURS, "kits": [kit]}], timeout=40)
    if not ok or not wait_event(s1, car, "arrived at " + TARGET):
        log("stuck", mission=m, step="transfer", carrier=car)
        return False
    acts = [{"kind": "deploy_kit", "kit_id": kit, "label": kit_l},
            {"kind": "bind_site_autonomy", "assembly_id": kit_l, "program_id": STATION_FDIR},
            {"kind": "scrap_assembly", "assembly_id": car}]  # never leave a spent stage in orbit
    if pair:
        acts.append({"kind": "scrap_assembly", "assembly_id": tank})
    ok, _ = do(f"{m}-deploy", acts)
    log("mission_done", mission=m, ok=ok, pair=pair)
    return ok


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", type=int, required=True)
    ap.add_argument("--last-launch-tick", type=int, default=9150)
    ap.add_argument("--min-payout", type=float, default=400.0)
    ap.add_argument("--end-tick", type=int, default=10070)
    a = ap.parse_args(argv)
    n, beat = a.start, 0
    while True:
        w = c.whoami()
        tick, cash = w["tick"], w["cash_usd"]
        payout, stations = payout_per_station()
        if beat % 9 == 0:
            log("heartbeat", tick=tick, cash=round(cash), nev=round(w["net_economic_value"]), stations=stations,
                payout=None if payout is None else round(payout))
        beat += 1
        if tick >= a.last_launch_tick or (payout is not None and stations and payout < a.min_payout):
            # A new station can no longer repay itself: use idle cash to pay down the credit line instead.
            if tick >= a.end_tick:
                log("stop", reason=f"tick {tick}: match end")
                return 0
            if cash > 60_000:
                do(f"repay-{tick}", [{"kind": "repay_credit", "amount": round(cash - 20_000, 2)}], timeout=30)
            time.sleep(60)
            continue
        if cash >= SINGLE_COST:
            lox, lh2 = staged()
            if lox >= TOPUP["lox_tonnes"] + 0.3 and lh2 >= TOPUP["lh2_tonnes"] + 0.1:
                log("go", mission=f"geo{n}", kind="single", tick=tick, cash=round(cash), staged_lox=round(lox, 1), staged_lh2=round(lh2, 1))
                if not mission(n, pair=False):
                    return 1
                n += 1
                continue
            if cash >= PAIR_COST:
                log("go", mission=f"geo{n}", kind="pair", tick=tick, cash=round(cash))
                if not mission(n, pair=True):
                    return 1
                n += 1
                continue
        time.sleep(20)


if __name__ == "__main__":
    sys.exit(main())
