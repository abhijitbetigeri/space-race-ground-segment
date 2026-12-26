"""Growth planner for the surface mine. Pure: no network, no clock, no files after import.

    batches, memory = plan(site, view, memory)

Each batch is (actions, reason), ready for dispatcher.send. `memory` is a small JSON-safe dict: store what is
returned and pass it back. Losing it is safe: everything but the learned build cap and ore trim is read from the world.

site    {"node": str, "dark_ticks": 28,                                     # the longest night there; unknown holds all building
         "grades": {"regolith": 0.91, "rare_earths": 0.02},      # surveyed; yields if measured
         "switch_units": 20000, "keep": {"structural_parts": 0.0},           # all three optional
         "direct": ["metals", "silicon"],    # ores the drills may also take as they are, where the grades name them
         "alloy": 1.0,                       # with "pgms" in direct: share of the parts made by alloy_niobium_nozzles, once it was seen to run
         "sun": true,                        # build the designs for constant light (SUN) while the sun never sets and all six are registered, else the usual ones
         "bank": "mn_bank_sun_v1",           # another design for the banks of the last phase; the night rule judges it like any other
         "join": [{"task": "bank", "units": 200}],      # once the mine has stopped growing: larger assemblies to try, one after another
         "refit": {"groups": {"parts": 2}},   # once its ore is gone: scrap wrecks and so many assemblies of a job, and repair the banks
                  # and in "refit": "lay_up": {"from": 158150, "until": 171040}, see _lay_up
         "spare": 0.04,                       # parts kept back for repairs once banks are built, as a share of what the banks are made of
         "least_ore_t": {"metals": 200000},   # no ship leaves for a body where others have left less, see evidence.py
         "shelter": {"hot": 1.15, "cool": 1.0},                              # once the mine is finished: try one group as a kit while the flux is high, "hold" ticks long; with "all": true the rest follow
         "hold": {"units": 4000, "until": 150490},          # no more machines than this before that tick
         "preserve": {"below": 0.94},        # last phase: repair before building, and keep the parts that the wear ahead will take
         "nozzle_start": "bare",              # true: no regolith or silicon there, start with the nozzle recipe. "bare": only once metals and regolith are found gone, with fewer than "rare_metals" machines
         "pgm_stock": 0.7,                    # with "rare_metals": share of the store to fill with platinum metals while rivals empty the ground, and grow on from the store after that
         "night_units": 50}                                                   # most units per assembly, see NIGHT_UNITS
view    {"tick": int, "in_contact": bool,
         "inventory": {commodity: tonnes},                                    # at site["node"]
         "assemblies": [{"assembly_id", "label", "unit_count", "health", "policy", "blueprint",
                         "site_autonomy_program_id", "last_output_note", "in_transit"}],
         "taken": [label],                                                   # machines and kits of the company elsewhere
         "kits": [{"kit_id", "label"}],                                       # stowed at site["node"]
         "programs": {program name: edge id},
         "designs": [name of every registered blueprint],                    # only read where site["sun"] is set
         "light": {"flux", "change"},                                        # sunlight now, ticks until it starts or stops
         "refusals": [receipt text, ...]}                                     # failed receipts since the last call

Every assembly of the mine is labelled mn-<task>-<size>-<n>, for example mn-ore-f-1. The label carries the task, and
the task decides the blueprint and the site program, so a restart needs nothing else.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

from rules import bridge

from . import longevity

PREFIX = "mn-"
TASKS = ("ore", "rare", "smelt", "refine", "parts", "avionics")
DIRECT = {"metal": "metals", "sili": "silicon", "pgm": "pgms"}     # drills on native ores: only where site["direct"] names the ore
DRILLS = {"ore": "regolith", "rare": "rare_earths", **DIRECT}
LATE = {"thor": "thorium_isotopes"}        # only dug for the store, by drills with nothing else left, where site["late"] names it
CORE = ("ore", "metal", "sili", "smelt", "parts", "avionics", "refine", "rare", "pgm", "alloy")     # which missing job to fill first
FIRST = ("ore", "metal", "sili", "smelt", "parts")               # these may take the last avionics: without them nothing starts
MAX_UNITS = 10_000       # per stationary assembly (doc); a refusal that names a lower number wins (500 was seen for a spacecraft)
NIGHT_UNITS = 50          # until an assembly of many units has been seen through a night: if the heat loss grows with the units,
                          # the largest heater command (150 kW, doc) keeps 60 units of our leakiest design warm, and no more
MAX_ACTIONS = 200
LABEL = re.compile(r"^mn-(ore|rare|metal|sili|pgm|smelt|refine|parts|avionics|alloy|bank|silo)-([sf])-(\d+)$")
PARTS_SHORT = re.compile(r"robotic repair .*requires ([0-9]+(?:\.[0-9]+)?)t structural_parts \(have ([0-9]+(?:\.[0-9]+)?)t\)")
CAP_TEXT = re.compile(r">\s*(\d+)\s*builds/tick")
SPENT_TEXT = "regolith reserves depleted"      # in the note of a drill
GONE_TEXT = " reserves depleted"               # the same for the other ores, after the name of the ore
DUG_TEXT = re.compile(r"(?:^|, )\+(\d+(?:\.\d+)?)t (metals|silicon|pgms|thorium_isotopes)\b")        # "+11.31t rare_earths" is what a drill's note says of its last tick
ALLOY_TEXT = "alloy_niobium_nozzles x"         # a factory's note: parts and avionics in one step from metals, platinum metals and refined rare earths
PGM_LAST = 5.0            # tonnes in store below which the nozzle recipe is at its end, where site["pgm_stock"] lets it live off the store
PGM_FROM = 4              # machines from which a mine still starting opens drills for that
PGM_SOON = 200.0          # ticks to an empty ground from which the platinum metals are brought in ahead of need
ALLOY_USE = {"metals": 1.2, "refined_rare": 0.2, "pgms": 0.15}
TRIAL_UNITS = 8                                # machines at the site before one drill tries a native ore
UNIT_TEXT = re.compile(r"exceeds max unit_count \((\d+)\)")
MAX_OPEN = 48             # new assemblies per look, all kinds together: three orders each now and one at the next look, of 256 a tick
MAX_KITS = 480            # stowed at once: the company may hold 512, and the stations in orbit need some
MAX_SITE = 1800           # labels in use, other sites included: the company may hold 2,048 assemblies, and ships need places too

_IDLE_KW = {"frame": 2.0, "radiator": 1.5, "cargo_bay": 1.2}          # drawn day and night; the other modules draw only at work
_BOM = {"frame": (2.6, 0.25), "extractor": (2.0, 0.25), "processor": (2.4, 0.4), "fabricator": (2.6, 0.7),
        "solar_array": (0.7, 0.12), "radiator": (0.9, 0.08), "battery_bank": (1.4, 0.18), "cargo_bay": (1.0, 0.08)}
_MASS = {"frame": 4.0, "extractor": 2.5, "processor": 3.2, "fabricator": 3.5, "solar_array": 0.85, "radiator": 1.0, "battery_bank": 2.0, "cargo_bay": 1.2}
_STORE = {"frame": 24.0, "extractor": 8.0, "processor": 10.0, "fabricator": 10.0, "cargo_bay": 38.0}      # tonnes of room each adds to the store of its site
_PRICE = {"extractor": 20000, "processor": 27000, "fabricator": 36000, "solar_array": 15000, "radiator": 9000, "battery_bank": 16000, "frame": 18000, "cargo_bay": 8500}      # import cost in the catalogue; the score counts 0.88 of it x health


def dark_kwh(idle_kw, mass):
    """What a battery loses in one dark tick, at worst: the idle draw of the catalogue and, on top of it, a heater that carries
    the whole leak of the insulation from 250 K to a night of 95 K. A battery gives back 96% of what it is drained of."""
    return math.ceil(8.64 * (idle_kw + (0.011 + 0.00075 * mass) * (250.0 - 95.0)) / 0.92 ** 0.5)


def _bp(**count):
    parts = [(k, n) for k, n in count.items()] + [("frame", 1)]
    return {"modules": [k for k, n in count.items() for _ in range(n)],
            "bom": {"structural_parts": round(sum(_BOM[k][0] * n for k, n in parts), 4),
                    "avionics": round(sum(_BOM[k][1] * n for k, n in parts), 4)},
            "price": sum(_PRICE[k] * n for k, n in parts),
            "size": count.get("extractor", 0) + count.get("processor", 0) + count.get("fabricator", 0),
            "fabs": count.get("fabricator", 0),
            "battery_kwh": int(850 * count.get("battery_bank", 0)),
            "store": sum(_STORE.get(k, 0.0) * n for k, n in parts),
            "mass_t": round(sum(_MASS[k] * n for k, n in parts), 2),
            "idle_kwh": dark_kwh(sum(_IDLE_KW.get(k, 0.0) * n for k, n in parts), sum(_MASS[k] * n for k, n in parts))}


BLUEPRINTS = {                                                  # all on frame_static
    "mn_miner_v1": _bp(extractor=7, solar_array=3, radiator=1, battery_bank=1),
    "mn_refinery_v1": _bp(processor=4, solar_array=5, radiator=2, battery_bank=1),
    "mn_factory_v1": _bp(fabricator=5, solar_array=4, radiator=2, battery_bank=1),
    "mn_bank_v1": _bp(solar_array=11, radiator=1),
    "mn_miner_s_v1": _bp(extractor=4, solar_array=3, radiator=1, battery_bank=1),
    "mn_refinery_s_v1": _bp(processor=2, solar_array=4, radiator=1, battery_bank=1),
    "mn_factory_s_v1": _bp(fabricator=2, solar_array=2, radiator=1, battery_bank=1),
    # The first set carries one battery, or none: at best 28 ticks of idle draw for a night of 28. Kept because it is registered.
    "mn_miner_v2": _bp(extractor=6, solar_array=3, radiator=1, battery_bank=2),
    "mn_refinery_v2": _bp(processor=4, solar_array=4, radiator=2, battery_bank=2),
    "mn_factory_v2": _bp(fabricator=4, solar_array=4, radiator=2, battery_bank=2),
    "mn_bank_v2": _bp(solar_array=9, radiator=1, battery_bank=2),
    "mn_miner_s_v2": _bp(extractor=4, solar_array=3, radiator=1, battery_bank=2),
    "mn_refinery_s_v2": _bp(processor=2, solar_array=4, radiator=1, battery_bank=2),
    "mn_factory_s_v2": _bp(fabricator=2, solar_array=2, radiator=1, battery_bank=2),
    # The second set was sized for the idle draw alone. These also carry the heater, with the same five spare ticks.
    "mn_miner_v3": _bp(extractor=5, solar_array=3, radiator=1, battery_bank=3),
    "mn_refinery_v3": _bp(processor=3, solar_array=4, radiator=1, battery_bank=3),
    "mn_factory_v3": _bp(fabricator=4, solar_array=4, radiator=1, battery_bank=3),
    "mn_bank_v3": _bp(solar_array=8, radiator=1, battery_bank=3),
    "mn_miner_s_v3": _bp(extractor=4, solar_array=3, radiator=1, battery_bank=3),
    "mn_refinery_s_v3": _bp(processor=2, solar_array=4, radiator=1, battery_bank=3),
    "mn_factory_s_v3": _bp(fabricator=2, solar_array=2, radiator=1, battery_bank=3),
    "mn_bank_sun_v1": _bp(solar_array=10, radiator=1, battery_bank=1),      # more value per tonne where the sun never sets: it would not outlast a night
    "mn_silo_v1": _bp(cargo_bay=8, solar_array=2, radiator=1, battery_bank=1),           # room for 328 t; for sites in constant light only
    "mn_seed_v3": _bp(fabricator=1, solar_array=1, radiator=1, battery_bank=3),       # the lightest one that passes; comes by ship only
}
# For constant sunlight: one battery in place of three, the saved tonnes in radiators. Heat, not power, holds the v3 set back: at the Earth's
# distance a mn_factory_v3 makes 0.95 batches a tick (ast_m_0119 confirms the law), this one 4.3, and they cost the same. The server took all six
# at tick 158,062 with these materials. company/designs.py registers them, each once: a refusal must not come back every tick.
SUN = {
    "mn_miner_sun_v1": _bp(extractor=6, solar_array=2, radiator=3, battery_bank=1),
    "mn_refinery_sun_v1": _bp(processor=4, solar_array=4, radiator=3, battery_bank=1),
    "mn_factory_sun_v1": _bp(fabricator=4, solar_array=3, radiator=4, battery_bank=1),
    "mn_miner_sun_s_v1": _bp(extractor=2, solar_array=1, radiator=1, battery_bank=1),
    "mn_refinery_sun_s_v1": _bp(processor=2, solar_array=2, radiator=2, battery_bank=1),
    "mn_factory_sun_s_v1": _bp(fabricator=2, solar_array=2, radiator=2, battery_bank=1),
}
BLUEPRINTS.update(SUN)
_KIND = {"ore": "miner", "rare": "miner", "metal": "miner", "sili": "miner", "pgm": "miner", "thor": "miner", "alloy": "factory", "smelt": "refinery", "refine": "refinery", "strip": "refinery", "parts": "factory", "avionics": "factory"}
_POLICY = {"ore": {"extract_target": "regolith"}, "rare": {"extract_target": "rare_earths"},
           "metal": {"extract_target": "metals"}, "sili": {"extract_target": "silicon"}, "pgm": {"extract_target": "pgms"}, "thor": {"extract_target": "thorium_isotopes"}, "alloy": {"recipe": "alloy_niobium_nozzles"},
           "smelt": {"recipe": "smelt_regolith"}, "refine": {"recipe": "refine_rare_earths"}, "strip": {"recipe": "refine_rare_earths"}, "refine_on": {"recipe": "refine_rare_earths"},
           "parts": {"recipe": "fabricate_parts"}, "avionics": {"recipe": "fabricate_avionics"}, "bank": {}, "silo": {}, "vent": {}, "dump": {}}

# One program per task: telemetry does not say which blueprint or label it runs on.
_SRC = (Path(__file__).resolve().parent.parent / "flight_sw" / "miner_v4.py").read_text()
PROGRAMS = {f"mine_{t}_v4": _SRC.replace('return "auto"', f'return "{t}"', 1) for t in TASKS + ("bank",)}
_SRC5 = (Path(__file__).resolve().parent.parent / "flight_sw" / "miner_v5.py").read_text()       # v4 with the two roles below: nothing that runs is bound again
PROGRAMS.update({f"mine_{t}_v5": _SRC5.replace('return "auto"', f'return "{t}"', 1) for t in ("metal", "sili")})
_SRC6 = (Path(__file__).resolve().parent.parent / "flight_sw" / "miner_v6.py").read_text()       # v5 with the roles pgm and alloy
PROGRAMS.update({f"mine_{t}_v6": _SRC6.replace('return "auto"', f'return "{t}"', 1) for t in ("alloy",)})
_SRC7 = (Path(__file__).resolve().parent.parent / "flight_sw" / "miner_v7.py").read_text()       # v6, and its pgm drills fill the store: that ore has a value of its own
PROGRAMS.update({"mine_pgm_v7": _SRC7.replace('return "auto"', 'return "pgm"', 1)})
_SRC8 = (Path(__file__).resolve().parent.parent / "flight_sw" / "miner_v8.py").read_text()       # v7 with the role thor
PROGRAMS.update({"mine_thor_v8": _SRC8.replace('return "auto"', 'return "thor"', 1)})
_SRC12 = (Path(__file__).resolve().parent.parent / "flight_sw" / "miner_v12.py").read_text()     # v8, and a bank rests: at work it is 13 to 18 K too warm.
PROGRAMS.update({"mine_bank_v12": _SRC12.replace('return "auto"', 'return "bank"', 1)})       # Only company/bank_rest.py binds it, after a trial; v4 stays for the way back
_VALVE = (Path(__file__).resolve().parent.parent / "flight_sw" / "valve_v1.py").read_text()
PROGRAMS.update({f"mine_{t}_v12": _VALVE.replace('return "auto"', f'return "{t}"', 1) for t in ("vent", "dump")})       # for one machine of a dug out mine, see _store; dump throws out platinum metals too: refit["dump"]
_SRC14 = (Path(__file__).resolve().parent.parent / "flight_sw" / "miner_v14.py").read_text()     # v8 with two rules for heat: a refinery that ran dry comes up from a quarter
CALM = ("smelt", "refine")                                                                       # again, and each finds its own ceiling. Without them it passed 395 K, 28% of its health a tick
PROGRAMS.update({f"mine_{t}_v14": _SRC14.replace('return "auto"', f'return "{t}"', 1) for t in CALM})       # only for sites with "sun": machines elsewhere are not bound again
_SRC15 = (Path(__file__).resolve().parent.parent / "flight_sw" / "miner_v15.py").read_text()     # v14 with the role strip: refining goes on for its metals
PROGRAMS.update({"mine_strip_v15": _SRC15.replace('return "auto"', 'return "strip"', 1)})        # only where site["rare_metals"] asks for it, once the metals and the regolith are gone
_SRC16 = (Path(__file__).resolve().parent.parent / "flight_sw" / "miner_v16.py").read_text()     # v14, but refining stops at 30% of the store in refined rare earths, not at 10%:
PROGRAMS.update({"mine_refine_v16": _SRC16.replace('return "auto"', 'return "refine"', 1)})      # four dug out mines stood at 10% with 455 kt of rare earths left (tick 172,661). Only where site["refine_on"] asks for it

# For machines without work at a dug out mine: asleep, and a fouled stack is baked out. Not in PROGRAMS, so nothing uploads it unless
# company/idle_care.py is switched on. One program for all roles, as all 32 places are taken.
CARE = "mine_care_v1"
CARE_SRC = (Path(__file__).resolve().parent.parent / "flight_sw" / "miner_care_v1.py").read_text()

# Six ships of 36 t. The first three work whether or not a landed hull can be scrapped for metals and parts.
FACTORY_KIT = {"blueprint": "mn_factory_s_v3", "label": "mn-parts-s-1", "mass_t": 19.7}
SEED_KIT = {"blueprint": "mn_seed_v3", "label": "mn-parts-s-1", "mass_t": 15.35}
SHIPS = [{"kits": [FACTORY_KIT], "cargo": {"structural_parts": 11.2, "avionics": 5.1}},
         {"kits": [], "cargo": {"structural_parts": 22.5, "avionics": 13.5}},
         {"kits": [], "cargo": {"avionics": 36.0}}] + [{"kits": [], "cargo": {"structural_parts": 18.0, "avionics": 18.0}}] * 3


def blueprint_for(task, size="f", sun=False):
    if task in ("bank", "silo"):
        return "mn_silo_v1" if task == "silo" else "mn_bank_sun_v1" if sun else "mn_bank_v3"
    return f"mn_{_KIND[task]}{'_sun' if sun else ''}{'_s' if size == 's' else ''}_v{1 if sun else 3}"


def sunny(site, view):
    """May this site build the designs for constant light now? Asked at every look: a design that is missing, or a night
    that is announced, brings the usual ones back, and the machines that stand go on working beside them."""
    light = view.get("light") or {}
    return bool(site.get("sun")) and (light.get("flux") or 0.0) > 0.0 and light.get("change") is None and {*SUN, "mn_bank_sun_v1"} <= set(view.get("designs") or ())


def bank_for(site):
    """The site's own choice of bank if it would outlast the night there, else the usual one."""
    own = site.get("bank")
    return own if own in BLUEPRINTS and night_ok(own, site.get("dark_ticks")) else blueprint_for("bank", sun=bool(site.get("sun")))


