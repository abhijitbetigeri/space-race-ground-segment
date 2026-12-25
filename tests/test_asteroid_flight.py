"""A mine on a scanned small body: routing, fuel, the soft landing, the charge probe, and the whole mission in the fake world."""
import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from company import approvals, astro, bodies, depot, designs as D, evidence, fuel, mine, routes
from company.planners import DESCENT, MICRO, MICRO_SRC, View, setup_batch
from company.service import descent_request
from tests.fake_world import FakeWorld
from tests.test_company import CFG as LIVE, landing, make, run
from tools import descent as stand, twin

CFG = {k: x for k, x in LIVE.items() if k != "charge_probe"}          # as live, with nothing to ask and no flight around the Sun
CFG["expeditions"] = [x for x in LIVE["expeditions"] if not x.get("tof_hours")]
UNTAKEN = json.loads(json.dumps(evidence.BOOK))                          # the evidence before anybody took a risk for this mission
for _f in (f for m in UNTAKEN["missions"].values() for f in m.values() if f):
    _f["accepted_for"] = [n for n in _f.get("accepted_for", ()) if not n.startswith("ast-mine-")]

HERE, PROGRAMS = Path(__file__).parent / "fixtures", Path(__file__).parent.parent / "flight_sw"
FOUND = json.loads((HERE / "small-bodies.json").read_text())             # two bodies as our scan reported them, ticks 140615-140645
ORBITS = {n["id"]: n for n in json.loads((HERE / "nodes.json").read_text())["nodes"]}
GOAL = json.loads((HERE / "ast-s-0169.json").read_text())                # the body chosen for the first mission, tick 141583
NEXT = json.loads((HERE / "ast-c-0167.json").read_text())                # where that ship went after it missed its only window
LARGE = json.loads((HERE / "ast-s-0026.json").read_text())               # the second mission's body, tick 143726
THIRD = json.loads((HERE / "ast-s-0169-now.json").read_text())           # the third and fourth, read when they were approved
FOURTH = json.loads((HERE / "ast-m-0119.json").read_text())
KNOWN = {**ORBITS, **{k: bodies.node(x) for k, x in {**FOUND, **GOAL, **NEXT, **LARGE, **THIRD, **FOURTH}.items()}}
DEST, SITE = "ast_c_0048", "site:ast_c_0048:0.0:0.0"
MISSION = {"name": "ast-mine-1", "least_lh2_t": 0.0, "evidence": "test", "kits": [D.MINE_KIT], "labels": {D.MINE_KIT: "mn-parts-s-951"}, "from": "leo_freeflyer", "dest": DEST,
           "land": True, "body": DEST, "lat": 0.0, "lon": 0.0, "cargo": {"structural_parts": 5.0, "avionics": 7.0, "silicon": 3.0},
           "keep": {"avionics": 5.0, "silicon": 1.0}, "cap_usd": 4_000_000, "max_tankers": 5, "tof_hours": [1000, 11000, 200], "look_ticks": 1500,
           "mine": {"grades": None, "dark_ticks": 28}}
FIRST = {"name": "ast-mine-1", "least_lh2_t": 0.0, "evidence": "asteroid-mine-ast_s_0169", "kits": [D.MINE_KIT], "labels": {D.MINE_KIT: "mn-parts-s-951"}, "from": "leo_freeflyer",
         "dest": "ast_s_0169", "land": True, "body": "ast_s_0169", "lat": 0.0, "lon": 0.0, "cargo": {"avionics": 5.0, "silicon": 3.0},
         "keep": {"avionics": 5.0, "silicon": 1.0}, "cap_usd": 4_000_000, "max_tankers": 5, "tof_hours": [2000, 6000, 100], "look_ticks": 1500,
         "max_dv_km_s": 6.3, "mine": {"grades": None, "dark_ticks": 28}}
