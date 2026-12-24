"""Where could another mine stand, and could it pay before the horizon? Lunar sites and small bodies. Offline.

    .venv/bin/python -m tools.colony_resources

Three kinds of ore figure are never mixed:
  measured   dug until it ran out: malapert_ridge only
  published  tonnes the server states for a body, once a belt scan has found it
  inferred   everything else. A survey grade says how rich the ground is, not how much of it there is.

Imports the simulator and its test server: never import from the telemetry loop.
"""
from concurrent.futures import ProcessPoolExecutor
import json
import math
import sqlite3

from company import mine as planner, mining
from tools import asteroid_mission as flight, colony_frame, mine_calibration, mine_replay as mr, world_state

BOOKED = 2_258_771           # USD, moon-mine-4: one ship and two tankers
CAP = 4_600_000              # USD, the most the operator allowed for moon-mine-5
PREPARE = 71                 # ticks from the start of moon-mine-4 to its departure
LEAD = 89                    # ... and to its landing
CYCLE, LIT, DARK = 82, 54, 28   # light at the ridge. The rim is taken to have the same
LAND = 7                     # ticks after sunrise at which a ship comes down, as moon-mine-4 did
RESERVES = (0., 1_000., 2_100., 5_000., 20_000., 100_000., 3e6)      # tonnes of regolith
LIKE_MALAPERT = 2_100.
STRESS_CREDIT = .5
AHEAD = 3_000                # ticks past the horizon in which a later flight to a small body is looked for
SCOUT_USD, SCOUT_BOM = 89_000, {"structural_parts": 6.0, "avionics": 1.58}
POLAR = 85.                  # degrees; only sites this near a pole can have a night as short as the ridge's


# ------------------------------------------------------------------ what the ledger holds
def recorded(ledger):
    """(survey cells, small bodies a scan has found)"""
    db = sqlite3.connect(ledger.resolve().as_uri()+"?mode=ro&immutable=1", uri=True)
    try:
        row = db.execute("select v from kv where k='geoscan'").fetchone()
        found = {}
        for v, in db.execute("select v from kv where k like 'belt_scan:%'"):
            found.update((json.loads(v) or {}).get("found") or {})
        return json.loads(row[0]) if row else {}, found
    finally:
        db.close()


def lost(ledger, node):
    """What the ledger says of a mine that has no factory left, or None: ticks of the landing, the last build and the first report, machines built."""
    db = sqlite3.connect(ledger.resolve().as_uri()+"?mode=ro&immutable=1", uri=True)
    try:
        if not db.execute("select 1 from sqlite_master where name='notes'").fetchone():
            return None
        first, last = db.execute("select min(tick),max(tick) from notes where planner='mine' and reason like ?", (f"{node}: no fabricator%",)).fetchone()
        orders = [(k, t, st, json.loads(a), json.loads(r or "[]")) for k, t, st, a, r in
                  db.execute("select key,tick,state,actions,receipts from orders where key like ?", (f"mine-{node}-%",))]
    finally:
        db.close()
    deployed, builds, _, _ = world_state.receipts(orders, node)
    made = deployed+builds
    if first is None or not made or max(r["tick"] for r in made) > last:         # a later kit may have started it again
        return None
    return dict(landed=min(r["tick"] for r in made), last_build=max(r["tick"] for r in made), reported=first, machines=sum(r["units"] for r in made))


# ------------------------------------------------------------------ lunar sites
def longest_night():
    """Dark ticks the weakest machine in use survives, by the proved night gate."""
    used = {planner.blueprint_for(t, z) for t in planner.TASKS+("bank",) for z in "sf"}
    return max((d for d in range(1, 60) if all(planner.night_ok(b, d) for b in used)), default=0)


def landing(node, now, lead=LEAD):
    """(tick, assumed) of the first landing after `lead` that comes LAND ticks after a sunrise.

    The catalog gives the next change of light only; the cycle after it is the ridge's."""
    change, flux = node.get("ticks_to_lighting_change"), node.get("solar_flux")
    if change is None or flux is None:
        return None
    rise = now+change if flux <= 0 else now+change+DARK
    down = rise+LAND
    while down < now+lead:
        down += CYCLE
    while down-CYCLE >= now+lead:
        down -= CYCLE
    return down


def grounds(base, grades, cargo, reserves=RESERVES, hull=1.):
    """The same landing over every deposit. Rare earths outlasted regolith at the one site that was mined, so only regolith is limited."""
    site = base.but(phase=LAND, regolith=grades.get("regolith", 0.), rare=grades.get("rare_earths", 0.), rare_yield=1., stock=(), shared_t=math.inf,
                    rare_t=math.inf, cargo=tuple(sorted(cargo.items())), hull=tuple((c, max(1e-6, q*hull)) for c, q in base.hull))
    return [site.but(regolith_t=r) for r in reserves]


