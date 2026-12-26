"""The checks that stand in for a person's yes. A program decides, never an agent: all must pass, or the ship is not bought.

    python -m tools.auto_approve ast-mine-6 STATE.json [--write]

STATE.json is one fresh read: {"tick": n, "ore": {body: {ore: tonnes}}}. With --write a passed check goes to company/checked.json, and the
guesses a person has accepted before for such missions are marked for this one. Any other open question fails the check.
"""
import json
import re
import math
import subprocess
import sys
import time
from pathlib import Path

from company import bodies, depot, evidence, fuel, mandate, routes
from company import designs as D

ROOT = Path(__file__).resolve().parent.parent
WORTH = 5e8             # dollars a mine must reach in simulation with only the ore of least_ore_t: a hundred times what the ship may cost
START = (300, 280)      # machines within ticks of the landing, on every hull below
HULLS = (0.62, 0.78, 0.95)
LH2_T = 1.0             # tonnes of hydrogen forecast at the landing, the person's own condition
LEAK = 0.0057           # of the hydrogen per tick on the way, the worst seen
DRY_T, VE, OVER = 27.4, 4.547, 1.013        # stage and exhaust speed from three departure receipts; the server flew up to 1.3% more than planned
KNOWN_GUESSES = {
    "longest night, ticks", "how the yield of a drill follows the ore grade", "units one fabricator may build per tick on the surface",
    "charging of a surface battery at a given sunlight", "score of a unit built on the surface", "heat loss of an assembly of many units",
    "wear and cooling of the ship in months of flight", "machines on a body without gravity", "orders across the solar system",
    "hydrogen that boils off per tick on the way", "ore that is still there", "hull left at the landing", "wear of machines at the warmest",
    "the world after tick 151,200"}


def hydrogen(payload, dv, hours, share):
    """Tonnes of LH2 left at the landing when the server charges for everything aboard: its dearer rule."""
    need = fuel.departure_fuel(payload, True, dv, share)
    full = DRY_T + payload + need
    left = need * D.HYDROLOX["lh2"] - full * (1 - math.exp(-OVER * dv / VE)) * D.HYDROLOX["lh2"]
    return max(0.0, left) * math.exp(-LEAK * routes.arrival(0, hours))


def other_ship(spec, payload, dv, hours):
    """The same forecast for a ship with a tank for hydrogen alone: its own dry mass and exhaust speed, everything aboard charged."""
    own = fuel.ship_of(spec)
    if set(own.cap) != {"lh2"}:
        return 0.0                                          # a kind of ship nobody has counted here never passes
    need = fuel.departure_fuel(payload, True, dv, **routes.terms(spec))
    left = need - (own.weighed + payload + need) * (1 - math.exp(-OVER * dv / own.ve))
    return max(0.0, left) * math.exp(-LEAK * routes.arrival(0, hours))


def fuel_check(spec, nodes, tick):
    load = depot.payload(spec)
    share = spec.get("landing_share", 0.0)
    own = fuel.ship_of(spec)
    left = lambda dv, h: hydrogen(load, dv, h, share) if own is fuel.CHEMICAL else other_ship(spec, load, dv, h)
    all_ = [(left(dv, h), t, h) for dv, t, h in routes.flights(nodes, spec, spec["from"], max(tick, spec.get("not_before_tick", 0)), tick + spec.get("look_ticks", 1500))
            if routes.lands(spec, load, h) and routes.fits(spec, load, dv)]
    good = [x for x in all_ if x[0] >= LH2_T]
    return bool(good), f"{len(good)} of {len(all_)} flights land with {LH2_T} t LH2 or more" + (f", best {max(good)[0]:.2f} t" if good else "")


def _mine(args):
    ore, grades, cargo, health, ticks, setting = args
    from tools import native_ore as N
    N.M.SCRAP = {"metals": 36.3 * health, "structural_parts": 24.3 * health}
    N.CARGO = cargo
    began = time.time()
    out, _ = N.run(dict(ore), grades, 0.8, ticks=ticks, units=setting.get("night_units", 200), switch=setting.get("switch_units", 8000), nozzles=True, dark=setting.get("dark_ticks") or 0,
                   more={k: setting[k] for k in ("nozzle_start",) if k in setting},
                   stop=lambda i, o: time.time() - began > 50 or (ticks <= START[1] and o[-1][0] >= START[0]) or (i > 400 and o[-1][0] == o[-150][0] > 100))
    return out[-1][0], max(x[1] for x in out), len(out)


def mine_check(spec, ore, grades, pool):
    cargo, setting = spec.get("cargo") or {}, spec.get("mine") or {}
    jobs = [(ore, grades, cargo, h, START[1], setting) for h in HULLS] + [(ore, grades, cargo, HULLS[1], 900, setting)]
    *starts, whole = list(pool.map(_mine, jobs))
    ok = all(n >= START[0] for n, _, _ in starts) and whole[1] >= WORTH
    return ok, f"{START[0]} machines after " + ", ".join(f"{t} ticks" if n >= START[0] else f"never ({n})" for n, _, t in starts) + f"; worth ${whole[1] / 1e9:.2f}B"


def guess_check(spec, node):
    rows = evidence.facts(spec, node)
    open_ = {n for n, r in rows.items() if r[0] == "guess"}
    return bool(rows) and open_ <= KNOWN_GUESSES, "open questions nobody has accepted: " + ", ".join(sorted(open_ - KNOWN_GUESSES)) if open_ - KNOWN_GUESSES else f"{len(open_)} known guesses", sorted(open_)


def suite(root=ROOT):
    """The whole suite of this very tree on a cloud machine, by ../bin/cloudsuite.sh. Passed only with both of its results, no failure, and the
    checksum of the tree at the end, which the script prints last."""
    r = subprocess.run(["bash", str(root.parent / "bin/cloudsuite.sh"), str(root)], cwd=root, capture_output=True, text=True)
    return read_suite(r.returncode, r.stdout)


