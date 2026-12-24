"""Daughter factories, the stock we already hold, and moving goods between sites. Offline: reads the frozen frame only.

    python -m tools.colony_daughters        print the options as JSON

    study(frame) -> [colony_frame.option(...)]

How things are counted
  * Stock that is used is deducted at its full linear score where it lies. Stock that is gained is credited as if it
    were all sold at once, which is how a node is scored. Both choices work against the option.
  * The parts on hand at a site are its repair stock. Only what an option adds may be built with.
  * The low case of anything that flies is the loss of the ship and its cargo.
  * Ship and tanker prices are the bookings of the last two Moon missions, read from the frozen ledger.
"""
from collections import Counter
import hashlib
import json
import math
import sqlite3
from pathlib import Path
from statistics import mean

from company import designs as D, fuel, mine as planner
from tools import colony_frame, mine_calibration, mine_replay, orbital_p0

STRATEGY = "daughters"
PARTS, SILICON, METALS = "structural_parts", "silicon", "metals"
SITE = "malapert_ridge"
HUB_CREDIT = .85
NIGHT, SPARE = 28, 5            # dark ticks, and the ticks a battery must have left
CYCLE, LIT = 82, 54
LEG_DV = 4.567                  # km/s between low Earth orbit and lunar orbit, 120 h, from the transfer solver
MISSIONS = ("moon-mine-4", "moon-mine-5")
UNITS = 43                      # machines standing at Malapert, each keeps avionics for one deep repair
REPAIR_AVIONICS = .32
RETURN_VEHICLE = 740_000.       # one Earth rocket with silicon up and fiber down, as quoted by tools/export_chain.py
HULL = {METALS: 34.1, PARTS: 22.7}
BANK = "mn_bank_v3"
KIT = "mn_seed_v3"
BASE_CARGO = {PARTS: 3., "avionics": 7., SILICON: 3.}
V_LAUNCH, DRIVE_EFF = 1703., .62
MODULES = ("solar_array", "battery_bank", "radiator", "sensor_suite", "comms_relay", "fabricator")
DRIVER = dict(mass_driver=1, solar_array=7, battery_bank=3, radiator=1)
MIN_DRIVER = dict(mass_driver=1, solar_array=1, radiator=1)
RESERVES = (0., 300., 1000., 2100., 4200.)


# ------------------------------------------------------------------ prices and stock
def surface_price(catalog, commodity):
    e = catalog["economy"]
    return e["company"]["surface_inventory_liquidation_factor"]*e["market"]["base_prices"][commodity]


def dumped(tonnes, k, floor):
    """Tonnes at the undisturbed price that a sale of `tonnes` at once is worth."""
    knee = -math.log(floor)/k
    return (1-math.exp(-k*min(tonnes, knee)))/k+floor*max(0., tonnes-knee)


def gained(catalog, commodity, have, more):
    m = catalog["economy"]["market"]
    worth = lambda q: dumped(q, m["price_elasticity"], m["min_price_multiplier"])
    return surface_price(catalog, commodity)*(worth(have+more)-worth(have))


def used(catalog, items):
    return sum(surface_price(catalog, c)*t for c, t in items.items())


def purchase(commodity, tonnes):
    """Dollars for a purchase on Earth, with the ask and the price impact."""
    k = D.IMPACT[commodity]
    return D.PRICE[commodity]*math.expm1(k*tonnes)/k if tonnes else 0.