def program_for(task, calm=False):
    if task == "strip":
        return "mine_strip_v15"
    if task == "refine_on":
        return "mine_refine_v16"
    if calm and task in CALM:
        return f"mine_{task}_v14"
    if task == "silo":                                       # it only has to live, like a bank
        task = "bank"
    return f"mine_{task}_v{12 if task in ('dump', 'vent') else 8 if task == 'thor' else 7 if task == 'pgm' else 6 if task == 'alloy' else 5 if task in DIRECT else 4}"


def setup_actions(blueprint_names, program_names):
    """What must be registered once before the first ship is loaded. Free."""
    acts = [{"kind": "register_blueprint", "name": n, "frame": "frame_static", "modules": b["modules"]}
            for n, b in BLUEPRINTS.items() if n not in blueprint_names and n not in SUN]
    return acts + [{"kind": "upload_site_autonomy", "name": n, "source": s} for n, s in PROGRAMS.items() if n not in program_names]


SLOTS = 32      # controllers a company may have registered


def retire_actions(programs, assemblies, want=PROGRAMS, slots=SLOTS):
    """Room for the controllers still to be uploaded: old versions of the mine's own controllers that no machine runs.

    Deleting a controller also unbinds the machines that run it, so one in use is never named, and without a
    list of machines nothing is. Only as many go as the uploads need. `programs` is {name: {"id": ...}}."""
    short = len(programs) + sum(n not in programs for n in want) - slots
    if short <= 0 or not assemblies:
        return []
    bound = {a.get("site_autonomy_program_id") for a in assemblies}
    old = sorted(n for n, p in programs.items() if re.fullmatch(r"mine_[a-z]+_v\d+", n) and n not in want and p.get("id") and not {n, p["id"]} & bound)
    return [{"kind": "delete_site_autonomy", "program_id": programs[n]["id"]} for n in old[:short]]


# ------------------------------------------------------------------ balance
def _work(parts, avionics, native=(), alloy=0.0, refined=False):
    """Recipe batches and ore per tick for this many tonnes of parts and avionics per tick.

    `native`: ores dug as they are. Regolith is smelted only for what they do not give."""
    both = alloy * (min(parts / 1.25, avionics / 0.18) if avionics else parts / 1.25)
    b = {"alloy": both, "parts": (parts - 1.25 * both) / 1.25, "avionics": max(0.0, avionics - 0.18 * both) / 0.65, "pgm": 0.15 * both}
    b["refine"] = (0.35 * b["avionics"] + 0.2 * both) / 0.48
    metals, silicon = 1.4 * b["parts"] + 0.3 * b["avionics"] + 1.2 * both - 0.3 * b["refine"], 0.3 * b["parts"] + 0.8 * b["avionics"]
    b["smelt"] = max(0.0 if "metals" in native else metals / 1.1, 0.0 if "silicon" in native else silicon / 0.55)
    b["metal"] = max(0.0, metals - 1.1 * b["smelt"]) if "metals" in native else 0.0
    b["sili"] = max(0.0, silicon - 0.55 * b["smelt"]) if "silicon" in native else 0.0
    if refined:                                              # no metals and no regolith left: refining rare earths gives 0.3 t of metals a batch, and nothing else does
        b["refine"], b["smelt"], b["metal"] = max(b["refine"], (1.4 * b["parts"] + 0.3 * b["avionics"] + 1.2 * both) / 0.3), 0.0, 0.0
    b["ore"], b["rare"] = 3.2 * b["smelt"], 1.6 * b["refine"]
    return b


def mix(grades, buy_avionics=False, duty=0.5, native=(), alloy=0.0, sun=False, refined=False):
    """Modules of each task, in shares, that grow fastest together. Avionics count as free when they are bought."""
    out = {t: 1.05 * duty for t in TASKS}
    out["ore"] = 2.4 * duty * max(grades.get("regolith", 0.0), 1e-6)
    out["rare"] = 2.4 * duty * grades.get("rare_earths", 0.0)
    native = tuple(c for c in native if grades.get(c, 0.0) > 1e-6)
    out.update({t: 2.4 * duty * grades[c] for t, c in DIRECT.items() if c in native})
    if out["rare"] <= 1e-6:
        buy_avionics, alloy = True, 0.0
    if alloy:
        out["alloy"] = 1.05 * duty
    tasks = [t for t in out if not (buy_avionics and (t == "avionics" or t in ("rare", "refine") and not alloy))]

    def grow(lam):
        n, rho = {t: 1.0 / len(tasks) for t in tasks}, 0.0
        for _ in range(60):
            p = a = 0.0
            for t in tasks:                                     # per module: a full blueprint shared over its working modules
                b = BLUEPRINTS[blueprint_for(t, sun=sun)]
                p += n[t] * b["bom"]["structural_parts"] / b["size"] * (lam + 1e-4)
                a += n[t] * b["bom"]["avionics"] / b["size"] * lam
            w = _work(p, 0.0 if buy_avionics else a, native, alloy, refined)
            new = {t: w[t] / out[t] for t in tasks}
            size = sum(new.values())
            done = abs(size - rho) < 1e-6
            rho, n = size, {t: x / size for t, x in new.items()}
            if done:
                break
        return rho, n

    lo, hi = 1e-6, 1.0
    for _ in range(24):
        mid = 0.5 * (lo + hi)
        lo, hi = (mid, hi) if grow(mid)[0] < 1.0 else (lo, mid)
    return grow(lo)[1]


# ------------------------------------------------------------------ build cap
def learn_cap(memory, texts):
    """Remember what a refusal says about the cap, with the number of fabricators at that moment."""
    seen = list(memory.get("cap_seen") or [])
    fabs = memory.get("asked_fabs")
    for text in texts or ():
        m = CAP_TEXT.search(str(text))
        if m and fabs:
            seen = [s for s in seen if s[0] != fabs][-1:] + [[fabs, int(m.group(1))]]
    return seen


def learn_unit_cap(memory, texts):
    """The most units one assembly may hold, as far as the server has said."""
    return min([memory.get("unit_cap") or MAX_UNITS] + [int(m.group(1)) for t in texts or () for m in [UNIT_TEXT.search(str(t))] if m])


def build_cap(fabs, seen):
    """Units per tick to ask for: one per fabricator, the lowest reading that fits the live refusal, until refused."""
    if not fabs:
        return 0
    if not seen:
        return fabs
    f1, n1 = seen[-1]
    slope = n1 / f1
    if len(seen) > 1 and seen[-2][0] != f1:
        slope = max(0.0, (n1 - seen[-2][1]) / (f1 - seen[-2][0]))
    return max(1, min(int(n1 + slope * (fabs - f1) + 1e-9), int(1.5 * fabs + 1)))


# ------------------------------------------------------------------ the plan
def _aid(a):
    return a.get("assembly_id") or a.get("id")


def _role(label):
    m = LABEL.match(label or "")
    return (m.group(1), m.group(2), int(m.group(3))) if m else None


def _start(label, task, calm=False):
    """Bind the program and give a sane policy to an assembly known by its label."""
    return [{"kind": "bind_site_autonomy", "assembly_id": label, "program_id": program_for(task, calm)},
            dict({"kind": "set_policy", "assembly_id": label, "enabled": True, "duty_cycle": 1.0}, **_POLICY[task])]


