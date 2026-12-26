"""What every methane mission has to show before it may leave, beyond its own flight and money tests.

Each rule stands for something that would waste a ship that flew well: no radio while the mine must grow, a program or a design the server does not
hold, no room left for machine groups, or a mine that only starts when everything goes right. Live facts are in launch-facts.json; a new mission needs its body there."""
import json
import math
import multiprocessing as mp
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pytest

from company.mine import MAX_SITE as LIMIT          # read before any test runs: a simulation in the same process changes it

HERE = Path(__file__).resolve().parent / "fixtures"
FACTS = json.loads((HERE / "launch-facts.json").read_text())
CFG = json.loads(Path(os.environ.get("LAUNCH_CONFIG") or Path.cwd() / "company" / "config.json").read_text())
SPECS = {x["name"]: x for x in CFG["expeditions"] if str(x.get("ship")).startswith("methane_ship")}
# A body near 2 AU gets a third of our sunlight, and its mine starts slowly: $0.13B after 500 ticks of a bad day, $1.9B after 900, $18B after 1,400. It is judged
# at 900 ticks, by 60 times what its own ship may cost, and only if it is large and reached early. The price: rivals have 400 more ticks to come.
FAR = set()
BUILT = {"methane-67"}          # in orbit with 447 t since tick 163,607: only three more tankers are bought. Its mine starts slowly, so it is judged after 900 ticks too, and by all it may cost
# Bodies for the ships with two and three stages. Each is judged at the ticks its mine has from the last landing to the end of the epoch, by 60 times what its ship may cost; the least such time, by name.
LEFT, END = {'methane-71': 3350, 'methane-72': 3800, 'methane-73': 4600, 'methane-74': 3700}, 171_360
LATER = FAR | BUILT | set(LEFT)
# The rule for every mission whose last landing leaves less than 500 ticks to END. The company goes on after END, but only as long as its approval runs, so such a
# mine is judged at 900 ticks if the approval covers them, on the same bad day, and by more than the others: 60 times its whole grant, with a rival digging from our landing on.
RIVAL = [(0, 0.0), (330, 0.10), (440, 0.50), (640, 0.90), (900, 1.0)]          # ticks since a rival's landing, share of the ore it has dug by then
# Small bodies, an exception and no wider than these words: ships may go to small asteroids (under 0.35 Mt) that fail the rival rule, if they bring at least 8 times their cost
# on a bad day, for up to $120M in total.
# Such a mission is judged by the value of its mine at the end of the mandate, on the same bad day and without a rival. Every other rule stays.
SMALL, SMALL_MT, SMALL_TIMES, SMALL_USD = {f"methane-{i}" for i in (95, 97, 98, 99, 100, 101, 102, 103, 104, 107)}, 0.35e6, 8, 120e6
# Two bodies slightly above 0.35 Mt, a second exception, for these two alone: ships may go to ast_m_0395 and ast_s_0275 for up to $12.5M each, although both fail the rival rule.
# Such a mission is judged by the rule for late landings as it stands, 900 ticks of a bad day and 60 times its grant, but without the rival. Every other rule stays.
TWO, TWO_USD = {"methane-105": "ast_m_0395", "methane-106": "ast_s_0275"}, 12.5e6
START, GROW, CONE, GROUPS = 200, 450, 3.5, 2048          # ticks a mine needs in contact at first, and until it is grown; degrees from the Sun; machine groups a company may hold


def nodes(*names):
    from company import bodies
    from tools import asteroid_mission as A
    known = {**FACTS["old"], **{b: x["node"] for b, x in FACTS["bodies"].items()}}
    return {"nodes": [*(n for n in A.M.CAT["nodes"] if n["id"] not in names), *(bodies.node(known[b]) for b in names)]}


def angle(body, tick):
    """Degrees between the body and the Sun, seen from Earth."""
    from company import astro
    cat, h = nodes(body), tick * astro.TICK_H
    e, x = astro._helio("earth", h)[0], astro.node_state(cat, body, h)[0]
    to, sun = astro._sub(x, e), tuple(-q for q in e)
    return math.degrees(math.acos(max(-1.0, min(1.0, astro._dot(to, sun) / astro._norm(to) / astro._norm(sun)))))