# ------------------------------------------------------------------ designs
def design(catalog, **modules):
    """Bill, list price and night of a machine on a static frame. Sensors and relays are charged as running all night."""
    kinds = {m["kind"]: m for m in catalog["modules"]}
    rows = [(kinds["frame_static"], 1)]+[(kinds[k], n) for k, n in modules.items() if n]
    total = lambda field: sum((m.get(field) or 0.)*n for m, n in rows)
    idle = 2.+sum((kinds[k].get("power_draw_kw") or 0.)*n for k, n in modules.items() if k in ("radiator", "sensor_suite", "comms_relay"))
    slots = sum(modules.values())
    storage = total("storage_kwh")
    need = planner.dark_kwh(idle, total("mass_t"))*(NIGHT+SPARE)
    return dict(modules={k: n for k, n in modules.items() if n}, slots=slots, fits=slots <= kinds["frame_static"]["slot_capacity"],
                bom={c: round(total(f), 4) for c, f in ((PARTS, "fab_parts_t"), ("avionics", "fab_avionics_t"), ("refined_rare", "fab_rare_t")) if total(f)},
                listed=total("import_cost"), mass_t=round(total("mass_t"), 2), storage_kwh=storage, night_kwh=need, night=storage >= need)


def registered(catalog, name):
    return design(catalog, **Counter(planner.BLUEPRINTS[name]["modules"]))


def densest(catalog, parts, avionics, credit):
    """The most valuable run of one design for a stock of parts and avionics. Every candidate outlasts a night."""
    best = None
    for s in range(1, 9):
        for b in range(1, 9):
            for n in range(0, 7):
                for c in range(0, 5):
                    for f in range(0, 3):
                        if s+b+1+n+c+f > 12:
                            continue
                        d = design(catalog, **dict(zip(MODULES, (s, b, 1, n, c, f))))
                        if not d["night"]:
                            continue
                        units = math.floor(min(parts/d["bom"][PARTS], avionics/d["bom"]["avionics"])+1e-9)
                        net = units*(credit*d["listed"]-used(catalog, d["bom"]))
                        if units and (best is None or net > best[0]):
                            best = net, units, d
    return best and dict(net=best[0], units=best[1], **best[2])


# ------------------------------------------------------------------ what the stock can make
def ledger(path):
    """Booked price of the last Moon flights and the price of one tanker."""
    db = sqlite3.connect(path.resolve().as_uri()+"?mode=ro&immutable=1", uri=True)
    try:
        spend = json.loads(db.execute("select v from kv where k='mission_spend'").fetchone()[0])
        tankers = [x for m in MISSIONS for x, in db.execute("select spent from commitments where state='closed' and reason like ?", (f"Tanker for {m}:%",))]
    finally:
        db.close()
    booked = {m: spend[m] for m in MISSIONS if m in spend}
    return dict(mission=max(b["usd"] for b in booked.values()), tankers=max(b["tankers"] for b in booked.values()), tanker=mean(tankers), flights=len(booked))


def recipes(catalog, stock):
    """Every recipe against the stock of the site: batches possible now, and the input that stops it."""
    out = []
    for r in catalog["recipes"]:
        lacking = sorted(c for c in r["inputs"] if c in stock and stock[c] <= 0)
        unknown = sorted(c for c in r["inputs"] if c not in stock)
        place = "a shipyard core in orbit" if r["required_module"] == "shipyard_core" else "a carbon dioxide atmosphere" if r["requires_co2_atmosphere"] \
            else "a deposit of platinum metals" if r["requires_pgm_deposit"] else None
        known = {c: stock[c]/q for c, q in r["inputs"].items() if c in stock}
        first = min(known, key=known.get) if known else None
        batches = 0 if place or lacking or unknown else math.floor(known[first]+1e-9)
        out.append(dict(recipe=r["id"], batches=batches, limiting=place or (lacking+unknown or [first])[0], unreported=unknown,
                        output={c: round(batches*q, 2) for c, q in r["outputs"].items()}))
    return out


def unlock(new_silicon, metals, rare, refine):
    """Parts from silicon and metals. With `refine` the rare earths on hand are refined first, for the metals in them."""
    ore = math.floor(rare/1.6) if refine else 0
    metals += .3*ore
    batches = min(new_silicon/.3, metals/1.4)
    return dict(parts=1.25*batches, metals_used=1.4*batches, silicon_used=.3*batches, ore_used=1.6*ore, refined=.48*ore, metals_made=.3*ore,
                limiting=SILICON if new_silicon/.3 <= metals/1.4 else METALS)


