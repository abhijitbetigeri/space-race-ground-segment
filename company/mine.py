"""Growth planner for the surface mine. Pure: no network, no clock, no files after import.

    batches, memory = plan(site, view, memory)

Each batch is (actions, reason), ready for dispatcher.send. `memory` is a small JSON-safe dict: store what is
returned and pass it back. Losing it is safe: everything but the learned build cap and ore trim is read from the world.

site    {"node": str, "dark_ticks": 28,                                     # the longest night there; unknown holds all building
         "grades": {"regolith": 0.91, "rare_earths": 0.02},      # surveyed; yields if measured
         "switch_units": 20000, "keep": {"structural_parts": 0.0},           # all three optional
         "direct": ["metals", "silicon"],    # ores the drills may also take as they are, where the grades name them
         "alloy": 1.0,                       # with "pgms" in direct: share of the parts made by alloy_niobium_nozzles, once it was seen to run
         "bank": "mn_bank_sun_v1",           # another design for the banks of the last phase; the night rule judges it like any other
         "join": [{"task": "bank", "units": 200}],      # once the mine has stopped growing: larger assemblies to try, one after another
         "refit": {"groups": {"parts": 2}},   # once its ore is gone: scrap wrecks and so many assemblies of a job, and repair the banks
         "spare": 0.04,                       # parts kept back for repairs once banks are built, as a share of what the banks are made of
         "least_ore_t": {"metals": 200000},   # no ship leaves for a body where others have left less, see evidence.py
         "shelter": {"hot": 1.15, "cool": 1.0},                              # once the mine is finished: try one group as a kit while the flux is high, "hold" ticks long; with "all": true the rest follow
         "hold": {"units": 4000, "until": 150490},          # no more machines than this before that tick
         "preserve": {"below": 0.94},        # last phase: repair before building, and keep the parts that the wear ahead will take
         "night_units": 50}                                                   # most units per assembly, see NIGHT_UNITS
view    {"tick": int, "in_contact": bool,
         "inventory": {commodity: tonnes},                                    # at site["node"]
         "assemblies": [{"assembly_id", "label", "unit_count", "health", "policy", "blueprint",
                         "site_autonomy_program_id", "last_output_note", "in_transit"}],
         "taken": [label],                                                   # machines and kits of the company elsewhere
         "kits": [{"kit_id", "label"}],                                       # stowed at site["node"]
         "programs": {program name: edge id},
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
LABEL = re.compile(r"^mn-(ore|rare|metal|sili|pgm|smelt|refine|parts|avionics|alloy|bank)-([sf])-(\d+)$")
CAP_TEXT = re.compile(r">\s*(\d+)\s*builds/tick")
SPENT_TEXT = "regolith reserves depleted"      # in the note of a drill
GONE_TEXT = " reserves depleted"               # the same for the other ores, after the name of the ore
DUG_TEXT = re.compile(r"(?:^|, )\+(\d+(?:\.\d+)?)t (metals|silicon|pgms|thorium_isotopes)\b")        # "+11.31t rare_earths" is what a drill's note says of its last tick
ALLOY_TEXT = "alloy_niobium_nozzles x"         # a factory's note: parts and avionics in one step from metals, platinum metals and refined rare earths
ALLOY_USE = {"metals": 1.2, "refined_rare": 0.2, "pgms": 0.15}
TRIAL_UNITS = 8                                # machines at the site before one drill tries a native ore
UNIT_TEXT = re.compile(r"exceeds max unit_count \((\d+)\)")
MAX_OPEN = 48             # new assemblies per look, all kinds together: three orders each now and one at the next look, of 256 a tick
MAX_KITS = 480            # stowed at once: the company may hold 512, and the stations in orbit need some
MAX_SITE = 1800           # labels in use, other sites included: the company may hold 2,048 assemblies, and ships need places too

_IDLE_KW = {"frame": 2.0, "radiator": 1.5}          # drawn day and night; the other modules draw only at work
_BOM = {"frame": (2.6, 0.25), "extractor": (2.0, 0.25), "processor": (2.4, 0.4), "fabricator": (2.6, 0.7),
        "solar_array": (0.7, 0.12), "radiator": (0.9, 0.08), "battery_bank": (1.4, 0.18)}
_MASS = {"frame": 4.0, "extractor": 2.5, "processor": 3.2, "fabricator": 3.5, "solar_array": 0.85, "radiator": 1.0, "battery_bank": 2.0}
_PRICE = {"extractor": 20000, "processor": 27000, "fabricator": 36000, "solar_array": 15000, "radiator": 9000, "battery_bank": 16000, "frame": 18000}      # import cost in the catalogue; the score counts 0.88 of it x health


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
    "mn_seed_v3": _bp(fabricator=1, solar_array=1, radiator=1, battery_bank=3),       # the lightest one that passes; comes by ship only
}
_KIND = {"ore": "miner", "rare": "miner", "metal": "miner", "sili": "miner", "pgm": "miner", "thor": "miner", "alloy": "factory", "smelt": "refinery", "refine": "refinery", "parts": "factory", "avionics": "factory"}
_POLICY = {"ore": {"extract_target": "regolith"}, "rare": {"extract_target": "rare_earths"},
           "metal": {"extract_target": "metals"}, "sili": {"extract_target": "silicon"}, "pgm": {"extract_target": "pgms"}, "thor": {"extract_target": "thorium_isotopes"}, "alloy": {"recipe": "alloy_niobium_nozzles"},
           "smelt": {"recipe": "smelt_regolith"}, "refine": {"recipe": "refine_rare_earths"},
           "parts": {"recipe": "fabricate_parts"}, "avionics": {"recipe": "fabricate_avionics"}, "bank": {}}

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

# Six ships of 36 t. The first three work whether or not a landed hull can be scrapped for metals and parts.
FACTORY_KIT = {"blueprint": "mn_factory_s_v3", "label": "mn-parts-s-1", "mass_t": 19.7}
SEED_KIT = {"blueprint": "mn_seed_v3", "label": "mn-parts-s-1", "mass_t": 15.35}
SHIPS = [{"kits": [FACTORY_KIT], "cargo": {"structural_parts": 11.2, "avionics": 5.1}},
         {"kits": [], "cargo": {"structural_parts": 22.5, "avionics": 13.5}},
         {"kits": [], "cargo": {"avionics": 36.0}}] + [{"kits": [], "cargo": {"structural_parts": 18.0, "avionics": 18.0}}] * 3


def blueprint_for(task, size="f"):
    return "mn_bank_v3" if task == "bank" else f"mn_{_KIND[task]}{'_s' if size == 's' else ''}_v3"


def bank_for(site):
    """The site's own choice of bank if it would outlast the night there, else the usual one."""
    own = site.get("bank")
    return own if own in BLUEPRINTS and night_ok(own, site.get("dark_ticks")) else blueprint_for("bank")