def _run(job):
    ground, ticks = job
    r = mr.replay(ground, ticks)
    return {k: r[k] for k in ("units", "listed", "stock_usd", "start_usd", "series", "mined")}


def replays(jobs, workers=2):
    if workers < 2 or len(jobs) < 2:
        return [_run(j) for j in jobs]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(_run, jobs))


def break_even(reserves, values):
    """Smallest deposit from which the mission pays, between grid points by straight line. None: at no deposit within the horizon."""
    last = None
    for r, v in zip(reserves, values):
        if v >= 0:
            if last is None or last[1] >= 0:
                return float(r)
            return round(last[0]+(r-last[0])*-last[1]/(v-last[1]))
        last = r, v
    return None


def telling(reserves, runs, margin=2):
    """{reserve: first tick after landing at which its machine count departs from the largest deposit's for good}"""
    full, out = runs[-1]["series"], {}
    for r, run in zip(reserves[:-1], runs):
        apart = [i for i, (a, b) in enumerate(zip(run["series"], full)) if b-a >= margin]
        out[r] = apart[0]+1 if apart else None
    return out


def lunar(frame, cells, workers=2):
    """Break-even tonnage of the two lit lunar sites at the time that is left, and why other ground is out."""
    cal, nodes = frame["calibration"], {n["id"]: n for n in frame["catalog"]["nodes"]}
    base, credit = mine_calibration.ground_of(cal), cal["credit"]
    out, spec = [], next((e for e in frame["config"]["expeditions"] if e["name"] == "moon-mine-5"), None)
    night = longest_night()

    # ---- the rim: already approved by the operator and flown by the service, so it is a commitment and not a proposal
    rim = nodes["shackleton_rim"]
    gone = lost(frame["ledger"], "shackleton_rim") if frame.get("ledger") else None
    if gone:
        out.append(colony_frame.option(
            "site:shackleton_rim", "Resource prospecting", "Second lunar mine at shackleton_rim (moon-mine-5, landed and lost)", feasible=False, delta=(0, 0, 0),
            reasons=[f"{gone['machines']} machines were built after tick {gone['landed']}. The batteries were empty before dawn, and at tick {gone['reported']} no factory was left.",
                     "The night gate allowed every design used, and the simulator loses none there: neither explains the loss yet."],
            assumptions=[("machines built and lost", "measured"), ("cause of the empty batteries", "assumed")],
            next_measurement="Battery, heater and bus temperature of one machine through a night at the site, from the free theater page. No second landing before that.",
            evidence=["mine orders and alarms of the ledger"], detail=dict(gone, committed=True)))
    down, grades = landing(rim, frame["catalog"]["tick"]), mining.surveyed(cells, rim)
    if not gone and spec and down and grades:
        left = max(0, frame["end"]-down)
        cases = grounds(base, grades, spec["cargo"])
        half = grounds(base, grades, spec["cargo"], (LIKE_MALAPERT,), .5)
        slow = [g.but(fixed_builds=True) for g in grounds(base, grades, spec["cargo"], (LIKE_MALAPERT, 3e6))]
        dim = [g.but(flux=.75) for g in grounds(base, grades, spec["cargo"], (LIKE_MALAPERT,))]
        late = grounds(base, grades, spec["cargo"], (LIKE_MALAPERT, 3e6))
        runs = replays([(g, left) for g in cases+half+slow+dim]+[(g, max(1, left-CYCLE)) for g in late], workers) if left else []
        grid = runs[:len(cases)]
        value = lambda run, score, cost: mr.worth(run, score)-cost
        table = {name: [round(value(r, score, cost)) for r in grid] for name, score, cost in (
            ("measured credit, booked cost", credit["value"], BOOKED), ("low credit, cost cap", credit["low"], CAP),
            ("half credit, booked cost", STRESS_CREDIT, BOOKED), ("half credit, cost cap", STRESS_CREDIT, CAP))} if grid else {}
        if grid:
            at = RESERVES.index(LIKE_MALAPERT)
            usual = table["measured credit, booked cost"]
            low = min(table["half credit, cost cap"][0], value(runs[len(cases)], STRESS_CREDIT, CAP))
            out.append(colony_frame.option(
                "site:shackleton_rim", "Resource prospecting", "Second lunar mine at shackleton_rim (moon-mine-5, already approved)", feasible=None,
                delta=(low, usual[at], max(usual)), spend=BOOKED, first_output=down+3, uses=["ship:moon-mine-5"],
                reasons=["The deposit of the rim is unmeasured.", "An existing commitment of the operator, not a new proposal."],
                stresses={"no ore at all": usual[0], "half credit and cost cap, like Malapert": table["half credit, cost cap"][at],
                          "half the hull, like Malapert": value(runs[len(cases)], credit["value"], BOOKED),
                          "three builds a tick, like Malapert": value(runs[len(cases)+1], credit["value"], BOOKED),
                          "three builds a tick, unlimited ore": value(runs[len(cases)+2], credit["value"], BOOKED),
                          "a quarter less sun, like Malapert": value(runs[len(cases)+3], credit["value"], BOOKED),
                          "one light cycle later, like Malapert": value(runs[len(cases)+4], credit["value"], BOOKED),
                          "one light cycle later, unlimited ore": value(runs[len(cases)+5], credit["value"], BOOKED)},
                break_even={k: break_even(RESERVES, v) for k, v in table.items()},
                assumptions=[("tonnes of regolith at the rim", "assumed"), ("ore yield twice the grade, as fitted at Malapert", "inferred"),
                             ("survey grades within 15 degrees", "inferred"), ("light cycle of the rim equals the ridge's", "assumed"),
                             ("score of a surface machine, other fleet changes not isolated", "inferred"), ("hull salvage as at Malapert", "inferred")],
                next_measurement="After landing, on the free theater page: last_output_note of the first drill (tonnes remaining), then last_power_ratio, bus temperature "
                                 "and the stock of regolith.",
                evidence=["company/config.json moon-mine-5", "plan/growth-proposal.md section D", "calibration "+cal["input"]],
                detail=dict(committed=True, ore=dict(status="inferred", regolith_t=None, only_measured_analogue_t=LIKE_MALAPERT), grades=grades, landing=down, ticks_left=left,
                            reserves_t=list(RESERVES), values=table, units=[r["units"] for r in grid], most_diggable_t=round(grid[-1]["mined"].get("regolith", 0)),
                            deposit_shows_in_machine_count_after_ticks={f"{r:,.0f} t": t for r, t in telling(RESERVES, grid).items()},
                            first_drill_note_after_ticks=4, note="The rigs at Malapert reported 0.0 t remaining. That a rig states the tonnes before they run out was not seen.",
                            share_of_gap_with_unlimited_ore=round(usual[-1]/frame["gap"], 3) if frame["gap"] else None)))

    # ---- the ridge: the only deposit anybody has measured
    ore = cal["measured"]["ore"]
    dug = [ore["regolith_from_metals_t"], ore["regolith_from_silicon_t"]]
    out.append(colony_frame.option(
        "site:malapert_ridge", "Resource prospecting", "More drills at malapert_ridge", feasible=False, delta=(0, 0, 0),
        reasons=["Its regolith is gone: the stock is at zero and the rigs reported 0.0 t remaining (plan/growth-proposal.md)."],
        assumptions=[("regolith dug before it ran out", "measured")],
        next_measurement="None for regolith. Rare earths: the drill's note once the site program lets it dig again.",
        evidence=["calibration "+cal["input"]], detail=dict(ore=dict(status="measured", regolith_t=dug, left_t=0, rare_earths_at_least_t=ore["rare_earths_t"]), grades=mining.surveyed(cells, nodes["malapert_ridge"]))))

    # ---- other ground on the Moon
    rich = sorted(((c["g"].get("rare_earths", 0.), k, c) for k, c in cells.items() if c.get("g")), reverse=True, key=lambda x: x[:2])
    far = next((r for r in rich if abs(float(r[1].split(":")[1])) < POLAR), None)
    near = next((r for r in rich if abs(float(r[1].split(":")[1])) >= POLAR), None)
    if far:
        out.append(colony_frame.option(
            "site:moon-lowland", "Resource prospecting", f"Mine on the richest surveyed ground, {far[1]}", feasible=False, delta=None,
            reasons=[f"A night there lasts about {CYCLE//2} ticks; the machines in use survive {night}."], break_even={"night the machines must survive, ticks": CYCLE//2},
            assumptions=[("tonnes in the ground", "assumed"), ("night away from the poles", "measured")], next_measurement="None before a design with a longer night exists.",
            evidence=["ledger geoscan", "company/mine.py night_ok"], detail=dict(ore=dict(status="inferred", regolith_t=None), grades=far[2]["g"], slope=far[2].get("slope"))))
    if near:
        out.append(colony_frame.option(
            "site:moon-polar-cell", "Resource prospecting", f"New pad on polar ground, {near[1]}", feasible=None, delta=None,
            reasons=["Light and night of a new pad are unknown until it exists.", "Nobody knows whether a new pad has a deposit of its own."],
            break_even={}, assumptions=[("tonnes in the ground", "assumed"), ("light at the pad", "assumed"), ("a pad more than 0.5 degrees away has its own deposit", "assumed")],
            next_measurement="Compare the first drill notes of moon-mine-5 with Malapert's: they show whether deposits differ from pad to pad.",
            evidence=["ledger geoscan", "docs-v2/actions.md landing by coordinate"], detail=dict(ore=dict(status="inferred", regolith_t=None), grades=near[2]["g"], slope=near[2].get("slope"))))
    if "shackleton_crater" in nodes:
        out.append(colony_frame.option(
            "site:shackleton_crater", "Resource prospecting", "Mine in shackleton_crater", feasible=False, delta=None, reasons=["No sunlight ever; every design in use runs on it."],
            assumptions=[("light at the site", "measured")], next_measurement="None.", evidence=["catalog lighting_mode"],
            detail=dict(ore=dict(status="inferred", regolith_t=None), grades=mining.surveyed(cells, nodes["shackleton_crater"]))))
    return out


# ------------------------------------------------------------------ small bodies
def curves(ticks):
    """List value of a mine on a small body tick by tick, for a poor and a moon-like deposit. Grades and tonnes are guesses."""
    return {k: flight.mine(lambda t: flight.DIM[0], flight.DIM[1], ticks, k)["worth"] for k in flight.MINES}


def pays_after(worth, credit):
    return next((i+1 for i, w in enumerate(worth) if credit*w > flight.COST), None)


def reach(dest, first, end, look=AHEAD):
    """Earliest flyable arrivals under the published transfer and under the rule the server uses to the Moon.

    No flight around the Sun was ever charged, so which rule holds is open. 1.2 and 1.42 are surcharges once seen."""
    planned, hops = flight.routes(dest, first, end+look), flight.hop_routes(dest, first, end+look)
    out = {}
    for case in flight.FACTOR:
        best = flight.earliest(hops if case == "hop" else planned, case)
        if best:
            arrive, depart, hours, dv = best
            load = flight.fuel(dv, arrive-depart, case)
            out[case] = dict(depart=depart, hours=hours, arrive=arrive, dv=round(dv, 2), fuel_t=round(load["cruise"]+load["keep"], 1), left=end-arrive)
    return out


def bodies(frame, found, look=AHEAD, grown=None):
    first, end, credit = frame["tick"]+PREPARE, frame["end"], frame["calibration"]["credit"]
    grown = grown or curves(300)
    need = {k: pays_after(w, credit["value"]) for k, w in grown.items()}
    out = []
    for dest in flight.TARGETS:
        trips = reach(dest, first, end, look)
        inside = {c: t for c, t in trips.items() if t["left"] > 0}
        soonest = min(trips.values(), key=lambda t: t["arrive"], default=None)
        sun = round(flight.flux(dest, end), 2)
        delta, reasons = None, []
        if inside:
            left = max(t["left"] for t in inside.values())
            at = lambda k, score: score*grown[k][min(left, len(grown[k]))-1]-flight.COST
            delta = (min(at("poor", STRESS_CREDIT), -flight.COST), at("poor", credit["low"]), max(at("moon-like", credit["high"]), at("poor", credit["low"])))
            reasons.append(f"Arrives inside the horizon only under the {' and '.join(sorted(inside))} charge, with {left} ticks left.")
            reasons.append("The charge on a flight around the Sun and a landing on such a body are unproven.")
        elif soonest:
            reasons.append(f"Earliest arrival is tick {soonest['arrive']}, {soonest['arrive']-end} past the horizon.")
        else:
            reasons.append(f"No flight fits the tank within {look} ticks of the horizon.")
        later = {}
        if soonest:
            later = {f"pays with a {k} deposit from tick": max(t["arrive"] for t in trips.values())+n for k, n in need.items() if n}
            later["earliest arrival"] = soonest["arrive"]
        # A trip that arrives too late to earn its cost even on the richest guess is out for this horizon, whatever the charge turns out to be.
        feasible = None if delta and delta[2] > 0 else False
        if delta and feasible is False:
            reasons.append("Even a moon-like deposit would not earn the flight back in that time.")
        out.append(colony_frame.option(
            f"body:{dest}", "Asteroid colonies", f"Mine seed to {dest}", feasible=feasible, delta=delta, spend=flight.COST, first_output=soonest and soonest["arrive"]+3,
            uses=[f"ship:{dest}"], reasons=reasons, break_even=later,
            assumptions=[("delta-v charged around the Sun", "assumed"), ("landing on a body with almost no gravity", "assumed"), ("ore grades and tonnes of the body", "assumed"),
                         ("sunlight at the body", "inferred"), ("builds per tick there", "assumed")],
            next_measurement="A belt scan states tonnes of a new body. A departure no ship can fly is refused with the charged delta-v, free of cost; it needs the operator's word.",
            evidence=["tools/asteroid_mission.py", "plan/belt-review.md"], detail=dict(ore=dict(status="inferred", regolith_t=None), sunlight=sun, flights=trips, ticks_to_pay=need)))
    for name, body in sorted(found.items()):
        out.append(colony_frame.option(
            f"found:{name}", "Asteroid colonies", f"Scanned body {name}", feasible=None, delta=None, reasons=["Found by a scan; no flight was planned to it yet."],
            assumptions=[("tonnes of the body", "measured")], next_measurement="Plan the transfer from its orbital elements.", evidence=["ledger belt_scan"],
            detail=dict(ore=dict(status="published", total_t=body.get("remaining_reserves_t"), by_ore=body.get("commodity_reserves_t")))))
    if "comet_234" not in found:
        out.append(colony_frame.option(
            "body:comet_234", "Asteroid colonies", "Mine seed to comet_234", feasible=None, delta=None,
            reasons=["Its reserve of 4.06 million t stands in the team's notes and in a test world, not in the frozen records.", "No orbit of it is on record here, so no flight can be computed."],
            assumptions=[("tonnes of the body", "inferred"), ("orbit", "assumed")], next_measurement="Read discovered_asteroids in the free company snapshot and keep its orbital elements.",
            evidence=["tests/fake_world.py"], detail=dict(ore=dict(status="inferred", total_t=None))))
    return out


def scan(frame, found):
    """The approved scout. It costs stock and no cash, and it decides whether a small body is ever worth a flight."""
    spec, prices = frame["config"].get("belt_scan"), frame["catalog"]["economy"]["market"]["base_prices"]
    if not spec:
        return []
    stock = sum(mr.M.HUB*prices[c]*q for c, q in SCOUT_BOM.items())
    list_low, credit = mr.M.INFRA, .88                                  # share of list seen on machines built in orbit
    return [colony_frame.option(
        "scan:"+spec["name"], "Resource prospecting", "Belt scan from a scout built in orbit (already approved)", feasible=True,
        delta=(-stock, list_low*SCOUT_USD-stock, max(credit*SCOUT_USD-stock, list_low*SCOUT_USD-stock)), first_output=frame["tick"]+spec["gap_ticks"],
        consumes={spec["node"]: dict(SCOUT_BOM)}, uses=["belt_scan"], reasons=["An existing commitment of the operator. The low case loses the scout at once."],
        assumptions=[("score of a scout built in orbit", "inferred"), ("price of a scan", "assumed")],
        next_measurement="remaining_reserves_t, commodity_reserves_t and orbital elements of each body found.", evidence=["company/config.json belt_scan"],
        detail=dict(committed=True, scans=spec["scans"], bodies_found=len(found),
                    decides=["A body with stated tonnes and an orbit replaces two of the guesses that hold every asteroid plan.",
                             "No result can add value before the horizon: no flight that leaves now earns its cost by then.",
                             "It decides the first flight after the horizon, or that no small body is worth one."]))]


# ------------------------------------------------------------------ all together
def ranking(options):
    """Sites by what is known: ore figure first, then feasibility, then the base case."""
    order = dict(measured=0, published=1, inferred=2)
    sites = [o for o in options if "ore" in o["detail"]]
    key = lambda o: ({True: 0, None: 1, False: 2}[o["feasible"]], -(o["delta"] or dict(base=-math.inf))["base"], order[o["detail"]["ore"]["status"]], o["first_output"] or math.inf)
    return [dict(id=o["id"], feasible=o["feasible"], ore=o["detail"]["ore"], grades=o["detail"].get("grades"), first_output=o["first_output"], spend_usd=o["spend_usd"],
                 base=o["delta"] and o["delta"]["base"]) for o in sorted(sites, key=key)]


def study(frame, workers=2):
    cells, found = recorded(frame["ledger"])
    return lunar(frame, cells, workers)+bodies(frame, found)+scan(frame, found)


if __name__ == "__main__":
    f = colony_frame.load()
    rows = study(f)
    print(json.dumps(dict(tick=f["tick"], end=f["end"], options=rows, ranking=ranking(rows)), indent=1, allow_nan=False))