def max_payload(dv, landing):
    """Heaviest load one full stage can take. The rating of the launcher is a second limit."""
    tank, lo, hi = fuel.TANK, 0., D.ROCKETS[D.HEAVY]["payload"]
    for _ in range(50):
        mid = (lo+hi)/2
        lo, hi = (mid, hi) if fuel.departure_fuel(mid, landing, dv) <= tank else (lo, mid)
    return lo


def arrival(cargo, dv=LEG_DV):
    """Propellant left in a full stage that carried `cargo` to lunar orbit."""
    share = 1.01*math.expm1(D.DV_FACTOR*dv/D.STAGE_VE)
    return max(0., (fuel.TANK-.3-share*(D.STAGE_DRY_T+cargo))/(1+share))


# ------------------------------------------------------------------ options
def orbital(frame, credits):
    out, books = [], orbital_p0.appraise(frame["catalog"])[0]
    for hub in frame["hubs"]:
        plan = orbital_p0.expand(hub, books)
        gross = plan["banks"]*books[D.BANK]["credit"]*books[D.BANK]["basis"]+plan["yards"]*books[D.YARD]["credit"]*books[D.YARD]["basis"]
        lost = gross-plan["net"]
        upkeep = 260*orbital_p0.TRIAL*(plan["banks"]+plan["yards"])
        at = lambda f: f*gross-lost-upkeep
        out.append(colony_frame.option(
            f"hub-stock-{hub['node']}", STRATEGY, f"Turn spare stock at {hub['node']} into {plan['banks']} power banks and {plan['yards']} yards",
            feasible=True if gross and not hub["reserve_short"] else False, delta=(at(.5), at(.9), at(1.)), first_output=frame["tick"]+3,
            reasons=["Needs no cash and no flight.", "The upkeep of 40 ticks is charged. What the machines cost after that is not measured."],
            stresses={"hardware credit 0.5": at(.5), "loss of the ship": at(.9), "no salvage": at(.9), "reduced sunlight": at(.9), "machines score nothing": at(0.)},
            break_even=dict(hardware_credit_share=round((lost+upkeep)/gross, 3)) if gross else None,
            consumes={hub["node"]: plan["consumed"]}, uses=[f"spare stock {hub['node']}"],
            assumptions=[("stock at the hub", "measured"), ("credit of new yards and banks", "inferred"), ("90% of that credit in the middle case", "assumed"), ("upkeep 260 dollars per machine and tick", "assumed")],
            next_measurement="Appraised value before and after one yard is added.", evidence=["tools/orbital_p0.py", "data/industry/frame/orbital-inputs.json"],
            detail=dict(plan={k: plan[k] for k in ("banks", "yards", "elapsed", "consumed", "extra_reserve")})))
    return out


def stock_options(frame, stock, credits):
    cat = frame["catalog"]
    parts = stock[PARTS]
    small = design(cat, solar_array=1, battery_bank=3)
    gain = credits[1]*small["listed"]-used(cat, small["bom"])
    keep = colony_frame.option(
        "stock-leave", STRATEGY, "Leave the stock at Malapert where it is", feasible=True, delta=(0, 0, 0), first_output=frame["tick"],
        reasons=["This is the baseline.", "Without silicon the site cannot make a tonne of parts or avionics."],
        assumptions=[("stock on hand", "measured"), ("silicon and oxygen are not reported", "measured")],
        next_measurement="Silicon and oxygen at the site.", evidence=["data/industry/frame/site-snapshots.json"],
        detail=dict(stock=stock, score_usd={c: round(used(cat, {c: t})) for c, t in stock.items()},
                    score_if_dumped_usd={c: round(gained(cat, c, 0., t)) for c, t in stock.items()}, recipes=recipes(cat, stock)))
    micro = colony_frame.option(
        "stock-small-machine", STRATEGY, "Build one small machine from the parts on hand", feasible=False, delta=None,
        reasons=[f"It needs {small['bom'][PARTS]:.1f} t of parts. The {parts:.1f} t on hand are the whole repair stock of {UNITS} machines.",
                 f"Missing: {small['bom'][PARTS]:.1f} t of parts beyond the repair stock. The smallest registered design needs 11.0 t."],
        consumes={SITE: small["bom"]}, assumptions=[("the parts on hand are needed for repairs", "inferred")],
        next_measurement="Parts used for repairs in one light cycle.", detail=dict(design=small, value_if_the_repair_stock_were_spent=round(gain)))
    return [keep, micro]


