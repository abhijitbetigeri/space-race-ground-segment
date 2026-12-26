"""Questions the documents leave open, each put to the live world once. A refusal is an answer too. None of them costs cash, but for
`materials`, a first small part of what a ship is built from; no such ship is bought before Earth has sold it (planners._expedition).

Off unless the configuration has `trials`; every part is optional and runs on its own:
    {"body": "ast_m_0119",
     "nuclear": true,                                       register NUCLEAR; nothing is built
     "driver": {"to": "leo_freeflyer", "cargo": {"pgms": 0.1}, "keeper": "site_fdir_v4", "keep_parts_t": 2000.0},
     "replicate": {"ticks": 50, "most_parts_t": 1000.0},    one factory at its present size, switched off again afterwards
     "replicate_ship": {"ticks": 80, "most_parts_t": 1000.0, "carrier": "lifter_heavy_v1"},     the same with a design that can fly; the first
                                                            trial named none, and the seed it printed (tick 156077) never left
                                                            (the server had chosen a station of ours as its carrier)
     "replicate_belt": {"ticks": 100, "most_parts_t": 1000.0, "carrier": "methane_ship_1290"},      again once bodies of the belts are known: the
     "replicate_foundry": {..., "carrier": "methane_ship_450c", "unit": "VN-Foundry"},      documents send seeds only to "discovered uncolonized
                                                            belt asteroids". `unit`: the label of the machine begins so; the foundry was built by the first trial

     "take_off": {"body": where the ship is built, "to": [our other mines], ...},      last of all: may a ship leave an asteroid?
                                                            "own_loss": true there is the rule for every ship without a cooler that carries something: once filled it
                                                            stands SETTLE ticks, and it leaves only if its own loss allows the landing. to-1 left without it and ran dry
     "replicate_ice": {"body": "ast_c_0038", "keeper": "site_fdir_v4", "carrier": "hydrogen_ship_240", "drills": 2, "stacks": 2, "fill": {"lh2": 45.0, "lox": 215.0}, ...},
                                                            again where a ship can be fuelled: ast_m_0119 has neither propellant nor ice. Machines of its own, built from
                                                            what the mine can spare, make hydrogen and oxygen first; its own factory then sends the seed. The mine's machines
                                                            are not touched. At the end the drills are set to an ore the body lacks, so they and the stacks stand idle

     "replicate_ice_2": true,                               the same once more with the same settings, now that the oxygen stays (oxygen_kept)

     "replicate_ice_3": {"fill": {..}, "least": {..}, "fill_ticks": 90, "keep_parts_t": 2000.0, "stop_parts_t": 1000.0},      and once more, with these settings changed: the
                                                            second run was ended after 5 ticks because the mine repaired its banks with 1,125 t of parts. This one
                                                            counts what the seeding built, and ends when a ship has left

     "replicate_grow": {"body": "ast_s_0169", "unit": "mn-alloy-s-7", "target_units": 40, "carrier": "hydrogen_ship_240", "keeper": "site_fdir_v4", "ticks": 300, ...},
                                                            every run above set the target to the size the factory already had. This one lets a single factory grow. One order switches it
                                                            on, one switches it off, and no other configure_von_neumann goes out: each brings a foundry of its own. The mine
                                                            planner leaves the factory alone meanwhile (spared). See _replicate_grow and grow_verdict

     "fuel_test": {"from_tick": 171360, "body": "ast_c_0081", "keeper": "site_fdir_v4", "drill": "mn-ore-s-15", "stack": "mn-smelt-s-12", "ticks": 8},
                                                            can the idle machines of a mine make fuel? Its two smallest ones are lent for a few ticks: one digs
                                                            ice, one makes hydrogen and oxygen of it. The mine planner leaves them alone and takes them back

     "own_yard": {"body": "ast_c_0038", "ship": "methane_ship_1290", "keeper": "site_fdir_v4", "keep_parts_t": 8000.0, "keep_avionics_t": 2000.0},
                                                            a shipyard and one empty ship from the stock of a mine: does the server allow both there?

     "own_kit": {"body": "ast_c_0081", "kit": "mn_seed_v3", "keep_parts_t": 2000.0, "keep_avionics_t": 500.0},
                                                            one packed mine kit from the stock of a mine, the first thing a ship of ours could carry on to the next body.
                                                            If the server refuses a packed one, the machine is built there and repacked. It stays where it is

     "designs_2": true,                                     register DESIGNS_2, the ship of the two trials below and a big one for low orbit; nothing is built
     "cold_pair": {"from_tick": 171360, "body": "ast_c_0038", "ship": "hydrogen_ship_240s", "load": {"lh2": 3.0, "lox": 18.0}, "ticks": 100, ...},
                                                            two equal ships from the stock of the mine, 3 t of hydrogen in each; one runs its cooler at 8 kW. How much does it hold?
     "take_off_2": {"from_tick": 171360, "body": "ast_c_0081", "ship": "hydrogen_ship_240s", "to": ["ast_c_0167"], "drill": .., "stack": .., "spare_lh2_t": 1.0, ...},
                                                            a ship with a cooler, bound before it is filled, flies to another mine of ours. It waits for cold_pair and stays
                                                            if the cooler does not hold. With "launch_site" on it waits up to PAD_WAIT ticks for the pad there; "dust" says what its take-off did to
                                                            the machines. Two machines of the mine are lent to make its fuel. "payload_t": tonnes it carries
     "hull": true,                                          register HULL, the ship for far bodies, and upload the program that cools it and cleans its array; nothing is built
     "spare_parts": {"from_tick": 171360, "groups": {"ast_c_0081": "mn-metal-f-14", "ast_c_0038": "mn-metal-f-13"}, "below_t": 2150.0},
                                                            a mine that is to build ships and has fewer parts than `below_t` takes one idle group apart, once. Its factories make none: they
                                                            have 125 kt of metals and no silicon. 444 drills give about 3,100 t, enough for 25 ships; they stand for $94M, one ship for billions
     "colony": {"off": true, "body": "ast_c_0081", "ship": "hydrogen_ship_1290p", "ships": [{"label": "hs-1", "to": "ast_c_0801", "window": [171890, 172000]}, ...], ...},
                                                            ships that carry a packed mine kit from a mine to a body nobody digs, one after the other. Each waits for launch_site and for a
                                                            cooler that was seen to hold, and for take_off_2 to land where it should; and it goes only while the ore is all there. If a take-off
                                                            costs a large machine group more than `most_damage` of its health, no further ship leaves. The mine there is set up by a later mission
     Any of them with "off": true is as good as not there.

     "launch_site": {"from_tick": 171360, "body": "ast_c_0081", "keeper": "site_fdir_v4", "drill": "mn-rare-f-41", "stack": "mn-refine-f-41", ...},
                                                            what a mine needs to send ships: a landing pad (a take-off without one cost 2.6% of the machines around it) and a
                                                            shipyard, asked one by one, and fuel: two idle groups of the mine, 143 drills and 583 stacks, are lent to make hydrogen and
                                                            oxygen of its ice until the store is `full`. A ship takes 184 t of hydrogen. No ship is built and nothing leaves

     "materials": {"from_tick": 156400, "port": "earth_cape_canaveral", "cargo": {"thorium_isotopes": 0.1}},      buy a little of what a ship needs: does Earth sell it?
     "designs": true,                                       register DESIGNS: a ship a mine can build and fuel by itself; nothing is built
     "cooler_stand_2": true,                                one paid run ($750) of the stand for site programs: does the cooler stop the loss from the tanks?
     "nuclear_build": {"node": "leo_freeflyer", "keep_parts_t": 1500.0, "keep_avionics_t": 60.0}}     ask our yard there once to build it from stock

The bill of materials of NUCLEAR is not published. The refusal of the build names what is missing; with everything there, the ship is built and
waits as SHIP. The driver is built once and fires once. Replication ends after `ticks`, or as soon as the site has used `most_parts_t` of parts,
whoever used them. The answers are in the log (`trial`) and in the ledger under trial:<name>.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

from . import astro, bodies, designs as D
from .mine import BLUEPRINTS
from .planners import GENTLE, MICRO, OLD_SITE_SW, ROOT, SITE_SLOTS, aid, kit_id

DRIVER, LABEL = "md_trial_v1", "md-trial-1"
MODULES = ["mass_driver"] + ["solar_array"] * 2 + ["battery_bank"] * 2 + ["radiator"]
BOM = {"structural_parts": 10.9, "avionics": 1.68, "refined_rare": 0.65}
READY_KWH, CHARGE_TICKS, WATCH_TICKS, EVERY = 1500.0, 12, 60, 5       # 0.1 t to low orbit takes about 1,200 kWh (12 MWh per tonne)
NUCLEAR = {"kind": "design_parametric_vehicle", "name": "nuclear_ship_v1", "frame": "frame_launcher", "vacuum_only": True,
           "stages": [{"name": "N1", "propellant": "lh2_ntp", "propellant_mass_t": 320.0, "engine_count": 3, "thrust_per_engine_kn": 100.0,
                       "nozzle_expansion_ratio": 120.0, "reusable": False}],
           "solar_area_m2": 14.0, "radiator_area_m2": 12.0, "cargo_capacity_t": 40.0}
# A ship for flights of 1,500 ticks and more that a mine can build and fuel by itself. A mine's shipyard refuses vacuum-only designs and berths
# 120 t (asked live), so: hydrogen and oxygen, which come from ice, and 300 m2 of array, the most without vacuum_only. 14 m2 feed little more
# than the 4 kW a ship draws itself; the rest is for the cooler, without which the hydrogen for the landing boils off. By our formula it weighs
# 105 to 109 t empty; the answer says how much the array adds. Nothing in it is a material that Earth does not sell.
DESIGNS = (dict(NUCLEAR, name="hydrogen_ship_1290g", vacuum_only=False, solar_area_m2=300.0,
                stages=[{"name": f"H{i}", "propellant": "hydrolox", "propellant_mass_t": t, "engine_count": 3, "thrust_per_engine_kn": 100.0,
                         "nozzle_expansion_ratio": 120.0, "reusable": False} for i, t in enumerate((650.0, 320.0, 320.0), 1)]),)
FACTS = ("dry_mass_t", "isp_s", "high_thrust_isp_s", "power_gen_solar_kw", "propellant_capacity_t", "vacuum_only", "fab_parts_t", "fab_avionics_t",
         "fab_semiconductors_t", "fab_rare_t", "fab_pgms_t", "fab_thorium_t", "import_cost")
COOLER = Path(__file__).resolve().parents[1] / "flight_sw" / "site_cooler_probe_v2.py"
TRACE = ("tick", "boiloff_t", "lh2_ullage_kpa", "lox_ullage_kpa", "lch4_ullage_kpa", "cryocooler_kw", "bus_temp_k", "battery_kwh", "power_ratio", "solar_flux")
SHIP = "nx-1"
OWN_YARD, OWN_SHIP, SHIP_TRIES, SHIP_WAIT = "ty-1", "tx-1", 4, 10
OWN_KIT = "ck-1"                                            # no planner of ours knows the label, so the mine does not unpack it
FACTORIES = ("mn-parts-", "mn-avionics-", "mn-alloy-")
NEAR = 5                  # ticks after an order of ours in which a new foundry is put down to the order
REPLICATE = ("replicate", "replicate_ship", "replicate_belt", "replicate_foundry")      # one at a time, or nobody knows whose seed flew
ICE_DRILL, ICE_STACK, ICE_FAB = "vi-dig-", "vi-gas-", "vi-fab-1"
ICE_MACHINES = {ICE_DRILL: "mn_miner_sun_v1", ICE_STACK: "mn_refinery_sun_v1", ICE_FAB: "mn_factory_sun_v1"}
ICE_IDLE = "thorium_isotopes"                               # no C body has it: a drill set to it digs nothing
HYDROGEN = {"kind": "design_parametric_vehicle", "name": "hydrogen_ship_240", "frame": "frame_launcher",      # under 80 t of cargo, so a factory at a mine may build it; methane needs a CO2 atmosphere
            "stages": [{"name": "H1", "propellant": "hydrolox", "propellant_mass_t": 240.0, "engine_count": 4, "thrust_per_engine_kn": 5.0,
                        "nozzle_expansion_ratio": 120.0, "reusable": False}],
            "solar_area_m2": 14.0, "radiator_area_m2": 12.0, "cargo_capacity_t": 56.0}
PAD = {"kind": "register_blueprint", "name": "mn_pad_v1", "frame": "frame_static", "modules": ["landing_pad", "solar_array", "radiator", "battery_bank"]}
PAD_BOM = {"structural_parts": 8.6, "avionics": 0.78}
SITE_PAD, SITE_YARD = "lp-1", "ty-2"                         # labels no planner knows
COLONY_BIG, COLONY_LOOK = 100, 3                             # units that make a group a main one; ticks after a take-off at which the machines are looked at
TAKE_OFF, LIFT = "to-1", "ascent_micro_v1"
LIFT_SRC = (ROOT / "flight_sw" / f"{LIFT}.py").read_text()
SHIP_DRY_T, SHIP_VE = 25.0, astro.ISP_BASE["hydrolox"] * 1.04 * 9.80665e-3
LH2_SHARE, LH2_FADE = 0.143, 0.0057                         # of the propellant; and lost per tick on the way, the worst we saw before to-1
OWN_FADE, SETTLE = 0.0115, 5                                # with `own_loss`: at least the loss in the store of ast_c_0038; and the ticks a full ship stands to show its own
COLD_SW, COLD_SHIPS, OLD_SW = "site_cooler_ship_v1", ("cp-1", "cp-2"), (*OLD_SITE_SW, "site_carrier_v3", "mine_vent_v9", "mine_vent_v10")       # cp-1 runs its cooler, cp-2 has no program
COLD_SRC = (ROOT / "flight_sw" / f"{COLD_SW}.py").read_text()
# The ships to far bodies. At 3.1-3.9 AU the 300 m2 of hydrogen_ship_1290g give 6-10 kW, 4 of which the ship draws itself, and a dust hit takes 35% of it: fitted to
# the pair cp-1/cp-2 (0.03 t off after 97 ticks) no hydrogen would be left at 3.85 AU. More area makes a ship vacuum-only, and that no mine can build (asked live). Three
# solar modules of 120 kW do not; they add 2.6 t and 12 kW of heat, so the radiator grows from 12 to 30 m2. See tests/test_deep_cooler.py for what is left on arrival.
DEEP_SW = "site_cooler_ship_v2"
DEEP_SRC = (ROOT / "flight_sw" / f"{DEEP_SW}.py").read_text()
# The controller of machines that make fuel for ships, site_fdir_v4 without its self-repair. Below 0.62 that one repairs itself from the store, and one repair of
# mn-refine-f-41 takes 1,400 t of parts, which no "aside" of company/mine.py can keep from it.
FUEL_SW = "site_fuel_v1"
HURRIED, STOP_LOOKS, MORE_LOOKS = ("launch_site", "colony"), 4, 10        # asked again between the orders of other planners; extra looks at one stop and in one round
HULL_TRIES = 12                                              # orders to take a landed ship apart, as in company/expedition.py
SPARE_PARTS_T = 3.0                                          # held over the bill of each ship: a server that rounds up must not leave a built ship without its cargo
FUEL_SRC = (ROOT / "flight_sw" / f"{FUEL_SW}.py").read_text()
# The same ship with 300 m2 of array, 96 kW at 1 AU: 14 m2 give 4.48 kW and the ship draws 4 kW, so nothing is left for a cooler. And the big one
# for low orbit: vacuum-only, so its tanks weigh 18% less.
DESIGNS_2 = (dict(HYDROGEN, name="hydrogen_ship_240s", solar_area_m2=300.0), dict(DESIGNS[0], name="hydrogen_ship_1290v", vacuum_only=True))
HULL = (dict(DESIGNS[0], name="hydrogen_ship_1290p", modules=["solar_array"] * 3, radiator_area_m2=30.0),)
# Pass and fail of the cooler, set before the first run. A ship to a far body needs 0.21 t of hydrogen on arrival; the cooler, at the 8 kW that
# 300 m2 leave at 2.8 AU, has to hold more than twice that. And the other ship has to lose something, or the run shows nothing.
HOLD_T, SEEN_LOSS = 0.5, 0.05
MIX = "mass ratio violation"                                # the server fills a ship only with six tonnes of oxygen to one of hydrogen
MIX_LEAST, MIX_MOST = 0.845, 0.867                           # share of oxygen in a tank that the server has taken, see fill_order
COLD_FLIGHT, WATCH_AT = "to-2", (50, 100, 200)               # ticks after take-off at which the hydrogen has to be there
# A ship that leaves bare ground blasts the machines around it: to-1 cost 24 of them 2.6% of their health each. Wear alone takes 0.03% in ten ticks.
PAD_LABEL, PAD_WAIT, DUST_TICKS, HURT = "lp-1", 60, 10, 0.005
BELT_AU = 1.8                                               # a mean distance from the Sun beyond this is a belt body


def cooler_verdict(mem, kw):
    """What the run shows. "holds" needs hydrogen in the tank, a cooler that was off, on and off, and a loss while it was off."""
    try:
        t = [float(mem[k][0]) for k in ("t0", "t24", "t48", "t71")]
    except (KeyError, IndexError, TypeError, ValueError):
        return "not shown: the readings are missing"
    if t[0] <= 0.0:
        return "not shown: no hydrogen in the tank"
    if len(kw) != 72 or any(kw[:24]) or not all(kw[24:48]) or any(kw[48:]):
        return "not shown: the cooler was not off, on and off again"
    off, on = max((t[0] - t[1]) / 24, (t[2] - t[3]) / 23), (t[1] - t[2]) / 24
    if off <= 1e-6 * t[0]:
        return "not shown: nothing was lost without the cooler either"
    return f"{'holds' if on <= 0.1 * off else 'does not hold'}: {on / t[0]:.5f} of the hydrogen lost per tick with the cooler, {off / t[0]:.5f} without"


def loss_rate(first, last, ticks):
    """Share of the hydrogen lost per tick, or None if it cannot be told."""
    return None if not first or first <= 0.0 or last is None or ticks <= 0 else math.inf if last <= 0.0 else math.log(first / last) / ticks


def held_t(rows):
    """Tonnes of hydrogen the cooler keeps from boiling, and the loss per tick without it. Without a cooler a tank loses `rate` times what is in
    it; the cooler takes away a fixed amount of heat, which is worth `rate` times the tonnes it holds. If nothing at all was lost, it holds more."""
    ticks = rows[-1][0] - rows[0][0]
    rate = loss_rate(rows[0][5], rows[-1][5], ticks)
    if not rate or math.isinf(rate):
        return None, 0.0
    mean = sum((b[0] - a[0]) * (a[1] + b[1]) / 2 for a, b in zip(rows, rows[1:])) / ticks
    return mean - (rows[0][1] - rows[-1][1]) / (rate * ticks), rate


def pair_verdict(rows):
    """Rows [tick, hydrogen t, cooler kW, bus K, health of the cooled ship, the same four of the other]. "holds" needs a loss in the other ship, a
    cooler that ran in one ship only, and at least HOLD_T kept by it."""
    rows = rows[1:]                                         # the first look may still be before the first tick with the tanks full
    if any(x is None for r in rows for x in r):
        return "not shown: readings are missing"
    rows = [r for r in rows if r[5] > 0.05]                 # once the other tank is as good as dry it says nothing more
    if len(rows) < 4 or rows[-1][0] - rows[0][0] < 15 or rows[0][1] <= 0.0:
        return "not shown: too few readings with hydrogen in both tanks"
    if any(r[6] > 0.0 for r in rows) or sum(r[2] > 0.0 for r in rows) < 0.9 * len(rows):
        return "not shown: the cooler did not run in one ship only"
    held, rate = held_t(rows)
    if held is None or rate * (rows[-1][0] - rows[0][0]) < SEEN_LOSS:
        return "not shown: hardly anything was lost without the cooler either"
    if rows[-1][4] < 0.9:
        return f"does not hold: the cooled ship is down to {rows[-1][4]:.0%} of its health"
    more = "at least " if rows[0][1] - rows[-1][1] < 0.01 * rows[0][1] else ""
    return f"{'holds' if held >= HOLD_T else 'does not hold'}: {sum(r[2] for r in rows) / len(rows):.1f} kW keep {more}{max(0.0, held):.2f} t, {rate:.5f} of the hydrogen lost per tick without a cooler"


def flight_verdict(rows, end, to):
    """Rows [tick, hydrogen t, cooler kW, bus K, health] of a ship on its way. It passes if it landed on one of `to` and if at 50, 100 and 200 ticks
    there was at least 0.2 t of hydrogen or, if it left with less than 0.25 t, four fifths of that."""
    rows = [r for r in rows if r[1] is not None]
    if not rows:
        return "not shown: no readings"
    seen = [next((r[1] for r in rows if r[0] - rows[0][0] >= n), None) for n in WATCH_AT]
    kept = all(x is None or x >= min(0.2, 0.8 * rows[0][1]) for x in seen) and rows[-1][1] >= min(0.2, 0.8 * rows[0][1])
    landed = any(b in str(end).split(":") for b in to)
    text = f"hydrogen {rows[0][1]:.3f} t at first, {', '.join('-' if x is None else f'{x:.3f}' for x in seen)} t after {', '.join(map(str, WATCH_AT))} ticks, {rows[-1][1]:.3f} t at last; {end}"
    return f"{'passes' if kept and landed else 'fails'}: {text}"


def dust_verdict(before, after, pad):
    """{label: [health, units]} of the machines just before a take-off and the lowest health of each in the ticks after it."""
    fell = {x: h - after[x][0] for x, (h, _) in before.items() if x in after}
    told = {x: d for x, d in fell.items() if d > -0.002}         # the others were repaired in between
    where = "with a pad" if pad else "without a pad"
    if not told:
        return f"not shown, {where}: no machine to compare"
    units, worst = sum(before[x][1] for x in told), max(told, key=told.get)
    return (f"{where}: {sum(d > HURT for d in told.values())} of {len(told)} machines lost more than {HURT:.1%}; mean loss {sum(told.values()) / len(told):.2%}, "
            f"by unit {sum(d * before[x][1] for x, d in told.items()) / units:.2%}, worst {told[worst]:.2%} ({worst}); {len(fell) - len(told)} repaired, {len(before) - len(fell)} gone")


def asked(cfg):
    """The trials of the configuration without those that are switched off."""
    return {n: q for n, q in (cfg.get("trials") or {}).items() if not (isinstance(q, dict) and q.get("off"))}


def _tank(a):
    """Hydrogen, cooler, bus temperature and health of a ship as the server shows them."""
    h = (a or {}).get("hardware") or {}
    return [(a or {}).get("fuel_lh2_t"), h.get("cryocooler_kw_cmd"), h.get("bus_temp_k"), (a or {}).get("health")]


def oxygen_kept(cfg, ledger):
    """Bodies where an open trial collects oxygen. The smelters of a mine throw out all there is, so company/mine.py gives them another program there."""
    spec = asked(cfg)
    open_ = [n for n in ("replicate_ice", "replicate_ice_2", "replicate_ice_3", "take_off") if spec.get(n) and (ledger.get(f"trial:{n}") or {}).get("phase") not in ("done", "fly")]
    # The launch site keeps its oxygen for good: ships are filled there after the trial is over. Its smelters have nothing left to smelt.
    site = spec.get("launch_site") and (ledger.get("trial:launch_site") or {}).get("ice")
    return {spec["take_off" if n == "take_off" else "replicate_ice"]["body"] for n in open_} | ({spec["launch_site"]["body"]} if site else set()) | set(lent(cfg, ledger)) | {
        spec[n]["body"] for n in ("cold_pair", "take_off_2") if spec.get(n) and (ledger.get(f"trial:{n}") or {}).get("phase") in ("fill", "bind", "fuel", "launch")}


def fill_order(tank, stock, full):
    """What to add to a tank that holds `tank`. The server looks at the tank after the order, not at the order: of 97 fillings it took those with 84.0% to
    86.8% oxygen, and it refused 92.5%. Hydrogen boils away faster, so the oxygen follows it and nothing goes in while the mix would be wrong."""
    h = min(full["lh2"], tank["lh2"] + 0.97 * stock["lh2"])
    o = max(tank["lox"], min(full["lox"], 6.0 * h, tank["lox"] + 0.97 * stock["lox"]))
    h = max(tank["lh2"], min(h, o / 5.6))
    share = o / (o + h) if o + h > 0.0 else 0.0
    if not MIX_LEAST <= share <= MIX_MOST:
        return None
    return {"lh2": math.floor(100 * (h - tank["lh2"])) / 100, "lox": math.floor(100 * (o - tank["lox"])) / 100}


def _volley(q, ledger):
    """The launch site has its fuel machines and ships are still to leave: until then the machines stay on the program that takes no parts."""
    site, st = ledger.get("trial:launch_site") or {}, ledger.get("trial:colony") or {}
    waits = any((st.get("ships") or {}).get(s["label"], {}).get("phase") not in ("dust", "fly", "land", "done") for s in q["ships"])      # those on their way need no more fuel
    return bool(site.get("phase") == "done" and site.get("ice")) and st.get("phase") != "done" and not st.get("hold") and waits


def whole(body, most_gone_t, whole_t=0.0):
    """Nobody has begun to dig there. `whole_t`: what was left when the body was listed; some start with up to 5,000 t more than their "initial" reserves. Somebody who took 0.5 t has landed: 21 of 27 that began went on, and most had 2% only 300 ticks later."""
    first = float(body.get("initial_reserves_t") or 0.0)
    left = body.get("remaining_reserves_t")
    return first > 0.0 and max(first, whole_t) - float(sum((body.get("commodity_reserves_t") or {}).values()) if left is None else left) <= most_gone_t


def ship_needs(v, q, phase):
    """Tonnes of parts a ship in this phase will still take from the store: hull, kit and cargo; hull and cargo; cargo."""
    hull = float((v.blueprints.get(q["ship"]) or {}).get("fab_parts_t") or 95.0)
    n = {"wait": 3, "unpacked": 3, "pack": 2, "ship": 2, "queue": 1, "fill": 1, "launch": 1}.get(phase, 0)
    return (q["cargo"]["structural_parts"] if n else 0.0) + (hull if n > 1 else 0.0) + (BLUEPRINTS[q["kit"]]["bom"]["structural_parts"] if n > 2 else 0.0)


def colony_mines(cfg, ledger):
    """[(settings, landing)] of the mines our own ships founded, in the words of a mission: company/mining.py runs them like those of the methane ships.
    What has landed is in the ledger by itself, so the mines go on when the trial is over, switched off or started again."""
    q = (cfg.get("trials") or {}).get("colony") or {}
    return [({"name": e["name"], "mine": {**(q.get("mine") or {}), **((q.get("mines") or {}).get(e["body"]) or {})}}, e) for _, e in sorted((ledger.get("colony_mines") or {}).items())]


ALL_OF_IT = 1e9


def set_aside(v, ledger):
    """{body: tonnes of parts that company/mine.py leaves alone there}: what pad, yard and the ships whose turn has come still take. Only as many ships as the
    store can pay for; what is over is free for repairs at once, and so is everything once no ship may leave."""
    spec = asked(v.cfg)
    q, st, site = spec.get("colony"), ledger.get("trial:colony") or {}, ledger.get("trial:launch_site") or {}
    st = {} if q and st.get("run", 1) != q.get("run", 1) else st
    node = q and next((str(a["node_id"]) for a in v.assemblies if str(a.get("label")).startswith("mn-") and not a.get("in_transit") and q["body"] in str(a.get("node_id")).split(":")), None)
    if not node or st.get("phase") == "done" or st.get("hold") or v.tick < q.get("aside_from", math.inf):
        return {}
    if v.tick < (ledger.get("volley_acted") or -1):          # a view from before our last order still shows the parts it took: no repair until the next look
        return {q["body"]: ALL_OF_IT}
    out = sum(b["structural_parts"] for b, ph in ((PAD_BOM, ("start",)), (D.STATIONS[D.YARD]["bom"], ("start", "yard"))) if site.get("phase", "start") in ph)
    ships, spare = st.get("ships") or {}, SPARE_PARTS_T if out else 0.0
    for i, s in enumerate(q["ships"]):
        if i and q.get("first_alone") and not (ships.get(q["ships"][0]["label"]) or {}).get("aboard"):
            break
        ph = (ships.get(s["label"]) or {}).get("phase", "wait")
        need = ship_needs(v, q, ph)
        if ph == "wait" and out + need > v.stock(node, "structural_parts"):           # one that has its kit keeps its parts in any case
            break
        out, spare = out + need, spare + (SPARE_PARTS_T if need else 0.0)
    return {q["body"]: round(out + spare, 1)} if out else {}


def lent(cfg, ledger):
    """{body: labels of mine machines that a trial has borrowed}. company/mine.py binds no program to them meanwhile."""
    out = {}
    fills = any(x.get("lent") and not x.get("rest") for x in ((ledger.get("trial:colony") or {}).get("ships") or {}).values())
    for n, phases in (("fuel_test", ("rest", "run")), ("take_off_2", ("fuel", "launch")), ("launch_site", ("lend", "fill", "stop")), ("colony", ("run",) if fills else ())):
        q = asked(cfg).get(n)
        if q and ((ledger.get(f"trial:{n}") or {}).get("phase") in phases or n == "colony" and q.get("keep_lent") and _volley(q, ledger)):
            out.setdefault(q["body"], []).extend(x for x in (q["drill"], q["stack"]) if x not in out.get(q["body"], []))
    return out


def spared(cfg, ledger):
    """{body: labels of machines that nobody but their trial may give an order}. Unlike `lent`, the rest of the mine runs on as it is."""
    q = asked(cfg).get("replicate_grow")
    return {q["body"]: [q["unit"]]} if q and (ledger.get("trial:replicate_grow") or {}).get("phase") in ("go", "watch", "off", "settle") else {}


def grow_verdict(st):
    """The reading of replicate_grow, fixed before it ran. A foundry within NEAR ticks of an order of ours is no copy: every such order brings one."""
    new = st.get("new", {}).values()
    if any(x["left"] for x in new):
        return "launches: something the seeding built is on its way or stands on a body that is not ours"
    if any(x["carrier"] for x in new):
        return "prepares: a carrier was built and stayed. Fuel is the likely next thing it lacks"
    if st.get("most_units", 0) > st.get("units", 0) or any(x["foundry"] and x["near"] == "no" for x in new):
        return "only grows: copying in place works. This says nothing about launching"
    return "nothing: with this target a stocked factory did not grow. This does not show that a mine with fuel cannot launch"


def fuel_verdict(rows, keeper):
    """Rows [tick, hydrogen t, oxygen t, ice t, program of the drill, program of the stack, ...]. "works" needs both to grow, oxygen at least five times as
    much as hydrogen (electrolysis gives eight; less means somebody throws it out), and both machines on the program of the trial all the time."""
    if len(rows) < 3:
        return "not shown: too few readings"
    if any(set(r[4:6]) != {keeper} for r in rows[1:]):
        return "does not work: a machine did not keep the program of the trial"
    h, o = (rows[-1][i] - rows[0][i] for i in (1, 2))
    text = f"{h:.3f} t of hydrogen and {o:.3f} t of oxygen in {rows[-1][0] - rows[0][0]} ticks"
    return f"does not work: {text}" if h <= 0.0 or o <= 0.0 else f"does not work, oxygen is lost: {text}" if o < 5.0 * h else f"works: {text}"


def _harm(who, before, after, most):
    """({main group: share of its health lost in a take-off}, why no further ship may leave or None). A group that is gone lost everything."""
    fell = {x: round((h - after.get(x, [0.0])[0]) / h, 4) for x, (h, n) in before.items() if h > 0.0 and n >= COLONY_BIG}
    worst = max(fell.values(), default=0.0)
    return fell, f"the take-off of {who} cost a main group {worst:.1%} of its health" if worst > most else None


class Trials:
    name = "experiment"

    def __init__(self, ledger, dispatcher, log, api):
        self.l, self.d, self.log, self.api = ledger, dispatcher, log, api
        self.looks, self.newest = 0, -1                      # extra looks in this round; tick of the newest view HURRIED was asked with

    def _mark(self):
        """What tells one step of the launch from the next: phases, targets and the tick of the last order. Readings alone are no step."""
        site, st = (self.l.get(f"trial:{n}") or {} for n in HURRIED)
        return [site.get("phase"), site.get("pad"), site.get("sw"), st.get("phase"), self.l.get("volley_acted"),
                *((n, *(x.get(k) for k in ("phase", "to", "lent", "digs", "go"))) for n, x in sorted((st.get("ships") or {}).items()))]

    def hurry(self, look, cfg):
        """launch_site and colony again, between the orders of other planners. A round takes 25 to 75 ticks and each of them needs a dozen steps before the first
        ship can leave: one step per round would miss the windows. No other rule: the same steps in the same order, each with a look of its own that is newer than
        the last order, none while an order of theirs has no answer, and at most MORE_LOOKS a round."""
        spec, st = asked(cfg), self.l.get("trial:colony") or {}
        q = spec.get("colony")
        if not q or "launch_site" not in spec:
            return
        old = st.get("run", 1) != q.get("run", 1)
        leaving = not st.get("ships") or any(x.get("phase") not in ("fly", "land", "done") for x in st["ships"].values())
        if not old and (st.get("phase") == "done" or not leaving):
            return
        for _ in range(STOP_LOOKS):
            if self.looks >= MORE_LOOKS or any(str(o["key"]).startswith(tuple(f"trial-{n}-" for n in HURRIED)) for o in self.l.unresolved()):
                return
            self.looks += 1
            v, was = look(), self._mark()
            self.step(v, only=HURRIED)
            if self._mark() == was:
                return

    def step(self, v, wait=False, only=None):
        """`wait`: a ship is being fuelled, so nothing that may take a minute. `only`: these alone, see hurry()."""
        spec = asked(v.cfg)
        stale = v.tick < max(self.newest, (self.l.get("volley_acted") or -1))           # the view of the round is older than what hurry() saw and did since
        if not stale:
            self.newest = v.tick
        for name in ("materials", "nuclear", "designs", "cooler_stand_2", "nuclear_build", "driver", "own_yard", "own_kit", *REPLICATE, "replicate_ice", "replicate_ice_2", "replicate_ice_3", "take_off", "fuel_test",
                     "launch_site", "designs_2", "hull", "cold_pair", "take_off_2", "spare_parts", "colony", "replicate_grow"):
            if not spec.get(name) or wait and name == "cooler_stand_2" or only and name not in only or stale and name in HURRIED:
                continue
            old = self.l.get(f"trial:{name}") or {"phase": "start", "at": v.tick, "log": []}
            if spec[name] is not True and isinstance(spec[name], dict) and old.get("run", 1) != spec[name].get("run", 1):       # asked again with other ships: a fresh start
                old = {"phase": "start", "at": v.tick, "log": [], "run": spec[name]["run"]}
            if name == "cold_pair" and old["phase"] == "done" and MIX in str(old.get("answer")) and not (old.get("again") or old.get("verdict")):
                old = dict(old, phase="fill", again=True, tries=0, at=v.tick, next=v.tick)       # its first load had the wrong mix; the two ships still stand there
            if name == "colony":
                old = self._again(v, spec[name], old)
            if old["phase"] == "done":
                continue
            st = getattr(self, "_" + name)(v, spec, dict(old, log=list(old["log"])))
            if st != old:
                self.l.set(f"trial:{name}", st)

    def _send(self, v, name, what, acts, why):
        """The result once the order is settled, else None: the same key goes out again and is never carried out twice."""
        r = self.d.send(key=f"trial-{name}-{what}", planner=self.name, actions=acts, tick=v.tick, reason=f"Trial {name}: {why}")
        if name in HURRIED:
            self.l.set("volley_acted", self._when(r, v) + 1)                             # the first tick whose view shows it for certain
        if r.state not in ("done", "failed"):
            return None
        self.log("trial", name=name, step=what, state=r.state, result=r.summaries()[:3])
        return r

    def _site(self, v, spec):
        """Where our machines stand on that body, or None while it cannot be reached."""
        nodes = {str(a.get("node_id")) for a in v.assemblies if str(a.get("label")).startswith("mn-") and not a.get("in_transit")}
        node = next((n for n in sorted(nodes) if spec["body"] in n.split(":")), None)
        return node if node and v.in_contact(node) else None

    def _materials(self, v, spec, st):
        q = spec["materials"]
        if v.tick < q.get("from_tick", 0):                  # it costs money, so not long before a ship needs it
            return st
        ships = [s["name"] for s in v.cfg.get("expeditions") or [] if s.get("vessel")]
        if ships and not any((self.l.get("landing_proven") or {}).get(n) for n in ships):       # the landing comes first, see Company._landings
            return st
        cost = sum(D.buy_cost(c, t, v.mfg(q["port"])) for c, t in q["cargo"].items())
        r = self.d.send(key="trial-materials-buy", planner=self.name, tick=v.tick, cost=cost, cash=v.cash, reason=f"Trial materials: does Earth sell {', '.join(q['cargo'])}?",
                        actions=[{"kind": "spot_trade", "node_id": q["port"], "commodity": c, "delta_tonnes": t} for c, t in q["cargo"].items()])
        if r.state not in ("done", "failed"):
            return st
        self.log("trial", name="materials", step="buy", state=r.state, result=r.summaries()[:3])
        return dict(st, phase="done", sold=r.ok, answer=r.summaries()[:3])

    def _nuclear(self, v, spec, st):
        if NUCLEAR["name"] in v.blueprints:
            return dict(st, phase="done", answer="registered")
        r = self._send(v, "nuclear", "register", [NUCLEAR], "will the server take a nuclear ship design?")
        return st if r is None else dict(st, phase="done", answer=r.summaries()[:1])

    def _designs_2(self, v, spec, st):
        return self._designs(v, spec, st, "designs_2", DESIGNS_2)

    def _hull(self, v, spec, st):
        """The ship for far bodies and the program of its cooler: a design and an upload, nothing is built."""
        if not st.get("designed"):
            st = self._designs(v, spec, st, "hull", HULL)
            return dict(st, phase="program", designed=True) if st["phase"] == "done" else st
        ready, st = self._cooler_program(v, st, "hull", DEEP_SW, DEEP_SRC)
        return dict(st, phase="done", program=True) if ready else st

    def _spare_parts(self, v, spec, st):
        """0.4 x 0.71 x empty mass x health comes back as parts (200 drills of ast_s_0034 gave 1,523 t). Only a group that does nothing, and only when parts are short."""
        q, did = spec["spare_parts"], dict(st.get("did") or {})
        if v.tick < q["from_tick"] or q.get("after") and not (((self.l.get("trial:colony") or {}).get("ships") or {}).get(q["after"]) or {}).get("aboard"):
            return st                                            # the parts are for further ships, and none of them leaves before the first one did well
        borrowed = {x for names in lent(v.cfg, self.l).values() for x in names}
        for body, label in q["groups"].items():
            node, unit = self._site(v, {"body": body}), v.asm(label)
            if body in did or node is None or unit is None or unit.get("node_id") != node or label in borrowed:
                continue
            if v.stock(node, "structural_parts") >= q["below_t"] or float((unit.get("policy") or {}).get("duty_cycle") or 0.0) > 0.0 or v.stock(node, "silicon") > 100.0:
                continue
            r = self._send(v, "spare_parts", body, [{"kind": "scrap_assembly", "assembly_id": aid(unit)}], f"{label} has nothing to do and {body} needs parts for ships")
            if r is not None:
                did[body] = [v.tick, r.ok, *r.summaries()[:1]]
        return dict(st, did=did, phase="done" if len(did) == len(q["groups"]) else "run")

    def _designs(self, v, spec, st, name="designs", designs=DESIGNS):
        """Each design goes out once by itself: a refusal of one says nothing about the others. Then what the server made of them."""
        said = dict(st.get("said") or {})
        for d in designs:
            if d["name"] in said:
                continue
            if d["name"] in v.blueprints:
                said[d["name"]] = [True, "registered"]
                continue
            r = self._send(v, name, d["name"], [d], "will the server take this ship design, and what does it weigh?")
            if r is not None:
                said[d["name"]] = [r.ok, *r.summaries()[:1]]
        facts = {n: {k: b.get(k) for k in FACTS} for n, (ok, *_) in said.items() if ok and (b := v.blueprints.get(n))}
        st = dict(st, said=said, facts=facts)
        if len(said) < len(designs) or len(facts) < sum(ok for ok, *_ in said.values()):       # the design shows in the next look
            return st
        self.log("trial", name=name, step="facts", state="done", result=facts)
        return dict(st, phase="done")

    def _cooler_stand_2(self, v, spec, st):
        """The first run (trial:cooler_stand) showed nothing: its program never switched the cooler off."""
        if st["phase"] == "asked":                          # stopped during the run: it may have been billed, so it is not sent again
            return dict(st, phase="done", verdict="not shown: no answer kept")
        self.l.set("trial:cooler_stand_2", dict(st, phase="asked", at=v.tick))
        try:
            res = self.api.site_stand({"code": COOLER.read_text(), "scenario": "cryo_boiloff", "ticks": 72, "seed": 42})
        except Exception as x:
            res = {"error": f"{type(x).__name__}: {x}"[:300]}
        answer = {k: x for k, x in res.items() if not isinstance(x, (list, dict))}
        kept, trace = res.get("final_mem") or {}, [[t.get(k) for k in TRACE] for t in res.get("trace") or []]
        verdict = cooler_verdict(kept, [r[TRACE.index("cryocooler_kw")] for r in trace])
        self.log("trial", name="cooler_stand_2", step="run", state="failed" if "error" in res else "done", verdict=verdict, mem=kept, result=answer)
        return dict(st, phase="done", at=v.tick, verdict=verdict, answer=answer, mem=kept, columns=TRACE, trace=trace)

    def _nuclear_build(self, v, spec, st):
        q = spec["nuclear_build"]
        node, yard = q["node"], any(a.get("node_id") == q["node"] and str(a.get("label")).startswith("yd-") and not a.get("in_transit") for a in v.assemblies)
        if NUCLEAR["name"] not in v.blueprints or not yard or not v.in_contact(node) or v.stock(node, "structural_parts") < q["keep_parts_t"] + 100.0 \
                or v.stock(node, "avionics") < q["keep_avionics_t"] + 10.0:
            return st
        r = self._send(v, "nuclear_build", "build", [{"kind": "build_assembly", "blueprint_id": NUCLEAR["name"], "node_id": node, "use_local_fabrication": True, "label": SHIP}],
                       f"which materials does the nuclear ship take at {node}?")
        return st if r is None else dict(st, phase="done", built=r.ok, answer=r.summaries()[:1])

    def _driver(self, v, spec, st):
        q, node = spec["driver"], self._site(v, spec)
        if node is None:
            return st
        unit, to = v.asm(LABEL), q["to"]
        if st["phase"] == "start":
            short = [c for c, t in BOM.items() if v.stock(node, c) < t + (q["keep_parts_t"] if c == "structural_parts" else 0.0)]
            short += [c for c, t in q["cargo"].items() if v.stock(node, c) < t]
            if short:
                return dict(st, short=short)
            acts = [] if DRIVER in v.blueprints else [{"kind": "register_blueprint", "name": DRIVER, "frame": "frame_static", "modules": MODULES}]
            acts += [{"kind": "build_assembly", "blueprint_id": DRIVER, "node_id": node, "use_local_fabrication": True, "label": LABEL},
                     {"kind": "bind_site_autonomy", "assembly_id": LABEL, "program_id": q["keeper"]}]
            r = self._send(v, "driver", "build", acts, f"one small mass driver at {node} from stock")
            return st if r is None else dict(st, phase="charge" if r.ok else "done", at=v.tick, answer=r.summaries()[:3])
        if st["phase"] == "charge":
            if unit is None or (float(unit.get("battery_kwh") or 0.0) < READY_KWH and v.tick - st["at"] < CHARGE_TICKS):
                return st if v.tick - st["at"] < 10 * CHARGE_TICKS else dict(st, phase="done", answer="the machine never appeared")
            before = {c: v.stock(to, c) for c in q["cargo"]}
            r = self._send(v, "driver", "fire", [{"kind": "fire_mass_driver", "assembly_id": aid(unit), "destination_node": to, "cargo": q["cargo"]}],
                           f"one shot of {q['cargo']} from {node} to {to}")
            return st if r is None else dict(st, phase="watch" if r.ok else "done", at=v.tick, before=before, answer=r.summaries()[:1])
        got = {c: round(v.stock(to, c) - st["before"][c], 3) for c in q["cargo"]}
        if v.tick - st["at"] < WATCH_TICKS and not all(got[c] > 0.5 * t for c, t in q["cargo"].items()):
            return st
        self.log("trial", name="driver", step="arrived", state="done", result=[f"{got} more at {to} {v.tick - st['at']} ticks after the shot"])
        return dict(st, phase="done", arrived=got)

    def _own_yard(self, v, spec, st):
        """Yard first; then the ship, asked again a few times because a new yard may still be charging. Every answer is kept."""
        q = spec["own_yard"]
        node = self._site(v, q)
        if node is None or q["ship"] not in v.blueprints or D.YARD not in v.blueprints or q["keeper"] not in v.site_sw:
            return st
        rich = v.stock(node, "structural_parts") >= q["keep_parts_t"] + 100.0 and v.stock(node, "avionics") >= q["keep_avionics_t"] + 10.0
        if st["phase"] == "start":
            if not rich:
                return st
            r = self._send(v, "own_yard", "yard", [{"kind": "build_assembly", "blueprint_id": D.YARD, "node_id": node, "use_local_fabrication": True, "label": OWN_YARD},
                                                   {"kind": "bind_site_autonomy", "assembly_id": OWN_YARD, "program_id": q["keeper"]}], f"a shipyard at {node} from stock")
            return st if r is None else dict(st, phase="ship" if r.ok else "done", yard=r.ok, at=v.tick, tries=0, answer=r.summaries()[:2])
        if v.tick - st["at"] < SHIP_WAIT or not rich:
            return st
        r = self._send(v, "own_yard", f"ship-{st['tries']}", [{"kind": "build_assembly", "blueprint_id": q["ship"], "node_id": node, "use_local_fabrication": True, "label": OWN_SHIP}],
                       f"one empty {q['ship']} at {node} from stock")
        if r is None:
            return st
        st = dict(st, at=v.tick, tries=st["tries"] + 1, ship=r.ok, log=st["log"] + [[v.tick, *r.summaries()[:1]]])
        return dict(st, phase="done") if r.ok or st["tries"] >= SHIP_TRIES else st

    def _own_kit(self, v, spec, st):
        """Asked for packed first. Refused, the machine is built and then repacked, a few times because a new one may not count as idle yet."""
        q = spec["own_kit"]
        node = self._site(v, q)
        if node is None or q["kit"] not in v.blueprints:
            return st
        rich = v.stock(node, "structural_parts") >= q["keep_parts_t"] + 100.0 and v.stock(node, "avionics") >= q["keep_avionics_t"] + 10.0
        build = {"kind": "build_assembly", "blueprint_id": q["kit"], "node_id": node, "use_local_fabrication": True, "label": OWN_KIT}
        if st["phase"] == "start":
            if not rich:
                return st
            r = self._send(v, "own_kit", "packed", [dict(build, packed=True)], f"one packed {q['kit']} at {node} from stock")
            return st if r is None else dict(st, phase="done" if r.ok else "build", kit=r.ok, at=v.tick, tries=0, log=st["log"] + [[v.tick, *r.summaries()[:1]]])
        if st["phase"] == "build":
            if not rich:
                return st
            r = self._send(v, "own_kit", "build", [build], f"one {q['kit']} at {node} from stock, to be packed there")
            return st if r is None else dict(st, phase="pack" if r.ok else "done", at=v.tick, log=st["log"] + [[v.tick, *r.summaries()[:1]]])
        own = v.asm(OWN_KIT)
        if own is None or v.tick - st["at"] < SHIP_WAIT:
            return st
        r = self._send(v, "own_kit", f"pack-{st['tries']}", [{"kind": "repack_assembly", "assembly_id": aid(own)}], f"pack {OWN_KIT} at {node}")
        if r is None:
            return st
        st = dict(st, at=v.tick, tries=st["tries"] + 1, kit=r.ok, log=st["log"] + [[v.tick, *r.summaries()[:1]]])
        return dict(st, phase="done") if r.ok or st["tries"] >= SHIP_TRIES else st

    def _launch_site(self, v, spec, st):
        """Pad, yard, fuel, each an order of its own: a refusal of one is noted and the others go on. Then one fill of the store, to know the rate."""
        q, name, ph = spec["launch_site"], "launch_site", st["phase"]
        node = self._site(v, q) if v.tick >= q["from_tick"] else None
        if node is None:
            return st
        rich = lambda *boms: all(v.stock(node, c) >= q[keep] + sum(b[c] for b in boms) for c, keep in (("structural_parts", "keep_parts_t"), ("avionics", "keep_avionics_t")))
        build = lambda bp, label: [{"kind": "build_assembly", "blueprint_id": bp, "node_id": node, "use_local_fabrication": True, "label": label},
                                   {"kind": "bind_site_autonomy", "assembly_id": label, "program_id": q["keeper"]}]
        if ph == "start":
            if q["keeper"] == FUEL_SW and FUEL_SW not in v.site_sw:
                _, sw = self._cooler_program(v, dict(st.get("sw") or {}), name, FUEL_SW, FUEL_SRC)
                return dict(st, sw=sw) if sw.get("phase") != "done" else dict(st, sw=sw, phase="done", ice=False, why="no program for the fuel machines")
            if q["keeper"] not in v.site_sw or D.YARD not in v.blueprints:
                return st
            if PAD["name"] not in v.blueprints and "design" not in st:
                r = self._send(v, name, "design", [PAD], "will the server take a landing pad for a mine?")
                return st if r is None else dict(st, design=r.ok, asked=v.tick, log=st["log"] + [[v.tick, "design", *r.summaries()[:1]]])
            if PAD["name"] not in v.blueprints and st["design"] and v.tick - st["asked"] < 10 * EVERY:
                return st                                        # accepted, but not in our view yet
            if PAD["name"] in v.blueprints:
                if not rich(PAD_BOM):
                    return st
                r = self._send(v, name, "pad", build(PAD["name"], SITE_PAD), f"a landing pad at {node} from stock")
                if r is None:
                    return st
                st = dict(st, pad=r.ok, log=st["log"] + [[v.tick, "pad", *r.summaries()[:2]]])
            return dict(st, phase="yard", pad=st.get("pad", False))
        if ph == "yard":
            if not rich(D.STATIONS[D.YARD]["bom"]):
                return st
            r = self._send(v, name, "yard", build(D.YARD, SITE_YARD), f"a shipyard at {node} from stock")
            return st if r is None else dict(st, phase="ice", yard=r.ok, log=st["log"] + [[v.tick, "yard", *r.summaries()[:2]]])
        pair = [v.asm(x) for x in (q["drill"], q["stack"])]
        if ph in ("ice", "lend"):
            ice = ((v.discovered.get(q["body"]) or {}).get("commodity_reserves_t") or {}).get("water_ice") or 0.0
            if any(a is None or a.get("node_id") != node for a in pair) or ice < q["least_ice_t"]:
                return dict(st, phase="done", ice=False, why="a machine is missing or there is too little ice")
            if ph == "ice":                                  # first lent, see lent(): the mine planner leaves them alone from its next look on
                return dict(st, phase="lend", at=v.tick)
            if v.tick - st["at"] < 2:
                return st
            r = self._send(v, name, "ice", self._make_fuel(pair, q["keeper"]), f"{q['drill']} digs ice at {node} and {q['stack']} makes hydrogen and oxygen of it")
            return st if r is None else dict(st, phase="fill" if r.ok else "stop", ice=r.ok, at=v.tick, tries=0, log=st["log"] + [[v.tick, "ice", *r.summaries()[:4]]])
        stock = {c: round(v.stock(node, c), 1) for c in q["full"]}
        if ph == "fill":
            if st["log"][-1][1] != "fill" or v.tick - st["log"][-1][0] >= EVERY:
                st["log"].append([v.tick, "fill", stock, round(v.stock(node, "water_ice"), 1)])
                self.log("trial", name=name, step="fill", state="open", result=st["log"][-1])
            full = all(stock[c] >= t for c, t in q["full"].items())
            if not full and v.tick - st["at"] < q["fill_ticks"]:
                return st
            st = dict(st, phase="stop", tries=0, full=full, took=v.tick - st["at"], filled=stock)
        if pair[0]:                                              # also after a refused order: part of it may have been carried out
            r = self._send(v, name, f"stop-{st['tries']}", [{"kind": "set_policy", "assembly_id": aid(pair[0]), "extract_target": ICE_IDLE}], "stop digging ice")
            if r is None:
                return st
            if not r.ok and st["tries"] < 5:
                return dict(st, tries=st["tries"] + 1)
        self.log("trial", name=name, step="end", state="done", pad=st["pad"], yard=st["yard"], ice=st["ice"], full=st.get("full"), took=st.get("took"))
        return dict(st, phase="done")

    def _later(self, v, spec, st, name):
        if any(spec.get(n) and (self.l.get(f"trial:{n}") or {}).get("phase") != "done" for n in REPLICATE[:REPLICATE.index(name)]):
            return st
        if spec[name].get("carrier", next(iter(v.blueprints), None)) not in v.blueprints:
            return st
        return self._replicate(v, spec, st, name)

    def _replicate_ship(self, v, spec, st):
        return self._later(v, spec, st, "replicate_ship")

    def _belt(self, v, spec, st, name):
        known = any(float((a.get("orbital_elements") or {}).get("a") or 0.0) >= BELT_AU for a in v.discovered.values())
        return self._later(v, spec, st, name) if known or st["phase"] != "start" else st

    def _replicate_belt(self, v, spec, st):
        return self._belt(v, spec, st, "replicate_belt")

    def _replicate_foundry(self, v, spec, st):
        return self._belt(v, spec, st, "replicate_foundry")

    def _replicate_ice_2(self, v, spec, st):
        """Again: in the first run the mine's smelters threw the oxygen away (seen at tick 169,657). The machines of that run are used again."""
        if (self.l.get("trial:replicate_ice") or {}).get("phase") != "done":
            return st
        return self._replicate_ice(v, spec, st, "replicate_ice_2")

    def _replicate_ice_3(self, v, spec, st):
        """And again: the guard of the second run took a repair of the mine for the seeding. Same machines."""
        if (self.l.get("trial:replicate_ice_2") or {}).get("phase") != "done":
            return st
        return self._replicate_ice(v, spec, st, "replicate_ice_3")

    @staticmethod
    def _seeding(v, node, carrier):
        """What the seeding has built at this mine, {id: tonnes of parts}, and which of its things are on their way."""
        names, built, away = {str((b or {}).get("id")): n for n, b in v.blueprints.items()}, {}, []
        for x in [*v.assemblies, *v.kits]:
            kind = names.get(str(x.get("blueprint_id")), str(x.get("blueprint_id")))
            if not str(x.get("label")).startswith("VN-") and kind != carrier:
                continue
            if x.get("in_transit"):
                away.append(aid(x))
            if x.get("node_id") == node:
                each = BLUEPRINTS[kind]["bom"]["structural_parts"] if kind in BLUEPRINTS else float((v.blueprints.get(kind) or {}).get("fab_parts_t") or x.get("dry_mass_t") or 30.0)
                built[aid(x)] = round(each * int(x.get("unit_count") or 1), 1)
        return built, sorted(away)

    @staticmethod
    def _others(v, unit):
        # Beware: every configure_von_neumann order, "off" too, makes the server build one more such factory, 80 t of parts (seen at each of ten orders,
        # ticks 170,204-170,510); left alone, asm-776934 built nothing for 160 ticks.
        """Factories, here or at another mine, that the server itself has set to send seeds: it makes them that way, with a carrier that cannot fly
        (asm-772801 and asm-774405). One at a time, or nobody knows whose seed flew."""
        return [{"kind": "configure_von_neumann", "assembly_id": aid(a), "enabled": False} for a in v.assemblies
                if aid(a) != unit and str(a.get("label")).startswith("VN-") and not a.get("in_transit") and (a.get("policy") or {}).get("von_neumann_mode") and v.in_contact(a.get("node_id"))]

    def _replicate_ice(self, v, spec, st, name="replicate_ice"):
        third = name == "replicate_ice_3"                    # only this one looks at what the seeding itself built
        q = dict(spec["replicate_ice"], **(spec[name] if third else {}))
        node = self._site(v, q)
        if node is None:
            return st
        ph, stock = st["phase"], {c: round(v.stock(node, c), 1) for c in q["fill"]}
        parts, dig = v.stock(node, "structural_parts"), [f"{ICE_DRILL}{i}" for i in range(1, q["drills"] + 1)]
        if ph == "start":
            first = [n for n in REPLICATE if spec.get(n)] + ["own_yard"] * ((spec.get("own_yard") or {}).get("body") == q["body"])
            if any((self.l.get(f"trial:{n}") or {}).get("phase") != "done" for n in first):
                return st                                    # one at a time, or nobody knows whose seed flew
            if q["carrier"] not in v.blueprints:
                if st.get("asked"):                          # accepted, but not in our view yet
                    return st if v.tick - st["asked"] < 10 * EVERY else dict(st, phase="done", why="the design never appeared")
                r = self._send(v, name, "design", [dict(HYDROGEN, name=q["carrier"])], "will the server take a hydrogen ship a mine can build?")
                return st if r is None else dict(st, asked=v.tick, answer=r.summaries()[:1]) if r.ok else dict(st, phase="done", answer=r.summaries()[:1])
            ice = ((v.discovered.get(q["body"]) or {}).get("commodity_reserves_t") or {}).get("water_ice") or 0.0
            units = [*dig, *(f"{ICE_STACK}{i}" for i in range(1, q["stacks"] + 1)), ICE_FAB]
            kinds = [next(b for k, b in ICE_MACHINES.items() if u.startswith(k)) for u in units]
            new = {u for u in units if v.asm(u) is None}
            if ice < q["least_ice_t"] or q["keeper"] not in v.site_sw or any(b not in v.blueprints for b in kinds) \
                    or any(v.stock(node, c) < q[keep] + sum(BLUEPRINTS[b]["bom"][c] for u, b in zip(units, kinds) if u in new) for c, keep in (("structural_parts", "keep_parts_t"), ("avionics", "keep_avionics_t"))):
                return st
            acts = []
            for u, b in zip(units, kinds):
                acts += [{"kind": "build_assembly", "blueprint_id": b, "node_id": node, "use_local_fabrication": True, "label": u}] if u in new else []
                acts += [{"kind": "bind_site_autonomy", "assembly_id": u, "program_id": q["keeper"]}]
                work = {"extract_target": "water_ice"} if u in dig else {"recipe": "electrolyze_ice"} if u.startswith(ICE_STACK) else None
                acts += [dict({"kind": "set_policy", "assembly_id": u, "enabled": True, "duty_cycle": 1.0}, **work)] if work else []
            r = self._send(v, name, "build", acts, f"{len(units)} machines at {node} to make hydrogen and oxygen from its ice")
            return st if r is None else dict(st, phase="fill" if r.ok else "stop", at=v.tick, tries=0, before=stock, answer=r.summaries())
        if ph == "fill":
            if not st["log"] or v.tick - st["log"][-1][0] >= EVERY:
                st["log"].append([v.tick, "fill", stock])
            late = v.tick - st["at"] >= q["fill_ticks"]
            if v.asm(ICE_FAB) is None or not all(stock[c] >= t for c, t in q["least" if late else "fill"].items()):
                return dict(st, phase="stop", why="no propellant in time") if late else st
            built, away = self._seeding(v, node, q["carrier"])
            others = st.get("others", self._others(v, aid(v.asm(ICE_FAB)))) if third else []
            r = self._send(v, name, "on", others + [{"kind": "configure_von_neumann", "assembly_id": aid(v.asm(ICE_FAB)), "enabled": True, "target_units": 1,
                                            "daughter_carrier_blueprint_id": (v.blueprints[q["carrier"]] or {}).get("id") or q["carrier"]}],
                           f"let {ICE_FAB} launch seeds to other bodies, with {stock} in store")
            if r is None:
                return dict(st, others=others) if third else st                # an order without an answer goes out again as it was
            if third:
                st = dict(st, built=built, away=away)
            return dict(st, phase="watch" if r.ok else "off", at=v.tick, unit=aid(v.asm(ICE_FAB)), parts=parts, filled=stock, bodies=self._bodies(v), answer=r.summaries()[:1])
        if ph == "watch":
            if st["log"][-1][1] == "fill" or v.tick - st["log"][-1][0] >= EVERY:
                row = [v.tick, "watch", stock, round(parts, 1), sorted(set(self._bodies(v)) - set(st["bodies"])), self._where(v)]
                st["log"].append(row)
                self.log("trial", name=name, step="watch", state="open", result=row)
            if third:
                built, away = self._seeding(v, node, q["carrier"])
                left = sorted(set(away) - set(st["away"]))
                took = round(sum(max(0.0, t - st["built"].get(i, 0.0)) for i, t in built.items()), 1)
                end = (f"a ship has left: {left}" if left else f"the seeding took {took} t of parts" if took > q["most_parts_t"] else f"only {parts:.0f} t of parts are left"
                       if parts < q["stop_parts_t"] else "no ship left in time" if v.tick - st["at"] >= q["ticks"] else None)
                if end is None:
                    asked = st.get("hushed", [])             # each new one is switched off once; the order at the end tries again
                    new = st.get("hush") or [x for x in self._others(v, st["unit"]) if x["assembly_id"] not in asked]
                    if new:
                        r = self._send(v, name, f"hush-{len(asked)}", new, "the server has made another factory that sends seeds")
                        st = dict(st, hush=new) if r is None else dict(st, hush=None, hushed=asked + [x["assembly_id"] for x in new])
                    return dict(st, seeding_t=took)
                self.log("trial", name=name, step="end", state="done", result=end, built=built)
                st = dict(st, seeding_t=took, end=end, ship_left=bool(left))
            elif v.tick - st["at"] < q["ticks"] and st["parts"] - parts <= q["most_parts_t"]:
                return st
            st = dict(st, phase="off", tries=0)
        if st["phase"] == "off":
            others = self._others(v, st["unit"]) if third else []
            r = self._send(v, name, f"off-{st['tries']}", st.get("offs") or [{"kind": "configure_von_neumann", "assembly_id": st["unit"], "enabled": False}, *others], "switch it off again")
            if r is None and third and not st.get("offs"):
                return dict(st, offs=[{"kind": "configure_von_neumann", "assembly_id": st["unit"], "enabled": False}, *others])
            st = dict(st, offs=None) if third and r is not None else st
            if r is None:
                return st
            if not r.ok and st["tries"] < 5:
                return dict(st, tries=st["tries"] + 1)
            st = dict(st, phase="stop", tries=0, off=r.ok, used_parts_t=round(st["parts"] - parts, 1))
        there = [u for u in dig if v.asm(u)]                 # also after a refused order: some of it may stand
        if there:
            r = self._send(v, name, f"stop-{st['tries']}", [{"kind": "set_policy", "assembly_id": u, "extract_target": ICE_IDLE} for u in there], "stop digging ice")
            if r is None:
                return st
            if not r.ok and st["tries"] < 5:
                return dict(st, tries=st["tries"] + 1)
        return dict(st, phase="done", left=stock)

    @staticmethod
    def _make_fuel(pair, keeper):
        """A drill to ice and a refinery to hydrogen and oxygen."""
        return [x for a, work in zip(pair, ({"extract_target": "water_ice"}, {"recipe": "electrolyze_ice"})) for x in
                ({"kind": "bind_site_autonomy", "assembly_id": aid(a), "program_id": keeper},
                 dict({"kind": "set_policy", "assembly_id": aid(a), "enabled": True, "duty_cycle": 1.0}, **work))]

    def _fuel_test(self, v, spec, st):
        q, name, ph = spec["fuel_test"], "fuel_test", st["phase"]
        node = self._site(v, q)
        if node is None or ph == "start" and v.tick < q["from_tick"]:
            return st
        pair = [v.asm(x) for x in (q["drill"], q["stack"])]
        if any(a is None or a.get("node_id") != node for a in pair) or q["keeper"] not in v.site_sw:
            return dict(st, phase="done", verdict="not shown: a machine or its program is missing")
        ids = {str(p.get("id")): n for n, p in v.site_sw.items()}
        runs = lambda a: ids.get(str(a.get("site_autonomy_program_id")), str(a.get("site_autonomy_program_id")))
        if ph == "start":                                    # from now on the smelters of the mine rest, see oxygen_kept
            return dict(st, phase="rest", at=v.tick)
        if ph == "rest":
            awake = [a["label"] for a in v.assemblies if a.get("node_id") == node and str(a.get("label")).startswith("mn-smelt-") and a["label"] != q["stack"]
                     and not a.get("in_transit") and runs(a) != "mine_refine_v14"]
            if awake:
                return st if v.tick - st["at"] < 60 else dict(st, phase="done", verdict=f"not shown: {awake[0]} still throws oxygen out")
            r = self._send(v, name, "on", self._make_fuel(pair, q["keeper"]),
                           f"{q['drill']} digs ice and {q['stack']} makes fuel of it for {q['ticks']} ticks")
            return st if r is None else dict(st, phase="run", at=v.tick) if r.ok else dict(st, phase="done", verdict="not shown: the order was refused", answer=r.summaries())
        if not st["log"] or st["log"][-1][0] < v.tick:
            hw = pair[1].get("hardware") or {}
            st["log"].append([v.tick, *(round(v.stock(node, c), 4) for c in ("lh2", "lox", "water_ice")), *map(runs, pair), pair[0].get("last_output_note"),
                              pair[1].get("last_output_note"), hw.get("stack_fouling")])
        if v.tick - st["at"] < q["ticks"]:
            return st
        verdict = fuel_verdict(st["log"], q["keeper"])       # done: the mine planner gives both their own programs and work at its next look
        self.log("trial", name=name, step="verdict", state="done", verdict=verdict, last=st["log"][-1])
        return dict(st, phase="done", verdict=verdict)

    def _drills(self, v, st, ore, why, name="take_off"):
        """Our own ice drills to `ore`. True once that is settled, or after five refusals."""
        there = [a["label"] for a in v.assemblies if str(a.get("label")).startswith(ICE_DRILL)]
        if not there:
            return True, st
        r = self._send(v, name, f"{ore}-{st.get('turns', 0)}", [{"kind": "set_policy", "assembly_id": u, "extract_target": ore} for u in sorted(there)], why)
        return r is not None and (r.ok or st.get("turns", 0) >= 5), st if r is None else dict(st, turns=st.get("turns", 0) + 1)

    @staticmethod
    def flight(v, q, load, fade=LH2_FADE):
        """(km/s, hours, body) of the cheapest flight that leaves now, or None. `load`: tonnes of hydrogen and oxygen aboard; `fade`: hydrogen lost per tick.
        With `spare_lh2_t` in `q` the ship has a cooler that was seen to hold: so much is left over at departure, whatever the length of the flight."""
        node = lambda b: bodies.node(dict(v.discovered[b], id=b))
        if q["body"] not in v.discovered:
            return None
        best, tick = None, v.tick + 1
        dry = max(SHIP_DRY_T, float((v.blueprints.get(q["ship"]) or {}).get("dry_mass_t") or 0.0)) + q.get("payload_t", 0.0)
        ours = {x for a in v.assemblies if str(a.get("label")).startswith("mn-") and not a.get("in_transit") for x in str(a.get("node_id")).split(":")}
        for b in q["to"]:
            if b not in v.discovered or b == q["body"] or b not in ours and not q.get("new_body"):          # only where a mine of ours stands now
                continue
            route = astro._Route({"nodes": [node(q["body"]), node(b)]}, q["body"], b)
            dep = route.a.state(tick * astro.TICK_H)
            for h in range(*q["tof_hours"]):
                try:
                    dv = route.cost(tick, float(h), dep)
                except (ValueError, ZeroDivisionError):
                    continue
                need = (dry + 2.0) * math.expm1(1.05 * dv / SHIP_VE) if 0 < dv <= q["max_dv_km_s"] else math.inf
                left = q["spare_lh2_t"] if "spare_lh2_t" in q else 0.1 * math.exp(fade * h / astro.TICK_H)                      # so that 0.1 t is there for the landing
                if need + left <= 0.97 * sum(load.values()) and need * LH2_SHARE + left <= load["lh2"] and (best is None or dv < best[0]):
                    best = (dv, h, b)
        return best

    def _take_off(self, v, spec, st, name="take_off", label=TAKE_OFF):
        """May a ship leave an asteroid? One ship from the stock of the mine, its tanks from what replicate_ice left, no cargo, to another body of ours."""
        q, ph, ship = spec[name], st["phase"], v.asm(label)
        if ph == "fly":                                          # the answer to the question came with the receipt; this is only how it ended
            if ship is not None and ship.get("in_transit") and v.tick - st["left"] < 2000:
                return st
            end = "lost" if ship is None else "under way" if ship.get("in_transit") else str(ship.get("node_id"))
            self.log("trial", name=name, step="end", state="done", result=end)
            return dict(st, phase="done", end=end)
        node = self._site(v, q)
        if node is None:
            return st
        if ph == "start":
            if any(spec.get(n) and (self.l.get(f"trial:{n}") or {}).get("phase") != "done" for n in ("replicate_ice", "replicate_ice_2")):
                return st                                        # the two share the machines and the tanks
            if q["ship"] not in v.blueprints or not any(p in v.flight_sw for p in (GENTLE, MICRO)):
                return dict(st, phase="done", why="no design or no landing program")
            if v.stock(node, "structural_parts") < q["keep_parts_t"] + 60.0 or v.stock(node, "avionics") < q["keep_avionics_t"] + 10.0:
                return st
            if LIFT not in v.flight_sw and not st.get("asked"):
                r = self._send(v, name, "program", [{"kind": "upload_flight_software", "name": LIFT, "phase": "ascent", "source": LIFT_SRC}], "a take-off program for almost no gravity")
                return st if r is None else dict(st, asked=v.tick, answer=r.summaries()[:1]) if r.ok else dict(st, phase="done", answer=r.summaries()[:1])
            if LIFT not in v.flight_sw:
                return st if v.tick - st["asked"] < 10 * EVERY else dict(st, phase="done", why="the program never appeared")
            r = self._send(v, name, "build", [{"kind": "build_assembly", "blueprint_id": q["ship"], "node_id": node, "use_local_fabrication": True, "label": label}],
                           f"one empty {q['ship']} at {node} from stock")
            return st if r is None else dict(st, phase="bind" if r.ok else "stop", at=v.tick, tries=0, answer=r.summaries()[:1])
        if ph == "bind":
            land = GENTLE if GENTLE in v.flight_sw else MICRO
            r = self._send(v, name, f"bind-{st['tries']}", [{"kind": "bind_flight_software", "assembly_id": label, "phase": "ascent", "program_id": LIFT},
                                                            {"kind": "bind_flight_software", "assembly_id": label, "phase": "powered_descent", "program_id": land}], "its take-off and landing programs")
            if r is None:
                return st
            return dict(st, phase="fuel" if r.ok else "bind" if st["tries"] < 3 else "stop", tries=0 if r.ok else st["tries"] + 1, at=v.tick, answer=r.summaries()[-1:])
        if ph == "fuel":                                         # tanks are filled only when there is a flight: hydrogen boils off faster in a ship
            lh2 = min(q["full"]["lh2"] - float((ship or {}).get("fuel_lh2_t") or 0.0), 0.97 * v.stock(node, "lh2"), 0.97 * v.stock(node, "lox") / 6.0)
            load = st.get("ask") or {"lh2": math.floor(100 * lh2) / 100, "lox": math.floor(600 * lh2) / 100}      # an order that got no answer goes out again as it was
            if v.tick - st["at"] >= q["give_up_ticks"]:
                return dict(st, phase="stop", tries=0, why="no fuel or no flight in time")
            if load["lh2"] < q["least_lh2_t"]:
                if "stack" in q:                                 # two machines of the mine make it, see _take_off_2
                    return st
                if not st.get("digs"):
                    ok, st = self._drills(v, st, "water_ice", "dig ice again until the ship can be filled")
                    return dict(st, digs=True) if ok else st
                return st
            if v.tick < st.get("next", 0):
                return st
            best = self.flight(v, q, dict(load, lh2=load["lh2"] * math.exp(-OWN_FADE * (SETTLE + 2))), OWN_FADE) if q.get("own_loss") else self.flight(v, q, load)
            if best is None:
                return dict(st, next=v.tick + EVERY)
            r = self._send(v, name, f"fuel-{st['tries']}", [{"kind": "refuel_assembly", "assembly_id": label, "lh2_tonnes": load["lh2"], "lox_tonnes": load["lox"]}],
                           f"fill it for {best[2]}: {best[0]:.2f} km/s, {best[1]} hours")
            if r is None:
                return dict(st, ask=load)
            st = dict(st, ask=None)
            if not r.ok:
                return dict(st, tries=st["tries"] + 1, next=v.tick + EVERY, answer=r.summaries()[:1]) if st["tries"] < 5 else dict(st, phase="stop", tries=0, answer=r.summaries()[:1])
            return dict(st, phase="launch", tries=0, at=v.tick, load=load, next=v.tick + 1)
        if ph == "launch":
            if v.tick < st["next"]:
                return st
            go = st.get("go")                                    # an order that got no answer goes out again as it was
            if not go:
                if q.get("own_loss"):
                    lh2 = float((ship or {}).get("fuel_lh2_t") or 0.0)
                    if lh2 <= 0.0:                               # not shown yet, or nothing left
                        return st if v.tick - st["at"] < 100 else dict(st, phase="stop", tries=0, why="the tanks never showed any hydrogen")
                    if not st.get("first"):
                        return dict(st, first=[v.tick, lh2], next=v.tick + SETTLE)
                    st = dict(st, fade=round(max(OWN_FADE, math.log(st["first"][1] / lh2) / (v.tick - st["first"][0])), 5))
                    best = self.flight(v, q, {"lh2": 0.98 * lh2, "lox": 0.98 * float(ship.get("fuel_lox_t") or st["load"]["lox"])}, st["fade"])
                else:
                    best = self.flight(v, q, {c: 0.99 * t for c, t in st["load"].items()})
                if best is None:
                    return dict(st, next=v.tick + EVERY) if v.tick - st["at"] < 100 else dict(st, phase="stop", tries=0, why="the flight it was filled for is over")
                go = [round(best[0], 3), best[1], best[2]]
            r = self._send(v, name, f"launch-{st['tries']}", [{"kind": "launch_transit", "assembly_id": label, "target_body": go[2], "target_lat_deg": q["lat"], "target_lon_deg": q["lon"],
                                                               "tof_hours": float(go[1])}], f"{'may a ship leave an asteroid?' if name == 'take_off' else 'does the cooler hold in flight?'} {q['body']} to {go[2]}, {go[0]} km/s")
            if r is None:
                return dict(st, go=go)
            st = dict(st, go=None, log=st["log"] + [[v.tick, go, r.ok, *r.summaries()[:1]]])
            if r.ok:
                return dict(st, phase="off", then="fly", left=v.tick, tries=0)
            return dict(st, tries=st["tries"] + 1, next=v.tick + EVERY) if st["tries"] < 2 else dict(st, phase="stop", tries=0)
        ok, st = self._drills(v, st, ICE_IDLE, "stop digging ice") if st.get("digs") else (True, st)      # "off" or "stop"
        return dict(st, phase=st.get("then", "done")) if ok else st

    def _cooler_program(self, v, st, name, sw=COLD_SW, src=COLD_SRC):
        """(is the program there, the new state): uploads it once. A trial that cannot get it ends."""
        if sw in v.site_sw:
            return True, st
        if st.get("asked"):
            return False, st if v.tick - st["asked"] < 10 * EVERY else dict(st, phase="done", why="the program never appeared")
        if sw == COLD_SW and any(x.get("asked") and x.get("phase") != "done" for n in ("cold_pair", "take_off_2") if n != name and (x := self.l.get(f"trial:{n}") or {})):
            return False, st                                     # the other trial has just sent it
        acts, bound = [], {a.get("site_autonomy_program_id") for a in v.assemblies}
        if len(v.site_sw) >= SITE_SLOTS:                         # deleting a program unbinds its machines, so only one that nothing runs
            acts = [{"kind": "delete_site_autonomy", "program_id": v.site_sw[n]["id"]} for n in OLD_SW if n in v.site_sw and not {n, v.site_sw[n]["id"]} & bound][:1]
            if not acts:
                return False, dict(st, phase="done", why="no room for another program")
        r = self._send(v, name, "program", acts + [{"kind": "upload_site_autonomy", "name": sw, "source": src}], "a program that runs the cooler of a ship")
        return False, st if r is None else dict(st, asked=v.tick, answer=r.summaries()[-1:]) if r.ok else dict(st, phase="done", answer=r.summaries()[-1:])

    def _cold_pair(self, v, spec, st):
        """Does a ship keep its hydrogen with the cooler on? Two equal ships side by side at the mine, one of them without a program."""
        q, name, ph = spec["cold_pair"], "cold_pair", st["phase"]
        if ph == "start" and (v.tick < q["from_tick"] or any(spec.get(n) and (self.l.get(f"trial:{n}") or {}).get("phase") not in ("done", "fly")
                                                             for n in ("replicate_ice", "replicate_ice_2", "replicate_ice_3", "take_off"))):
            return st                                            # they share the machines and the store
        node = self._site(v, q)
        if node is None:
            return st
        if ph == "start":
            if q["ship"] not in v.blueprints:
                return dict(st, phase="done", why="the design was refused") if (self.l.get("trial:designs_2") or {}).get("phase") == "done" else st
            ready, st = self._cooler_program(v, st, name)
            if not ready:
                return st
            if v.stock(node, "structural_parts") < q["keep_parts_t"] + 70.0 or v.stock(node, "avionics") < q["keep_avionics_t"] + 10.0:
                return st
            r = self._send(v, name, "build", [*({"kind": "build_assembly", "blueprint_id": q["ship"], "node_id": node, "use_local_fabrication": True, "label": x} for x in COLD_SHIPS),
                                              {"kind": "bind_site_autonomy", "assembly_id": COLD_SHIPS[0], "program_id": COLD_SW}], f"two empty {q['ship']} at {node} from stock, one with a cooler program")
            return st if r is None else dict(st, phase="fill" if r.ok else "stop", at=v.tick, tries=0, answer=r.summaries()[:3])
        ships = [v.asm(x) for x in COLD_SHIPS]
        if ph == "fill":
            if v.tick - st["at"] >= q["fill_ticks"]:
                return dict(st, phase="stop", why="no fuel in time")
            if v.tick < st.get("next", 0) or None in ships:
                return st
            if any(v.stock(node, c) < 2.2 * t for c, t in q["load"].items()):
                if st.get("digs"):
                    return st
                ok, st = self._drills(v, st, "water_ice", "dig ice again until the two ships can be filled", name)
                return dict(st, digs=True) if ok else st
            r = self._send(v, name, f"fuel-{q['load']['lox']:g}-{st['tries']}", [{"kind": "refuel_assembly", "assembly_id": x, "lh2_tonnes": q["load"]["lh2"], "lox_tonnes": q["load"]["lox"]} for x in COLD_SHIPS],
                           f"{q['load']} into each of the two ships")
            if r is None:
                return st
            if not r.ok:
                return dict(st, tries=st["tries"] + 1, next=v.tick + EVERY, answer=r.summaries()) if st["tries"] < 3 else dict(st, phase="stop", answer=r.summaries())
            return dict(st, phase="watch", at=v.tick, answer=r.summaries())
        if ph == "watch":
            if not st["log"] or v.tick - st["log"][-1][0] >= EVERY:
                st["log"].append([v.tick, *_tank(ships[0]), *_tank(ships[1])])
            if v.tick - st["at"] < q["ticks"] and None not in ships:
                return st
            st = dict(st, phase="stop", verdict=pair_verdict(st["log"]) if None not in ships else "not shown: a ship is gone")
            self.log("trial", name=name, step="verdict", state="done", verdict=st["verdict"], first=st["log"][0], last=st["log"][-1])
        ok, st = self._drills(v, st, ICE_IDLE, "stop digging ice", name) if st.get("digs") else (True, st)
        return dict(st, phase="done") if ok else st

    @staticmethod
    def _healths(v, node):
        return {a["label"]: [a.get("health") or 0.0, a.get("unit_count") or 1] for a in v.assemblies
                if a.get("node_id") == node and not a.get("in_transit") and str(a.get("label")).startswith(("mn-", PAD_LABEL))}

    def _dust(self, v, st, name):
        """What a take-off did to the machines beside it: the lowest health of each in the DUST_TICKS after it, so that a repair hides nothing."""
        node, before, now = st["ground"]["node"], st["ground"]["before"], self._healths(v, st["ground"]["node"])
        low = {x: [min(h, (st.get("low") or {}).get(x, [h])[0]), n] for x, (h, n) in now.items()}
        st = dict(st, low={**(st.get("low") or {}), **low})
        if v.tick - st["left"] < DUST_TICKS:
            return st
        ship = v.asm(st["ground"]["ship"][0]) or {}
        dust = dust_verdict(before, st["low"], PAD_LABEL in before) + f"; the ship {st['ground']['ship'][1]} -> {ship.get('health')}"
        self.log("trial", name=name, step="dust", state="done", verdict=dust, ticks=v.tick - st["left"])
        return dict(st, dust=dust)

    def _take_off_2(self, v, spec, st):
        """The second ship: its cooler runs before it is filled and all the way. Built at once, filled only when cold_pair has shown that a cooler holds."""
        q, name, ph, ship = spec["take_off_2"], "take_off_2", st["phase"], v.asm(COLD_FLIGHT)
        phase = lambda n: (self.l.get(f"trial:{n}") or {}).get("phase")
        if st.get("ground") and st.get("left") and not st.get("dust"):
            st = self._dust(v, st, name)
            if ph == "fly" and (ship is None or not ship.get("in_transit")) and not st.get("dust"):
                return st                                    # lost at once: the machines are still looked at
        if ph == "fly":
            if ship is not None and ship.get("in_transit") and v.tick - st["left"] < 2000:
                rows = st.get("seen") or []
                late = not rows or v.tick - rows[-1][0] >= (10 if v.tick - st["left"] <= WATCH_AT[-1] + 10 else 50)
                return dict(st, seen=rows + [[v.tick, *_tank(ship)]]) if late else st
            end = "lost" if ship is None else "under way" if ship.get("in_transit") else str(ship.get("node_id"))
            verdict = flight_verdict(st.get("seen") or [], end, q["to"])
            self.log("trial", name=name, step="end", state="done", verdict=verdict)
            return dict(st, phase="done", end=end, verdict=verdict)
        node = self._site(v, q)
        if node is None or ph == "start" and v.tick < q["from_tick"]:
            return st
        if ph == "start":
            if q["ship"] not in v.blueprints:
                return dict(st, phase="done", why="the design was refused") if phase("designs_2") == "done" else st
            if LIFT not in v.flight_sw or not any(p in v.flight_sw for p in (GENTLE, MICRO)) or q["keeper"] not in v.site_sw:
                return dict(st, phase="done", why="a program is missing")
            ready, st = self._cooler_program(v, st, name)
            if not ready or v.stock(node, "structural_parts") < q["keep_parts_t"] + 60.0 or v.stock(node, "avionics") < q["keep_avionics_t"] + 10.0:
                return st
            r = self._send(v, name, "build", [{"kind": "build_assembly", "blueprint_id": q["ship"], "node_id": node, "use_local_fabrication": True, "label": COLD_FLIGHT},
                                              {"kind": "bind_site_autonomy", "assembly_id": COLD_FLIGHT, "program_id": COLD_SW}], f"one empty {q['ship']} at {node} from stock, its cooler program bound")
            return st if r is None else dict(st, phase="bind" if r.ok else "done", at=v.tick, tries=0, answer=r.summaries()[:2])
        if ph == "fuel" and not st.get("made"):
            pair = self.l.get("trial:cold_pair") or {}
            if pair.get("phase") != "done" or spec.get("fuel_test") and phase("fuel_test") != "done":
                return dict(st, at=v.tick) if "cold_pair" in spec else dict(st, phase="stop", why="cold_pair is not asked for")
            if not str(pair.get("verdict")).startswith("holds"):
                return dict(st, phase="stop", why="the cooler was not shown to hold")
            if spec.get("launch_site") and v.tick - q["from_tick"] < PAD_WAIT and (v.asm(PAD_LABEL) or {}).get("node_id") != node:
                return dict(st, at=v.tick)
            both = [v.asm(x) for x in (q["drill"], q["stack"])]
            if any(a is None or a.get("node_id") != node for a in both):
                return dict(st, phase="stop", why="a machine is missing")
            r = self._send(v, name, "make", self._make_fuel(both, q["keeper"]), f"{q['drill']} and {q['stack']} make its fuel")
            return st if r is None else dict(st, made=v.tick, at=v.tick) if r.ok else dict(st, phase="stop", why="the two machines did not take the order", answer=r.summaries())
        if ph == "launch" and not float((_tank(ship)[1]) or 0.0) > 0.0:       # filled, but no cooler at work: it would fly like to-1
            return st if v.tick - st["at"] < 30 else dict(st, phase="stop", why="the cooler does not run")
        if ph == "launch" and not st.get("go"):                  # the last look before the order; one without an answer may have been carried out
            st = dict(st, ground={"node": node, "ship": [COLD_FLIGHT, ship.get("health")], "before": self._healths(v, node)})
        return self._take_off(v, spec, st, name, COLD_FLIGHT)

    @staticmethod
    def _again(v, q, st):
        """`again` {ship: number}: a ship that was refused three times and still stands there with its kit is filled again, once for each number, under orders of new
        names, and those that waited for it wait again. (vl-1 was refused with 49.9 t: its design carries 40.)"""
        ships = dict(st.get("ships") or {})
        for n, k in (q.get("again") or {}).items():
            x = ships.get(n) or {}
            if x.get("phase") == "done" and str(x.get("why")).startswith("no body of the list") and not v.asm(n) and (st.get("asked_again") or {}).get(n) != k and not st.get("hold"):
                del ships[n]                                 # it never had an order; the list has other bodies now, so it waits as at first
                st = dict(st, phase="run", ships=ships, asked_again={**(st.get("asked_again") or {}), n: k})
                continue
            if x.get("phase") == "done" and x.get("why") == "refused three times" and x.get("again") != k and v.asm(n) and v.kit(f"ck-{n}") and not st.get("hold"):
                ships = {m: y for m, y in ships.items() if y.get("why") != "the first ship did not leave with its load"}
                ships[n] = dict(x, phase="fill", again=k, fails=0, fills=x["fills"] + 1, look=v.tick, next=v.tick, why=None, go=None, sure=None, ask=None, lent=None, digs=None, rest=None)
                st = dict(st, phase="run", ships=ships)
        return st

    def _colony(self, v, spec, st):
        """Each ship has a state of its own; only one is filled at a time, and nothing is filled after a take-off that did too much harm."""
        q, ships, hold, test = spec["colony"], dict(st.get("ships") or {}), st.get("hold"), self.l.get("trial:take_off_2") or {}
        if not hold and test.get("dust"):                    # the test flight before them counts as well
            hold = _harm("the test flight", (test.get("ground") or {}).get("before") or {}, test.get("low") or {}, q["most_damage"])[1]
        for i, s in enumerate(q["ships"]):
            old = ships.get(s["label"]) or {"phase": "wait", "log": []}
            if old["phase"] == "done":
                continue
            gone = old["phase"] in ("dust", "fly", "land") or old.get("then")
            if i and q.get("first_alone") and not gone:
                first = ships.get(q["ships"][0]["label"]) or {}
                if not hold and not first.get("aboard") and first.get("phase") != "done":
                    continue
                if hold or not first.get("aboard"):
                    ships[s["label"]] = dict(old, phase="off" if old["phase"] in ("fill", "launch") else "done", why=hold or "the first ship did not leave with its load")
                    continue
            if q.get("targets") and not gone and not old.get("sure") and old["phase"] != "off":
                old = self._aim(v, {**q, **s}, old, {x.get("to") for n, x in ships.items() if n != s["label"] and (x["phase"] != "done" or x.get("left"))})
                if old["phase"] in ("done", "off"):
                    ships[s["label"]] = old
                    continue
            if q.get("targets"):
                s = dict(s, to=old["to"], window=old["window"], whole_t=old.get("whole_t", 0.0))
            busy = hold or next((f"{x['label']} is being filled" for x in q["ships"] if x["label"] != s["label"] and (ships.get(x["label"]) or {}).get("phase") in ("fill", "launch", "dust")), None)
            new = self._colony_ship(v, spec, {**q, **s, "to": [s["to"]], "new_body": True}, dict(old, log=list(old["log"])), busy)
            hold = hold or new.get("hold")
            ships[s["label"]] = new
        over = all((ships.get(s["label"]) or {}).get("phase") == "done" for s in q["ships"])
        return dict(st, ships=ships, **({"hold": hold} if hold else {}), phase="done" if over else "run")

    def _aim(self, v, q, st, others):
        """The state of the ship with its body: the first of the list, best first, that is still whole and can be reached. Asked at every look until the take-off."""
        ours = {x for a in v.assemblies if str(a.get("label")).startswith("mn-") for x in str(a.get("node_id")).split(":")} | {e.get("dest") for e in v.cfg.get("expeditions") or []}
        soon = v.tick + (q["least_ticks"] if st["phase"] == "wait" else 0)
        best = next((t for t in q["targets"] if t["to"] not in others | ours and soon <= t["window"][1] and whole(v.discovered.get(t["to"]) or {}, q["most_gone_t"], t.get("whole_t", 0.0))), None)
        if best is None:
            why = "no body of the list is whole and within reach"
            self.log("trial", name="colony", step="aim", state="done", result=why)
            return dict(st, phase="off" if st["phase"] in ("fill", "launch") else "done", why=why)
        if best["to"] == st.get("to"):
            return st
        self.log("trial", name="colony", step="aim", state="open", result=[st.get("to"), best["to"]])
        return dict(st, to=best["to"], window=best["window"], whole_t=best.get("whole_t", 0.0), log=st["log"] + [[v.tick, "aim", st.get("to"), best["to"]]], **({"phase": "fill", "go": None, "look": v.tick} if st["phase"] == "launch" else {"go": None} if st.get("go") else {}))

    def _colony_ready(self, v, spec, q):
        """(why this ship never goes, why it still waits). What other trials have to show first, the programs, and the ore."""
        kept = lambda n: self.l.get(f"trial:{n}") or {}
        for n in ("cold_pair", "launch_site", "hull"):
            if n not in spec:
                return f"{n} is not asked for", None
            if kept(n).get("phase") != "done":
                return None, f"{n} is not over"
        if not str(kept("cold_pair").get("verdict")).startswith("holds"):
            return "the cooler was not shown to hold", None
        if not kept("launch_site").get("yard") or not kept("launch_site").get("ice"):
            return "no yard or no ice machines", None
        if "take_off_2" in spec:
            test = kept("take_off_2")
            if test.get("phase") != "done":
                return None, "take_off_2 is not over"
            if not any(b in str(test.get("end")).split(":") for b in spec["take_off_2"]["to"]):
                return None, f"the test flight did not land: {test.get('end') or test.get('why')}"
        if q["ship"] not in v.blueprints or q["kit"] not in v.blueprints or DEEP_SW not in v.site_sw or LIFT not in v.flight_sw or not any(p in v.flight_sw for p in (GENTLE, MICRO)):
            return "a design or a program is missing", None
        bp = v.blueprints[q["ship"]]
        if float(bp.get("power_gen_solar_kw") or 0.0) < q["least_kw"] or bp.get("vacuum_only") or float(bp.get("dry_mass_t") or math.inf) > q["most_dry_t"]:
            return f"the ship is not the one that was asked for: {bp.get('power_gen_solar_kw')} kW, {bp.get('dry_mass_t')} t empty, vacuum only: {bp.get('vacuum_only')}", None
        body = v.discovered.get(q["to"][0]) or {}
        if not whole(body, q["most_gone_t"], q.get("whole_t", 0.0)):
            return f"somebody digs there: {body.get('remaining_reserves_t', 'part')} of {body.get('initial_reserves_t')} t left", None
        return None, None

    def _hull_for_mine(self, v, q, st, ship, me, kit):
        """The landed ship is taken apart for the mine, by the rules of expedition._landed: not before the first machines stand, for a new site has no room for it."""
        if ship is None or st["hull"] >= HULL_TRIES:
            return dict(st, phase="done", scrapped=ship is None)
        where, waited = st["end"], v.tick - st["down"]
        built = sum(str(a.get("label")).startswith("mn-") and a.get("node_id") == where for a in v.assemblies)
        if (v.kit(kit) and waited < 90) or (built < 3 and waited < 15) or not v.in_contact(where) or st["hull"] >= 4 and v.tick - st["hull_tick"] < 6:
            return st
        r = self._send(v, "colony", f"{me}-hull-{st['hull']}", [{"kind": "scrap_assembly", "assembly_id": aid(ship)}], f"take the landed {me} apart for the mine")
        return st if r is None else dict(st, hull=st["hull"] + 1, hull_tick=v.tick, log=st["log"] + [[v.tick, "hull", r.ok, *r.summaries()[:1]]], **({"phase": "done", "scrapped": True} if r.ok else {}))

    def _colony_ship(self, v, spec, q, st, busy):
        name, ph, me, kit = "colony", st["phase"], q["label"], f"ck-{q['label']}"
        ship, node = v.asm(me), self._site(v, q)
        more = f"-{st['again']}" if st.get("again") else ""      # a settled order never goes out twice under one name
        done = lambda why: dict(st, phase="done", why=why)
        say = lambda what, r: st["log"] + [[v.tick, what, r.ok, *r.summaries()[:2]]]
        if ph == "fly":
            if ship is not None and ship.get("in_transit"):
                rows = st.get("seen") or []
                late = not rows or v.tick - rows[-1][0] >= (10 if v.tick - st["left"] <= WATCH_AT[-1] + 10 else 50)
                return dict(st, seen=rows + [[v.tick, *_tank(ship)]]) if late else st
            end = "lost" if ship is None else str(ship.get("node_id"))
            verdict = flight_verdict(st.get("seen") or [], end, q["to"])
            self.log("trial", name=name, step="end", ship=me, state="done", verdict=verdict)
            if q.get("mine") and ship is not None and end.startswith("site:") and end != node:
                body = end.split(":")[1]                     # wherever it came down: the kit is there
                self.l.set("colony_mines", {**(self.l.get("colony_mines") or {}), me: {"name": me, "body": body, "site": end, "down": v.tick, "kits": {kit: f"mn-parts-s-{q['number'] + [s['label'] for s in q['ships']].index(me)}"}}})
                return dict(st, phase="land", end=end, verdict=verdict, down=v.tick, hull=0)
            return dict(st, phase="done", end=end, verdict=verdict)
        if ph == "land":
            return self._hull_for_mine(v, q, st, ship, me, kit)
        if node is None:
            return st
        if ph == "dust":
            if v.tick - st["left"] < COLONY_LOOK:
                return st
            now = self._healths(v, node)
            fell, hold = _harm(me, st["before"], now, q["most_damage"])
            left, said = v.kit(kit), re.search(r"payload ([\d.]+) ?t", str(st["log"][-1]))
            aboard = not (left and left.get("node_id") == node) and not (said and float(said[1]) < 0.9 * q["payload_t"])
            hold = hold or (f"{me} was lost in its take-off" if ship is None else None if aboard else f"{me} left without its load")
            self.log("trial", name=name, step="dust", ship=me, state="done", fell=fell, before=st["before"], after=now, aboard=aboard)
            return dict(st, phase="fly", after=now, fell=fell, aboard=aboard and not hold, **({"hold": hold} if hold else {}))
        first, last = q["window"]
        if ph != "off" and v.tick < first - q["lead_ticks"]:
            return st
        if ph not in ("off", "launch"):
            never, wait = self._colony_ready(v, spec, q)
            never = never or ("its window is over" if v.tick > last else None)
            if never:
                return dict(st, phase="off", why=never) if ph == "fill" else done(never)
            if wait:                                         # noted, so that it can be seen from outside; the window may close meanwhile
                if st.get("waits") == wait:
                    return st
                self.log("trial", name=name, step="wait", ship=me, state="open", why=wait)
                return dict(st, waits=wait)
        rich = lambda parts, avionics: v.stock(node, "structural_parts") >= q["keep_parts_t"] + parts and v.stock(node, "avionics") >= q["keep_avionics_t"] + avionics
        cargo, bom = q["cargo"], BLUEPRINTS[q["kit"]]["bom"]
        bp = v.blueprints.get(q["ship"]) or {}
        bill = [float(bp.get(k) or least) for k, least in (("fab_parts_t", 95.0), ("fab_avionics_t", 2.0))]
        if ph == "wait":                                     # the kit first: without one no ship is built
            if not rich(bill[0] + bom["structural_parts"] + cargo["structural_parts"], bill[1] + bom["avionics"] + cargo["avionics"]):
                return st
            order = {"kind": "build_assembly", "blueprint_id": q["kit"], "node_id": node, "use_local_fabrication": True, "label": kit}
            r = self._send(v, name, f"{me}-kit", [dict(order, packed=True)], f"one packed {q['kit']} at {node} for {q['to'][0]}")
            return st if r is None else dict(st, phase="ship" if r.ok else "unpacked", at=v.tick, tries=0, log=say("kit", r))
        if ph == "unpacked":
            r = self._send(v, name, f"{me}-machine", [{"kind": "build_assembly", "blueprint_id": q["kit"], "node_id": node, "use_local_fabrication": True, "label": kit}],
                           f"one {q['kit']} at {node}, to be packed there")
            return st if r is None else dict(st, phase="pack", at=v.tick, tries=0, log=say("machine", r)) if r.ok else dict(done("no kit"), log=say("machine", r))
        if ph == "pack":
            unit = v.asm(kit)
            if unit is None or v.tick - st["at"] < SHIP_WAIT:
                return st if v.tick - st["at"] < 10 * EVERY else done("the machine never appeared")
            r = self._send(v, name, f"{me}-pack-{st['tries']}", [{"kind": "repack_assembly", "assembly_id": aid(unit)}], f"pack {kit}")
            if r is None:
                return st
            st = dict(st, at=v.tick, tries=st["tries"] + 1, log=say("pack", r))
            return dict(st, phase="ship") if r.ok else done("no kit") if st["tries"] >= SHIP_TRIES else st
        if ph == "ship":
            if not rich(bill[0] + cargo["structural_parts"], bill[1] + cargo["avionics"]):
                return st
            land = GENTLE if GENTLE in v.flight_sw else MICRO
            r = self._send(v, name, f"{me}-ship", [{"kind": "build_assembly", "blueprint_id": q["ship"], "node_id": node, "use_local_fabrication": True, "label": me},
                                                   {"kind": "bind_site_autonomy", "assembly_id": me, "program_id": DEEP_SW},
                                                   {"kind": "bind_flight_software", "assembly_id": me, "phase": "ascent", "program_id": LIFT},
                                                   {"kind": "bind_flight_software", "assembly_id": me, "phase": "powered_descent", "program_id": land}],
                           f"one empty {q['ship']} at {node} from stock, with its programs")
            return st if r is None else dict(st, phase="queue", at=v.tick, log=say("ship", r)) if r.ok else dict(done("no ship"), log=say("ship", r))
        if ph == "queue":
            if busy or ship is None or v.tick < first - q["fill_ticks"]:
                return st
            return dict(st, phase="fill", at=v.tick, fills=0, next=v.tick)
        pair = [v.asm(x) for x in (q["drill"], q["stack"])]
        if ph == "fill":
            if ship is None:
                return dict(st, phase="off", why="the ship is gone")
            if any(a is None or a.get("node_id") != node for a in pair):
                return dict(st, phase="off", why="a machine is missing")
            if not st.get("lent"):                           # two looks before the order, so that the mine planner leaves them alone
                return dict(st, lent=v.tick)
            if not st.get("digs"):
                r = None if v.tick - st["lent"] < 2 else self._send(v, name, f"{me}-dig{more}", self._make_fuel(pair, q["keeper"]), f"{q['drill']} and {q['stack']} make the fuel of {me}")
                return st if r is None else dict(st, digs=v.tick, log=say("dig", r))
            tank = {c: float(ship.get(f"fuel_{c}_t") or 0.0) for c in q["full"]}
            go = st.get("go")
            if not go and first <= v.tick <= last and not busy and float(_tank(ship)[1] or 0.0) > 0.0 and v.tick >= st.get("look", 0) and v.kit(kit):
                best = self.flight(v, q, tank)
                go = [round(best[0], 3), best[1], best[2]] if best else None
                st = dict(st, look=v.tick + 2)
            if go and v.kit(kit) and rich(cargo["structural_parts"], cargo["avionics"]):                            # the last look before the order; one without an answer may have been carried out
                return dict(st, phase="launch", go=go, tank=tank, tries=0, load=kit_id(v.kit(kit)), before=self._healths(v, node))
            least = 4.0 if v.tick >= first - 5 else 15.0     # a full tank loses about a tonne per tick; it is topped up closely only when the ship may leave
            add = st.get("ask") or fill_order(tank, {c: v.stock(node, c) for c in q["full"]}, q["full"])
            if not st.get("ask") and (add is None or v.tick < st["next"] or add["lh2"] < least):
                return st
            r = self._send(v, name, f"{me}-fuel-{st['fills']}", [{"kind": "refuel_assembly", "assembly_id": aid(ship), "lh2_tonnes": add["lh2"], "lox_tonnes": add["lox"]}], f"fill {me} for {q['to'][0]}")
            if r is None:
                return dict(st, ask=add)
            return dict(st, ask=None, fills=st["fills"] + 1, next=v.tick + (2 if r.ok else EVERY), log=(st["log"] + [[v.tick, "fuel", r.ok, tank, add, *([] if r.ok else r.summaries()[:1])]])[-60:])
        if ph == "launch":
            go = st["go"]
            if not st.get("sure") and not whole(v.discovered.get(go[2]) or {}, q["most_gone_t"], q.get("whole_t", 0.0)):          # the last look, together with the order itself
                return dict(st, phase="off", why=f"somebody digs at {go[2]}")
            r = self._send(v, name, f"{me}-launch-{st['tries']}-{st['fills']}", [{"kind": "launch_transit", "assembly_id": aid(ship) if ship else me, "target_body": go[2], "target_lat_deg": q["lat"], "target_lon_deg": q["lon"],
                                                                                  "tof_hours": float(go[1]), "kits": [st["load"]], "cargo": dict(cargo)}],
                           f"the first machines for {go[2]} leave {q['body']}, {go[0]} km/s")
            if r is None:
                return dict(st, sure=True)                       # it may have been carried out: the same order again, and no other body
            st = dict(st, sure=None, log=say("launch", r))
            if r.ok:
                return dict(st, phase="off", then="dust", left=v.tick)
            fails = st.get("fails", 0) + 1
            return dict(st, phase="off", why="refused three times", fails=fails) if fails >= 3 else dict(st, phase="fill", go=None, fails=fails, fills=st["fills"] + 1, look=v.tick + 3)
        # "off": the drills rest again, then the look at the machines or the end
        if st.get("digs") and not st.get("rest") and pair[0]:
            r = self._send(v, name, f"{me}-rest{more}", [{"kind": "set_policy", "assembly_id": aid(pair[0]), "extract_target": ICE_IDLE}], "stop digging ice")
            if r is None:
                return st
            st = dict(st, rest=v.tick)
        return dict(st, rest=st.get("rest") or v.tick, phase=st.get("then", "done"))

    def _replicate(self, v, spec, st, name="replicate"):
        q, node = spec[name], self._site(v, spec)
        if node is None:
            return st
        parts = v.stock(node, "structural_parts")
        if st["phase"] == "start":
            able = [a for a in v.assemblies if a.get("node_id") == node and str(a.get("label")).startswith(q.get("unit") or FACTORIES) and not a.get("in_transit")
                    and a.get("site_autonomy_program_id") and float(a.get("health") or 0.0) >= 0.8]
            if not able:
                return st
            a = min(able, key=lambda a: (a.get("unit_count") or 1, str(a.get("label"))))
            units = int(a.get("unit_count") or 1)
            carrier = {"daughter_carrier_blueprint_id": (v.blueprints[q["carrier"]] or {}).get("id") or q["carrier"]} if q.get("carrier") else {}
            r = self._send(v, name, "on", [dict({"kind": "configure_von_neumann", "assembly_id": aid(a), "enabled": True, "target_units": units}, **carrier)],
                           f"let {a.get('label')} ({units} units) launch seeds to other bodies")
            if r is None:
                return st
            return dict(st, phase="watch" if r.ok else "done", at=v.tick, unit=aid(a), parts=parts, bodies=self._bodies(v), answer=r.summaries()[:1])
        if st["phase"] == "watch":
            if not st["log"] or v.tick - st["log"][-1][0] >= EVERY:
                mine = v.asm(st["unit"]) or {}
                row = [v.tick, round(parts, 1), mine.get("unit_count"), self._seeds(v), sorted(set(self._bodies(v)) - set(st["bodies"])),
                       self.api.own_score(v.cfg["company_id"]), self._where(v)]
                st["log"].append(row)
                self.log("trial", name=name, step="watch", state="open", result=row)
            if v.tick - st["at"] < q["ticks"] and st["parts"] - parts <= q["most_parts_t"]:
                return st
            st = dict(st, phase="off", tries=0)
        r = self._send(v, name, f"off-{st['tries']}", [{"kind": "configure_von_neumann", "assembly_id": st["unit"], "enabled": False}], "switch it off again")
        if r is None:
            return st
        if not r.ok and st["tries"] < 5:
            return dict(st, tries=st["tries"] + 1)
        return dict(st, phase="done", off=r.ok, used_parts_t=round(st["parts"] - parts, 1))

    @staticmethod
    def _built_new(v, st, carrier):
        """`st` with everything the seeding has built since the start: VN- machines and kits, and ships of the carrier's design, wherever they are."""
        names, new = {str((b or {}).get("id")): n for n, b in v.blueprints.items()}, dict(st.get("new", {}))
        for x in [*v.assemblies, *v.kits]:
            i, label = aid(x) or kit_id(x), str(x.get("label"))
            kind = names.get(str(x.get("blueprint_id")), str(x.get("blueprint_id")))
            if i in st["had"] or not label.startswith("VN-") and kind != carrier:
                continue
            n, bom = int(x.get("unit_count") or 1), BLUEPRINTS.get(kind, {}).get("bom")
            each = bom or {"structural_parts": float((v.blueprints.get(kind) or {}).get("fab_parts_t") or x.get("dry_mass_t") or 30.0), "avionics": 4.0}
            if i not in new:                                 # it came after `looked` and by now. With a long round between the two nobody can tell
                since = [(st["looked"] - t, v.tick - t) for t in st["orders"]]
                new[i] = {"label": label, "from": st["looked"], "seen": v.tick, "near": "yes" if any(a >= -NEAR and b <= NEAR for a, b in since) else "no" if all(a >= NEAR for a, _ in since) else "not sure"}
            was = new[i]
            body = str(x.get("node_id"))
            new[i] = dict(was, units=n, node=body, target=(x.get("policy") or {}).get("von_neumann_target_units"), seeding=bool((x.get("policy") or {}).get("von_neumann_mode")),
                          foundry=label.startswith("VN-Foundry"), carrier=kind == carrier and not label.startswith("VN-Seed"), parts=round(each["structural_parts"] * n, 1), avionics=round(each["avionics"] * n, 1),
                          left=was.get("left", False) or bool(x.get("in_transit")) or body.startswith("site:") and body not in st["ours"])
        return dict(st, new=new, looked=v.tick)

    def _replicate_grow(self, v, spec, st, name="replicate_grow"):
        """May one factory grow, and what does the server do then? `on` and `off` go out once each, under one key, also after a restart."""
        q, ph = spec[name], st["phase"]
        node = self._site(v, q)
        unit = v.asm(q["unit"])
        if ph in ("start", "go"):
            sun, stock = (v.nodes.get(node) or {}).get("solar_flux"), {c: v.stock(node, c) for c in ("structural_parts", "avionics")}
            program = (v.site_sw.get(q["keeper"]) or {}).get("id")
            waits = ("no contact" if node is None else "the factory is not there" if unit is None or unit.get("node_id") != node or unit.get("in_transit")
                     else "it is too late in the epoch" if v.tick > q["last_start"] else "the factory is worn" if float(unit.get("health") or 0.0) < 0.8
                     else "the program or the ship is not registered" if not program or q["carrier"] not in v.blueprints
                     else "too much sunlight" if sun is None or sun > q["most_flux"] else "too little in store" if any(stock[c] < q["least"][c] for c in stock) else None)
            sent = self.l.order(f"trial-{name}-on") if hasattr(self.l, "order") else None
            if waits and not sent:                           # once the order is out there is no way back to waiting
                return {"phase": "start", "at": st["at"], "log": st["log"], "waits": waits}
            if ph == "start":                                # one round ahead of the order, so that the mine planner has let go of it
                return dict(st, phase="go", waits=None)
            if "had" not in st:                              # written down before the order goes: what stands after a restart is not "there before"
                return dict(st, had=sorted({aid(x) or kit_id(x) for x in [*v.assemblies, *v.kits]}), unit=aid(unit), units=int(unit.get("unit_count") or 1), ours=self._bodies(v),
                            stock=stock, looked=v.tick, orders=[], bp=next((n for n, b in v.blueprints.items() if (b or {}).get("id") == unit.get("blueprint_id")), None))
            r = self._send(v, name, "on", [{"kind": "bind_site_autonomy", "assembly_id": st["unit"], "program_id": q["keeper"]},
                                           {"kind": "set_policy", "assembly_id": st["unit"], "enabled": True, "duty_cycle": 1.0},
                                           {"kind": "configure_von_neumann", "assembly_id": st["unit"], "enabled": True, "target_units": q["target_units"],
                                            "daughter_carrier_blueprint_id": (v.blueprints.get(q["carrier"]) or {}).get("id") or q["carrier"]}],
                           f"let {q['unit']} grow from {st['units']} to {q['target_units']} units")
            if r is None:
                return st
            on = r.ok or any("Von Neumann mode=true" in x for x in r.summaries())
            if not on:
                return dict(st, phase="done", verdict="refused: the server did not take the order", answer=r.summaries())
            return dict(st, phase="watch", at=v.tick, orders=[self._when(r, v)], most_units=st["units"], grew=v.tick, answer=r.summaries())
        if node is None:                                     # out of contact: neither an order nor a reading
            return st
        st = self._built_new(v, st, q["carrier"])
        size = int((unit or {}).get("unit_count") or 0)
        if size > st["most_units"]:
            st.update(most_units=size, grew=v.tick)
        bom = BLUEPRINTS.get(st["bp"], {}).get("bom") or BLUEPRINTS["mn_factory_v3"]["bom"]
        took = {c: round((st["most_units"] - st["units"]) * bom[c] + sum(x[k] for x in st["new"].values()), 1) for c, k in (("structural_parts", "parts"), ("avionics", "avionics"))}
        st["took"] = took
        row = [v.tick, size, len(st["new"]), took["structural_parts"], took["avionics"], round(v.stock(node, "structural_parts"), 1), round(v.stock(node, "avionics"), 1)]
        if not st["log"] or st["log"][-1][1:5] != row[1:5] or v.tick - st["log"][-1][0] >= EVERY:      # every change, and else now and then
            st["log"].append(row)
            self.log("trial", name=name, step=ph, state="open", result=row, new=st["new"])
        if ph == "watch":
            new, full = st["new"].values(), st["most_units"] >= q["target_units"]
            ship = min((x["seen"] for x in new if x["carrier"]), default=None)
            end = ("something left" if any(x["left"] for x in new) else "a carrier was built and stays" if ship is not None and v.tick - ship >= q["rest_ticks"]
                   else "it is at its target and builds no carrier" if full and ship is None and v.tick - st["grew"] >= q["rest_ticks"]
                   else "it has stopped growing" if st["most_units"] > st["units"] and ship is None and v.tick - st["grew"] >= 2 * q["rest_ticks"]
                   else f"it took {took['structural_parts']} t of parts" if took["structural_parts"] >= q["most_parts_t"] else f"it took {took['avionics']} t of avionics" if took["avionics"] >= q["most_avionics_t"]
                   else f"{len(new)} new machines and kits" if len(new) >= q["most_new"] else "the store runs down" if v.stock(node, "structural_parts") < q["keep_parts_t"]
                   else "the factory is gone" if unit is None else "its time is over" if v.tick - st["at"] >= q["ticks"] else None)
            if end is None:
                return st
            return dict(st, phase="off", end=end)
        if ph == "off":                                      # once, whatever the answer: a second one would bring one more foundry
            r = self._send(v, name, "off", [{"kind": "configure_von_neumann", "assembly_id": st["unit"], "enabled": False}], f"switch it off again: {st['end']}")
            return st if r is None else dict(st, phase="settle", ended=v.tick, off=r.ok, orders=[*st["orders"], self._when(r, v)])
        # "settle": what stands here with the seeding on and room to grow would go on taking parts. No order to switch it off: it is taken apart, if that was allowed
        grow = sorted(i for i, x in st["new"].items() if x["foundry"] and x["seeding"] and x["node"] == node and v.asm(i) and int(x["target"] or 0) > x["units"])
        n = st.get("apart", 0)
        if grow and q.get("take_apart") and n < q["most_apart"]:
            r = self._send(v, name, f"apart-{n}", [{"kind": "scrap_assembly", "assembly_id": i} for i in st.get("going") or grow], "foundries of this trial that would go on growing")
            return dict(st, going=st.get("going") or grow) if r is None else dict(st, apart=n + 1, going=None, scrapped=[*st.get("scrapped", []), *(st.get("going") or grow)])
        if v.tick - st["ended"] < q["settle_ticks"]:
            return st
        verdict = grow_verdict(st)
        self.log("trial", name=name, step="verdict", state="done", verdict=verdict, end=st["end"], took=took, still_growing=grow, off=st["off"], new=st["new"])
        return dict(st, phase="done", verdict=verdict, still_growing=grow)

    @staticmethod
    def _when(r, v):
        """The tick at which the server carried an order out."""
        return max((int(x["tick"]) for x in getattr(r, "receipts", ()) if isinstance(x, dict) and x.get("tick") is not None), default=v.tick)

    @staticmethod
    def _seeds(v):
        return sorted(str(x.get("label")) for x in [*v.assemblies, *v.kits] if str(x.get("label")).startswith("VN-Seed"))

    @staticmethod
    def _where(v):
        """Every seed and foundry of the replication, and where it is."""
        return sorted([str(x.get("label")), str(x.get("node_id")), bool(x.get("in_transit"))] for x in [*v.assemblies, *v.kits] if str(x.get("label")).startswith("VN-"))

    @staticmethod
    def _bodies(v):
        return sorted({str(a.get("node_id")) for a in v.assemblies if "ast_" in str(a.get("node_id")) or "comet_" in str(a.get("node_id"))})