def program_for(task):
    return f"mine_{task}_v{8 if task == 'thor' else 7 if task == 'pgm' else 6 if task == 'alloy' else 5 if task in DIRECT else 4}"


def setup_actions(blueprint_names, program_names):
    """What must be registered once before the first ship is loaded. Free."""
    acts = [{"kind": "register_blueprint", "name": n, "frame": "frame_static", "modules": b["modules"]}
            for n, b in BLUEPRINTS.items() if n not in blueprint_names]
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
def _work(parts, avionics, native=(), alloy=0.0):
    """Recipe batches and ore per tick for this many tonnes of parts and avionics per tick.

    `native`: ores dug as they are. Regolith is smelted only for what they do not give."""
    both = alloy * (min(parts / 1.25, avionics / 0.18) if avionics else parts / 1.25)
    b = {"alloy": both, "parts": (parts - 1.25 * both) / 1.25, "avionics": max(0.0, avionics - 0.18 * both) / 0.65, "pgm": 0.15 * both}
    b["refine"] = (0.35 * b["avionics"] + 0.2 * both) / 0.48
    metals, silicon = 1.4 * b["parts"] + 0.3 * b["avionics"] + 1.2 * both - 0.3 * b["refine"], 0.3 * b["parts"] + 0.8 * b["avionics"]
    b["smelt"] = max(0.0 if "metals" in native else metals / 1.1, 0.0 if "silicon" in native else silicon / 0.55)
    b["metal"] = max(0.0, metals - 1.1 * b["smelt"]) if "metals" in native else 0.0
    b["sili"] = max(0.0, silicon - 0.55 * b["smelt"]) if "silicon" in native else 0.0
    b["ore"], b["rare"] = 3.2 * b["smelt"], 1.6 * b["refine"]
    return b