def import_plan(catalog, stock, credit, refine, payload):
    """Fill one lander with silicon first, parts after that, and build with everything it unlocks."""
    metals = stock[METALS]+HULL[METALS]
    rare = stock["rare_earths"] if refine else 0.
    si = min(payload, .3*(metals+.3*math.floor(rare/1.6))/1.4)
    made = unlock(si, metals, rare, refine)
    bought = payload-si
    parts = HULL[PARTS]+bought+made["parts"]
    avionics = max(0., stock["avionics"]-REPAIR_AVIONICS*UNITS)
    d = registered(catalog, BANK)
    units = math.floor(min(parts/d["bom"][PARTS], avionics/d["bom"]["avionics"])+1e-9)
    # What came with the ship scores nothing in the baseline, so only stock of the site is deducted.
    taken = {"avionics": units*d["bom"]["avionics"], METALS: max(0., made["metals_used"]-HULL[METALS]-made["metals_made"]), "rare_earths": made["ore_used"]}
    left = gained(catalog, PARTS, stock[PARTS], max(0., parts-units*d["bom"][PARTS]))+gained(catalog, "refined_rare", stock["refined_rare"], made["refined"])
    cargo = {SILICON: round(si, 2), PARTS: round(bought, 2)}
    return dict(cargo=cargo, cargo_usd=sum(purchase(c, t) for c, t in cargo.items()), parts_t=round(parts, 1), units=units, listed=units*d["listed"],
                design=d, taken=taken, taken_usd=used(catalog, taken), left_usd=left, limiting=made["limiting"])


