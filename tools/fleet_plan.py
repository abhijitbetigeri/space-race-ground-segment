"""Several asteroid mines at once: which windows exist, how many ships fit into them, and what the sites would be worth.

    .venv/bin/python -m tools.fleet_plan windows --file now.json --out windows.json          departures that company/routes.py accepts
    .venv/bin/python -m tools.fleet_plan value   --file now.json --out value.json [--part 0/2]   one growth curve per body and build law
    .venv/bin/python -m tools.fleet_plan value   ... --every 8 --out slow.json          the same with one look in 8 ticks at each site
    .venv/bin/python -m tools.fleet_plan plan    --windows windows.json --value value.json --slow slow.json --out plan/asteroid-fleet.json

It orders nothing, runs no stand and opens no connection. `--file` is a saved snapshot of our own telemetry; nothing of it but
the bodies, their grades and the tick is read, and nothing else is written out.

Launches are the unit of the schedule. The service flies one at a time (company/planners.py, FlightPlanner.active): `SLOT` ticks
each, and the stations take `STATIONS` of all slots. A schedule with `lanes` > 1 assumes the code change described in
plan/asteroid-fleet.md. Departures from low orbit are kept `GAP` ticks apart, because the service sleeps until the exact tick.
"""
import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tests")]
from company import bodies, depot, designs as D, fuel, routes  # noqa: E402
from tools import asteroid_mission as A, rank_bodies as R  # noqa: E402

M, P, twin = R.M, R.P, R.twin
END = 151_200                       # epoch_start_tick + epoch_length_ticks of the public leaderboard
FIRST, LAST = 144_200, 148_500
CARGO = {"avionics": 5.0, "silicon": 3.0}
PAYLOAD = A.KIT["mass_t"] + sum(CARGO.values())
LEAST_SHARE = 0.10                  # landing reserve, t per t landed: what routes.lands() asks for a flight of that length, and never less than this
HOURS = 1000, 6000, 100
SHIP_USD, TANKER_USD = 830_000, 750_000
SLOT, STATIONS = 12, 0.23           # ticks per launch, buying to scrapping (20 logged flights, 9 to 19); share of the slots taken by
                                    # supply flights for the stations (13 flights in 672 ticks)
GAP = 10
PLACES = 1540                       # assemblies for all mines together: company/mine.py stops at 1,800 labels (MAX_SITE; the server at 2,048), 260 are in use
SLACK = fuel.MIN_LEAD + 4           # ticks between the last tanker's arrival and the departure, as company/expedition.py asks
APART = 2                           # most sites on one body; its reserves are shared, and so is whatever goes wrong there
ORE_T = 60.0                        # regolith per unit that a site limited to 3 builds a tick uses in the end (56 to 59 in the runs that emptied a body)
PER_ASM = 50                        # company/mine.py NIGHT_UNITS
LAWS = "flat3", "per_fab"
PROOF = {"body": "ast_c_0167", "land": 144_190}


def load(path):
    snap = json.loads(Path(path).read_text())
    base = {n["id"]: n for n in M.CAT["nodes"]}
    found = {k: x for k, x in snap["discovered_asteroids"].items() if (x.get("remaining_reserves_t") or 0) > 200_000 and x.get("orbital_elements")}
    intel = (snap.get("company") or {}).get("intel") or snap.get("intel") or {}
    known = {**base, **{k: bodies.node(x) for k, x in found.items()}}
    return snap["tick"], known, found, {k: bodies.grades(intel, k) for k in found}, [k for k in base if k.startswith("nea_")]


# ------------------------------------------------------------------ 1. windows
def tankers(dv, share, wait):
    """Flights that bring propellant and cargo, counted as company/depot.py does, for a ship that waits this long."""
    need = fuel.plan(PAYLOAD, True, dv, wait, {"lox": 0.0, "lh2": 0.0}, {"lox": 0.0, "lh2": 0.0}, share=share, margin=routes.MARGIN)
    return depot.trips(need.short, CARGO) if need.state != "infeasible" else None


def share_for(hours):
    """The smallest `landing_share` that passes routes.lands() after so long a coast."""
    return max(LEAST_SHARE, math.ceil(100 * routes.BURN_T * math.exp(routes.LOSS * routes.arrival(0, hours)) / (D.STAGE_DRY_T + PAYLOAD)) / 100)