PROBE = {"name": "sun-1", "from": "leo_freeflyer", "body": DEST, "lat": 0.0, "lon": 0.0}
START = 140_560                         # the window that closes at 140,800
LATE = dict(MISSION, landing_share=0.05, max_dv_km_s=5.8, landing_burn_t=0.0)      # what a small reserve would open if no hydrogen boiled off: 141,570 to 141,760


# ---- nodes and routes
def test_without_the_probe_the_live_configuration_sees_no_new_node_and_registers_nothing_new():
    snap = {"discovered_asteroids": FOUND, "inventories": {SITE: {}}, "tick": 1}
    assert bodies.nodes(snap, CFG, ORBITS) == {}
    assert not any(routes.solar(s) for s in CFG["expeditions"])
    sent = [a.get("name") for a in setup_batch(View(snap, {}, {}, ORBITS, CFG))]
    assert DESCENT in sent and MICRO not in sent


def test_a_named_body_and_our_site_on_it_become_nodes():
    snap = {"discovered_asteroids": FOUND, "inventories": {SITE: {}, "site:ast_m_0119:1.0:1.0": {}}}
    got = bodies.nodes(snap, {"expeditions": [MISSION]}, ORBITS)
    assert set(got) == {DEST, SITE} and got[SITE]["id"] == SITE
    assert got[DEST]["solar_flux"] == pytest.approx(1446.12 / 1361, abs=1e-4) and got[DEST]["ticks_to_lighting_change"] is None
    v = View(dict(snap, tick=1), {}, {}, {**ORBITS, **got}, {"expeditions": [MISSION]})
    assert MICRO in [a.get("name") for a in setup_batch(v)] and bodies.micro(MISSION, v.nodes)
    assert not bodies.micro(CFG["expeditions"][-1], v.nodes)


def test_the_table_is_the_published_transfer_and_is_computed_once():
    routes._TABLE.clear()
    first = routes.flights(KNOWN, MISSION, "leo_freeflyer", START, START + 1500)
    for dv, t, h in first[::97]:
        assert dv == pytest.approx(astro.transfer({"nodes": list(KNOWN.values())}, "leo_freeflyer", DEST, t, float(h)).dv_total)
    began = time.perf_counter()
    for n in range(20):                                         # twenty looks in a row, as the service does
        routes.flights(KNOWN, MISSION, "leo_freeflyer", START + n, START + 1500)
    assert time.perf_counter() - began < 0.5
    real, routes.astro._Route = routes.astro._Route, None       # a known departure must not be computed again
    try:
        assert routes.flights(KNOWN, MISSION, "leo_freeflyer", START, START + 1500) == first
    finally:
        routes.astro._Route = real


def test_the_ship_is_bought_only_when_a_flight_that_fits_is_near():
    at = lambda tick, **k: depot.window_near(SimpleNamespace(nodes=KNOWN, tick=tick, cfg={}), dict(MISSION, **k), (90,))
    payload, seen = depot.payload(MISSION), [t for t in range(140_500, 142_000, 50) if at(t)]
    assert seen == list(range(140_550, 140_750, 50))            # nothing else keeps enough for the landing, with room in the tanks, before 142,000
    small = [t for t in range(140_850, 142_000, 50) if at(t, landing_share=0.05, landing_burn_t=0.0)]
    assert {141_450, 141_600} <= set(small) and not set(small) & set(seen)
    dv, t, h = at(seen[0])
    assert fuel.departure_fuel(payload, True, dv, **routes.terms(MISSION)) <= fuel.TANK and t - seen[0] >= depot.AHEAD[0]
    assert at(seen[0], not_before_tick=seen[0] + 10_000) is None