def landings(spec):
    """First and last tick on which a flight that the mission code accepts would land."""
    from company import bodies, depot, routes
    from tests import measured_world as M
    known, load, first = {**M.KNOWN, spec["dest"]: bodies.node(FACTS["bodies"][spec["dest"]]["node"])}, depot.payload(spec), spec["not_before_tick"]
    down = [routes.arrival(t, h) for dv, t, h in routes.flights(known, spec, spec["from"], first, first + 260)
            if dv <= spec["max_dv_km_s"] and routes.lands(spec, load, h) and routes.fits(spec, load, dv) and routes.keeps(spec, load, dv, h)]
    return min(down), max(down)


def silent(name, land, ticks=GROW):
    """Ticks without contact after a landing, with a small margin."""
    return [t for t in range(land - 10, land + ticks, 5) if angle(SPECS[name]["dest"], t) < CONE + 0.3]


def taken(x):
    """Share of the ore a rival has dug x ticks after it landed."""
    for (a, p), (b, q) in zip(RIVAL, RIVAL[1:]):
        if x <= b:
            return p + (q - p) * (x - a) / (b - a)
    return 1.0


def late(name, last):
    """True for a landing so close to END that 500 ticks pass it. A mission with a judging time of its own is not meant."""
    return name not in LATER and last + 500 > END


def grow(case):
    """A mine on its true orbit with an empty hull. Runs in a process of its own, because the patches would stack up."""
    name, land, ore, look, output, sun, places, ticks, *gap = case
    from company import mine as P
    from tests import test_mine_planner as T
    from tools import native_ore as N
    spec = SPECS[name]
    body, m, fact = spec["dest"], spec["mine"], FACTS["bodies"][spec["dest"]]
    load, step, apply, hot, used = N.M.Blueprint.load, N.M.Complex.step, N.Server.apply, [0.0, 999.0], (set(), set())

    def slower(self, recipe, **k):
        kw, heat, n = load(self, recipe, **k)
        return kw, heat, n * (output if recipe in ("fabricate_parts", "fabricate_avionics", "alloy_niobium_nozzles") else 1.0)

    def watched(self, *a, **k):
        step(self, *a, **k)
        temps = [x.temp for x in self.asms if x.health > 0.05]
        hot[:] = max(hot[0], *temps), min(hot[1], *temps)

    def noted(self, acts):
        used[0].update(a["program_id"] for a in acts if a.get("kind") == "bind_site_autonomy")
        used[1].update(a["blueprint_id"] for a in acts if a.get("kind") == "build_assembly")
        return apply(self, acts)
    if gap:                                  # no orders reach the mine from gap[0] to gap[1]; what stands there works on
        plan, clock = N.P.plan, [land]
        inner = watched

        def watched(self, *a, **k):
            clock[0] += 1
            inner(self, *a, **k)
        N.P.plan = lambda site, view, mem: ([], mem) if gap[0] <= clock[0] <= gap[1] else plan(site, view, mem)
    N.M.Blueprint.load, N.M.Complex.step, N.Server.apply = slower, watched, noted
    T.Server.designs = [d for d in P.BLUEPRINTS if sun or "sun" not in d]
    scrap = {"methane_ship_650": 31.9}.get(spec["ship"], 24.4) * 0.71 * FACTS["hull"].get(name, 0.0)          # tonnes
    N.CARGO, N.M.SCRAP = spec["cargo"], {"metals": 0.6 * scrap, "structural_parts": max(1e-6, 0.4 * scrap)}          # nothing, but for a mission that says it needs the hull
    cat, seen = nodes(body), {}

    def light(t):
        k = (land + int(t)) // 10
        if k not in seen:
            N.A._FLUX.clear()
            seen[k] = N.A.flux(body, 10 * k, cat)
        return seen[k]
    ores = {o: float((m["least_ore_t"] if ore.startswith("least") else fact["ore"]).get(o, 0.0)) for o in N.ORES}
    more = {k: m[k] for k in ("sun", "nozzle_start", "preserve", "refit", "spare", "alloy") if k in m}
    if ore.endswith("end"):          # the simulator cannot take worn machines apart, which the planner orders once the ore is gone; without it they stay there, worth nothing
        more.pop("refit", None)
    full = dict(ores)

    def shared(i, _):
        if ore.endswith("rival"):
            ores.update({o: q * (1.0 - taken(i)) for o, q in full.items()})
        return False
    out, srv = N.run(ores, m.get("grades") or fact["grades"], ticks=ticks, units=m["night_units"], switch=m["switch_units"], nozzles=True, dark=m["dark_ticks"], look=look, places=places, orbit=light, more=more, stop=shared)
    return {"n": out[-1][0], "usd": out[-1][1], "groups": max(o[2] for o in out), "hot": hot[0], "cold": hot[1], "wrecks": sum(x.units for x in srv.cx.asms if x.health <= 0.05), "programs": sorted(used[0]), "designs": sorted(used[1])}