def windows(known, name, first=FIRST, last=LAST, step=1):
    """([(land, depart, hours, dv, fuel, share, tankers)], least dv): the first landing among the flights that pass, for each tick."""
    out, least, lo, hi, by = {}, None, *HOURS
    spec = {"dest": name, "land": True, "tof_hours": HOURS}
    for dv, t, h in routes.table(known, "leo_freeflyer", name, range(first, last + 1, step), range(lo, hi + 1, by)):
        least = min(least or dv, dv)
        s = dict(spec, landing_share=share_for(h))
        if t in out and out[t][0] <= routes.arrival(t, h) or not (routes.fits(s, PAYLOAD, dv) and routes.lands(s, PAYLOAD, h)):
            continue
        n = tankers(dv, s["landing_share"], 60)
        if n is not None:
            out[t] = (routes.arrival(t, h), t, h, round(dv, 2), round(fuel.departure_fuel(PAYLOAD, True, dv, s["landing_share"], routes.MARGIN)), s["landing_share"], n)
    return [out[t] for t in sorted(out)], least


def cmd_windows(a):
    tick, known, found, grades, near = load(a.file)
    out = {"tick": tick, "first": FIRST, "last": LAST, "payload_t": PAYLOAD, "bodies": {}}
    part, of = (int(x) for x in a.part.split("/"))
    for name in [*found, *near][part::of]:
        body = found.get(name) or {}
        rows, least = windows(known, name)
        out["bodies"][name] = {"reserves_kt": round(body["remaining_reserves_t"] / 1e3) if body else None,
                               "regolith_kt": round(body["commodity_reserves_t"].get("regolith", 0) / 1e3) if body else None,
                               "rare_kt": round(body["commodity_reserves_t"].get("rare_earths", 0) / 1e3) if body else None,
                               "grades": {o: round(g, 2) for o, g in (grades.get(name) or {}).items() if o in R.ORES} or None,
                               "least_dv": least and round(least, 2), "windows": rows}
        print(name, out["bodies"][name]["regolith_kt"], "least dv", out["bodies"][name]["least_dv"], "n", len(rows), "at service step", sum(r[1] % routes.STEP == 0 for r in rows),
              "first", rows[0] if rows else None, "soonest", min(rows, default=None), "last departure", rows[-1][1] if rows else None, flush=True)
    Path(a.out).write_text(json.dumps(out))