def test_a_flight_whose_reserve_boils_off_on_the_way_is_not_flown():
    payload = depot.payload(MISSION)
    assert routes.lands(MISSION, payload, 4400) and not routes.lands(MISSION, payload, 6400)
    assert not any(routes.lands(dict(MISSION, landing_share=0.05), payload, h) for h in range(1200, 11_001, 200))
    now = SimpleNamespace(nodes=KNOWN, tick=141_500, cfg={})
    assert depot.window_near(now, LATE, ()) and depot.window_near(now, dict(LATE, landing_burn_t=routes.BURN_T), ()) is None


# ---- fuel
def test_the_moon_is_planned_as_before_and_the_sun_with_a_margin():
    assert routes.terms(CFG["expeditions"][-1]) == {}
    assert routes.terms(MISSION) == {"share": 0.3, "margin": 1.03}
    assert routes.terms(dict(MISSION, landing_share=0.05, route_margin=1.05)) == {"share": 0.05, "margin": 1.05}
    plain = fuel.departure_fuel(26.0, True, 4.0)
    assert fuel.departure_fuel(26.0, True, 4.0, margin=1.2) == pytest.approx(fuel.departure_fuel(26.0, True, 4.8))
    assert fuel.departure_fuel(26.0, True, 4.8) > plain
    assert fuel.departure_fuel(26.0, True, 4.0, share=0.05) < plain
    now, later = (fuel.plan(26.0, True, 4.0, wait, {"lox": 0, "lh2": 0}, {"lox": 0, "lh2": 0}, margin=1.2) for wait in (5, 80))
    assert later.target["lh2"] > now.target["lh2"]              # what boils off before departure is loaded too


# ---- the landing
MICRO_STEP = twin.load_script(PROGRAMS / f"{MICRO}.py")
SMALL = [stand.small(seed) for seed in range(40)]


def test_the_grapple_program_lands_on_small_bodies():
    for case in SMALL:
        r = stand.fly(MICRO_STEP, case)
        assert r["ok"], (case, r)


def test_without_the_grapple_or_with_the_moon_program_it_is_lost():
    bare = lambda telem, mem: {k: x for k, x in (MICRO_STEP(telem, mem) or {}).items() if k != "anchor_grapple"}
    assert {stand.fly(bare, c)["why"] for c in SMALL[:5]} == {"bounced off: no grapple"}
    moon = twin.load_script(PROGRAMS / f"{DESCENT}.py")
    assert not any(stand.fly(moon, c)["ok"] for c in SMALL[:5])


def test_the_stand_is_asked_about_the_body_itself():
    ask = descent_request("bp-1", SITE, 26.0, MICRO_SRC)
    assert (ask["blueprint_id"], ask["phase"], ask["body_node_id"], ask["script"]) == ("bp-1", "powered_descent", SITE, MICRO_SRC)
    assert ask["payload_mass_t"] == pytest.approx(26.0 + D.STAGE_DRY_T - 9.43) and 0.05 <= ask["fuel_fraction"] < 0.1


# ---- evidence and light
def test_an_asteroid_mine_is_held_by_what_nobody_measured():
    facts = evidence.BOOK["missions"]["asteroid-mine-ast_c_0048"]
    still = {n for n, f in facts.items() if "open" in f}
    assert {"longest night, ticks", "hydrogen that boils off per tick on the way", "machines on a body without gravity"} <= still
    assert facts["departure cost over the planned delta-v, permille"]["model"] == 1000 * routes.MARGIN
    assert facts["propellant a landing burns, kg"]["model"] == 1000 * routes.BURN_T
    assert facts["hydrogen that boils off per tick, millionths"]["model"] == 1e6 * routes.LOSS
    assert facts["propellant the server keeps for the landing, kg"]["model"] <= 1000 * routes.RESERVE * (D.STAGE_DRY_T + depot.payload(FIRST))
    assert all(facts.values())
    assert facts["regolith grade, permille"]["seen"] == round(1000 * 1.27)
    assert facts["battery at unpacking, percent"] == evidence.BOOK["missions"]["lunar-mine"]["battery at unpacking, percent"]
    ok, why = evidence.ready(dict(MISSION, evidence="asteroid-mine-ast_c_0048"), KNOWN[DEST], UNTAKEN)
    assert not ok and all(f"{n} (guessed)" in why for n in still) and "site field" not in why
    book = json.loads(json.dumps(evidence.BOOK))
    for f in book["missions"]["asteroid-mine-ast_c_0048"].values():
        if "open" in f:
            f.update(accepted_by="a person", accepted_for=["ast-mine-1"])
    assert evidence.ready(dict(MISSION, evidence="asteroid-mine-ast_c_0048"), KNOWN[DEST], book) == (True, "")