def imports(frame, stock, credits, booked):
    cat = frame["catalog"]
    payload = min(30.4, max_payload(4.569, True))           # 30.4 t is what the last lander carried on two tankers
    arrive, kit = frame["tick"]+95, registered(cat, KIT)["listed"]
    bank = registered(cat, BANK)
    store = 2578.
    out = []
    for id, name, refine in (("import-silicon", "Send one lander with silicon and parts, build power banks", False),
                             ("import-silicon-refine", "The same lander, with the rare earths refined for the metals in them", True)):
        p = import_plan(cat, stock, credits[1], refine, payload)
        spend = booked["mission"]-kit+p["cargo_usd"]        # the small cargo inside the booking is left in
        at = lambda c, q=p: c*q["listed"]-q["taken_usd"]+q["left_usd"]-spend
        # Without the hull: its metals are missing before fabrication and its parts after it.
        q = import_plan(cat, dict(stock, **{METALS: stock[METALS]-HULL[METALS]}), credits[1], refine, payload)
        bare = at(credits[1], dict(q, listed=max(0, q["units"]-math.ceil(HULL[PARTS]/bank["bom"][PARTS]))*bank["listed"]))
        best = densest(cat, p["parts_t"], max(0., stock["avionics"]-REPAIR_AVIONICS*UNITS), credits[1])
        list_per_t = bank["listed"]/bank["bom"][PARTS]
        out.append(colony_frame.option(
            id, STRATEGY, name, feasible=None if refine else True, delta=(min(-spend, at(credits[0])), at(credits[1]), at(credits[2])), spend=spend, first_output=arrive+5,
            reasons=[f"{p['parts_t']} t of parts become {p['units']} machines with a list price of ${p['listed']/1e6:.2f}M, for ${spend/1e6:.2f}M of cash.",
                     f"{p['limiting'].capitalize()} sets the limit. Build cap, light and storage do not."]
            + (["The site program stops refining at 10% of the store, so it would need a change that nobody has tried."] if refine else []),
            stresses={"hardware credit 0.5": at(.5), "loss of the ship": -spend, "no salvage": bare, "reduced sunlight": at(credits[1])},
            break_even=dict(hardware_credit=round((spend+p["taken_usd"]-p["left_usd"])/p["listed"], 3)),
            consumes={SITE: {c: math.floor(t*100)/100 for c, t in p["taken"].items() if t}}, uses=["Moon lander", "stock Malapert"],
            assumptions=[("price of the ship and tankers", "measured"), ("metals and parts from the hull", "measured"), ("hardware credit", "inferred"), ("the ship lands", "assumed")],
            next_measurement="Appraised value of one power bank built alone at Malapert.", evidence=["data/industry/frame/company.db", "company/mine.py"],
            detail=dict(p, payload_t=round(payload, 1), delivered_usd_per_t=round(spend/payload), list_usd_per_t=dict(parts=round(list_per_t), silicon=round(list_per_t*1.25/.3)),
                        machines_per_t=dict(parts=round(1/bank["bom"][PARTS], 3), silicon=round(1.25/.3/bank["bom"][PARTS], 3)),
                        silicon_useful_up_to_t=round(.3*(stock[METALS]+HULL[METALS])/1.4, 1), store_share_added=round((payload+sum(HULL.values()))/store, 3),
                        lit_ticks_to_build=math.ceil(p["units"]/8), light=f"{LIT} lit ticks in every {CYCLE}", most_valuable_design=best and best["modules"],
                        sunlight="Banks score by list price, so less light changes the building time and not the score.")))
    return out


def driver(catalog, tonnes, modules):
    """Lit ticks one driver needs for a load. The battery sets the size of a shot."""
    d = design(catalog, **modules)
    per_t = .5*1000*V_LAUNCH**2/(3.6e6*DRIVE_EFF)
    income = 120*modules["solar_array"]*8.64*.92
    shot = min(25., min(d["storage_kwh"], income)/per_t)
    return dict(design=d, kwh_per_t=round(per_t), t_per_tick=round(shot, 2), lit_ticks=math.ceil(tonnes/shot), ticks=math.ceil(math.ceil(tonnes/shot)*CYCLE/LIT))


def fiber(catalog, tonnes, chance=1., price_cut=0.):
    m = catalog["macro_economy"]["sectors"]["zero_g_manufacturing"]
    price = m["base_price_usd"]/(1+.65*(m["tick_world_supply"]+tonnes)/m["demand_capacity"])
    return price*tonnes*(1-price_cut)*chance