@pytest.fixture(scope="module")
def runs():
    """All mines at once: one process per case, four at a time."""
    cases = {}
    for n, s in SPECS.items():
        first, last = landings(s)
        cases.update({(n, "bad day"): (n, last, "least", 8, 0.5, True, 1500, END - last if n in LEFT else 900 if n in LATER else 500), (n, "late sun"): (n, last, "least", 3, 0.5, False, 1500, 500), (n, "all ore"): (n, first, "all", 3, 0.5, True, 1500, 500)})
        if late(n, last):
            cases[n, "rival"] = (n, last, "least, rival", 8, 0.5, True, 1500, 900)
        if n in TWO:
            cases[n, "alone"] = (n, last, "least", 8, 0.5, True, 1500, 900)
        if n in SMALL:
            cases[n, "end"] = (n, last, "least, end", 8, 0.5, True, 1500, CFG["mandate"]["until_tick"] - last)
        dark = silent(n, last)
        if dark:
            far = 1_400 if n in FAR | set(LEFT) else 900         # a slow mine is delayed by 100-200 ticks: a third of its value after 900 ticks, all of it after 1,400
            cases.update({(n, "in contact"): (n, last, "least", 3, 0.5, True, 1500, far), (n, "radio gap"): (n, last, "least", 3, 0.5, True, 1500, far, dark[0], dark[-1] + 200)})
    with ProcessPoolExecutor(max(4, min(16, os.cpu_count() or 4)), mp_context=mp.get_context("spawn"), max_tasks_per_child=1) as ex:
        return dict(zip(cases, ex.map(grow, cases.values())))


ALL = pytest.mark.parametrize("name", list(SPECS))


@pytest.mark.parametrize("body", [*FACTS["old"]])
def test_the_radio_rule_agrees_with_what_was_seen(body):
    assert all(angle(body, t) < CONE for t in FACTS["blind"].get(body, [])) and all(angle(body, t) >= CONE for t in FACTS["seen"].get(body, []))


@ALL
def test_the_mine_can_be_reached_by_radio_while_it_starts_and_a_later_gap_costs_little(runs, name):
    """A gap once the mine runs by itself only delays it, and is simulated; in the first 200 ticks one of more than 10 ticks leaves a few machines alone."""
    first, last = landings(SPECS[name])
    early = [t for x in (first, last) for t in silent(name, x, START)]
    assert not early or early[-1] - early[0] <= 10, f"no contact from {early[0]} to {early[-1]}, landings {first}-{last}"
    if (name, "radio gap") in runs:
        a, b = runs[name, "in contact"], runs[name, "radio gap"]
        print(name, "last landing", last, "no contact from", silent(name, last)[0], "value %.2f -> %.2f $B" % (a["usd"] / 1e9, b["usd"] / 1e9))
        assert b["usd"] >= 0.9 * a["usd"] and not b["wrecks"], (a, b)


@ALL
def test_the_server_holds_every_program_and_design_the_mine_uses(runs, name):
    for (n, case), r in runs.items():
        if n == name:
            assert set(r["programs"]) <= set(FACTS["programs"]) and set(r["designs"]) <= set(FACTS["designs"]), (case, r)
    assert SPECS[name]["ship"] in FACTS["designs"] and set(SPECS[name]["kits"]) <= set(FACTS["designs"]) and "descent_micro_v3" in FACTS["flight_sw"]