def mix(grades, buy_avionics=False, duty=0.5, native=(), alloy=0.0):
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
                b = BLUEPRINTS[blueprint_for(t)]
                p += n[t] * b["bom"]["structural_parts"] / b["size"] * (lam + 1e-4)
                a += n[t] * b["bom"]["avionics"] / b["size"] * lam
            w = _work(p, 0.0 if buy_avionics else a, native, alloy)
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


def _start(label, task):
    """Bind the program and give a sane policy to an assembly known by its label."""
    return [{"kind": "bind_site_autonomy", "assembly_id": label, "program_id": program_for(task)},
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
            wrecks.append(_aid(a))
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
        mem["gone"] = sorted(gone)
        native = tuple(c for c in native if c not in gone)
        mem["alloy"] = bool(mem.get("alloy")) or any(ALLOY_TEXT in n for n in notes)
        nozzles = mem["alloy"] and {"metals", "pgms"} <= set(native) and "rare_earths" not in gone
        mem["spent"] = "regolith" in gone and not {"metals", "silicon"} <= set(native) and not nozzles
        for x in live:
            x["task"] = _next_job(x["task"], gone, native)
        dug = dict(mem.get("dug") or {})                     # tonnes per tick of one unit, as the first notes gave it
        for x, n in zip(live, notes):
            m = DUG_TEXT.search(n)
            if m and float(m[1]) > 0.0:
                dug.setdefault(m[2], round(float(m[1]) / x["units"], 3))
        mem["dug"] = dug
        _late(site, live, gone, dug)
        if nozzles and "pgms" in dug:
            alloy = float(site.get("alloy", 1.0))
        if "regolith" not in gone:                           # one drill tries each ore; more follow once a note shows tonnes
            trial, native = tuple(c for c in native if c not in dug), tuple(c for c in native if c in dug)
    else:
        mem["spent"] = bool(mem.get("spent")) or any(SPENT_TEXT in str(x["a"].get("last_output_note")).lower() for x in live)
    refit = site.get("refit") if mem["spent"] else None
    if refit:                                                # these factories make parts and most of the avionics for repairs in one step
        for x in live:
            x["task"] = "alloy" if x["task"] == "parts" and mem.get("alloy") else x["task"]
    if site.get("shelter") and mem["spent"]:
        acts, why, wait = _shelter(site["shelter"], live, kits, (view.get("light") or {}).get("flux"), mem, tick)
        if acts:
            mem["sent_tick"] = tick
        if acts or wait:
            return ([(acts, why)] if acts else []), mem
    first = _wake(view, live, kits, names, mem["spent"])
    if first:
        batches.append((first[:MAX_ACTIONS], f"Start {len(kits) if daylight(view) else 0} landed kits and set up {len(first)} controls"))
    if refit:
        acts, why = _refit(refit, live, wrecks, stock, mem, (view.get("light") or {}).get("flux"), tick)
        if acts:
            batches.append((acts, why))
        if batches:
            mem["sent_tick"] = tick
        if batches or any(x["task"] == "bank" and x["health"] <= FRESH_BANK for x in live):
            return batches, mem
    late = bool(site.get("preserve")) and (mem["spent"] or sum(x["units"] for x in live if x["task"] != "bank") >= site.get("switch_units", 20_000))
    if late and view.get("loss_ahead") is not None:          # the forecast takes the place of the fixed share; without one the share stays
        site = dict(site, spare=0.0)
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
    if late:
        room = min(room, _spare(site, live, stock, view.get("loss_ahead"), mem))
    if room and daylight(view, "build"):
        room = charge_room(live, view.get("light"), site.get("dark_ticks"), room)
    grow, why = _grow(site, live, stock, names, room, mem["trim"], min(mem["unit_cap"], site.get("night_units", NIGHT_UNITS)), mem["spent"], native, trial, alloy, bool(native) and "pgms" in native and not mem.get("alloy"))
    weak = sorted({b for b in (*(blueprint_for(t, z) for t in TASKS + ("bank",) for z in "sf"), bank_for(site)) if not night_ok(b, site.get("dark_ticks"))})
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


def charge_room(live, light, dark_ticks, most):
    """How many machines, up to `most`, may join so that the whole site still enters the night with enough charge?

    The machines of a site share one charge, so all are counted, each new one with an empty battery.
    A machine whose battery nobody read stops the growth."""
    flux = (light or {}).get("flux")
    if most <= 0 or dark_ticks is None or flux is None:
        return 0
    read = all(x["a"].get("battery_kwh") is not None for x in live)
    new = [BLUEPRINTS[blueprint_for(t, z)] for t in TASKS + ("bank",) for z in "sf"]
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
    """What a drill digs once its own ore has run out."""
    if DRILLS.get(task) not in gone:
        return task
    left = [t for t, c in (("ore", "regolith"), ("metal", "metals"), ("sili", "silicon"), ("rare", "rare_earths"), ("pgm", "pgms")) if c not in gone and (t not in DIRECT or c in native)]
    return left[0] if left else task


def _late(site, live, gone, dug):
    """Drills whose ore has run out dig what counts only as stock. One drill of one unit tries it; the rest follow once its note shows tonnes."""
    for t, c in LATE.items():
        if c not in (site.get("late") or ()):
            continue
        idle = sorted((x for x in live if DRILLS.get(x["task"]) in gone), key=lambda x: (x["units"], str(x["a"].get("label"))))
        for x in idle if c in dug else idle[:1]:
            x["task"] = t


def _wake(view, live, kits, names, spent=False):
    acts, taken = [], {a.get("label") for a in view.get("assemblies") or ()} | set(view.get("taken") or ())
    for k in kits if daylight(view) else ():
        label = _free(*_role(k["label"])[:2], names) if k["label"] in taken else k["label"]
        taken.add(label)
        acts.append({"kind": "deploy_kit", "kit_id": k.get("kit_id") or k.get("id") or k["label"], "label": label})
        acts += _start(label, _role(label)[0])
    ids = view.get("programs") or {}
    for x in live:
        task = "rare" if spent and x["task"] == "ore" else x["task"]        # an idle drill can still dig the rare earths
        want = program_for(task)
        if x["a"].get("site_autonomy_program_id") not in (want, ids.get(want, want)):
            acts += _start(x["id"], task)
        elif (x["a"].get("policy") or {}).get("enabled") is False:
            acts += _start(x["id"], task)[1:]
    return acts


def _repairs(live, stock):
    """One repair gives 25% health for about a tenth of the assembly's parts. Factories first."""
    acts = []
    for x in sorted(live, key=lambda x: (BLUEPRINTS[x["bp"]]["fabs"] == 0, x["health"])):
        if x["health"] >= 0.78 or x["a"].get("health") is None:
            continue
        need = 0.1 * BLUEPRINTS[x["bp"]]["bom"]["structural_parts"] * x["units"]
        thin = 0.32 * x["units"] if x["health"] < 0.66 else 0.0          # avionics, once health is low
        if need <= stock.get("structural_parts", 0.0) and thin <= stock.get("avionics", 0.0):
            stock["structural_parts"] = stock.get("structural_parts", 0.0) - need
            stock["avionics"] = stock.get("avionics", 0.0) - thin
            acts.append({"kind": "repair_assembly", "assembly_id": x["id"]})
    return acts[:40]


def _rows(live):
    """The machines as company/longevity.py wants them."""
    return [{"id": x["id"], "units": x["units"], "health": x["health"], "parts": BLUEPRINTS[x["bp"]]["bom"]["structural_parts"], "kind": x["task"],
             "avionics": BLUEPRINTS[x["bp"]]["bom"]["avionics"], "price": BLUEPRINTS[x["bp"]]["price"], "works": x["task"] != "bank"} for x in live]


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
    ids, used = longevity.repairs(rows, stock, longevity.due_below(site["preserve"].get("below", 0.94), tick, until), MAX_ACTIONS)
    for c, q in used.items():
        stock[c] = stock.get(c, 0.0) - q
    return [{"kind": "repair_assembly", "assembly_id": i} for i in ids]


def _spare(site, live, stock, loss, mem):
    """How many machines may be built without touching the parts that repairs will need.

    The proved rule that guards the company's cash guards this stock too: kilograms in place of dollars, the reserve as the floor."""
    if loss is None:
        mem["alarms"].append("the wear ahead is unknown: only the fixed share of parts is kept for repairs")
        return MAX_UNITS
    last = BLUEPRINTS[bank_for(site)]["bom"]["structural_parts"]
    parts, held = stock.get("structural_parts", 0.0), longevity.reserve([(r["units"], r["health"], r["parts"]) for r in _rows(live)], loss)
    mem["reserve_t"] = round(held, 1)
    n = longevity.affordable(parts, held, last, loss)
    kg = dict(cash=int(1000 * parts), reserved=0, cost=math.ceil(1000 * n * last), cash_floor=int(1000 * held))
    return n if n and bridge.decide_many("reserve", [kg])[0]["allow"] else 0


FRESH_BANK = 0.94         # above this a repair gains too little for its order; with every bank there, spare parts become new ones


def _recycle(rule, live, stock, mem, flux, tick):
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
        if lack <= 0.0 or len(out) >= 60 or x["units"] > room:
            break
        out.append(x)
        lack -= gives(x) + (0.95 * want(x) if x["id"] in able else 0.0)
        room -= x["units"]
    if out:
        past.append([tick, sum(x["units"] for x in out)])
    return out


def _refit(refit, live, wrecks, stock, mem, flux=None, tick=0):
    """The last phase of a worn mine that has no ore left: wrecks and some machines become metal, and that repairs the banks.

    A repair gives four times the value per tonne of parts that a new machine does. site["refit"] = {"groups": {task: how many
    assemblies of that job may be scrapped in all}}, the job being the one in the label. Without groups only wrecks go.
    "recycle": {"cool": flux, "share": 0.12} does it again after every hot pass, see _recycle."""
    acts, said = [{"kind": "scrap_assembly", "assembly_id": i} for i in wrecks[:60]], []
    if acts:
        said.append(f"scrap {len(acts)} wrecks")
    done = dict(mem.get("scrapped") or {})
    for job, most in (refit.get("groups") or {}).items():
        if job in DRILLS and "pgms" not in (mem.get("gone") or ()):        # they still dig what has a value of its own
            continue
        mine = sorted((x for x in live if _role(x["a"].get("label"))[0] == job and x["units"] > 1), key=lambda x: (x["health"], x["id"]))
        picked = mine[:max(0, min(60, int(most) - done.get(job, 0)))]
        if picked:
            acts += [{"kind": "scrap_assembly", "assembly_id": x["id"]} for x in picked]
            done[job] = done.get(job, 0) + len(picked)
            said.append(f"scrap {len(picked)} {job}")
            gone = {x["id"] for x in picked}
            live = [x for x in live if x["id"] not in gone]
    mem["scrapped"] = done
    picked = _recycle(refit["recycle"], live, stock, mem, flux, tick) if refit.get("recycle") else []
    if picked:
        acts += [{"kind": "scrap_assembly", "assembly_id": x["id"]} for x in picked]
        said.append(f"scrap {len(picked)} banks to repair the rest after the heat")
        live = [x for x in live if x["id"] not in {y["id"] for y in picked}]
    fixed = 0
    for x in sorted((x for x in live if x["task"] == "bank"), key=lambda x: -x["health"]):
        gain, bom = min(0.25, 1.0 - x["health"]) * x["units"], BLUEPRINTS[x["bp"]]["bom"]
        need, thin = 0.51 * bom["structural_parts"] * gain, 0.41 * bom["avionics"] * gain       # receipts: 332.5 t and 36.6 t for 25% of 200 banks
        if x["health"] > FRESH_BANK or len(acts) >= MAX_ACTIONS or need > stock.get("structural_parts", 0.0) or thin > stock.get("avionics", 0.0):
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


def _grow(site, live, stock, names, cap, trim, unit_cap=MAX_UNITS, spent=False, native=(), trial=(), alloy=0.0, try_alloy=False):
    """Expand what the balanced mix lacks most, within the stock and the build cap."""
    units = sum(x["units"] for x in live if x["task"] != "bank")
    have, orders = _modules(live), {}

    def room(bp, hold=0.0):
        free = dict(stock, avionics=max(0.0, stock.get("avionics", 0.0) - hold))
        return min(int(free.get(c, 0.0) / q + 1e-9) for c, q in BLUEPRINTS[bp]["bom"].items())

    def buy(task, bp, k):
        nonlocal cap
        orders[(task, bp)] = orders.get((task, bp), 0) + k
        cap -= k
        for c, q in BLUEPRINTS[bp]["bom"].items():
            stock[c] = stock[c] - q * k

    if spent or units >= site.get("switch_units", 20_000):             # a bank scores most per tonne, a factory most per place
        last = "parts" if 2 * len(live) > MAX_SITE and not spent else "bank"      # its own labels: those of other sites say nothing about this one
        bp = bank_for(site) if last == "bank" else blueprint_for(last)
        bom, parts = BLUEPRINTS[bp]["bom"]["structural_parts"], stock.get("structural_parts", 0.0)
        spare = site.get("spare", 0.0) * bom * sum(x["units"] for x in live if x["task"] == "bank")     # kept back for repairs, which give more per tonne
        k = min(room(bp), cap, int(max(0.0, parts - spare) / bom))
        if k > 0:
            buy(last, bp, k)
    else:
        grades = site.get("grades") or {"regolith": 0.9, "rare_earths": 0.02}
        real = {"regolith": grades.get("regolith", 0.0) * trim["ore"], "rare_earths": grades.get("rare_earths", 0.0) * trim["rare"]}
        real.update({c: grades.get(c, 0.0) * trim[t] for t, c in DIRECT.items()})
        bought = stock.get("avionics", 0.0) > 8.0 + 2.0 * units
        want = {t: x for t, x in mix(real, bought, native=native if alloy else tuple(c for c in native if c != "pgms"), alloy=alloy).items() if x > 1e-9}
        if units >= TRIAL_UNITS and all(have[t] for t in want):
            for t in [t for t, c in DIRECT.items() if c in trial and not have[t]]:
                if cap > 0 and room(blueprint_for(t, "s")) > 0:
                    buy(t, blueprint_for(t, "s"), 1)
            if try_alloy and not have["alloy"] and stock.get("pgms", 0.0) > 1.0 and cap > 0 and room(blueprint_for("alloy", "s")) > 0:
                buy("alloy", blueprint_for("alloy", "s"), 1)
        for _ in range(12):
            if cap <= 0:
                break
            level = {t: have[t] / want[t] for t in want}
            for t, c, user, each in (("ore", "regolith", "smelt", 3.2), ("rare", "rare_earths", "refine", 1.6),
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
            order = sorted(level, key=lambda t: (level[t], CORE.index(t)))
            t = order[0]
            bp = blueprint_for(t)
            if not have[t]:                                     # nobody does this job: a small rig, unless there is plenty
                others = [BLUEPRINTS[blueprint_for(o, "s")]["bom"] for o in want if o != t and not have[o]]
                if any(stock.get(c, 0.0) < q + sum(o[c] for o in others) for c, q in BLUEPRINTS[bp]["bom"].items()):
                    bp = blueprint_for(t, "s")
            # The mine lives off its own avionics only once all three rigs of that chain exist. Until then keep what
            # the missing ones need, or a purchase now could leave it unable to finish the chain for good.
            gaps = [o for o in ("rare", "refine", "avionics") if o != t and not have[o]] if grades.get("rare_earths") else []
            hold = 0.0 if t in FIRST and not have[t] else sum(BLUEPRINTS[blueprint_for(o, "s")]["bom"]["avionics"] for o in gaps)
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
            acts += _start(label, task)
    return acts, "Grow the mine from its own stock: " + ", ".join(said)