def export(frame, stock, booked):
    """54 t of refined rare earths by mass driver to lunar orbit, by ship to Freeflyer, drawn into fiber, sold on Earth."""
    cat = frame["catalog"]
    load, lines = 54., 3
    back = fuel.departure_fuel(load, False, LEG_DV)
    per_ship = 54.5+arrival(54.5)
    tug = arrival(0.)
    ships = 1+math.ceil(max(0., back-tug)/per_ship)
    kit = registered(cat, KIT)["listed"]
    bare = booked["mission"]-kit-booked["tankers"]*booked["tanker"]
    leg = bare+(booked["tankers"]+1)*booked["tanker"]    # a full tank and a full cargo take one tanker more than a lander
    vehicles = lines*RETURN_VEHICLE
    spend = ships*leg+vehicles
    out_t = load/.45*.6
    rare = used(cat, {"refined_rare": load+.65})
    base = fiber(cat, out_t, .81, .10)-spend-rare
    small = fiber(cat, 15., .81, .10)-spend-rare
    high = 2*(fiber(cat, 2*out_t)/2-spend-rare)
    d = driver(cat, load, DRIVER)
    m = driver(cat, load, MIN_DRIVER)
    raw = 58_500.*load*.9*.81-spend-rare
    hub = HUB_CREDIT*.18*cat["economy"]["market"]["base_prices"]["refined_rare"]
    need = d["design"]["bom"][PARTS]
    return colony_frame.option(
        "export-rare-fiber", STRATEGY, "Send 54 t of refined rare earths to orbit, draw fiber, sell it on Earth", feasible=None,
        delta=(-spend-rare, base, high), spend=spend, first_output=frame["tick"]+95+80,
        reasons=[f"The 54 t are worth ${rare/1e3:.0f}k on the ground. As {out_t:.0f} t of fiber they list at ${fiber(cat, out_t)/1e6:.1f}M on Earth, in a market with no supply today.",
                 f"No step of the chain has been flown: no driver stands at Malapert, nothing was ever caught in lunar orbit, no yard has drawn fiber, and the largest load we brought back is 5 t.",
                 f"The driver needs {need:.1f} t of parts. {stock[PARTS]:.1f} t are there, and they are the repair stock. Its price is not in the figures.",
                 f"Bringing 54 t back takes {back:.0f} t of propellant in lunar orbit, which is {ships} fully fuelled departures from Earth orbit."],
        stresses={"hardware credit 0.5": base, "loss of the ship": -spend-rare, "no salvage": base, "reduced sunlight": base,
                  "each return limited to 5 t": small, "no fiber, refined metal sold as it is": raw},
        break_even=dict(success_of_the_whole_chain=round((spend+rare)/fiber(cat, out_t, 1., .10), 3)),
        consumes={SITE: {"refined_rare": load+.65}}, uses=["Moon transfer ship", "a mass driver at Malapert", "three yards", "stock Malapert"],
        assumptions=[("price and demand for fiber", "measured"), ("transfer speeds and propellant", "inferred"), ("price of ships and tankers", "inferred"),
                     ("catch in lunar orbit without a ring", "assumed"), ("40 batches per yard within 40 ticks", "assumed"),
                     ("24 t in one return", "assumed"), ("90% success on each of two legs, 10% lower price", "assumed")],
        next_measurement="One shot of the driver into lunar orbit, and one return with 24 t from Freeflyer.",
        evidence=["tools/export_chain.py", "plan/export-chain.md", "data/industry/frame/catalog.json"],
        detail=dict(route=dict(return_propellant_t=round(back, 1), left_in_tug_t=round(tug, 1), delivered_per_ship_t=round(per_ship, 1), ships=ships,
                               usd_per_t_in_lunar_orbit=round(ships*leg/back), leg_usd=round(leg), vehicles_usd=round(vehicles)),
                    driver=d, smallest_driver=dict(m, note="Fits in the parts on hand and freezes in its first night."),
                    parts_to_hub_only=dict(score_in_orbit_usd=round(hub*load), score_on_the_ground_usd=round(rare), note="Less than the flights cost.")))