def test_the_target_can_be_reached_and_keeps_enough_to_land_at_the_worst_loss():
    spec = next(x for x in LIVE["expeditions"] if x["name"] == "ast-mine-1")
    held = evidence.BOOK["missions"][spec["evidence"]]
    assert held["ore in the ground at the site"]["model"] <= NEXT[spec["dest"]]["commodity_reserves_t"]["regolith"]
    ok, why = evidence.ready(spec, KNOWN[spec["dest"]], UNTAKEN)
    assert not ok and "rosier" not in why and "longest night, ticks (guessed)" in why           # a person has to take what is still open
    for tick, there in ((143_600, False), (143_800, True), (143_850, True), (144_000, False)):
        near = depot.window_near(SimpleNamespace(nodes=KNOWN, tick=tick, cfg={}), spec, ())
        assert bool(near) is there, tick
        if near:
            assert routes.burn_left(spec, depot.payload(spec), near[2]) >= routes.BURN_T and routes.arrival(near[1], near[2]) < 144_300


def test_no_plan_needs_nearly_full_tanks():
    """The first ship needed 236 to 238 of 240 t and lost 0.3 t too much while it waited."""
    load = depot.payload(FIRST)
    need = {dv: fuel.departure_fuel(load, True, dv, **routes.terms(FIRST)) for dv, _, _ in routes.flights(KNOWN, FIRST, FIRST["from"], 142_450, 142_700)}
    near_full = [dv for dv, t in need.items() if 0.95 * fuel.TANK < t <= fuel.TANK and dv <= FIRST["max_dv_km_s"]]
    assert near_full and not any(routes.fits(FIRST, load, dv) for dv in near_full)
    assert all(routes.fits(FIRST, load, dv) for dv, t in need.items() if t <= 0.9 * fuel.TANK)


def test_a_ship_leaves_with_what_the_landing_needs_and_never_with_less():
    load, dv, hours = depot.payload(FIRST), 5.7, 2200
    full, enough = routes.terms(FIRST), routes.least(FIRST, load, hours)
    assert 0 < enough["share"] < full["share"] and enough["margin"] == full["margin"]
    assert routes.burn_left(dict(FIRST, landing_share=enough["share"]), load, hours) == pytest.approx(routes.BURN_T)
    assert routes.least(dict(FIRST, landing_share=0.01), load, hours)["share"] == 0.01          # never more than was planned
    need = fuel.departure_fuel(load, True, dv, **enough)
    state = lambda q: fuel.plan(load, True, dv, 1, {c: q * r for c, r in D.HYDROLOX.items()}, {"lox": 0.0, "lh2": 0.0}, **enough).state
    assert state(need * 1.005) == "ready" and state(need * 0.99) == "missed"


def test_a_site_planned_without_nights_stops_building_when_one_is_announced():
    assert bodies.dark_ticks(0, {"ticks_to_lighting_change": None}) == 0
    assert bodies.dark_ticks(0, {"ticks_to_lighting_change": 30}) is None and not mine.night_ok(D.MINE_KIT, None)
    assert bodies.dark_ticks(28, {"ticks_to_lighting_change": 30}) == 28
    assert bodies.grades({DEST: {"revealed_deposits": {"regolith": 1.27}}}, SITE) == {"regolith": 1.27} and bodies.grades({}, SITE) is None