@ALL
def test_it_grows_with_the_least_ore_half_the_output_an_empty_hull_and_slow_rounds(runs, name):
    if name in SMALL:                        # the exception for small bodies, at the top of this file. No wrecks while it grows; at the end some machines are worn out and count for nothing
        most = max(7.5e6, CFG["approved_missions"].get(name, {}).get("max_usd", 0))
        print(name, "value at the end $%.0fM, needed $%.0fM" % (runs[name, "end"]["usd"] / 1e6, SMALL_TIMES * most / 1e6))
        for other in SPECS[name].get("or", ()):          # a body it may take over (company/target.py) must be worth as much to this ship, at its own price
            assert other in SMALL and runs[other, "end"]["usd"] >= SMALL_TIMES * most, (other, runs[other, "end"])
        assert runs[name, "end"]["usd"] >= SMALL_TIMES * most and not runs[name, "bad day"]["wrecks"] and not runs[name, "rival"]["wrecks"], (runs[name, "end"], runs[name, "rival"])
        return
    if name in TWO:                          # the exception for two bodies, at the top of this file
        last, r, most = landings(SPECS[name])[1], runs[name, "alone"], max(7.5e6, CFG["approved_missions"].get(name, {}).get("max_usd", 0))
        print(name, "without a rival $%.0fM, needed $%.0fM; with one $%.0fM" % (r["usd"] / 1e6, 60 * most / 1e6, runs[name, "rival"]["usd"] / 1e6))
        assert CFG["mandate"]["until_tick"] >= last + 900 and r["usd"] >= 60 * most and not r["wrecks"] and not runs[name, "rival"]["wrecks"] and not runs[name, "bad day"]["wrecks"], (last, r)
        for other in SPECS[name].get("or", ()):          # there it is a ship to a small body, under the first exception and out of its $120M
            assert other in SMALL and runs[other, "end"]["usd"] >= SMALL_TIMES * most, (other, runs[other, "end"])
        return
    if (name, "rival") in runs:              # the rule for late landings, at the top of this file
        last, r = landings(SPECS[name])[1], runs[name, "rival"]
        most = max(7.5e6, CFG["approved_missions"].get(name, {}).get("max_usd", 0))
        assert CFG["mandate"]["until_tick"] >= last + 900 and r["usd"] >= 60 * most and not r["wrecks"], (last, r)
        return
    r = runs[name, "bad day"]                # everything goes wrong together: it must still be worth 60 times the most a ship may cost ($7.5M)
    most = max(7.5e6, CFG["approved_missions"].get(name, {}).get("max_usd", 0)) if name in LATER else 7.5e6
    assert r["usd"] >= 60 * most and not r["wrecks"], r


@ALL
def test_no_machine_overheats_or_freezes(runs, name):
    for (n, case), r in runs.items():
        assert n != name or (218.0 < r["cold"] and r["hot"] < 385.0), (case, r)


@ALL
def test_it_starts_without_the_sun_designs_or_they_are_all_registered(runs, name):
    """Some landings (ast_m_0107, and ast_s_0202 after tick 159,600) only grow on the six designs for constant sunlight, so those must be there."""
    from company import mine as P
    alone, six = runs[name, "late sun"]["n"] >= 1_000, {*P.SUN, "mn_bank_sun_v1"} <= set(FACTS["designs"])
    print(name, "grows on the usual designs" if alone else "NEEDS the sun designs")
    assert alone or six, runs[name, "late sun"]



def test_a_ship_left_out_of_the_count_is_one_that_cannot_leave():
    from company import evidence
    for n in FACTS["stays"]:
        assert not evidence.ready(SPECS[n], nodes(SPECS[n]["dest"])["nodes"][-1])[0], n


def test_only_the_light_ships_rely_on_their_hull_and_on_less_than_any_hull_gave():
    seen = [15.5, 14.3, 13.0, 12.5]          # tonnes from mx-5, mx-4, mx-1 and mx-7
    assert set(FACTS["hull"]) <= {"methane-37", "methane-38", "methane-40", "methane-42", "methane-41", "methane-43", "methane-26", "methane-46", "methane-44", "methane-26", "methane-14", "methane-57", "methane-54", "methane-55", "methane-56", "methane-58", "methane-67", "methane-9", "methane-73", "methane-72", "methane-71", "methane-74", "methane-75", "methane-77", "methane-78", "methane-83", "methane-84", "methane-85", "methane-92", "methane-93", "methane-89", "methane-86", "methane-88", "methane-91", "methane-95", "methane-98", "methane-99", "methane-100", "methane-102", "methane-103", "methane-97", "methane-101", "methane-104", "methane-105", "methane-106", "methane-107"} and max(FACTS["hull"].values()) * 0.71 * 24.4 < 0.85 * min(seen)