def read_suite(code, text):
    lines = text.splitlines()
    totals = [l for l in lines if re.search(r"\b\d+ passed", l)]
    n = sum(int(re.search(r"(\d+) passed", l)[1]) for l in totals)
    bad = [l for l in lines if l.startswith(("FAILED", "ERROR")) or re.search(r"\b\d+ (failed|errors?)\b", l)]
    whole = code == 0 and any(l.startswith("LOCAL ") for l in totals) and len(totals) == 2 and bool(lines) and re.fullmatch(r"TREE [0-9a-f]{40}", lines[-1]) is not None
    return whole and n > 900 and not bad, f"{n} tests passed, {len(bad)} failures" + ("" if whole else ", the run is not complete")


def verdict(name, cfg, state, nodes, grades, pool, tests=suite):
    """{check: (passed, text)}, open guesses."""
    spec = next((s for s in cfg.get("expeditions") or [] if s["name"] == name), None)
    if spec is None:
        return {"plan": (False, "no such mission")}, []
    body, tick = spec["body"], state["tick"]
    ore = (state.get("ore") or {}).get(body)
    if not ore or not math.isfinite(sum(ore.values())):
        return {"ore": (False, "its ore was not read")}, []
    if body not in nodes or not grades:                      # an unknown is a refusal, never a zero
        return {"ore": (False, "its orbit or its ore grades were not read")}, []
    floor = (spec.get("mine") or {}).get("least_ore_t") or {}
    if not floor or any(not 0 < q < math.inf for q in floor.values()):
        return {"ore": (False, "the mission names no least ore, so nothing would stop it when others have dug the body out")}, []
    node = dict(nodes[body], ore_left_t=ore)
    out = {}
    g, text, open_ = guess_check(spec, node)
    out["evidence"] = (g, text)
    taken = {n: dict(f, accepted_by="x", accepted_for=[name]) if f and "open" in f and n in KNOWN_GUESSES else f for n, f in evidence.BOOK["missions"].get(spec.get("evidence"), {}).items()}
    out["ore, heat and night"] = evidence.ready(spec, node, dict(evidence.BOOK, missions={spec.get("evidence"): taken}))
    out["fuel"] = fuel_check(spec, dict(nodes, **{body: node}), tick)
    if all(ok for ok, _ in out.values()):                    # the slow ones only when the rest is right
        out["mine"] = mine_check(spec, {c: float(floor.get(c, 0.0)) for c in set(grades) | set(floor)}, grades, pool)
    if all(ok for ok, _ in out.values()):
        out["tests"] = tests()
    return out, open_


def write(name, spec, state, out, open_, root=ROOT):
    book = mandate.checked()
    book[name] = {"passed": True, "spec": mandate.digest(spec), "tick": state["tick"], "checks": {k: t for k, (_, t) in out.items()}}
    (root / "company/checked.json").write_text(json.dumps(book, indent=1) + "\n")
    p = root / "company/evidence.json"
    ev = json.loads(p.read_text())
    seen = [spec["evidence"]]
    while seen[-1] in ev["based_on"]:
        seen.append(ev["based_on"][seen[-1]])
    for n in open_:
        f = next(ev["missions"][m][n] for m in seen if ev["missions"][m].get(n))
        f.setdefault("accepted_by", "the operator's standing approval")
        f["accepted_for"] = sorted(set(f.get("accepted_for") or ()) | {name})
    p.write_text(json.dumps(ev, indent=1) + "\n")


def read_state(snapshot):
    """What the checks need of one snapshot, and nothing else of it: no credentials, no telemetry of ours."""
    found = snapshot.get("discovered_asteroids") or {}
    intel = (snapshot.get("company") or {}).get("intel") or snapshot.get("intel") or {}
    keep = ("id", "name", "radius_km", "gravity_ms2", "ambient_temp_k", "orbital_elements", "state_vector", "commodity_reserves_t", "spectral_class")
    return {"tick": snapshot["tick"], "bodies": {k: {c: b[c] for c in keep if c in b} for k, b in found.items()},
            "ore": {k: b.get("commodity_reserves_t") or {} for k, b in found.items()}, "grades": {k: bodies.grades(intel, k) for k in found}}


def main(argv):
    if argv[0] == "read":                                    # python -m tools.auto_approve read STATE.json: one read of the live state
        from company.api import LiveApi
        Path(argv[1]).write_text(json.dumps(read_state(LiveApi().snapshot())))
        return 0
    from concurrent.futures import ProcessPoolExecutor
    from tools import asteroid_mission as A
    name, state = argv[0], json.loads(Path(argv[1]).read_text())
    cfg = json.loads((ROOT / "company/config.json").read_text())
    nodes = {**{n["id"]: n for n in A.M.CAT["nodes"]}, **{k: bodies.node(b) for k, b in state["bodies"].items() if b.get("orbital_elements")}}
    body = next((s["body"] for s in cfg["expeditions"] if s["name"] == name), None)
    with ProcessPoolExecutor(4) as pool:
        out, open_ = verdict(name, cfg, state, nodes, state["grades"].get(body) or {}, pool, **({"tests": lambda: (False, "not run")} if "--quick" in argv else {}))
    for k, (ok, text) in out.items():
        print("pass" if ok else "FAIL", k + ":", text or "ok")
    good = "tests" in out and all(ok for ok, _ in out.values())
    print("APPROVED within the standing approval" if good else "NOT approved")
    if good and "--write" in argv:
        write(name, next(s for s in cfg["expeditions"] if s["name"] == name), state, out, open_)
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