# ---- the charge probe
def sky(w, tick=START):
    """The fake world with real orbits and the bodies our scan found."""
    w.tick, w.orbits, w.asteroids = tick, ORBITS, json.loads(json.dumps({**FOUND, **GOAL, **NEXT, **LARGE}))
    plain, snap = w.catalog, w.snapshot
    w.catalog = lambda: (lambda c: dict(c, nodes=[dict(ORBITS.get(n["id"], {}), **n) for n in c["nodes"]]))(plain())
    w.snapshot = lambda max_age=0: dict(snap(max_age), intel={DEST: {"revealed_deposits": {"regolith": 1.27, "rare_earths": 1.33, "metals": 0.52}}})
    return w


def probing(tmp_path, **cfg):
    w = sky(FakeWorld())
    c, led = make(w, tmp_path / "l.db")
    c.growth.best = lambda v: {"wait": "test"}
    c.cfg = dict({k: x for k, x in c.cfg.items() if k != "charge_probe"}, **cfg)
    run(c, 3)
    heavy = next(i for i, b in w.bps.items() if b["name"] == D.HEAVY)
    w.asm["spent"] = dict(w._asm("spent", "lift-7", "leo_freeflyer", heavy), fuel_lox_t=8.0, fuel_lh2_t=1.3)
    c.flight.step = c.maint.step = lambda *a, **k: None         # keep the stage: here only the probe is looked at
    return w, c, led


def test_the_probe_is_off_unless_asked_for(tmp_path):
    w, c, led = probing(tmp_path)
    run(c, 20)
    assert not [k for k in w.keys if k.startswith("charge-")] and not getattr(w, "charged", [])


@pytest.mark.parametrize("kind", [None, "lose_receipts", "cut_after_send", "cut_before_send"])
def test_the_probe_reads_the_charge_from_a_refusal_and_moves_nothing(tmp_path, kind):
    w, c, led = probing(tmp_path, charge_probe=PROBE)
    w.solar_factor, w.solar_keep = 1.07, 0.31
    if kind:
        setattr(w, kind, 1)
    cash = w.cash
    run(c, 60)
    got = led.get("charge_probe:sun-1")["answer"]
    assert got["margin"] == pytest.approx(1.07, abs=0.01) and got["landing_share"] == pytest.approx(0.31 * 27.43 / D.STAGE_DRY_T, abs=0.01)
    assert w.asm["spent"]["node_id"] == "leo_freeflyer" and not w.asm["spent"]["in_transit"] and w.cash == cash
    assert len([k for k in w.keys if k.startswith("charge-")]) <= (2 if kind == "lose_receipts" else 1)
    assert all(need > 1.3 * 240 for _, _, need, _ in w.charged)


def test_the_probe_never_asks_for_a_flight_any_ship_could_make():
    for body in FOUND:
        for tick in range(140_700, 143_000, 230):
            best = routes.impossible(KNOWN, "leo_freeflyer", body, tick)
            for late in range(6):
                dv = astro.transfer({"nodes": list(KNOWN.values())}, "leo_freeflyer", body, tick + late, float(best[0])).dv_total
                assert routes.EMPTY_T * (2.718281828 ** (dv / D.STAGE_VE) - 1) > 1.29 * fuel.TANK


def test_the_live_refusal_is_understood():
    from company.experiment import QUOTE
    said = ("Lambert mission requires 260.3t propellant (cruise 226.8t + arrival EDL reserve 33.5t, \u0394v 5831 m/s), exceeding active tank capacity 240.0t "
            "\u2014 wait for optimal synodic window")                   # tick 135790
    assert QUOTE.search(said).groups() == ("260.3", "226.8", "33.5", "5831")
    assert QUOTE.search("Lambert mission requires 300.0t propellant (cruise 300.0t, \u0394v 6000 m/s)").groups() == ("300.0", "300.0", None, "6000")