def plan(site, view, memory=None):
    """See the module docstring. Returns (batches, memory); changes neither argument."""
    mem = dict(memory or {})
    mem["cap_seen"] = learn_cap(mem, view.get("refusals"))
    mem["unit_cap"] = learn_unit_cap(mem, view.get("refusals"))
    mem["alarms"] = []
    tick = int(view["tick"])
    # An order runs on the next tick: until the world shows its effect, a second look would order it twice.
    if tick < mem.get("sent_tick", -10) + 2 and tick >= mem.get("sent_tick", -10) or not view.get("in_contact", True):
        return [], mem

    calm = bool(site.get("sun"))                             # both sets run hot there, so the controllers do not depend on the designs
    if calm:                                                 # from here on "sun" says what this look may build
        sun = sunny(site, view)
        site = dict(site, sun=sun, dark_ticks=0 if sun else site.get("dark_ticks"))
    stock = {c: max(0.0, float(x or 0.0) - (site.get("keep") or {}).get(c, 0.0)) for c, x in (view.get("inventory") or {}).items()}
    wrecks = []
    names, live = set(view.get("taken") or ()), []           # labels in use at the company's other sites: one label, one machine
    for a in view.get("assemblies") or ():
        role = _role(a.get("label"))
        names.add(a.get("label"))
        if not role or a.get("in_transit"):
            continue
        health = 1.0 if a.get("health") is None else float(a["health"])
        if health <= 0.05:
            mem["alarms"].append(f"{a['label']} is a wreck")
            wrecks.append({"id": _aid(a), "units": int(a.get("unit_count") or 1), "health": health, "bp": a.get("blueprint") if a.get("blueprint") in BLUEPRINTS else blueprint_for(role[0], role[1])})
            continue
        bp = a.get("blueprint") if a.get("blueprint") in BLUEPRINTS else blueprint_for(role[0], role[1])
        live.append({"a": a, "id": _aid(a), "task": role[0], "bp": bp, "units": int(a.get("unit_count") or 1), "health": health})
    kits = [k for k in view.get("kits") or () if _role(k.get("label"))]
    names |= {k["label"] for k in kits}
    recent = {n: t for n, t in (mem.get("opened") or {}).items() if abs(tick - t) < 20}     # given out already, though an old view may not show it
    names |= set(recent)

    batches = []
    native = tuple(c for c in site.get("direct") or () if c in DIRECT.values() and (site.get("grades") or {}).get(c, 0.0) > 0.0)
    trial, alloy = (), 0.0
    if native:                                               # ores run out one by one; drills move on to what is left
        notes = [str(x["a"].get("last_output_note")).lower() for x in live]
        gone = set(mem.get("gone") or ()) | {c for c in (*DRILLS.values(), *LATE.values()) if any(c + GONE_TEXT in n for n in notes)}
        if site.get("nozzle_start") == "bare":               # decided at the site, once: only where neither metals nor regolith are left while the mine is small
            left = view.get("left") or {}                    # the survey may say so before the landed parts are spent on drills for them; an ore it does not name is unknown, not gone
            if all(c in left and float(left[c] or 0.0) <= 0.0 for c in ("metals", "regolith")):
                gone |= {"metals", "regolith"}
            if {"regolith", "metals"} <= gone and "refined" not in mem:
                none = "pgms" in gone or "pgms" in left and float(left["pgms"] or 0.0) <= 0.0      # the recipe cannot run without them, and turning to it would stop the silicon drills
                small = sum(x["units"] for x in live if x["task"] not in ("bank", "silo")) < site.get("rare_metals", 0)
                mem["refined"] = small and "rare_earths" not in gone and (not none or stock.get("pgms", 0.0) >= PGM_LAST)
            site = dict(site, nozzle_start=bool(mem.get("refined")))
        if site.get("nozzle_start"):                         # neither regolith nor silicon there: the recipe seen to run elsewhere is the only one
            gone, mem["alloy"] = gone | {"regolith", "silicon"}, True
        mem["gone"] = sorted(gone)
        native = tuple(c for c in native if c not in gone)
        mem["alloy"] = bool(mem.get("alloy")) or any(ALLOY_TEXT in n for n in notes)
        nozzles = mem["alloy"] and {"metals", "pgms"} <= set(native) and "rare_earths" not in gone
        if site.get("rare_metals") and {"regolith", "metals"} <= gone and "refined" not in mem:      # decided once: a mine that is large by then does better with silos
            mem["refined"] = sum(x["units"] for x in live if x["task"] not in ("bank", "silo")) < site["rare_metals"]
        lasts = bool(site.get("pgm_stock")) and stock.get("pgms", 0.0) >= PGM_LAST      # the recipe takes them from the store: none in the ground is no end yet
        refined = bool(site.get("rare_metals") and mem.get("refined")) and mem["alloy"] and ("pgms" in native or lasts) and "rare_earths" not in gone
        nozzles = nozzles or refined
        mem["spent"] = "regolith" in gone and not {"metals", "silicon"} <= set(native) and not nozzles
        for x in live:
            x["task"] = "rare" if refined and (x["task"] in ("ore", "metal", "sili") or x["task"] == "pgm" and "pgms" not in native) else _next_job(x["task"], gone, native)
        dug = dict(mem.get("dug") or {})                     # tonnes per tick of one unit, as the first notes gave it
        for x, n in zip(live, notes):
            m = DUG_TEXT.search(n)
            if m and float(m[1]) > 0.0:
                dug.setdefault(m[2], round(float(m[1]) / x["units"], 3))
        mem["dug"] = dug
        _late(site, live, gone, dug)
        if nozzles and ("pgms" in dug or site.get("nozzle_start")):
            alloy = float(site.get("alloy", 1.0))
        if nozzles and site.get("nozzle_start"):
            lack = _hoard(site, view, live, stock, mem, tick) if refined and site.get("pgm_stock") and "pgms" in native else 0.0
            site = dict(site, tasks=NOZZLE_TASKS[refined:], only=_nozzle_start(live, stock, mem, refined, lack), refined=refined, pgm_lack=lack)
        if "regolith" not in gone:                           # one drill tries each ore; more follow once a note shows tonnes
            trial, native = tuple(c for c in native if c not in dug), tuple(c for c in native if c in dug)
    else:
        mem["spent"] = bool(mem.get("spent")) or any(SPENT_TEXT in str(x["a"].get("last_output_note")).lower() for x in live)
    refit = site.get("refit") if mem["spent"] else None
    away = _laid_up(refit, view, tick)
    store = _store(live, view.get("inventory") or {}, mem, bool((refit or {}).get("dump")), _vent_start(refit)) if mem["spent"] and not away else None      # in that time the store is overfull on purpose
    held = len(wrecks)
    wrecks = [x["id"] for x in _fits(wrecks, store)]
    if held > len(wrecks):
        mem["alarms"].append(f"{held - len(wrecks)} wrecks stay: their metal would overfill the store")
    if refit:                                                # these factories make parts and most of the avionics for repairs in one step
        for x in live:
            x["task"] = "alloy" if x["task"] == "parts" and mem.get("alloy") else x["task"]
    if site.get("shelter") and mem["spent"]:
        acts, why, wait = _shelter(site["shelter"], live, kits, (view.get("light") or {}).get("flux"), mem, tick)
        if acts:
            mem["sent_tick"] = tick
        if acts or wait:
            return ([(acts, why)] if acts else []), mem
    strip = [x for x in live if x["task"] == "refine"] if site.get("refined") else []
    onward = [x for x in live if x["task"] == "refine"] if site.get("refine_on") and tick >= int(site["refine_on"]) and mem["spent"] and not strip else []      # true, or the tick from which
    for x in strip:
        x["task"] = "strip"
    for x in onward:
        x["task"] = "refine_on"
    # Smelters throw out all the oxygen of their site, slag to them. Where a trial makes propellant they get the refineries' program, which never
    # does, for as long as there is nothing to smelt; without the flag, or with regolith in the store, the next look binds their own again.
    rest = "smelt" if site.get("keep_oxygen") and stock.get("regolith", 0.0) < 1.0 else None
    free = [x for x in live if x["a"].get("label") not in (site.get("lent") or ())]        # a trial has borrowed the others
    if view.get("care"):                                     # only with company/idle_care.py switched on; else a machine on its program is given back its own
        mem["no_work"] = _no_work(site, view, free, set(mem.get("gone") or ())) if mem["spent"] and not away else []
    else:
        mem.pop("no_work", None)
    first = _wake(view, free, kits, names, mem["spent"], calm, rest, set(mem.get("no_work") or ()))
    for x in strip + onward:
        x["task"] = "refine"
    if first:
        batches.append((first[:MAX_ACTIONS], f"Start {len(kits) if daylight(view) else 0} landed kits and set up {len(first)} controls"))
    light = view.get("light") or {}
    steady = (light.get("flux") or 0.0) > 0.0 and light.get("change") is None      # no night to come, whatever longest night the site was planned for
    if away:
        acts, why = _lay_up(site, refit, live, wrecks, stock, names, mem, tick, away == "rebuild")
        if acts:
            batches.append((acts, why))
        if batches:
            mem["sent_tick"] = tick
        return batches, mem
    if site.get("pack") and mem["spent"] and not batches and not wrecks:
        acts, why = _pack(site["pack"], live, mem, tick, view.get("pack_lead"), bool(view.get("pack_wait")))
        if acts:
            mem["sent_tick"] = tick
            return [(acts, why)], mem
    if refit and store and refit.get("silos") and not wrecks and daylight(view, "build") and night_ok("mn_silo_v1", 0 if steady else site.get("dark_ticks")):
        acts, why = _silos(site, refit, live, stock, names, store, mem, tick)
        if acts:
            batches.append((acts, why))
            mem["sent_tick"] = tick
            return batches, mem
    if refit:
        if store and refit.get("silos") and store[1] > SILO_FULL * store[0]:      # taking more apart would only shrink a store that is full
            refit = {k: q for k, q in refit.items() if k != "recycle"}
        acts, why, wait = _shops(site, refit, live, stock, names, store, mem, light.get("flux"), steady) if not wrecks else ([], "", False)
        if acts or wait:
            if acts:
                batches.append((acts, why))
            if batches:
                mem["sent_tick"] = tick
            return batches, mem
        # The ledger keeps the same refusal until the next dispatch. Expire from
        # the dispatch tick so polling an old refusal never extends the hold.
        if store and refit.get("last") and not wrecks and daylight(view, "build") and night_ok("mn_silo_v1", 0 if steady else site.get("dark_ticks")):
            acts, why, wait = _last_room(site, refit["last"], live, stock, names, mem, tick)
            if acts:
                batches.append((acts, why))
                mem["sent_tick"] = tick
                return batches, mem
            if wait:                                         # the scrap is still being made into parts: no repair takes them first
                return batches, mem
        mem["refit_margin_t"] = refit_margin(view.get("refusals"), tick, mem.get("sent_tick"))
        acts, why = _refit(refit, live, wrecks, stock, mem, (view.get("light") or {}).get("flux"), tick, store, view.get("until"), bank_for(site))
        if acts:
            batches.append((acts, why))
        if batches:
            mem["sent_tick"] = tick
        if batches or any(x["task"] == "bank" and x["health"] <= FRESH_BANK for x in live):
            return batches, mem
    late = bool(site.get("preserve")) and (mem["spent"] or sum(x["units"] for x in live if x["task"] not in ("bank", "silo")) >= site.get("switch_units", 20_000))
    if late and view.get("loss_ahead") is not None:          # the forecast takes the place of the fixed share; without one the share stays
        site = dict(site, spare=0.0)
    held = _held_for_silos(refit, mem)
    if held:
        stock = dict(stock, structural_parts=max(0.0, stock.get("structural_parts", 0.0) - held))
    fix = _preserve(site, live, stock, mem["spent"], tick, view.get("until")) if late else _repairs(live, stock)
    if fix:
        batches.append((fix, f"Repair {len(fix)} worn mine assemblies"))
    join = _merge(site, live, mem, tick) if not (first or fix) else []
    if join:
        batches.append((join, f"Join {1 + len(join[0]['secondary_assembly_ids'])} {mem['joined'][-1]['task']} assemblies into one of {mem['joined'][-1]['units']}, to see how a larger one keeps"))
    fabs = sum(BLUEPRINTS[x["bp"]]["fabs"] * x["units"] for x in live)
    if not fabs and not any(_role(k["label"])[0] in ("parts", "avionics") for k in kits):
        mem["alarms"].append("no fabricator at the site: send a factory kit")
    mem["trim"] = _trim(site, live, stock, mem, tick)
    room = build_cap(fabs, mem["cap_seen"])
    hold = site.get("hold") or {}
    if tick < hold.get("until", 0):                          # stay small for now: machines wear on a hot pass, ore in the ground does not
        room = min(room, max(0, int(hold.get("units", 0)) - sum(x["units"] for x in live)))
    grown = mem["spent"] or sum(x["units"] for x in live if x["task"] not in ("bank", "silo")) >= site.get("switch_units", 20_000)
    begun = grown or sum(x["units"] for x in live if x["task"] not in ("bank", "silo")) >= site.get("silos_from", 0)      # the landed parts are the first drills
    silos = _silos_ahead(view, live, stock, grown) if begun and steady and "pgms" in (*native, *trial) else 0
    if late and not silos:                                   # a silo brings in seven times what its parts save in repairs
        paired = site["preserve"].get("paired") is True
        if paired:
            room = min(room, _paired_room(site, live, stock, view.get("loss_ahead"), mem, fix))
        else:
            room = min(room, _spare(site, live, stock, view.get("loss_ahead"), mem, fix))
    if room and daylight(view, "build"):
        room = charge_room(live, view.get("light"), site.get("dark_ticks"), room, bool(site.get("sun")))
    grow, why = _grow(site, live, stock, names, room, mem["trim"], min(mem["unit_cap"], site.get("night_units", NIGHT_UNITS)), mem["spent"], native, trial, alloy, bool(native) and "pgms" in native and not mem.get("alloy"), silos, calm)
    weak = sorted({b for b in (*(blueprint_for(t, z, bool(site.get("sun"))) for t in TASKS + ("bank",) for z in "sf"), bank_for(site)) if not night_ok(b, site.get("dark_ticks"))})
    if weak:
        mem["alarms"].append(f"nothing is built: {', '.join(weak)} would not outlast a night of {site.get('dark_ticks')} ticks")
    if grow and not weak and daylight(view, "build"):          # what is built at dusk or at night has no charge, and one freezing tick costs 30% health
        batches.append((grow, why))
        mem["asked_fabs"] = fabs
        recent.update({a["label"]: tick for a in grow if a["kind"] == "build_assembly"})
    mem["opened"] = recent
    if batches:
        mem["sent_tick"] = tick
    return batches, mem


_SAID = {}


def _ask(kind, **q):
    """The proved rule's answer. The same few questions come up every tick, so answers are kept; failures are not."""
    key = (kind, *sorted(q.items()))
    if key not in _SAID:
        d = bridge.decide_many(kind, [q])[0]
        if d["reason"] in ("engine_error", "invalid_input"):
            return False
        _SAID[key] = d["allow"]
    return _SAID[key]


def daylight(view, need="unpack"):
    """May a machine be unpacked ("unpack") or added ("build") now? It starts with an empty battery and freezes in the dark."""
    light = view.get("light") or {}
    flux, change = light.get("flux"), light.get("change")
    state = "unknown" if flux is None else "dark" if flux <= 0.0 else "always" if change is None else "lit"
    return _ask("light", state=state, ticks_left=int(change or 0), need_ticks=bridge.limits()[f"{need}_light_ticks"])


def night_ok(blueprint, dark_ticks):
    """Does this design outlast the longest night of the site, with ticks to spare? An unknown night is a no."""
    b = BLUEPRINTS[blueprint]
    return dark_ticks is not None and _ask("night", battery_kwh=b["battery_kwh"], idle_kwh=b["idle_kwh"], dark_ticks=dark_ticks)


REST_TICKS = 6            # counted here of the 8 for which the controller rests the mine before dusk (flight_sw/miner_v3.py)
NIGHT_DRAW_KWH = 50       # per unit and dark tick: 41 to 43 were measured over a whole night at two sites (43 and 13 units)
DUSK_SUN = 0.2            # sunlight in that time over the sunlight now: a site's day is half a sine wave, 0.23 of its peak at the end