def test_every_mission_left_out_of_the_count_has_its_reason():
    assert set(FACTS["stays"]) <= set(FACTS["out"]) <= set(SPECS) and all(len(why) > 20 for why in FACTS["out"].values())


def test_all_mines_together_leave_room_for_machine_groups(runs):
    print("groups held", FACTS["groups"], "wanted", {n: runs[n, "all ore"]["groups"] for n in SPECS}, "limit", LIMIT)
    need = {n: runs[n, "all ore"]["groups"] for n in SPECS if n not in FACTS["out"]}          # what has landed is in the held count; the others cannot go
    assert FACTS["groups"] + sum(need.values()) <= LIMIT < GROUPS, (FACTS["groups"], need, LIMIT)


def test_the_rule_for_late_landings_is_used_only_where_500_ticks_pass_the_end(runs):
    assert {n for n, case in runs if case == "rival"} == {n for n, s in SPECS.items() if n not in LATER and landings(s)[1] > END - 500}
    assert [taken(x) for x in (0, 330, 440, 900, 2_000)] == [0.0, 0.10, 0.50, 1.0, 1.0]


def test_the_exception_for_two_bodies_holds_only_these_two():
    assert TWO == {"methane-105": "ast_m_0395", "methane-106": "ast_s_0275"} and TWO_USD == 12.5e6 and not set(TWO) & (SMALL | LATER)
    for n, body in TWO.items():
        assert SPECS[n]["dest"] == SPECS[n]["body"] == body and CFG["approved_missions"].get(n, {}).get("max_usd", 0) <= TWO_USD, n
        assert [s["name"] for s in SPECS.values() if s["dest"] == body] == [n]                       # one ship each
    said = Path(__file__).read_text().split("TWO, TWO_USD")[0]
    assert "ast_m_0395" in said and "for up to $12.5M each, although both fail the rival rule" in said


def test_the_exception_for_small_bodies_is_no_wider_than_what_was_allowed():
    assert (SMALL_MT, SMALL_TIMES, SMALL_USD) == (0.35e6, 8, 120e6) and SMALL == {f"methane-{i}" for i in (95, 97, 98, 99, 100, 101, 102, 103, 104, 107)} and not SMALL & LATER
    for n in SMALL:
        assert sum(FACTS["bodies"][SPECS[n]["dest"]]["ore"].values()) < SMALL_MT and SPECS[n].get("body") == SPECS[n]["dest"], n
    also = {n for n in TWO if set(SPECS[n].get("or", ())) & SMALL}          # such a ship may end at a small body
    assert sum(CFG["approved_missions"].get(n, {}).get("max_usd", 0) for n in SMALL | also) <= SMALL_USD
    said = Path(__file__).read_text().split("SMALL, SMALL_MT")[0]
    assert "under 0.35 Mt" in said and "up to $120M in total" in said


def test_only_a_large_body_reached_in_time_is_judged_later():
    for n in FAR:
        assert sum(FACTS["bodies"][SPECS[n]["dest"]]["ore"].values()) > 8e6 and landings(SPECS[n])[1] <= 171_360 - 5_000          # the end of the epoch: such a mine is grown after 1,100 ticks


def test_a_ship_with_more_stages_goes_only_to_its_own_large_body_with_the_time_that_was_judged():
    for n, least in LEFT.items():
        assert SPECS[n]["ship"] in ("methane_ship_970", "methane_ship_1290") and sum(FACTS["bodies"][SPECS[n]["dest"]]["ore"].values()) > 5e6 and END - landings(SPECS[n])[1] >= least, n


def test_a_ship_that_stands_in_orbit_is_judged_later_only_with_time_left():
    for n in BUILT:
        assert sum(FACTS["bodies"][SPECS[n]["dest"]]["ore"].values()) > 5e6 and landings(SPECS[n])[1] <= 171_360 - 5_000