def avionics_to_orbit(frame, stock, booked):
    cat = frame["catalog"]
    t = max(0., stock["avionics"]-REPAIR_AVIONICS*UNITS)
    back = fuel.departure_fuel(t, False, LEG_DV)
    ships = 1+math.ceil(max(0., back-arrival(0.))/(54.5+arrival(54.5)))
    book = orbital_p0.appraise(cat)[0][D.BANK]
    units = math.floor(t/book["bom"]["avionics"])
    worth = units*book["credit"]*book["basis"]
    bare = booked["mission"]-registered(cat, KIT)["listed"]-booked["tankers"]*booked["tanker"]
    spend = ships*(bare+(booked["tankers"]+1)*booked["tanker"])
    lost = used(cat, {"avionics": t})
    net = worth-spend-lost
    return colony_frame.option(
        "export-avionics", STRATEGY, f"Send {t:.0f} t of idle avionics to the orbital yards", feasible=None, delta=(-spend-lost, net, 1.25*worth-spend-lost), spend=spend,
        first_output=frame["tick"]+110, reasons=["Avionics limit building in orbit, and Malapert has more than it can use.",
                                                 f"They would allow {units} more banks worth ${worth/1e6:.1f}M. The flights cost ${spend/1e6:.1f}M. Avionics from Earth are cheaper."],
        stresses={"hardware credit 0.5": worth*.5/book["credit"]-spend-lost, "loss of the ship": -spend-lost, "no salvage": net, "reduced sunlight": net},
        consumes={SITE: {"avionics": math.floor(t*100)/100}}, uses=["Moon transfer ship", "stock Malapert"],
        assumptions=[("a driver and a catch in lunar orbit", "assumed"), ("price of ships", "inferred")], next_measurement="None while the flights cost more than the banks score.",
        detail=dict(earth_price_usd=round(purchase("avionics", t)), units=units, return_propellant_t=round(back, 1)))


def surface_kit(frame, stock):
    kit = registered(frame["catalog"], KIT)
    lift = 15.35+D.STAGE_DRY_T
    need = 1.01*lift*math.expm1(1.9/D.STAGE_VE)
    return colony_frame.option(
        "daughter-from-malapert", STRATEGY, "Build a seed factory at Malapert and fly it to a second site", feasible=False, delta=None,
        reasons=[f"No vehicle at Malapert can lift it. Landed stages were taken apart, and no program for a lunar ascent exists.",
                 f"A stage and the kit need about {need:.0f} t of propellant, {need*D.HYDROLOX['lh2']:.1f} t of it hydrogen. No hydrogen is reported there.",
                 f"The kit takes {kit['bom'][PARTS]:.1f} t of parts. {stock[PARTS]:.1f} t are on hand, all of it repair stock.",
                 "The mass driver takes loose cargo only. The skyhook that can lift a kit does not exist at the Moon."],
        consumes={SITE: kit["bom"]}, assumptions=[("the driver refuses kits", "measured"), ("fuel for the ascent", "inferred")],
        next_measurement="None until a stage is kept on the surface with propellant.", evidence=["docs-v2/actions.md", "data/industry/frame/megastructures.json"],
        detail=dict(missing=["an ascent vehicle", "a lunar ascent program", "liquid hydrogen", "structural parts"], later_generations="not modelled: the first transfer is not possible"))