def charge_room(live, light, dark_ticks, most, sun=False):
    """How many machines, up to `most`, may join so that the whole site still enters the night with enough charge?

    The machines of a site share one charge, so all are counted, each new one with an empty battery.
    A machine whose battery nobody read stops the growth."""
    flux = (light or {}).get("flux")
    if most <= 0 or dark_ticks is None or flux is None:
        return 0
    read = all(x["a"].get("battery_kwh") is not None for x in live)
    new = [BLUEPRINTS[blueprint_for(t, z, sun)] for t in TASKS + ("bank",) for z in "sf"]
    cells, arrays = min(b["battery_kwh"] for b in new), min(b["modules"].count("solar_array") for b in new)
    here = [(BLUEPRINTS[x["bp"]], x["units"]) for x in live]
    kwh = sum(max(0.0, float(x["a"]["battery_kwh"])) for x in live) if read else 0.0
    sun = 120.0 * 8.64 * 0.92 ** 0.5 * DUSK_SUN * max(0.0, flux)               # kWh per array and tick of rest

    def ask(n):
        draw = NIGHT_DRAW_KWH * (sum(u for _, u in here) + n)
        power = sun * (sum(b["modules"].count("solar_array") * u for b, u in here) + arrays * n)
        return dict(state="read" if read else "unknown", kwh=int(kwh), gain_kwh=min(10 ** 8, max(0, int(power - draw))), rest_ticks=REST_TICKS,
                    cap_kwh=sum(b["battery_kwh"] * u for b, u in here) + cells * n, draw_kwh=draw, dark_ticks=int(dark_ticks))

    tries = sorted({most} | {max(1, most * k // 40) for k in range(1, 40)}, reverse=True)
    return next((n for n, d in zip(tries, bridge.decide_many("charge", [ask(n) for n in tries])) if d["allow"]), 0)


def _free(task, size, names):
    """The next label nobody in the company carries, not even a wreck: orders find an assembly by its label."""
    n = 1
    while f"{PREFIX}{task}-{size}-{n}" in names:
        n += 1
    names.add(f"{PREFIX}{task}-{size}-{n}")
    return f"{PREFIX}{task}-{size}-{n}"


def _next_job(task, gone, native):
    """What a drill digs once its own ore has run out. Without metals nothing more is built, so silicon is of no use then,
    while platinum metals count as they lie in the store: every drill but those of the avionics chain goes there."""
    if {"regolith", "metals"} <= set(gone) and "pgms" in native and task in DRILLS and task != "rare":
        return "pgm"
    if DRILLS.get(task) not in gone:
        return task
    left = [t for t, c in (("ore", "regolith"), ("metal", "metals"), ("sili", "silicon"), ("rare", "rare_earths"), ("pgm", "pgms")) if c not in gone and (t not in DIRECT or c in native)]
    return left[0] if left else task


NOZZLE_TASKS = ("metal", "refine", "rare", "pgm", "alloy")          # the whole chain of alloy_niobium_nozzles, in the order it is opened
FILL = {"metal": ("metals", 15.0), "rare": ("rare_earths", 8.0), "pgm": ("pgms", 1.5)}      # tonnes in store at which a drill turns to the next ore


def _nozzle_start(live, stock, mem, refined=False, hoard=0.0):
    """The first machines of a mine without regolith and silicon: the job to open next, or None once the chain stands.

    The factory makes parts from the silicon aboard until the store holds what a few batches of the nozzle recipe take; from then on
    it makes parts and avionics in one step. Until each ore has its own drill, the drills there turn to the ore that is shortest."""
    shops, drills = [x for x in live if x["task"] in ("parts", "alloy")], [x for x in live if x["task"] in ("ore", *FILL)]
    ready = all(stock.get(c, 0.0) >= 2.0 * q for c, q in ALLOY_USE.items())
    dry = stock.get("silicon", 0.0) < 0.9 or stock.get("metals", 0.0) < 1.4
    mem["nozzles"] = bool(mem.get("nozzles")) or ready
    for x in shops:
        x["task"] = "alloy" if mem["nozzles"] and (ready or dry) else "parts"
    have = {x["task"] for x in live if x["task"] == "refine"} | {_role(x["a"].get("label"))[0] for x in drills}
    first = next((x for x in drills if _role(x["a"].get("label"))[0] == "ore"), None)
    if first and "metal" not in have and not refined:                        # the drill of a landed kit
        have.add("metal")
    lack = [t for t in NOZZLE_TASKS[refined:4] if t not in have and not (refined and t == "pgm")]     # little of them is needed: the other drills take turns
    few = refined and sum(x["units"] for x in live if x["task"] not in ("bank", "silo")) < 30       # until then a drill too many fills the store, and refining stops
    if not lack and few:
        short = "pgm" if hoard > 0.0 and sum(x["units"] for x in live) >= PGM_FROM else "alloy" if stock.get("metals", 0.0) > 6.0 else "rare" if stock.get("rare_earths", 0.0) < 6.0 else "refine"
        lack, shut = [short], True
    else:
        shut = False
    if lack or shut:
        level = {t: stock.get(c, 0.0) / most for t, (c, most) in FILL.items() if not (refined and t == "metal")}
        level["rare"] += 0.0 if refined else stock.get("refined_rare", 0.0) / 2.0
        turns = dict(mem.get("turns") or {})
        for x in sorted(drills, key=lambda x: str(x["a"].get("label"))):
            if mem.get("ebbing") and _role(x["a"].get("label"))[0] == "pgm":
                continue                                     # built to bring in what rivals would take
            now = turns.get(x["id"])
            if now not in level or level[now] >= 1.0 or (now != min(level, key=level.get) and level[now] > 0.5 > min(level.values())):
                now = min(level, key=level.get)
            x["task"] = turns[x["id"]] = now
            level[now] += 1.0                                # the next drill takes another ore
        mem["turns"] = turns
    return lack[0] if lack else None


def _hoard(site, view, live, stock, mem, tick):
    """Others dig here too: modules of platinum drills still missing to fill `pgm_stock` of the store before the ground is empty.

    The nozzle recipe takes 0.15 t a batch and stops for good without them, and what is left over counts as it lies. Drills whose own
    ore is gone help at once, as long as the refineries have rare earths for a few ticks."""
    left = float((view.get("left") or {}).get("pgms") or 0.0)
    seen = [x for x in mem.get("ebb") or [] if tick - 40 <= x[0] < tick] + [[tick, round(left)]]
    mem["ebb"] = seen
    pace = (seen[0][1] - left) / (tick - seen[0][0]) if tick - seen[0][0] >= 4 else 0.0
    room = 32.0 + sum(BLUEPRINTS[x["bp"]]["store"] * x["units"] for x in live)
    short = site["pgm_stock"] * room - stock.get("pgms", 0.0)
    if pace <= 0.0 or left / pace > PGM_SOON or short <= 0.0:
        mem["hoard"] = mem["ebbing"] = False
        return 0.0
    mem["ebbing"] = True
    modules = _modules(live)
    each = 1.2 * float((site.get("grades") or {}).get("pgms") or 0.0)
    want = short / max(8.0, left / pace) / each if each else 0.0
    feed = stock.get("rare_earths", 0.0) / max(0.1, 0.8 * modules["refine"])      # ticks the refineries can run without a drill
    mem["hoard"] = feed > (3.0 if mem.get("hoard") else 6.0)
    have = modules["pgm"]
    for x in sorted(live, key=lambda x: (-x["units"], x["id"])) if mem["hoard"] else ():
        if have >= want:
            break
        if x["task"] == "rare" and _role(x["a"].get("label"))[0] in ("ore", "metal", "sili"):
            x["task"] = "pgm"
            have += BLUEPRINTS[x["bp"]]["size"] * x["units"]
    return max(0.0, want - have)


def _late(site, live, gone, dug):
    """Drills whose ore has run out dig what counts only as stock. One drill of one unit tries it; the rest follow once its note shows tonnes."""
    for t, c in LATE.items():
        if c not in (site.get("late") or ()):
            continue
        idle = sorted((x for x in live if DRILLS.get(x["task"]) in gone), key=lambda x: (x["units"], str(x["a"].get("label"))))
        for x in idle if c in dug else idle[:1]:
            x["task"] = t


SCRAPS_T = 1.0            # what may be left of an ore that counts as gone
STACKS = ("smelt", "refine", "refine_on")       # what melts regolith or refines rare earths, and nothing else


def _no_work(site, view, live, gone):
    """Drills and stacks of a dug out mine that cannot work: ids. They may sleep on CARE; any other machine is bound to its own program by _wake.

    Both must say so: the notes of the drills, and the survey. A drill needs every ore this mine may dig to be gone, a stack only the two it works on:
    metals in the ground are nothing to it. The notes alone are never taken back, and a new mine counts ores as gone that it only skips (`nozzle_start`).
    An ore the survey does not name is unknown, not gone. `live`: without the machines a trial has borrowed."""
    left, have, food = view.get("left") or {}, view.get("inventory") or {}, {"regolith", "rare_earths"}
    empty = lambda ores: ores <= gone and all(left.get(c) is not None and float(left[c]) <= SCRAPS_T for c in ores)
    drills = empty(food | {*(site.get("direct") or ()), *(site.get("late") or ())})
    stacks = empty(food) and not any(float(have.get(c) or 0.0) > SCRAPS_T for c in food)
    return sorted(x["id"] for x in live if x["task"] in (*DRILLS, *LATE) and drills or x["task"] in STACKS and stacks)


def _wake(view, live, kits, names, spent=False, calm=False, rest=None, no_work=()):
    acts, taken = [], {a.get("label") for a in view.get("assemblies") or ()} | set(view.get("taken") or ())
    for k in kits if daylight(view) else ():
        label = _free(*_role(k["label"])[:2], names) if k["label"] in taken else k["label"]
        taken.add(label)
        acts.append({"kind": "deploy_kit", "kit_id": k.get("kit_id") or k.get("id") or k["label"], "label": label})
        acts += _start(label, _role(label)[0], calm)
    ids = view.get("programs") or {}
    for x in live:
        task = "rare" if spent and x["task"] == "ore" else "refine" if x["task"] == rest else x["task"]        # an idle drill can still dig the rare earths
        want = program_for(task, calm or x["bp"] in SUN)        # a sun refinery passes 400 K on the old one, whatever the site asks for by now
        fine = (want, "mine_bank_v12") if x["task"] == "bank" else (want, CARE) if x["id"] in no_work else (want,)
        if x["a"].get("site_autonomy_program_id") not in (*fine, *(ids.get(n, n) for n in fine)):
            acts += _start(x["id"], task, calm or x["bp"] in SUN)
        elif (x["a"].get("policy") or {}).get("enabled") is False:
            acts += _start(x["id"], task)[1:]
    return acts


def _repairs(live, stock):
    """Budget the measured repair bill before building. Factories first."""
    acts = []
    for x in sorted(live, key=lambda x: (BLUEPRINTS[x["bp"]]["fabs"] == 0, x["health"])):
        if x["health"] >= 0.78 or x["a"].get("health") is None:
            continue
        if len(acts) == 40:
            break
        bill = BLUEPRINTS[x["bp"]]["bom"]
        gain = min(longevity.REPAIR_MOST, 1 - x["health"])
        need = longevity.parts_for(x["units"], bill["structural_parts"], gain)
        thin = longevity.REPAIR_AVIONICS * bill["avionics"] * gain * x["units"] if x["health"] < longevity.THIN else 0.0
        if need <= stock.get("structural_parts", 0.0) and thin <= stock.get("avionics", 0.0):
            stock["structural_parts"] = stock.get("structural_parts", 0.0) - need
            stock["avionics"] = stock.get("avionics", 0.0) - thin
            acts.append({"kind": "repair_assembly", "assembly_id": x["id"]})
    return acts[:40]


def _rows(live):
    """The machines as company/longevity.py wants them."""
    return [{"id": x["id"], "units": x["units"], "health": x["health"], "parts": BLUEPRINTS[x["bp"]]["bom"]["structural_parts"], "kind": x["task"],
             "avionics": BLUEPRINTS[x["bp"]]["bom"]["avionics"], "price": BLUEPRINTS[x["bp"]]["price"], "works": x["task"] not in ("bank", "silo")} for x in live]


def rows_of(view):
    """All machines of the mine in a view, wrecks too, for longevity.report. Health is None for one nobody can read."""
    out = []
    for a in view.get("assemblies") or ():
        role = _role(a.get("label"))
        if role and not a.get("in_transit"):
            bp = a.get("blueprint") if a.get("blueprint") in BLUEPRINTS else blueprint_for(role[0], role[1])
            out.append(_rows([{"id": _aid(a), "units": int(a.get("unit_count") or 1), "health": a.get("health"), "bp": bp, "task": role[0]}])[0])
    return out


def _preserve(site, live, stock, spent, tick, until):
    """Repairs of the last phase. They come before any new machine; what they use leaves the stock."""
    rows = [dict(r, works=r["works"] and not spent) for r, x in zip(_rows(live), live) if x["a"].get("health") is not None]
    ids, used = longevity.repairs(rows, stock, longevity.due_below(site["preserve"].get("below", 0.94), tick, until, site["preserve"].get("closing")), MAX_ACTIONS)
    for c, q in used.items():
        stock[c] = stock.get(c, 0.0) - q
    return [{"kind": "repair_assembly", "assembly_id": i} for i in ids]


def _after_repairs(live, repairs):
    fixed = {a["assembly_id"] for a in repairs}
    rows = _rows(live)
    for r in rows:
        if r["id"] in fixed:
            r["health"] = min(1.0, r["health"] + longevity.REPAIR_MOST)
    return rows


def _paired_room(site, live, stock, loss, mem, repairs):
    """Reserve both inputs after planned repairs. Only the terminal build phase uses this."""
    mem.pop("paired_reserve_t", None)
    if loss is None or not math.isfinite(loss) or loss < 0 or any(x["a"].get("health") is None for x in live):
        mem["alarms"].append("paired reserve: missing wear or health, holding growth")
        return 0
    rows = _after_repairs(live, repairs)
    # Match the fallback when the site runs low on assembly labels.
    bp = blueprint_for("parts") if 2 * len(live) > MAX_SITE and not mem["spent"] else bank_for(site)
    bill = BLUEPRINTS[bp]["bom"]
    held = longevity.paired_reserve(rows, loss)
    mem["paired_reserve_t"] = {c: round(q, 4) for c, q in held.items()}
    mem["reserve_t"] = round(held["structural_parts"], 1)
    costs = {c: bill[c] * (1 + factor * loss) for c, factor in longevity.REPAIR_INPUTS.items()}
    n = min(MAX_UNITS, *(int((stock.get(c, 0.0) - held[c]) / costs[c] + 1e-9) for c in costs))
    if n <= 0:
        return 0
    checks = [dict(cash=math.floor(stock[c]*1000), reserved=0, cost=math.ceil(costs[c]*n*1000),
                   cash_floor=math.ceil(held[c]*1000)) for c in costs]
    answers = bridge.decide_many("reserve", checks)
    return n if len(answers) == len(checks) and all(a["allow"] for a in answers) else 0


def _spare(site, live, stock, loss, mem, repairs=()):
    """How many machines may be built without touching the parts that repairs will need.

    The proved rule that guards the company's cash guards this stock too: kilograms in place of dollars, the reserve as the floor."""
    if loss is None:
        mem["alarms"].append("the wear ahead is unknown: only the fixed share of parts is kept for repairs")
        return MAX_UNITS
    last = BLUEPRINTS[bank_for(site)]["bom"]["structural_parts"]
    parts, held = stock.get("structural_parts", 0.0), longevity.reserve([(r["units"], r["health"], r["parts"]) for r in _after_repairs(live, repairs)], loss)
    mem["reserve_t"] = round(held, 1)
    n = longevity.affordable(parts, held, last, loss)
    kg = dict(cash=int(1000 * parts), reserved=0, cost=math.ceil(1000 * n * last), cash_floor=int(1000 * held))
    return n if n and bridge.decide_many("reserve", [kg])[0]["allow"] else 0


FRESH_BANK = 0.94         # above this a repair gains too little for its order; with every bank there, spare parts become new ones


def _recycle(rule, live, stock, mem, flux, tick, store=None):
    """The banks to take apart after a hot pass, the weakest first: just as many as the repair of the others needs.

    Wear is so much health per machine, whatever it is worth, so fewer machines at full health lose less in the next pass. Receipts:
    scrap gives 0.71 x dry mass x health, 60% metals; full health costs half the parts of a machine. Only while it is cool, only with
    factories to turn the metals into parts, and never more than `share` of the banks in 600 ticks, whatever the readings say."""
    banks = [x for x in live if x["task"] == "bank" and x["a"].get("health") is not None]
    mem["recycled"] = past = [r for r in mem.get("recycled") or [] if 0 <= tick - r[0] < 600]
    if not banks or flux is None or flux >= rule["cool"] or not any(x["task"] == "alloy" and x["health"] > 0.1 for x in live):
        return []
    if any(tick - t < 12 for t, _ in past) or min(stock.get("pgms", 0.0), stock.get("refined_rare", 0.0)) < 1000.0:
        return []
    want = lambda x: 0.51 * BLUEPRINTS[x["bp"]]["bom"]["structural_parts"] * (1.0 - x["health"]) * x["units"] if x["health"] <= FRESH_BANK else 0.0
    gives = lambda x: 0.71 * BLUEPRINTS[x["bp"]]["mass_t"] * x["health"] * x["units"] * (0.4 + 0.6 * 1.25 / 1.2)
    thin, able = stock.get("avionics", 0.0), []                          # scrap gives no avionics, so only the repairs these cover count
    for x in sorted(banks, key=lambda x: -x["health"]):                  # the order in which _refit repairs
        use = 0.41 * BLUEPRINTS[x["bp"]]["bom"]["avionics"] * (1.0 - x["health"]) * x["units"] if want(x) else 0.0
        if use <= thin:
            thin -= use
            able.append(x["id"])
    lack = 0.95 * sum(want(x) for x in banks if x["id"] in able) - stock.get("structural_parts", 0.0) - stock.get("metals", 0.0) * 1.25 / 1.2
    room, out = rule.get("share", 0.12) * (sum(x["units"] for x in banks) + sum(n for _, n in past)) - sum(n for _, n in past), []
    for x in sorted(banks, key=lambda x: (x["health"], x["id"])):
        if lack <= 0.0 or len(out) >= 60 or x["units"] > room or len(_fits([*out, x], store)) <= len(out):
            break
        out.append(x)
        lack -= gives(x) + (0.95 * want(x) if x["id"] in able else 0.0)
        room -= x["units"]
    if out:
        past.append([tick, sum(x["units"] for x in out)])
    return out


RECAST_GAIN = 1.1         # what comes out must be worth this much more than what goes in
RECAST_ENDS = 400         # ticks before the count from which nothing is recast: scrap, metals, parts and orders need time


def _makers(live, without=None):
    """Factories that can turn metals into parts, one assembly left out."""
    return sum(x["units"] for x in live if x["task"] in ("alloy", "parts") and x["health"] > 0.3 and x is not without)


def _recast(x, live, stock, tick, until, bank="mn_bank_sun_v1", reserve=0.0):
    """Would these idle machines be worth more as banks? Scrap gives 0.284 of the mass as parts, 0.426 as metals and 0.34 of the avionics, times health.

    The metals become parts with platinum metals and refined rare earths (nozzles, with some avionics on top) or else with silicon. A bank takes 11.9 t of parts and 1.71 t of
    avionics, and a mine that is short of these keeps its nozzle factories (ast_s_0030: without them 78 kt of parts were left over). Counted against it: the machines at their price, and all that is used up at what it is worth in store. Never while metals still wait for the factories."""
    if until is None or tick > until - RECAST_ENDS or stock.get("metals", 0.0) > 2000.0:
        return False
    b, last = BLUEPRINTS[x["bp"]], BLUEPRINTS[bank]
    idle = stock.get("structural_parts", 0.0) - reserve      # what repairs do not need and no bank took: then the last groups did not bring the avionics that were counted on
    if idle > 5000.0 and stock.get("avionics", 0.0) / last["bom"]["avionics"] < 0.5 * idle / last["bom"]["structural_parts"]:
        return False
    n = x["units"] * x["health"]
    parts, metals, avionics = 0.284 * b["mass_t"] * n, 0.426 * b["mass_t"] * n, 0.34 * b["bom"].get("avionics", 0.0) * n
    lots = min(metals / 1.2, stock.get("pgms", 0.0) / 0.15, stock.get("refined_rare", 0.0) / 0.2) if any(y["task"] == "alloy" and y is not x and y["units"] > 1 and y["health"] > 0.3 for y in live) else 0.0
    plain = min((metals - 1.2 * lots) / 1.4, max(0.0, stock.get("silicon", 0.0)) / 0.3)
    parts, avionics = parts + 1.25 * (lots + plain), avionics + 0.18 * lots
    count = lambda p, q: min(p / last["bom"]["structural_parts"], q / last["bom"]["avionics"])
    old = max(0.0, stock.get("structural_parts", 0.0)), max(0.0, stock.get("avionics", 0.0))
    banks = count(old[0] + parts, old[1] + avionics) - count(*old)          # parts that already wait for avionics come first
    spent = 3360.0 * 0.15 * lots + 2160.0 * 0.2 * lots + 1920.0 * max(0.0, banks * last["bom"]["avionics"] - avionics) + 192.0 * 0.3 * plain
    return 0.88 * last["price"] * banks - spent > RECAST_GAIN * 0.88 * b["price"] * n


def _holds(live, stock, without=None, what=("structural_parts", "avionics")):
    """Tonnes of `what` a mine holds in its store and in its machines, one assembly left out: a new machine counts in full, a repair with half the bill for the health it brings.

    So it does not matter whether scrap still lies there, was built in, or went into machines below 0.62 that mend themselves (ast_s_0034, tick 174,010: 760 t in six ticks)."""
    return sum(max(0.0, stock.get(c, 0.0)) for c in what) + sum(
        0.5 * sum(BLUEPRINTS[x["bp"]]["bom"].get(c, 0.0) for c in what) * (1.0 + x["health"]) * x["units"] for x in live if x["id"] != without)


def _last_scrap(rule, live, stock, mem, tick, store=None, until=None, new="mn_bank_sun_v1"):
    """The next group of idle machines to take apart after the last hot pass, or None.

    A drill of a dug out mine is worth its price x health; as parts and metals it brings banks back by 2.5 times that (receipts of ast_s_0034, tick 160,928: 200 drills gave
    2,070 t of metals and 1,380 t of parts). That holds only while parts are short, so the lack is counted again at every look: parts for the full repair of every other machine,
    less the parts in store and those the factories make of its metals and silicon. One group at a time, and the next only when the last is out of the telemetry.

    With "bank" among the jobs banks go too, after the drills: a bank at 0.9 gives 9 t of parts, and full health costs the others 6 t each. "share": at most that share of
    the banks in 600 ticks, 0.12 unless it says otherwise. Without this limit scrap that never arrives would leave the lack as it is, and the whole mine would go.
    Where the metal of the last group is not in the store once it is gone, nothing goes for 600 ticks, and after a second time none in this epoch. And they go only where the factories can use the metal: the parts alone
    mend less than was given up.

    With "recast": true idle machines also go without a lack of parts, where they are worth more as banks, see _recast; "keep" factories always stay.
    With "silos": true a store that is too full for the next group gets silos first, see _last_room: mem["last_short"] says how many tonnes of room are missing."""
    if tick < rule["from"] or "pgms" not in (mem.get("gone") or ()):
        return None
    metals, parts = max(0.0, stock.get("metals", 0.0)), max(0.0, stock.get("structural_parts", 0.0))
    due = mem.get("last_due")
    if due and len(due) == 4:                                # the most seen since the order; what the machines wore off since then is no loss of scrap
        worn = 2.5e-5 * (tick - due[3]) * _holds(live, {}, due[0])
        mem["last_seen"] = max(mem.get("last_seen") or 0.0, round(metals + _holds(live, stock, due[0]) + worn, 1))
    if any(x["id"] == mem.get("last_scrap", (None, 0))[0] for x in live) and tick < mem["last_scrap"][1] + 20 or tick < mem.get("last_scrap", (None, -9))[1] + 3:
        return None
    mem.pop("last_short", None)                              # only now: while scrap is on its way the silos still come before the repairs
    makes = any(x["task"] in ("alloy", "parts") and x["units"] > 1 and x["health"] > 0.3 for x in live)
    made = lambda metals: 1.25 * min(metals / 1.4, max(0.0, stock.get("silicon", 0.0)) / 0.3) if makes else 0.0
    full = lambda x: 0.51 * BLUEPRINTS[x["bp"]]["bom"]["structural_parts"] * (1.0 - x["health"]) * x["units"]
    due, seen = mem.pop("last_due", None), mem.pop("last_seen", None) or 0.0
    if due and len(due) == 4 and not any(x["id"] == due[0] for x in live):          # a shorter one is from before this was counted
        mem["last_lost"] = lost = mem.get("last_lost", 0) + 1 if seen - due[2] < 0.4 * due[1] else 0
        if lost:                                             # one odd reading costs a pause, two in a row end it for this epoch
            mem["last_hold"] = tick + (600 if lost == 1 else longevity.EPOCH)
            mem["alarms"].append(f"{due[1]:.0f} t of scrap did not arrive: no more are taken apart until tick {mem['last_hold']}")
    if mem.get("last_sili") and metals < 200.0:              # the metals of the last group are used up: nozzles take none of the silicon, plain parts 0.3 t for 1.4 t of metals
        had = mem.pop("last_sili")
        used, came = had[0] - max(0.0, stock.get("silicon", 0.0)), _holds(live, stock, None, ("avionics",)) - (had[2] if len(had) > 2 else 0.0)
        if len(had) > 2 and used > 0.5 * 0.3 / 1.4 * had[1] and came < 0.3 * 0.15 * had[1]:          # silicon alone says little: the avionics factories take it too, and what they make is welcome
            mem["last_plain"] = mem.get("last_plain", 0) + 1     # one odd reading costs a pause, two in a row end it for this epoch
            mem["last_hold"] = max(mem.get("last_hold", 0), tick + (600 if mem["last_plain"] == 1 else longevity.EPOCH))
            mem["alarms"].append(f"the factories make plain parts, not nozzles: no avionics for new banks, nothing more is recast until tick {mem['last_hold']}")
        else:
            mem["last_plain"] = 0
    held = tick < mem.get("last_hold", 0) or mem.get("last_sili") and tick < mem["last_scrap"][1] + 60
    if held and not rule.get("silos"):                       # with silos a pause still keeps their parts: at ast_s_0034 repairs took the last 436 t in the first one
        return None
    tight = None
    bank = lambda x: _role(x["a"].get("label"))[0] == "bank"
    mem["last_banks"] = past = [r for r in mem.get("last_banks") or [] if 0 <= tick - r[0] < 600]
    gone = sum(n for _, n in past)
    room = rule.get("share", 0.12) * (sum(x["units"] for x in live if bank(x)) + gone) - gone
    order = lambda x: (bank(x), -x["units"], x["id"])
    if rule.get("recast"):                                   # the small groups first and the factories last: if something is not as counted on, it shows while little is gone
        order = lambda x: (bank(x), x["task"] in ("alloy", "parts"), x["units"], x["id"])
    for x in sorted((x for x in live if _role(x["a"].get("label"))[0] in rule["jobs"] and x["units"] > 1 and x["health"] > longevity.WRECK), key=order):
        if bank(x) and x["units"] > room:
            continue
        scrap = 0.71 * BLUEPRINTS[x["bp"]]["mass_t"] * x["health"] * x["units"]
        gives = 0.4 * scrap + made(metals + 0.6 * scrap) - made(metals)
        if bank(x) and gives < 1.2 * 0.51 * BLUEPRINTS[x["bp"]]["bom"]["structural_parts"] * x["health"] * x["units"]:
            continue
        lack = sum(full(y) for y in live if y["id"] != x["id"] and y["health"] > longevity.WRECK) - parts - made(metals)
        fits = _fits([x], store, _last_most(rule))
        recast = bool(rule.get("recast")) and mem.get("reserve_t") is not None and not bank(x) and _recast(x, live, stock, tick, until, new, mem["reserve_t"])
        if x["task"] in ("alloy", "parts") and _makers(live, x) < rule.get("keep", 400):
            continue                                         # somebody has to work the metals up
        if lack < 0.5 * gives and not recast and (fits or not rule.get("silos")):
            continue
        if not fits:                                         # its silos are built before the lack is there: once the last parts are spent, nothing could build them
            if rule.get("silos"):
                after = _store_after([x], store)
                mem["last_short"] = round(min(mem.get("last_short", math.inf), after[1] / _last_most(rule) - after[0]), 1)
                if lack >= 0.5 * gives and not bank(x) and (tight is None or after[1] / after[0] < tight[0]):
                    tight = after[1] / after[0], x, scrap
        else:
            mem.pop("last_short", None)
            if held:
                return None
            mem["last_scrap"] = [x["id"], tick]
            if bank(x):
                past.append([tick, x["units"]])
            if rule.get("recast") and any(y["task"] == "alloy" and y is not x and y["units"] > 1 for y in live) and min(stock.get("pgms", 0.0) / 0.15, stock.get("refined_rare", 0.0) / 0.2) * 1.2 > 0.6 * scrap + metals:
                mem["last_sili"] = [round(max(0.0, stock.get("silicon", 0.0)), 1), round(0.6 * scrap, 1),
                                    round(_holds(live, stock, x["id"], ("avionics",)) + 0.34 * BLUEPRINTS[x["bp"]]["bom"].get("avionics", 0.0) * x["health"] * x["units"], 1)]          # enough for nozzles: is that what they make?
            mem["last_due"] = [x["id"], round(scrap, 1), round(metals + _holds(live, stock, x["id"]), 1), tick]
            return x
    # Nothing fits and there are no parts for the silos either, nor metals to make them: one group may go all the same, if it leaves a little room. Its parts are the silos.
    if tight and not held and metals < 50.0 and parts < _held_for_silos({"last": rule}, mem) and tight[0] <= min(float(rule.get("stuck", 0.0)), STUCK_MOST):
        _, x, scrap = tight
        mem["last_scrap"], mem["last_due"] = [x["id"], tick], [x["id"], round(scrap, 1), round(metals + _holds(live, stock, x["id"]), 1), tick]
        return x
    return None


STUCK_MOST = 0.995        # under a full store, where the factories stand still


def _vent_start(refit):
    """The share of the room at which the valve opens at a dug out mine: later where the last scrap may fill the store further, for it would throw out refined rare earths."""
    return STUCK_MOST + 0.002 if ((refit or {}).get("last") or {}).get("stuck") else None


def _last_most(rule):
    """The share of the room a scrap for the last repairs may fill: SCRAP_MOST, or rule["most"], but always under the point where the valve opens."""
    return min(float(rule.get("most", SCRAP_MOST)), VENT_START - 0.001)


def _last_room(site, rule, live, stock, names, mem, tick):
    """Silos before the last repairs, where idle machines cannot be taken apart because the store is full: (orders, reason, wait).

    A silo of 14.3 t of parts holds 328 t, and a group of 200 idle refineries takes 13 kt of room with it but brings 2 to 3 kt of parts.
    `wait` keeps the parts at hand for the silos, as long as metals and silicon are there to make more or enough for one silo is in store."""
    short = mem.get("last_short") or 0.0
    if not rule.get("silos") or tick < rule["from"] or short <= 0.0:
        return [], "", False
    bom, holds = BLUEPRINTS["mn_silo_v1"]["bom"], BLUEPRINTS["mn_silo_v1"]["store"]
    fabs = sum(BLUEPRINTS[x["bp"]]["fabs"] * x["units"] for x in live)
    able = max(0, int(min(stock.get(c, 0.0) / q for c, q in bom.items()) + 1e-9))
    k = min(math.ceil(short / holds) + 1, able, build_cap(fabs, mem["cap_seen"]), 1000)
    if k <= 0:
        return [], "", min(stock.get("metals", 0.0), 4.0 * stock.get("silicon", 0.0)) > 50.0
    mem["last_short"] = round(short - k * holds, 1)          # counted again at the next look
    return _open_silos(site, live, names, mem, k, fabs), f"Build {k} silos, so that idle machines can be taken apart for the last repairs", True


def _held_for_silos(refit, mem):
    """Tonnes of parts no repair and no new machine may take: first come the silos that let the next idle machines go, whose parts mend many times what these would."""
    short = (mem.get("last_short") or 0.0) if (refit or {}).get("last") else 0.0
    return (math.ceil(short / BLUEPRINTS["mn_silo_v1"]["store"]) + 1) * BLUEPRINTS["mn_silo_v1"]["bom"]["structural_parts"] if short > 0.0 else 0.0


def _open_silos(site, live, names, mem, k, fabs):
    """The orders for k more silos: first the assemblies there are, then new ones."""
    acts, unit_cap = [], min(mem["unit_cap"], site.get("night_units", NIGHT_UNITS))
    mem["asked_fabs"], n = fabs, k
    for x in live:
        add = min(n, unit_cap - x["units"]) if x["task"] == "silo" else 0
        if add > 0:
            acts.append({"kind": "expand_facility", "assembly_id": x["id"], "add_units": add, "use_local_fabrication": True})
            n -= add
    for _ in range(min(math.ceil(n / unit_cap), MAX_OPEN, max(0, MAX_SITE - len(names)))):
        label = _free("silo", "f", names)
        acts.append({"kind": "build_assembly", "blueprint_id": "mn_silo_v1", "node_id": site["node"], "use_local_fabrication": True, "label": label})
        acts += _start(label, "silo")
    return acts


def _store(live, inventory, mem, dump=False, start=None):
    """(room, used) of the site's common store in tonnes, and the one machine that keeps it from filling up.

    The room is 32 t and what every machine there adds, so scrapping machines shrinks it. ast_s_0026, tick 156416: 894 kt lay in
    room for 707 kt after half its banks were scrapped, and every factory stood still over 52 kt of metals the banks needed."""
    room = 32.0 + sum(BLUEPRINTS[x["bp"]]["store"] * x["units"] for x in live)
    used = sum(max(0.0, float(q or 0.0)) for q in inventory.values())
    keep = next((x for x in live if x["id"] == mem.get("vent") and x["health"] > 0.1), None)
    dug_out = "pgms" in (mem.get("gone") or ())              # nothing more comes in, and the controller would throw out good avionics down to 0.85 of the room
    if keep and dug_out and used < VENT_REST * room:
        keep = None
    elif keep is None and used > ((start or VENT_START) if dug_out else 0.8) * room:
        idle = sorted((x for x in live if _role(x["a"].get("label"))[0] in DRILLS and x["units"] == 1 and x["health"] > 0.1), key=lambda x: (x["task"] == "pgm", x["id"]))
        keep = idle[0] if idle else None
    mem["vent"] = keep["id"] if keep else None
    if keep:
        keep["task"] = "dump" if dump else "vent"
        said = keep["a"].get("site_autonomy_mem") or {}
        if said.get("cap"):                                  # what the site itself says, a few ticks old
            if abs(said["cap"] / room - 1.0) > 0.1:
                mem["alarms"].append("the store has not the room that was counted")
            room = min(room, float(said["cap"]))
    if used > room:
        mem["alarms"].append("the store is full: factories and drills stand still")
    return room, used


def _silos_ahead(view, live, stock, grown):
    """How many silos the platinum metals still in the ground want: once the mine is `grown` and would build banks, or once the
    metals left are only just enough for them; 0 before.

    They count in the company's value as they lie in the store, but only what finds room there is dug. A silo of 14.3 t of parts
    holds 328 t of them. So the last parts of a mine become silos, and all before that become the machines that dig and build."""
    left = view.get("left") or {}
    if not left.get("pgms"):
        return 0
    room = 32.0 + sum(BLUEPRINTS[x["bp"]]["store"] * x["units"] for x in live)
    used = sum(max(0.0, float(q or 0.0)) for c, q in (view.get("inventory") or {}).items() if c not in ("metals", "structural_parts"))
    silo = BLUEPRINTS["mn_silo_v1"]
    want = math.ceil((used + float(left["pgms"]) - 0.88 * room) / (0.88 * silo["store"]))          # the drills stop at 0.92 of the room
    ahead = stock.get("structural_parts", 0.0) + 1.04 * (stock.get("metals", 0.0) + float(left.get("metals") or 0.0))
    return want if want > 0 and (grown or want * silo["bom"]["structural_parts"] >= 0.9 * ahead) else 0


VENT_START, VENT_REST = 0.985, 0.97    # shares of the room at which the machine that throws out surplus starts and rests, once all ores are gone
SCRAP_MOST = 0.98          # of the room that is left: fuller than this no scrapping may make the store, or the valve would open for it
SILO_FULL, SILO_GOAL = 0.99, 0.97      # act above the first share of the room, build for the second
SURPLUS = {"thorium_isotopes": 0.0, "regolith": 0.0, "lox": 0.0, "silicon": 5000.0, "refined_rare": 14000.0, "avionics": 5000.0}      # what flight_sw/valve_v1.py may throw out, down to this


def _spill(stock):
    """Tonnes flight_sw/valve_v1.py may still throw out of an overfull store, platinum metals apart: the surplus, and what no factory can use."""
    get = lambda c: stock.get(c, 0.0)
    over = {c: get(c) - keep for c, keep in SURPLUS.items()}
    metals, refined = get("metals"), get("refined_rare")
    if get("pgms") < 0.125 * metals:                         # no nozzles without them: silicon and metals make plain parts
        return {c: t for c, t in over.items() if t > 0.5}
    over["silicon"] = get("silicon")
    over["refined_rare"] = max(over["refined_rare"], refined - metals / 6.0)
    over["metals"] = metals - 6.0 * (refined + 0.3 * get("rare_earths"))
    return {c: t for c, t in over.items() if t > 0.5}


def _store_after(rows, store):
    """(room, used) of the store once these machines are scrapped."""
    if not store:
        return store
    room, used = store
    for x in rows:
        b, wreck = BLUEPRINTS[x["bp"]], x["health"] <= 0.05
        room -= 0.0 if wreck else b["store"] * x["units"]
        used += (0.35 if wreck else 0.71 * x["health"]) * b["mass_t"] * x["units"]
    return room, used


def _fits(rows, store, most=None):
    """Those of these machines that may be scrapped, in this order, with the store still under its limit afterwards.

    Scrapping takes the room of a machine and brings its metal: five groups of wrecked banks closed the store of ast_s_0026 that
    way (ticks 157402-157502). A wreck's room is not in the count of _store, so for it only the metal counts."""
    if not store:
        return list(rows)
    out = []
    for x in rows:
        room, used = _store_after([x], store)
        if used <= (most or SCRAP_MOST) * room:
            store = room, used
            out.append(x)
    return out


def _silos(site, refit, live, stock, names, store, mem, tick):
    """Room for a full store: silos from the parts at hand, and from machines taken apart when these are too few.

    Everything the mine can spare is thrown out first (flight_sw/valve_v1.py). What is left is worth more than the banks: a silo
    of 14.3 t of parts holds 328 t of platinum metals. Idle factories go first: one gives 66 t of room, a worn bank 29, and a few
    hundred of them turn all the metals into parts in a hundred ticks. refit["silos"] says how many stay. Banks follow, the
    healthiest first, and count against the share of _recycle, but only where refit["silo_banks"] says so: a bank below 0.62
    repairs itself from the store (flight_sw/miner_v4.py) and eats those parts first (ast_s_0026, ticks 156843-157006). The first assembly goes alone: only if its parts arrive in the
    full store do others follow."""
    room, used = store
    s = mem["silos"] = dict(mem.get("silos") or {})
    t = s.get("test")
    if t and "ok" not in s and tick >= t["tick"] + 2:
        s["ok"] = stock.get("structural_parts", 0.0) >= t["parts"] + 0.6 * t["due"]
        if not s["ok"]:
            mem["alarms"].append(f"scrap in a full store gave {stock.get('structural_parts', 0.0) - t['parts']:.0f} t of parts, not {t['due']:.0f} t: no more is scrapped for silos")
    if used <= SILO_FULL * room or any(t > 0.002 * room for t in _spill(stock).values()):
        return [], ""
    bom, holds = BLUEPRINTS["mn_silo_v1"]["bom"], BLUEPRINTS["mn_silo_v1"]["store"]
    lack, over = used - SILO_GOAL * room, used - (SILO_FULL - 0.005) * room       # just under the brim the factories run again and make the rest
    fabs = sum(BLUEPRINTS[x["bp"]]["fabs"] * x["units"] for x in live)
    able = max(0, int(min(stock.get(c, 0.0) / q for c, q in bom.items()) + 1e-9))
    k = min(math.ceil(lack / (holds + bom["structural_parts"])), able, build_cap(fabs, mem["cap_seen"]), 1000)
    acts, said = [], []
    if k > 0:
        lack -= k * (holds + bom["structural_parts"])
        over -= k * holds
        acts += _open_silos(site, live, names, mem, k, fabs)
        said.append(f"build {k} silos")
    elif over > 0.0 and s.get("ok") is not False and not (t and "ok" not in s):
        banks = sorted((x for x in live if x["task"] == "bank" and x["a"].get("health") is not None), key=lambda x: (-x["health"], x["id"]))
        past = [r for r in mem.get("recycled") or [] if 0 <= tick - r[0] < 600]
        left = (refit.get("recycle") or {}).get("share", 0.0) * (sum(x["units"] for x in banks) + sum(n for _, n in past)) - sum(n for _, n in past)
        out, due, spare = [], 0.0, sum(x["units"] for x in live if x["task"] == "alloy") - int(refit["silos"])
        shops = sorted((x for x in live if x["task"] in ("avionics", "alloy") and x["units"] > 1), key=lambda x: (x["task"] == "alloy", x["health"], x["id"]))
        for x in shops + (banks if refit.get("silo_banks") else []):
            if over <= 0.0 or len(out) >= (4 if s.get("ok") else 1):
                break
            if x["units"] < 2 or x["task"] != "avionics" and x["units"] > (left if x["task"] == "bank" else spare):
                continue
            parts, metals = (0.71 * BLUEPRINTS[x["bp"]]["mass_t"] * f * x["health"] * x["units"] for f in (0.4, 0.6))       # receipts of 24 December
            gain = parts / bom["structural_parts"] * holds - metals - BLUEPRINTS[x["bp"]]["store"] * x["units"]
            if gain <= 0.0:                                  # too worn to give more room than it takes away
                continue
            over -= gain
            if x["task"] == "bank":
                left -= x["units"]
            elif x["task"] == "alloy":                       # these make avionics too, so the others are not needed
                spare -= x["units"]
            due += parts
            out.append(x)
        if out:
            if "ok" not in s:
                s["test"] = {"tick": tick, "parts": round(stock.get("structural_parts", 0.0), 1), "due": round(due, 1)}
            took = sum(x["units"] for x in out if x["task"] == "bank")
            mem["recycled"] = [*past, *([[tick, took]] if took else [])]
            acts = [{"kind": "scrap_assembly", "assembly_id": x["id"]} for x in out]
            said.append(f"scrap {len(out)} assemblies for silos")
    return acts, f"Room for a full store ({used:.0f} of {room:.0f} t): " + ", ".join(said)


SHOP_FLUX = 1.4           # in more sunlight than this the factories stand still from heat, whatever their health (ast_s_0026, ticks 157335-157402)
SHOP_METALS = 10_000.0    # tonnes still to be worked up that make it worth while to mend the factories before the banks


NEW_SHOPS = {"blueprint": "mn_factory_v2", "units": 200}
MOST_SHOPS = 100          # machines a look


def _shops(site, refit, live, stock, names, store, mem, flux, steady):
    """The factories of a worn mine come before its banks: (orders, reason, wait); `wait` saves the parts at hand for them.

    A worn factory makes less: ast_s_0026 with factories at 0.70 made 0.58 batches per machine and tick where 1.5 were measured at
    ast_m_0119 with new ones in the same sunlight. Wear takes so much health per tick from good and bad banks alike, so banks lose
    nothing by waiting.

    First comes one more group of a design with two radiators, NEW_SHOPS, or refit["shops"], or none with {}: in the same sunlight
    a tonne of parts in it makes several times what it does in a repair. It is bought a few machines at a look, and only
    in constant light, where fewer good machines than that stand, and while the metals left are five times what it costs."""
    if flux is None or flux > SHOP_FLUX or not store or store[1] > SILO_FULL * store[0]:
        return [], "", False
    if stock.get("metals", 0.0) < SHOP_METALS or stock.get("refined_rare", 0.0) < SHOP_METALS / 6.0:
        return [], "", False
    acts, parts, thin = [], stock.get("structural_parts", 0.0), stock.get("avionics", 0.0)
    rule = refit.get("shops", NEW_SHOPS)
    bp = rule.get("blueprint")
    if bp in BLUEPRINTS and BLUEPRINTS[bp]["fabs"] and steady and night_ok(bp, 0):
        bom, group = BLUEPRINTS[bp]["bom"], [x for x in live if x["task"] == "alloy" and x["bp"] == bp]
        lack = int(rule.get("units", 0)) - sum(x["units"] for x in group)
        if sum(x["units"] * x["health"] for x in live if x["task"] == "alloy" and x["bp"] != bp) >= rule.get("units", 0):
            lack = 0                                         # there are enough good ones
        # banks below 0.62 repair themselves and may take part of the parts before the order runs; one that is short is refused whole
        k = min(lack, int(min(0.6 * parts / bom["structural_parts"], thin / bom["avionics"]) + 1e-9), MOST_SHOPS)
        if lack > 0 and thin >= bom["avionics"] and stock["metals"] > 5.0 * lack * bom["structural_parts"]:
            if k <= 0:
                return [], "", True
            mem["asked_fabs"] = sum(BLUEPRINTS[x["bp"]]["fabs"] * x["units"] for x in live)
            k = min(k, build_cap(mem["asked_fabs"], mem["cap_seen"]))
            unit_cap = min(mem["unit_cap"], site.get("night_units", NIGHT_UNITS))
            home = next((x for x in group if x["units"] < unit_cap), None)
            if home and k > 0:
                k = min(k, unit_cap - home["units"])
                return [{"kind": "expand_facility", "assembly_id": home["id"], "add_units": k, "use_local_fabrication": True}], f"Add {k} factories with more radiators before the banks", True
            if k > 0 and len(names) < MAX_SITE:              # one machine first; it grows on the next looks
                label = _free("alloy", "f", names)
                return [{"kind": "build_assembly", "blueprint_id": bp, "node_id": site["node"], "use_local_fabrication": True, "label": label}, *_start(label, "alloy")], "Open a group of factories with more radiators", True
    shops = [x for x in live if x["task"] == "alloy" and x["a"].get("health") is not None]
    for x in sorted((x for x in shops if x["health"] <= FRESH_BANK and x["units"] > 1), key=lambda x: (-x["units"], -x["health"], x["id"])):
        gain, bom = min(0.25, 1.0 - x["health"]) * x["units"], BLUEPRINTS[x["bp"]]["bom"]
        need, avi = 0.51 * bom["structural_parts"] * gain, 0.41 * bom["avionics"] * gain
        if avi > thin or need > 0.25 * 1.25 / 1.2 * stock["metals"]:
            continue
        if need > parts:
            return acts, "Mend the factories first", True
        parts, thin = parts - need, thin - avi
        acts.append({"kind": "repair_assembly", "assembly_id": x["id"]})
    if acts:
        return acts, f"Mend {len(acts)} factories before the banks", True
    return [], "", False


def _laid_up(refit, view, tick):
    """"apart" from refit["lay_up"]["from"] on, "rebuild" from its "until" on, None before, without the rule, or where there are nights."""
    rule, light = (refit or {}).get("lay_up"), view.get("light") or {}
    if not rule or tick < rule["from"] or not light.get("flux") or light.get("change") is not None:
        return None
    return "rebuild" if tick >= rule["until"] else "apart"


LAY_STEP = 4              # groups a look, unless the rule says "step"
RAW = ("regolith", "rare_earths", "thorium_isotopes", "water_ice")


def _stock_lost(laid, live, stock):
    """What the store lost since the lay-up began that nobody here used, as text; "" if nothing. `laid`: {"stock", "due"}, both since the start.

    Counted from the start and not from look to look, so that a slow leak adds up. Platinum metals and metals go into recipes only together
    with refined rare earths or silicon, so the fall of those says how much may be missing. Scrap that never arrived counts as lost metal."""
    was, now = laid["stock"], lambda c: float(stock.get(c) or 0.0)
    fell = lambda c: max(0.0, was.get(c, 0.0) - now(c))
    slack = lambda t: max(5.0, 1e-4 * t)
    used = {"pgms": 0.75 * fell("refined_rare"), "metals": 6.0 * fell("refined_rare") + 1.4 / 0.3 * fell("silicon")}       # nozzles 0.15 : 0.2 : 1.2, parts 1.4 : 0.3
    due = {"metals": 0.9 * laid["due"]}                      # the yield is known to a few percent
    stacks = any(x["task"] in ("smelt", "refine", "strip") and (x["a"].get("policy") or {}).get("duty_cycle") for x in live)
    out = []
    for c in ("pgms", "metals", *(() if stacks else RAW)):
        gone = was.get(c, 0.0) + due.get(c, 0.0) - used.get(c, 0.0) - now(c)
        if gone > slack(was.get(c, 0.0) + laid["due"] * (c == "metals")):
            out.append(f"{gone:.0f} t of {c}")
    return ", ".join(out)


def _lay_watch(rule, live, stock, mem, tick):
    """(may more banks be taken apart now, the record). One step at a time: the next only when the last is out of the telemetry and nothing is missing.

    Once something is missing it stops for good; another "from" in the rule starts a new record."""
    laid = mem.get("laid")
    if not laid or laid["from"] != rule["from"]:
        laid = {"from": rule["from"], "stock": {c: float(stock.get(c) or 0.0) for c in ("pgms", "metals", "silicon", "refined_rare", *RAW)}, "due": 0.0, "open": {}, "sent": tick}
    laid = mem["laid"] = dict(laid, open=dict(laid["open"]))
    there = {x["id"] for x in live}
    waits = [i for i in laid["open"] if i in there]
    if not waits or tick >= laid["sent"] + 20:               # what still stands after that was refused, and brings nothing
        laid["due"] += sum(t for i, t in laid["open"].items() if i not in there)
        laid["open"] = {}
    if not laid.get("stop") and not laid["open"] and tick >= laid["sent"] + 2:
        lost = _stock_lost(laid, live, stock)
        laid["bad"] = laid.get("bad", 0) + 1 if lost else 0
        if laid["bad"] >= 2:                                 # one odd reading holds the next step back, two in a row end it
            laid["stop"] = f"the store lost {lost} by tick {tick}: no more banks are taken apart"
    if laid.get("stop"):
        mem["alarms"].append(laid["stop"])
    return not laid.get("stop") and not laid.get("bad") and not laid["open"] and (tick >= laid["sent"] + 2 or not laid["due"]), laid


def _lay_up(site, refit, live, wrecks, stock, names, mem, tick, rebuild):
    """A dug out mine on a hot orbit spends the passes near the Sun as parts in the store, which do not wear, and is built again at the end.

    refit["lay_up"] = {"from": tick, "until": tick, "share": 0.12}: `share` of the banks may be taken apart in 600 ticks, 0.12 unless it
    says more. Scrap arrived in an overfull store, stock over the brim stayed and building from it worked (ast_s_0026, 156843-157010, up to
    138%). What is over the brim is not thrown out in this time: _store is not asked. That it stays at several times the limit was never
    seen, so "step" groups go at a look (LAY_STEP), and _lay_watch ends it when stock is missing. "silos": 0.3 keeps
    the silos above being wrecks; without it they wear out."""
    rule = refit["lay_up"]
    banks = [x for x in live if x["task"] == "bank"]
    if not rebuild:
        if not any(x["task"] in ("alloy", "parts", "avionics") and x["health"] > 0.3 for x in live):
            mem["alarms"].append("no factory would be left to build the banks again: nothing is taken apart")
            return [], ""
        go, laid = _lay_watch(rule, live, stock, mem, tick)
        past = [r for r in mem.get("recycled") or [] if 0 <= tick - r[0] < 600]
        gone, out = sum(n for _, n in past), []
        room = rule.get("share", 0.12) * (sum(x["units"] for x in banks) + gone) - gone
        for x in sorted(banks, key=lambda x: (-x["health"], x["id"])):
            if go and x["units"] <= room and len(out) < min(60, rule.get("step", LAY_STEP)):
                out.append(x)
                room -= x["units"]
        mem["recycled"] = [*past, *([[tick, sum(x["units"] for x in out)]] if out else [])]
        if go and not banks:                                        # one group of factories is enough to build with; each more costs repairs, and those cost avionics
            out = sorted((x for x in live if x["task"] == "alloy" and x["units"] > 1), key=lambda x: (-x["health"], x["id"]))[1:]
        if not out:                                          # what is kept has to build the banks again: without repairs it is down to 0.06 after six passes
            low = rule.get("silos", 0.0)                     # silos under this health are mended too: nobody has seen what an overfull store does once they are wrecks
            mend = _repairs([x for x in live if x["task"] not in ("bank", "silo") or x["task"] == "silo" and x["health"] < low], dict(stock))
            return mend, f"Mend {len(mend)} assemblies that will build the banks again"
        for x in out:                                        # a wreck gives 0.35 of its mass, all metal
            h, m = x["health"], BLUEPRINTS[x["bp"]]["mass_t"] * x["units"]
            laid["open"][x["id"]] = round((0.35 if h <= 0.05 else 0.71 * 0.6 * h) * m, 1)
        laid["sent"] = tick
        return [{"kind": "scrap_assembly", "assembly_id": x["id"]} for x in out], f"Take {len(out)} assemblies apart before the heat"
    acts = [{"kind": "scrap_assembly", "assembly_id": i} for i in wrecks[:60]]
    bp = rule.get("blueprint", "mn_bank_sun_v1")
    bom, fabs = BLUEPRINTS[bp]["bom"], sum(BLUEPRINTS[x["bp"]]["fabs"] * x["units"] for x in live)
    n = k = max(0, min(int(min(stock.get(c, 0.0) / q for c, q in bom.items()) + 1e-9), build_cap(fabs, mem["cap_seen"])))
    mem["asked_fabs"], unit_cap = fabs, min(mem["unit_cap"], site.get("night_units", NIGHT_UNITS))
    for x in banks:
        add = min(n, unit_cap - x["units"]) if x["bp"] == bp else 0
        if add > 0:
            acts.append({"kind": "expand_facility", "assembly_id": x["id"], "add_units": add, "use_local_fabrication": True})
            n -= add
    for _ in range(min(math.ceil(n / unit_cap), MAX_OPEN, max(0, MAX_SITE - len(names)))):
        label = _free("bank", "f", names)
        acts.append({"kind": "build_assembly", "blueprint_id": bp, "node_id": site["node"], "use_local_fabrication": True, "label": label})
        acts += _start(label, "bank")
    return acts[:MAX_ACTIONS], f"Build up to {k} banks again from the store"


def refit_margin(refusals, tick, sent):
    """Allow one short replenishment window for stock consumed before execution."""
    if sent is None or not 0 <= tick - sent < 20:
        return 0.0
    gaps = [float(m[1]) - float(m[2]) for text in refusals or ()
            if (m := PARTS_SHORT.search(str(text)))]
    return round(max([0.0, *gaps]), 2)


def _refit(refit, live, wrecks, stock, mem, flux=None, tick=0, store=None, until=None, bank="mn_bank_sun_v1"):
    """The last phase of a worn mine that has no ore left: wrecks and some machines become metal, and that repairs the banks.

    A repair gives four times the value per tonne of parts that a new machine does. site["refit"] = {"groups": {task: how many
    assemblies of that job may be scrapped in all}}, the job being the one in the label. Without groups only wrecks go.
    "groups_from": tick keeps them waiting until then: a mine that has just landed never takes its own drills apart.
    "recycle": {"cool": flux, "share": 0.12} does it again after every hot pass, see _recycle."""
    acts, said = [{"kind": "scrap_assembly", "assembly_id": i} for i in wrecks[:60]], []
    if acts:
        said.append(f"scrap {len(acts)} wrecks")
    done = dict(mem.get("scrapped") or {})
    for job, most in (refit.get("groups") or {}).items() if tick >= refit.get("groups_from", 0) else ():
        if job in DRILLS and "pgms" not in (mem.get("gone") or ()):        # they still dig what has a value of its own
            continue
        mine = sorted((x for x in live if _role(x["a"].get("label"))[0] == job and x["units"] > 1), key=lambda x: (x["health"], x["id"]))
        picked = _fits(mine[:max(0, min(60, int(most) - done.get(job, 0)))], store)
        if picked:
            acts += [{"kind": "scrap_assembly", "assembly_id": x["id"]} for x in picked]
            store = _store_after(picked, store)              # the next job and the banks share what room is left
            done[job] = done.get(job, 0) + len(picked)
            said.append(f"scrap {len(picked)} {job}")
            gone = {x["id"] for x in picked}
            live = [x for x in live if x["id"] not in gone]
    mem["scrapped"] = done
    spare = _last_scrap(refit["last"], live, stock, mem, tick, store, until, bank) if refit.get("last") else None
    if spare:
        acts.append({"kind": "scrap_assembly", "assembly_id": spare["id"]})
        said.append(f"scrap {spare['units']} idle machines ({spare['task']}) for the last repairs")
        live = [x for x in live if x["id"] != spare["id"]]
        if refit["last"].get("recast"):                      # nothing is spent at this look, so that the next one sees what the scrap brought
            return acts[:MAX_ACTIONS], "Refit the worn mine: " + ", ".join(said)
    picked = _recycle(refit["recycle"], live, stock, mem, flux, tick, store) if refit.get("recycle") else []
    if picked:
        acts += [{"kind": "scrap_assembly", "assembly_id": x["id"]} for x in picked]
        said.append(f"scrap {len(picked)} banks to repair the rest after the heat")
        live = [x for x in live if x["id"] not in {y["id"] for y in picked}]
    # Apply only to repair spending. A temporary buffer must never trigger scrap.
    margin = mem.get("refit_margin_t", 0.0) + _held_for_silos(refit, mem)
    fixed = 0
    for x in sorted((x for x in live if x["task"] in ("bank", "silo")), key=lambda x: -x["health"]):
        gain, bom = min(0.25, 1.0 - x["health"]) * x["units"], BLUEPRINTS[x["bp"]]["bom"]
        need = 0.51 * bom["structural_parts"] * gain
        thin = 0.41 * bom["avionics"] * gain if x["health"] < longevity.THIN else 0.0       # receipts: 332.5 t and 36.6 t for 25% of 200 banks at 58%; from 66% on parts alone
        if x["health"] > FRESH_BANK or len(acts) >= MAX_ACTIONS or need + margin > stock.get("structural_parts", 0.0) or thin > stock.get("avionics", 0.0):
            continue
        stock["structural_parts"] -= need
        stock["avionics"] = stock.get("avionics", 0.0) - thin
        acts.append({"kind": "repair_assembly", "assembly_id": x["id"]})
        fixed += 1
    if fixed:
        said.append(f"repair {fixed} banks")
    return acts[:MAX_ACTIONS], "Refit the worn mine: " + ", ".join(said)


def _shelter(rule, live, kits, flux, mem, tick):
    """Machines of a finished mine wait out the hot part of the orbit as stowed kits: site["shelter"] = {"hot": flux to pack above,
    "cool": flux to unpack below, "all": true once more than the trial is wanted}. Returns (orders, reason, wait); `wait` keeps every other order for the site back.

    Seen in orbit: single stations come back from a kit as they were and score about the same inside. For an assembly of many units
    nobody has seen it, so the smallest one goes first: packed, unpacked, and only if units and health are back, the others follow."""
    s = mem["shelter"] = dict(mem.get("shelter") or {})
    if s.get("in") and flux is not None and flux < rule["cool"]:
        s["in"] = False                                      # from here _wake unpacks the kits, a few at each look
    hot = flux is not None and flux > rule["hot"]
    if s.get("proof") == "no" or not (hot or s.get("in") or s.get("test") and not s.get("proof")):
        return [], "", False
    if s.get("proof") != "ok":
        t = s.get("test")
        if not t:
            many = sorted((x for x in live if x["units"] > 1 and x["health"] > 0.5), key=lambda x: (x["units"], x["id"]))
            if not many:
                return [], "", False
            x = many[0]
            s["test"] = {"label": x["a"].get("label"), "units": x["units"], "health": round(x["health"], 4), "tick": tick}
            return [{"kind": "repack_assembly", "assembly_id": x["id"]}], f"Pack {x['a'].get('label')} (x{x['units']}) into a kit and out again, to see that nothing is lost", True
        t = s["test"] = dict(t)
        me, kit = next((x for x in live if x["a"].get("label") == t["label"]), None), next((k for k in kits if k.get("label") == t["label"]), None)
        if kit and not t.get("out"):
            if tick < t["tick"] + rule.get("hold", 0):       # stowed through the heat, which is what the kit has to survive
                return [], "", True
            t.update(out=tick, tick=tick)
            return ([{"kind": "deploy_kit", "kit_id": kit.get("kit_id") or kit.get("id") or t["label"], "label": t["label"]}] + _start(t["label"], _role(t["label"])[0]),
                    f"Unpack {t['label']} again", True)
        if me and t.get("out"):
            same = me["units"] == t["units"] and me["health"] >= t["health"] - 0.02
            s["proof"], t["back"] = "ok" if same else "no", [me["units"], round(me["health"], 4)]
        elif tick > t["tick"] + 15:
            s["proof"] = "no"
        else:
            return [], "", True
        if s["proof"] == "no":
            mem["alarms"].append(f"packing test failed at tick {tick}: {t}")
            return [], "", False
    if not rule.get("all"):                                  # the trial alone
        return [], "", False
    tried = s["tried"] = dict(s.get("tried") or {}) if s.get("in") else {}
    if not s.get("in"):
        s.update({"in": True, "since": tick, "units": sum(x["units"] for x in live), "health": round(sum(x["units"] * x["health"] for x in live) / max(1, sum(x["units"] for x in live)), 4)})
    todo = sorted((x for x in live if x["health"] > 0.1 and tried.get(x["id"], 0) < 3), key=lambda x: (-x["units"] * x["health"], x["id"]))[:max(0, min(MAX_ACTIONS, MAX_KITS - len(kits)))]
    for x in todo:
        tried[x["id"]] = tried.get(x["id"], 0) + 1
    return [{"kind": "repack_assembly", "assembly_id": x["id"]} for x in todo], f"Pack {len(todo)} assemblies into kits until the site is cool", True


def _merge(site, live, mem, tick):
    """One trial at a time from site["join"], [{"task", "units"}]: assemblies of one kind joined into one of `units`.

    Only at a mine that has stopped growing. Each trial is asked for once, 12 ticks apart, and the list ends at a
    joined assembly that has lost 2% more health than the rest of its kind since."""
    done = mem.get("joined") or []
    trials = site.get("join") or []
    if not mem.get("spent") or len(done) >= len(trials) or (done and tick < done[-1]["tick"] + 12):
        return []
    by_id = {x["id"]: x for x in live}
    for j in done:
        rest = [x["health"] for x in live if x["task"] == j["task"] and x["id"] != j["id"]]
        if j["id"] not in by_id or rest and by_id[j["id"]]["health"] < min(j["health"], sum(rest) / len(rest)) - 0.02:
            return []
    task, units = trials[len(done)]["task"], int(trials[len(done)]["units"])
    used = {j["id"] for j in done}
    kinds = {}
    for x in sorted(live, key=lambda x: (-x["health"], x["id"])):
        if x["task"] == task and x["id"] not in used and x["a"].get("stages_expended") in (0, None):
            kinds.setdefault(x["bp"], []).append(x)
    for group in kinds.values():
        size = max(x["units"] for x in group)
        same = [x for x in group if x["units"] == size]
        n = units // size
        if n >= 2 and len(same) >= n:
            mem["joined"] = [*done, {"task": task, "units": n * size, "tick": tick, "id": same[0]["id"], "health": round(min(x["health"] for x in same[:n]), 4)}]
            return [{"kind": "consolidate_assemblies", "primary_assembly_id": same[0]["id"], "secondary_assembly_ids": [x["id"] for x in same[1:n]]}]
    return []


PACK_WAIT, PACK_SEEN, PACK_JOINS, PACK_GAP, PACK_WORN = 40, 30, 3, 4, 0.002       # ticks a trial is watched, ticks by which a join must show, joins a look, ticks between looks, health a joined one may lose beyond the rest


def _pack(rule, live, mem, tick, lead=None, wait=False):
    """All banks of a dug out mine into few large assemblies, because the company may hold only so many: site["pack"] = {"sizes": [500, 2000]}.

    The server keeps units, cost, charge and the mean health in a join. For every size one join comes first; the others follow once it has shown
    and has worn like the rest for PACK_WAIT ticks. A join that does not show, or one that wears faster, ends the packing for good. Banks on
    another controller, such as the one bank_rest compares with, are never mixed. With rule["after"] the mine begins only when the one named there
    has passed the same sizes: `lead` is the state of that mine. `wait`: a ship is about to leave, so no order goes out, but the watch goes on.
    State in mem["pack"], which the ledger keeps: an end stays an end after a restart."""
    st = dict(mem.get("pack") or {})
    if st.get("stopped") or rule.get("after") and ((lead or {}).get("stopped") or not set(rule["sizes"]) <= set((lead or {}).get("passed") or ())):
        return [], ""
    banks = {x["id"]: x for x in live if x["task"] == "bank" and x["a"].get("stages_expended") in (0, None)}
    stop = lambda why: (mem.update(pack=dict(st, stopped=why)), mem.setdefault("alarms", []).append(f"packing ends: {why}"), ([], ""))[-1]
    if st.get("sent"):                                       # what the last orders did is read from the machines
        lost = [i for i, _ in st["sent"] if i not in banks]
        late = [i for i, n in st["sent"] if i in banks and banks[i]["units"] < n]
        more = [i for i, n in st["sent"] if i in banks and banks[i]["units"] > n]
        if lost:
            return stop(f"{lost[0]} is gone after a join")
        if more:
            return stop(f"{more[0]} holds more machines than were joined")
        if late:
            return stop(f"{late[0]} did not grow") if tick >= st["tick"] + PACK_SEEN else ([], "")
        st.pop("sent")
        mem["pack"] = st
    passed = list(st.get("passed") or [])
    size = next((int(n) for n in rule["sizes"] if n not in passed), None)
    trial = st.get("trial")
    if trial:
        x = banks.get(trial["id"])
        if not x:
            return stop(f"{trial['id']} is gone after a join")
        if tick < trial["tick"] + PACK_WAIT:
            return [], ""
        rest = [h - banks[i]["health"] for i, h in trial["rest"].items() if i in banks and banks[i]["health"] <= h]      # a repaired one says nothing about wear
        if not rest:
            others = {i: b["health"] for i, b in banks.items() if i != x["id"]}
            if not others:
                return stop("nothing is left to compare with")
            mem["pack"] = dict(st, trial=dict(trial, tick=tick, health=x["health"], rest=others))
            return [], ""
        if trial["health"] - x["health"] > sum(rest) / len(rest) + PACK_WORN:
            return stop(f"{trial['id']} wore faster than the rest")
        st.pop("trial")
        st["passed"] = passed = [*passed, trial["size"]]
        mem["pack"] = st
        size = next((int(n) for n in rule["sizes"] if n not in passed), None)
    if wait or tick < st.get("tick", -99) + PACK_GAP:
        return [], ""
    joins = _joins(banks.values(), max(passed), PACK_JOINS) if passed else []
    if not joins and size:                                   # everything fits the size that passed: try the next one, once
        joins = _joins(banks.values(), size, 1)
        kept = [x for x in banks.values() if not joins or x["id"] not in {y["id"] for y in joins[0]}]
        if joins and not kept:
            joins = []                                       # nothing would be left to compare with
        if joins:
            group, units = joins[0], sum(x["units"] for x in joins[0])
            st["trial"] = {"id": group[0]["id"], "size": size, "tick": tick, "health": sum(x["health"] * x["units"] for x in group) / units,
                           "rest": {x["id"]: x["health"] for x in kept}}
    if not joins:
        return [], ""
    mem["pack"] = dict(st, tick=tick, sent=[(g[0]["id"], sum(x["units"] for x in g)) for g in joins])
    return ([{"kind": "consolidate_assemblies", "primary_assembly_id": g[0]["id"], "secondary_assembly_ids": [x["id"] for x in g[1:]]} for g in joins],
            f"Join {sum(map(len, joins))} assemblies of banks into {len(joins)} of up to {max(sum(x['units'] for x in g) for g in joins)}: the company may hold only so many")


def _joins(banks, size, most):
    """Up to `most` groups of like banks, each of at least two and at most `size` units. Health decides the order, so that like joins like."""
    kinds, out = {}, []
    for x in sorted(banks, key=lambda x: (-x["health"], x["id"])):
        kinds.setdefault((x["bp"], x["a"].get("site_autonomy_program_id")), []).append(x)
    for rows in kinds.values():
        group, units = [], 0
        for x in [*(x for x in rows if 2 * x["units"] <= size), None]:
            if x is not None and units + x["units"] <= size and len(group) < 100:
                group, units = [*group, x], units + x["units"]
                continue
            if len(group) > 1:
                out.append(group)
            group, units = ([x], x["units"]) if x is not None else ([], 0)
        if len(out) >= most:
            break
    return out[:most]


def _modules(live):
    have = {t: 0.0 for t in (*TASKS, *DIRECT, "alloy")}
    for x in live:
        if x["task"] in have:
            have[x["task"]] += BLUEPRINTS[x["bp"]]["size"] * x["units"]
    return have


def _trim(site, live, stock, mem, tick):
    """Slow correction of the two dig rates, because the law from grade to tonnes is not published.

    Ore piling up beyond ten ticks of use means the ground gives more than assumed. Ore at zero means little by
    itself; when the next stock down the line is empty too, the ground gives less."""
    trim = {"ore": 1.0, "rare": 1.0, "metal": 1.0, "sili": 1.0, "pgm": 1.0, **(mem.get("trim") or {})}
    dt = min(6, max(0, tick - mem.get("trim_tick", tick)))
    mem["trim_tick"] = tick
    have = _modules(live)
    short = {"ore": stock.get("metals", 0.0) < 1.4 * have["parts"],
             "rare": stock.get("refined_rare", 0.0) < 0.35 * have["avionics"] and stock.get("avionics", 0.0) < 0.04 * stock.get("structural_parts", 0.0)}
    short["metal"], short["sili"] = short["ore"], stock.get("silicon", 0.0) < 0.3 * have["parts"]
    short["pgm"] = stock.get("pgms", 0.0) < 0.15 * have["alloy"]
    both = have["alloy"]
    grades = site.get("grades") or {}
    for t, c, eats in (("ore", "regolith", 3.2 * have["smelt"]), ("rare", "rare_earths", 1.6 * have["refine"]), ("pgm", "pgms", 0.15 * both),
                       ("metal", "metals", 1.4 * have["parts"] + 0.3 * have["avionics"] + 1.2 * both), ("sili", "silicon", 0.3 * have["parts"] + 0.8 * have["avionics"])):
        if not have[t] or not eats:
            continue
        ticks = stock.get(c, 0.0) / eats
        step = 1.03 ** dt if ticks > 10.0 else (0.98 ** dt if ticks < 1.0 and short[t] else 1.0)
        most = min(20.0, max(1.0, 1.0 / max(grades.get(c) or 0.0, 0.01)))        # ore cannot be richer than pure
        trim[t] = round(min(most, max(0.2, trim[t] * step)), 4)
    return trim


def _grow(site, live, stock, names, cap, trim, unit_cap=MAX_UNITS, spent=False, native=(), trial=(), alloy=0.0, try_alloy=False, silos=0, calm=False):
    """Expand what the balanced mix lacks most, within the stock and the build cap."""
    units = sum(x["units"] for x in live if x["task"] not in ("bank", "silo"))
    have, orders, sun = _modules(live), {}, bool(site.get("sun"))

    def room(bp, hold=0.0):
        free = dict(stock, avionics=max(0.0, stock.get("avionics", 0.0) - hold))
        return min(int(free.get(c, 0.0) / q + 1e-9) for c, q in BLUEPRINTS[bp]["bom"].items())

    def buy(task, bp, k):
        nonlocal cap
        orders[(task, bp)] = orders.get((task, bp), 0) + k
        cap -= k
        for c, q in BLUEPRINTS[bp]["bom"].items():
            stock[c] = stock[c] - q * k

    if silos > 0:                                                      # room for ore that counts as it lies: seven times what a bank of the same parts is worth
        k = min(room("mn_silo_v1"), cap, silos)
        if k > 0:
            buy("silo", "mn_silo_v1", k)
    elif spent or units >= site.get("switch_units", 20_000):             # a bank scores most per tonne, a factory most per place
        last = "parts" if 2 * len(live) > MAX_SITE and not spent else "bank"      # its own labels: those of other sites say nothing about this one
        bp = bank_for(site) if last == "bank" else blueprint_for(last, sun=sun)
        bom, parts = BLUEPRINTS[bp]["bom"]["structural_parts"], stock.get("structural_parts", 0.0)
        spare = site.get("spare", 0.0) * bom * sum(x["units"] for x in live if x["task"] == "bank")     # kept back for repairs, which give more per tonne
        k = min(room(bp), cap, int(max(0.0, parts - spare) / bom))
        if k > 0:
            buy(last, bp, k)
    elif site.get("only"):
        if cap > 0 and room(blueprint_for(site["only"], "s", sun)) > 0:
            buy(site["only"], blueprint_for(site["only"], "s", sun), 1)
    else:
        grades = site.get("grades") or {"regolith": 0.9, "rare_earths": 0.02}
        real = {"regolith": grades.get("regolith", 0.0) * trim["ore"], "rare_earths": grades.get("rare_earths", 0.0) * trim["rare"]}
        real.update({c: grades.get(c, 0.0) * trim[t] for t, c in DIRECT.items()})
        bought = stock.get("avionics", 0.0) > 8.0 + 2.0 * units
        want = {t: x for t, x in mix(real, bought, native=native if alloy else tuple(c for c in native if c != "pgms"), alloy=alloy, sun=sun, refined=bool(site.get("refined"))).items() if x > 1e-9 and t in site.get("tasks", (t,))}
        if units >= TRIAL_UNITS and all(have[t] for t in want):
            for t in [t for t, c in DIRECT.items() if c in trial and not have[t]]:
                if cap > 0 and room(blueprint_for(t, "s", sun)) > 0:
                    buy(t, blueprint_for(t, "s", sun), 1)
            if try_alloy and not have["alloy"] and stock.get("pgms", 0.0) > 1.0 and cap > 0 and room(blueprint_for("alloy", "s", sun)) > 0:
                buy("alloy", blueprint_for("alloy", "s", sun), 1)
        for _ in range(12):
            if cap <= 0:
                break
            level = {t: have[t] / want[t] for t in want}
            for t, c, user, each in (("rare", "rare_earths", "refine", 1.6), ("refine", "metals", "alloy", 0.0), ("pgm", "pgms", "alloy", 0.0)) if site.get("refined") else (("ore", "regolith", "smelt", 3.2), ("rare", "rare_earths", "refine", 1.6),
                                     ("smelt", "metals", "parts", 1.4), ("refine", "refined_rare", "avionics", 0.35),
                                     ("metal", "metals", "parts", 1.4), ("sili", "silicon", "parts", 0.9), ("pgm", "pgms", "alloy", 0.0)):
                more = ALLOY_USE.get(c, 0.0) * have["alloy"]
                if t in level and (have[user] > 0 and each or more):               # stock, in ticks of use, corrects the planned mix
                    ticks = stock.get(c, 0.0) / (each * have[user] + more)
                    level[t] *= max(0.8, min(1.6, 0.8 + 0.1 * ticks))
                    if ticks > 8.0 and user in level:
                        level[user] *= 0.8
            if "avionics" in level:                             # and so does a surplus of one end product: a unit takes 8 to 1
                lean = (8.0 * stock.get("avionics", 0.0) + 40.0) / (stock.get("structural_parts", 0.0) + 40.0)
                lean = max(0.3, min(3.0, lean)) ** 0.5
                level = {t: x * lean if t in ("rare", "refine", "avionics") else x / lean for t, x in level.items()}
            if site.get("pgm_lack", 0.0) > sum(k * BLUEPRINTS[bp]["size"] for (t, bp), k in orders.items() if t == "pgm") and "pgm" in level:
                level["pgm"] = 0.0
            order = sorted(level, key=lambda t: (level[t], CORE.index(t)))
            t = order[0]
            bp = blueprint_for(t, sun=sun)
            if not have[t]:                                     # nobody does this job: a small rig, unless there is plenty
                others = [BLUEPRINTS[blueprint_for(o, "s", sun)]["bom"] for o in want if o != t and not have[o]]
                if any(stock.get(c, 0.0) < q + sum(o[c] for o in others) for c, q in BLUEPRINTS[bp]["bom"].items()):
                    bp = blueprint_for(t, "s", sun)
            # The mine lives off its own avionics only once all three rigs of that chain exist. Until then keep what
            # the missing ones need, or a purchase now could leave it unable to finish the chain for good.
            gaps = [o for o in ("rare", "refine", "avionics") if o != t and o in want and not have[o]] if grades.get("rare_earths") else []
            hold = 0.0 if t in FIRST and not have[t] else sum(BLUEPRINTS[blueprint_for(o, "s", sun)]["bom"]["avionics"] for o in gaps)
            size = BLUEPRINTS[bp]["size"]
            goal = 1.05 * level[order[1]] if len(order) > 1 else 1.5 * level[t]
            k = min(max(1, math.ceil((goal - level[t]) * want[t] / size)), room(bp, hold), cap)
            if k <= 0:
                break
            buy(t, bp, k)
            have[t] += k * size

    acts, said, free = [], [], max(0, min(MAX_OPEN, MAX_SITE - len(names)))
    for (task, bp), k in orders.items():
        said.append(f"{k} {task}")
        size = "s" if "_s_v" in bp else "f"
        for x in live:                                          # fill the assemblies that are there
            if k and x["task"] == task and x["bp"] == bp and x["units"] < unit_cap:
                add = min(k, unit_cap - x["units"])
                acts.append({"kind": "expand_facility", "assembly_id": x["id"], "add_units": add, "use_local_fabrication": True})
                k -= add
        new = min(free, math.ceil(k / unit_cap))                 # then open new assemblies; they expand on a later look
        free -= new
        for _ in range(new):
            label = _free(task, size, names)
            acts.append({"kind": "build_assembly", "blueprint_id": bp, "node_id": site["node"], "use_local_fabrication": True, "label": label})
            acts += _start(label, task, calm)
    return acts, "Grow the mine from its own stock: " + ", ".join(said)