# ---- the ranking
def test_the_ranking_puts_the_body_that_can_be_reached_first(tmp_path, capsys):
    from tools import rank_bodies as R
    snap = {"discovered_asteroids": FOUND, "tick": START, "intel": {DEST: {"revealed_deposits": {"regolith": 1.27, "rare_earths": 1.33}}}}
    rows = R.rank(snap, START, at=START + 1300, also=("nea_apophis",))
    assert rows[0]["body"] == DEST and rows[0]["grades_seen"] and {r["body"] for r in rows} == {DEST, "ast_m_0119", "nea_apophis"}
    f = rows[0]["flights"][routes.RESERVE]
    v = SimpleNamespace(nodes=KNOWN, tick=START, cfg={})
    assert f["flown"] and f["depart"] <= 140_800 and f["land"] == routes.arrival(f["depart"], f["hours"]) and f["value_usd"] > 1e7
    near = depot.window_near(v, MISSION, ())                    # the service looks 130 ticks ahead, the ranking further: never later than it
    assert f["land"] <= routes.arrival(near[1], near[2])
    assert all(not x["flown"] for r in rows for s, x in r["flights"].items() if s == 0.05 and x["hours"] > 1000 and x["burn_t"][1] < 2.9)
    path = tmp_path / "found.json"
    path.write_text(json.dumps(FOUND))
    R.main(["--file", str(path), "--tick", str(START), "--at", str(START + 900)])
    out = capsys.readouterr().out
    assert DEST in out and "ast_m_0119" in out and "*" in out
    with pytest.raises(SystemExit):
        R.main(["--file", str(path)])


def test_an_ore_that_runs_out_ends_the_growth_of_the_simulated_mine():
    from tools import rank_bodies as R
    rich, poor = (R.worth(1.0, 260.0, {"regolith": 1.27, "rare_earths": 1.33}, {"regolith": t, "rare_earths": t}, 400)[-1] for t in (1e6, 60.0))
    assert rich > 2 * poor > 0


# ---- the whole mission
@pytest.mark.parametrize("spec,start,kind,at", [(MISSION, START, None, 0), (LATE, 141_350, None, 0)] + [
    (MISSION, START, kind, at) for kind in ("lose_receipts", "cut_after_send", "cut_before_send") for at in (2, 20, 40, 60, 80, 200, 640)])
def test_a_mission_flies_to_the_asteroid_and_starts_a_mine(w, tmp_path, spec, start, kind, at):
    sky(w, start)
    home = f"site:{spec['dest']}:0.0:0.0"
    c, led = landing(w, tmp_path)
    del c.expedition.window                                     # the real one, not the stub of the lunar tests
    c.cfg = dict(c.cfg, expeditions=[spec], abandoned=["moon-mine-1"])
    w.inv["leo_freeflyer"] = {"structural_parts": 100.0, "avionics": 20.0}
    w.strict_mix, w.dodging, w.tank_leak = True, 0.43, 0.0022
    w.solar_factor = 1.18                                       # dearer than planned: that is what the margin is for
    seen, e = [], None
    c.expedition.log = lambda event, **k: seen.append((event, k))
    run(c, at)
    if kind:
        setattr(w, kind, 2)
    for _ in range(60):
        run(c, 60)
        e = (led.get("expeditions") or [None])[0]
        if e and e.get("done"):
            break
    assert e and e["done"] and not e.get("lost"), (e, seen[-3:])
    assert e["site"] == home and len([x for x in w.departures if x[1] == home]) == 1 and e["tankers"] <= 5
    assert e["down"] - e["sent"] > 100 and e["flight_ticks"] >= e["down"] - e["sent"] - 5
    assert any(k.startswith(f"descent@{home}") for k in led.get("qualified"))
    flown = [x for x in w.charged if x[2] <= x[3]]
    assert len(flown) == 1 and flown[0][3] <= 240.01
    for x, q in {"structural_parts": 60.0, "avionics": 10.0}.items():       # this world has no smelting: what the first machines would make
        w.inv[home][x] = w.inv[home].get(x, 0.0) + q
    run(c, 90)
    there = [a for a in w.asm.values() if a["node_id"] == home]
    assert "mn-parts-s-951" in {a["label"] for a in there} and {a["label"].split("-")[1] for a in there} >= {"parts", "ore", "smelt"}
    assert not any(D.is_rocket(a["label"]) for a in there) and min(w.inv[home].values()) > -1e-6