# ------------------------------------------------------------------ 2. what a site is worth
def curve(known, name, ores, grades, land, law, ticks, light=None, every=1):
    """Units and list value every 50 ticks after the landing. The planner of the service on the simulator of tools/mine.py.
    `every`: ticks between two looks at this site. The planner itself never acts more often than every second tick."""
    sun = [A.flux(name, land + 50 * i, {"nodes": list(known.values())}) for i in range(ticks // 50 + 2)]
    site = R.Ground("site", light or (lambda t: sun[min(int(t) // 50, len(sun) - 1)]), known[name].get("ambient_temp_k") or 250.0, grades)
    srv = twin.Server(site, ships=1, manifest=[{"kits": [A.KIT], "cargo": CARGO}])
    cx, mem, out = srv.cx, {}, []
    cx.pool, cx.draw = True, 1.5                     # as measured at the lunar site
    site.ores, site.mined = ores, cx.led["mined"]
    if law == "flat3":
        cx.build_cap = lambda: (3 if cx.fabs() else 0) - cx.used_builds
    # one assembly may hold any number here: the count of places is worked out afterwards, and the run stays short
    where = {"node": "site", "grades": grades, "dark_ticks": 0 if light is None else 28, "night_units": P.MAX_UNITS}
    for i in range(ticks):
        srv.arrive(i)
        if i % every == 0:                           # refusals wait in `srv` until the next look, as they do in the ledger
            batches, mem = P.plan(where, srv.view(), mem)
            for acts, _ in batches:
                srv.apply(acts)
        cx.step()
        if i % 50 == 49:
            alive = [x for x in cx.asms if x.health > 0.05]
            out.append((sum(x.units for x in alive), round(sum(x.units * x.bp.cost for x in alive)), round(cx.led["mined"].get("regolith", 0.0))))
            if len(out) > 8 and out[-1][0] == out[-9][0]:            # the ground is empty: nothing changes any more
                break
    return out


def cmd_value(a):
    _, known, found, grades, _ = load(a.file)
    seen = json.loads(Path(a.windows).read_text())["bodies"]
    part, of = (int(x) for x in a.part.split("/"))
    names = [k for k in (a.only.split(",") if a.only else found) if (seen[k]["windows"] or k == PROOF["body"]) and (seen[k]["regolith_kt"] or 0) > 20][part::of]
    out = {}
    for name in names:
        land = PROOF["land"] if name == PROOF["body"] else min(seen[name]["windows"])[0]
        ores = {o: found[name]["commodity_reserves_t"].get(o, 0.0) for o in R.ORES}
        for law in LAWS:
            rows = curve(known, name, ores, {o: grades[name][o] for o in R.ORES}, land, law, min(a.ticks, END - land), every=a.every)
            out.setdefault(name, {})[law] = rows
            print(name, law, "land", land, "every 500:", [(r[0], round(r[1] / 1e6), r[2] // 1000) for r in rows[9::10]], "last", rows[-1], len(rows) * 50, flush=True)
        Path(a.out).write_text(json.dumps(out))


# ------------------------------------------------------------------ 3. the schedule
def standing(rows, ticks):
    """(units, list value) of a site this many ticks after its landing."""
    i = min(ticks // 50, len(rows)) - 1
    return (rows[i][0], rows[i][1]) if i >= 0 else (0, 0)


def worth(sites, law, value, regolith_kt):
    """(list value at the end of the epoch, units, places wanted). Sites on one body share its ore, all sites share the places."""
    usd = units = places = 0
    for body in {s["body"] for s in sites}:
        rows = value[body][law]
        got = [standing(rows, END - s["land"]) for s in sites if s["body"] == body]
        most = rows[-1][0] if law == "per_fab" else max(rows[-1][0], regolith_kt[body] * 1000 / ORE_T)
        n = sum(u for u, _ in got)
        keep = min(1.0, most / n) if n else 0.0
        usd, units = usd + keep * sum(v for _, v in got), units + keep * n
        places += sum(math.ceil(keep * u / PER_ASM) + 5 for u, _ in got)
    keep = min(1.0, PLACES / places) if places else 1.0
    return keep * usd, round(keep * units), places


def book(busy, lanes, flights, ready, go, each):
    """Start ticks of so many launches, as late as they fit before `ready`, or None. `busy` holds the starts given out already."""
    out, at = [], ready - each
    while len(out) < flights:
        if at < go:
            return None
        if sum(abs(at - b) < each for b in busy + out) < lanes:
            out.append(at)
        else:
            at -= 1
    return sorted(out)


def schedule(win, value, go, sites, lanes, law="flat3"):
    """Mission after mission takes the window that adds most at the end of the epoch; its launches are booked backwards from it."""
    each = math.ceil(SLOT / (1 - STATIONS / lanes))
    kt, out, busy = {k: b["regolith_kt"] for k, b in win.items()}, [], []
    for _ in range(sites):
        best, base = None, worth(out + [PROOF], law, value, kt)[0]
        for name, body in win.items():
            if name not in value or name == PROOF["body"] or sum(r["body"] == name for r in out) >= APART:
                continue
            for land, t, h, dv, tonnes, share, n in body["windows"]:
                gain = worth(out + [PROOF, {"body": name, "land": land}], law, value, kt)[0] - base
                if gain * M.INFRA < 3 * (SHIP_USD + n * TANKER_USD) or best and (gain, -t) <= best[0] or any(abs(t - r["depart"]) < GAP for r in out):
                    continue
                starts = book(busy, lanes, 1 + n, t - SLACK, go, each)
                if not starts:
                    continue
                docked = starts[0] + SLOT
                again = tankers(dv, share, max(1, t - docked))
                if again is None or again > n:                   # too long a wait: the hydrogen lost needs another flight
                    continue
                best = ((gain, -t), starts, dict(body=name, first_launch=starts[0], last_launch=starts[-1], depart=t, land=land, hours=h, dv_km_s=dv, fuel_t=tonnes,
                                                 landing_share=share, tankers=n, waits_docked=t - docked, usd=SHIP_USD + n * TANKER_USD))
        if best is None:
            break
        busy += best[1]
        out.append(best[2])
    return sorted(out, key=lambda r: r["depart"])


def summary(rows, value, kt):
    dock = [(r["depart"] - r["waits_docked"], r["depart"]) for r in rows]
    out = {"sites": len(rows), "launches": sum(1 + r["tankers"] for r in rows), "usd": sum(r["usd"] for r in rows),
           "most_docked": max((sum(a <= t < b for a, b in dock) for t, _ in dock), default=0), "last_land": max((r["land"] for r in rows), default=None), "value_usd": {}}
    for law in LAWS:
        with_first, units, places = worth(rows + [PROOF], law, value, kt)
        alone = worth([PROOF], law, value, kt)[0]
        out["value_usd"][law] = {"added_at_0.79": round(M.INFRA * (with_first - alone)), "added_at_0": 0, "units_with_first": units, "places_wanted": places}
    return out


def spans(ticks):
    """[[first, last], ...] of the unbroken runs in a sorted list."""
    out = []
    for t in ticks:
        if out and t == out[-1][1] + 1:
            out[-1][1] = t
        else:
            out.append([t, t])
    return out


def cmd_plan(a):
    seen, value = json.loads(Path(a.windows).read_text()), json.loads(Path(a.value).read_text())
    kt = {k: b["regolith_kt"] for k, b in seen["bodies"].items()}
    out = {"generated_from_tick": seen["tick"], "epoch_end_tick": END, "go_tick": a.go, "payload_t": PAYLOAD, "first_site": PROOF,
           "assumptions": {"slot_ticks": SLOT, "station_share_of_slots": STATIONS, "ship_usd": SHIP_USD, "tanker_usd": TANKER_USD, "places_left": PLACES,
                           "units_per_assembly": PER_ASM, "appraisal": [M.INFRA, 0.0], "build_laws": {"flat3": "3 per tick per site", "per_fab": "1 per tick per fabricator"}},
           "windows": {}, "schedules": {}, "delay": {}}
    for name, b in seen["bodies"].items():
        w = b["windows"]
        out["windows"][name] = {**{k: b[k] for k in ("reserves_kt", "regolith_kt", "rare_kt", "grades", "least_dv")}, "departures": len(w),
                                "first": w[0] if w else None, "soonest_landing": min(w) if w else None, "last_departure": w[-1][1] if w else None, "open": spans([x[1] for x in w])}
    for lanes in (1, 4):
        for n in (3, 7, 12):
            rows = schedule(seen["bodies"], value, a.go, n, lanes)
            out["schedules"][f"{n}_sites_{lanes}_lanes"] = {"missions": rows, **summary(rows, value, kt)}
        out["delay"][f"{lanes}_lanes_7_sites"] = {str(a.go + d): summary(schedule(seen["bodies"], value, a.go + d, 7, lanes), value, kt)["value_usd"]["flat3"]["added_at_0.79"]
                                                   for d in (0, 250, 500, 750, 1000, 1250, 1500)}
    out["first_site_alone"] = {law: dict(zip(("list_usd", "units", "places"), worth([PROOF], law, value, kt))) for law in LAWS}
    if a.slow:
        slow = json.loads(Path(a.slow).read_text())
        for k, s in out["schedules"].items():
            s["one_look_in_8_ticks_usd"] = {law: round(M.INFRA * (worth(s["missions"] + [PROOF], law, slow, kt)[0] - worth([PROOF], law, value, kt)[0])) for law in LAWS}
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    for k, s in out["schedules"].items():
        print(k, {x: s[x] for x in s if x != "missions"})
        for r in s["missions"]:
            print("  ", r)
    print(out["first_site_alone"], out["delay"])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("windows", "value", "plan"))
    ap.add_argument("--file")
    ap.add_argument("--windows")
    ap.add_argument("--value")
    ap.add_argument("--out", required=True)
    ap.add_argument("--every", type=int, default=1, help="ticks between two looks at one site: about one per site while the service waits for each receipt")
    ap.add_argument("--slow", help="a second value file, made with --every 8: the same schedules under the dispatcher as it is")
    ap.add_argument("--part", default="0/1")
    ap.add_argument("--only", default="")
    ap.add_argument("--ticks", type=int, default=END)
    ap.add_argument("--go", type=int, default=144_250, help="tick of the go decision: the first launch follows at once")
    a = ap.parse_args(argv)
    {"windows": cmd_windows, "value": cmd_value, "plan": cmd_plan}[a.what](a)


if __name__ == "__main__":
    main()