def daughter(frame, credits, booked, reserves=RESERVES):
    cat, ground = frame["catalog"], mine_calibration.ground_of(frame["calibration"])
    lead = 95
    ticks = max(1, frame["remaining"]-lead)
    at_new = ground.but(stock=(), cargo=tuple(sorted(BASE_CARGO.items())))
    runs = {r: mine_replay.replay(at_new.but(regolith_t=r), ticks) for r in reserves if r}
    dim = mine_replay.replay(at_new.but(regolith_t=1000., flux=.7), ticks)
    bare = mine_replay.replay(at_new.but(regolith_t=1000., hull=((METALS, 1e-6), (PARTS, 1e-6))), ticks)
    kit = registered(cat, KIT)
    ground_stock = lambda r: sum(gained(cat, c, 0., q) for c, q in r["inventory"].items() if c in cat["economy"]["market"]["base_prices"])
    value = lambda r, c: c*r["listed"]+ground_stock(r)
    cost = booked["mission"]
    # Nothing to dig: the seed, and what the hull and the cargo are worth as stock.
    empty = lambda c: c*kit["listed"]
    table = {int(r): dict(units=runs[r]["units"] if r else 1, lost=runs[r]["lost"] if r else 0, listed=runs[r]["listed"] if r else kit["listed"],
                          net_usd=round((value(runs[r], credits[1]) if r else empty(credits[1]))-cost)) for r in reserves}
    mid, top = runs[1000.], runs[2100.]
    pairs = sorted((r, t["net_usd"]) for r, t in table.items())
    even = next((r0+(r1-r0)*-n0/(n1-n0) for (r0, n0), (r1, n1) in zip(pairs, pairs[1:]) if n0 < 0 <= n1), None)
    hub = next(h for h in frame["hubs"] if h["node"] == "leo_return")
    stock_cost = sum(HUB_CREDIT*cat["economy"]["market"]["base_prices"][c]*t for c, t in kit["bom"].items())
    out = []
    for id, name, saving, extra in (
            ("daughter-from-earth", "Send a seed factory from Earth to a third Moon site", 0., []),
            ("daughter-from-orbit", "The same, with the seed factory built at leo_return from spare stock", kit["listed"]-stock_cost,
             ["The orbital yard takes 11.0 t of parts and 1.7 t of avionics that would have made about one other machine.",
              "It saves the price of the kit and no tanker, so it hardly changes the result."])):
        cash = cost-(kit["listed"] if saving else 0.)
        net = lambda run, credit: value(run, credit)-cost+saving
        out.append(colony_frame.option(
            id, STRATEGY, name, feasible=None, delta=(-cost+saving, net(mid, credits[1]), net(top, credits[2])), spend=cash, first_output=frame["tick"]+lead,
            reasons=[f"With ore like Malapert it ends with {top['units']} machines. With half of that ore, {mid['units']}.",
                     f"It pays from about {even:.0f} t of regolith. Nobody has measured the ore at another site." if even else "It does not pay at any deposit tried.",
                     f"The last build at Malapert came 179 ticks after landing, so {ticks} ticks are enough."]+extra,
            stresses={"hardware credit 0.5": net(mid, .5), "loss of the ship": -cost+saving, "no salvage": net(bare, credits[1]),
                      "reduced sunlight": net(dim, credits[1]), "no ore at the site": empty(credits[1])-cost+saving},
            break_even=dict(regolith_t=round(even) if even else None, landing_chance=round(cost/(value(mid, credits[1])), 3)),
            consumes={hub["node"]: kit["bom"]} if saving else {}, uses=["Moon lander", "third Moon site"],
            assumptions=[("machines outlast the nights of the new site; the last new site was lost at night", "assumed"), ("price of the mission", "measured"), ("growth at Malapert", "measured"), ("ore yield at the new site as at Malapert", "assumed"),
                         ("reserve of 1,000 t in the middle case", "assumed"), ("hardware credit", "inferred"), ("the ship lands", "assumed")],
            next_measurement="Metals and silicon made at Shackleton by the last mission before its ore runs out.",
            evidence=["tools/mine_replay.py", "data/industry/frame/mine-calibration.json", "data/industry/frame/company.db"],
            detail=dict(by_reserve=table, planner=hashlib.sha256(Path(planner.__file__).read_bytes()).hexdigest()[:12], landed_after=lead, parents_lost_output="none: the factories at Malapert are idle for want of silicon",
                        kit=kit["bom"], saving_usd=round(saving))))
    return out


def study(frame):
    cat = frame["catalog"]
    inventory = frame["site"]["inventory"] or {}
    stock = {c: float(t) for c, t in inventory.items() if t is not None}
    if not {PARTS, METALS, "avionics", "rare_earths", "refined_rare"} <= set(stock):
        raise ValueError("the frame lacks the stock of the site")
    c = frame["calibration"]["credit"]
    credits = (min(.79, c["low"]), c["low"], c["value"])        # the simulator's credit, then the measured interval
    booked = ledger(frame["ledger"])
    return [*orbital(frame, credits), *stock_options(frame, stock, credits), *imports(frame, stock, credits, booked), export(frame, stock, booked),
            avionics_to_orbit(frame, stock, booked), surface_kit(frame, stock), *daughter(frame, credits, booked)]


if __name__ == "__main__":
    print(json.dumps(study(colony_frame.load()), indent=1, allow_nan=False))