STRANDED = dict(fuel_lox_t=154.7, fuel_lh2_t=2.9, health=0.68, flight_programs={"ascent": "a"})       # tick 143,694


@pytest.mark.parametrize("start,leak,kind", [(143_760, 0.0040, None), (143_800, 0.0022, None), (143_800, 0.0040, "lose_receipts"),
                                             (143_760, 0.0030, "cut_after_send"), (143_800, 0.0040, "cut_before_send")])
def test_the_ship_that_missed_its_window_leaves_for_another_body_within_what_was_approved(w, tmp_path, start, leak, kind):
    sky(w, start)
    c, led = landing(w, tmp_path)
    del c.expedition.window
    spec = next(x for x in LIVE["expeditions"] if x["name"] == "ast-mine-1")
    c.cfg = dict(LIVE, expeditions=[spec])
    w.inv["leo_freeflyer"] = {"structural_parts": 2327.0, "avionics": 76.0, "lox": 55.0, "silicon": 4.0, "metals": 4139.0}
    w.strict_mix, w.dodging, w.tank_leak, w.solar_factor = True, 0.43, leak, 1.03
    c.growth.best = lambda v: {"wait": "test"}
    run(c, 2)
    ids = {b["name"]: i for i, b in w.bps.items()}
    soft = next(i for i, p in w.fsw.items() if p["name"] == MICRO)
    w.asm["ship"] = dict(w._asm("ship", "lift-880", "leo_freeflyer", ids[D.HEAVY]), **dict(STRANDED, flight_programs={"ascent": "a", "powered_descent": soft}))
    w.asm["yard"] = w._asm("yard", "yd-9a", "leo_freeflyer", "x")
    w.kits["kk"] = {"kit_id": "kk", "label": "mn-parts-s-951", "node_id": "leo_freeflyer", "blueprint_id": ids[D.MINE_KIT]}
    led.set("expeditions", [{"id": "f880", "name": "ast-mine-1", "rocket": "ship", "label": "lift-880", "kits": ["mn-parts-s-951"], "since": 142_402,
                             "tries": {"fuel-142570": 4}, "tankers": 5}])
    led.set("mission_spend", {"ast-mine-1": {"ships": 1, "tankers": 5, "usd": 4_607_740.0}})
    vars(c.growth).pop("_supply", None)

    def best(v):
        p = c.growth._supply(v) or c.growth._tanker(v)
        return p if p and (approvals.mission(led, p, c.cfg) or not p.get("tanker_for")) else {"wait": "test"}
    c.growth.best = best
    if kind:
        run(c, 80)
        setattr(w, kind, 2)
    for _ in range(8):
        run(c, 60)
        e = led.get("expeditions")[0]
        if e.get("down"):
            break
    used = led.get("mission_spend")["ast-mine-1"]
    assert e.get("down") and not e.get("lost") and [x[1] for x in w.departures] == [f"site:{spec['dest']}:0.0:0.0"], (e, used, w.departures)
    assert used["usd"] <= 5_000_000 and used["ships"] == 1 and used["tankers"] <= 6
    assert len([x for x in w.charged if x[2] <= x[3]]) == 1


@pytest.mark.parametrize("name,start,leak,kind,at", [("ast-mine-3", 152_050, 0.0022, None, 0), ("ast-mine-3", 152_060, 0.0040, None, 0), ("ast-mine-3", 152_060, 0.0030, "lose_receipts", 40),
                                                     ("ast-mine-4", 154_180, 0.0022, None, 0), ("ast-mine-4", 154_180, 0.0040, None, 0), ("ast-mine-4", 154_180, 0.0030, "cut_after_send", 60),
                                                     ("ast-mine-4", 154_190, 0.0030, "cut_before_send", 90)])
def test_the_next_mines_are_flown_as_configured_and_approved(w, tmp_path, name, start, leak, kind, at):
    sky(w, start)
    c, led = landing(w, tmp_path)
    del c.expedition.window
    spec = next(x for x in LIVE["expeditions"] if x["name"] == name)
    c.cfg = dict(LIVE, expeditions=[spec])
    home = f"site:{spec['dest']}:0.0:0.0"
    w.inv["leo_freeflyer"] = {"structural_parts": 2300.0, "avionics": 70.0, "lox": 60.0, "silicon": 0.7, "metals": 4100.0}
    w.strict_mix, w.dodging, w.tank_leak, w.solar_factor = True, 0.43, leak, 1.03
    c.review_growth = True                                      # as live: only the named approval lets the ship and its tankers fly
    seen = []
    c.expedition.log = lambda event, **k: seen.append((event, k))
    run(c, at)
    if kind:
        setattr(w, kind, 2)
    for _ in range(12):
        run(c, 60)
        e = next((e for e in led.get("expeditions") or [] if e["name"] == name), {})
        if e.get("down"):
            break
    used = (led.get("mission_spend") or {}).get(name)
    print(name, start, leak, kind, "sent", e.get("sent"), "down", e.get("down"), "spend", used, "charged", [tuple(round(y, 1) for y in x[2:]) for x in w.charged])
    assert e.get("down") and not e.get("lost") and [x[1] for x in w.departures if x[1] == home] == [home], (e, used, seen[-4:])
    assert used["ships"] == 1 and used["tankers"] <= 6 and used["usd"] <= LIVE["approved_missions"][name]["max_usd"]
    assert len([x for x in w.charged if x[2] <= x[3]]) == 1


def test_no_ship_is_bought_for_a_body_that_gets_too_hot_or_was_dug_empty():
    specs = {x["name"]: x for x in LIVE["expeditions"]}
    for name in ("ast-mine-3", "ast-mine-4"):
        spec, there = specs[name], KNOWN[specs[name]["dest"]]
        assert evidence.ready(spec, there) == (True, "")
        dug = dict(there, ore_left_t=dict(there["ore_left_t"], metals=50_000.0))
        assert "metals are left" in evidence.ready(spec, dug)[1]
        assert not evidence.ready(spec, dict(there, ore_left_t={}))[0]
    ok, why = evidence.ready(specs["ast-mine-2"], KNOWN["ast_s_0026"])
    assert not ok and "closest to the Sun" in why
    assert 385 < bodies.hottest_k(KNOWN["ast_s_0026"]) < 395 and bodies.hottest_k(ORBITS["malapert_ridge"]) is None


def test_a_ship_in_flight_for_months_is_not_called_lost(w, tmp_path):
    c, led = landing(w, tmp_path)
    c.cfg = dict(c.cfg, expeditions=[MISSION])
    led.set("expeditions", [{"id": "f2", "name": "ast-mine-1", "rocket": "gone", "label": "gone", "kits": [], "since": 1, "tries": {}, "sent": w.tick, "flight_ticks": 700}])
    now = c.look()
    for later, lost in ((700, None), (755, None), (790, True)):
        now.tick = led.get("expeditions")[0]["sent"] + later
        c.expedition._one(now, led.get("expeditions")[0])
        assert led.get("expeditions")[0].get("lost") is lost, later


@pytest.fixture
def w():
    return FakeWorld()
