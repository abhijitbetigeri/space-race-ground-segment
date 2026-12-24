"""Growth planner for the surface mine. Pure: no network, no clock, no files after import.

    batches, memory = plan(site, view, memory)

Each batch is (actions, reason), ready for dispatcher.send. `memory` is a small JSON-safe dict: store what is
returned and pass it back. Losing it is safe: everything but the learned build cap and ore trim is read from the world.

site    {"node": str, "dark_ticks": 28,                                     # the longest night there; unknown holds all building
         "grades": {"regolith": 0.91, "rare_earths": 0.02},      # surveyed; yields if measured
         "switch_units": 20000, "keep": {"structural_parts": 0.0},           # all three optional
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

PREFIX = "mn-"
TASKS = ("ore", "rare", "smelt", "refine", "parts", "avionics")
CORE = ("ore", "smelt", "parts", "avionics", "refine", "rare")     # which missing job to fill first
MAX_UNITS = 10_000       # per stationary assembly (doc); a refusal that names a lower number wins (500 was seen for a spacecraft)
NIGHT_UNITS = 50          # until an assembly of many units has been seen through a night: if the heat loss grows with the units,
                          # the largest heater command (150 kW, doc) keeps 60 units of our leakiest design warm, and no more
MAX_ACTIONS = 200
LABEL = re.compile(r"^mn-(ore|rare|smelt|refine|parts|avionics|bank)-([sf])-(\d+)$")
CAP_TEXT = re.compile(r">\s*(\d+)\s*builds/tick")
SPENT_TEXT = "regolith reserves depleted"      # in the note of a drill
UNIT_TEXT = re.compile(r"exceeds max unit_count \((\d+)\)")
MAX_OPEN = 48             # new assemblies per look, all kinds together: three orders each now and one at the next look, of 256 a tick
MAX_SITE = 1800           # labels in use, other sites included: the company may hold 2,048 assemblies, and ships need places too

_IDLE_KW = {"frame": 2.0, "radiator": 1.5}          # drawn day and night; the other modules draw only at work
_BOM = {"frame": (2.6, 0.25), "extractor": (2.0, 0.25), "processor": (2.4, 0.4), "fabricator": (2.6, 0.7),
        "solar_array": (0.7, 0.12), "radiator": (0.9, 0.08), "battery_bank": (1.4, 0.18)}
_MASS = {"frame": 4.0, "extractor": 2.5, "processor": 3.2, "fabricator": 3.5, "solar_array": 0.85, "radiator": 1.0, "battery_bank": 2.0}


def dark_kwh(idle_kw, mass):
    """What a battery loses in one dark tick, at worst: the idle draw of the catalogue and, on top of it, a heater that carries
    the whole leak of the insulation from 250 K to a night of 95 K. A battery gives back 96% of what it is drained of."""
    return math.ceil(8.64 * (idle_kw + (0.011 + 0.00075 * mass) * (250.0 - 95.0)) / 0.92 ** 0.5)


def _bp(**count):
    parts = [(k, n) for k, n in count.items()] + [("frame", 1)]
    return {"modules": [k for k, n in count.items() for _ in range(n)],
            "bom": {"structural_parts": round(sum(_BOM[k][0] * n for k, n in parts), 4),
                    "avionics": round(sum(_BOM[k][1] * n for k, n in parts), 4)},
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
    "mn_seed_v3": _bp(fabricator=1, solar_array=1, radiator=1, battery_bank=3),       # the lightest one that passes; comes by ship only
}
_KIND = {"ore": "miner", "rare": "miner", "smelt": "refinery", "refine": "refinery", "parts": "factory", "avionics": "factory"}
_POLICY = {"ore": {"extract_target": "regolith"}, "rare": {"extract_target": "rare_earths"},
           "smelt": {"recipe": "smelt_regolith"}, "refine": {"recipe": "refine_rare_earths"},
           "parts": {"recipe": "fabricate_parts"}, "avionics": {"recipe": "fabricate_avionics"}, "bank": {}}

# One program per task: telemetry does not say which blueprint or label it runs on.
_SRC = (Path(__file__).resolve().parent.parent / "flight_sw" / "miner_v3.py").read_text()
PROGRAMS = {f"mine_{t}_v3": _SRC.replace('return "auto"', f'return "{t}"', 1) for t in TASKS + ("bank",)}

# Six ships of 36 t. The first three work whether or not a landed hull can be scrapped for metals and parts.
FACTORY_KIT = {"blueprint": "mn_factory_s_v3", "label": "mn-parts-s-1", "mass_t": 19.7}
SEED_KIT = {"blueprint": "mn_seed_v3", "label": "mn-parts-s-1", "mass_t": 15.35}
SHIPS = [{"kits": [FACTORY_KIT], "cargo": {"structural_parts": 11.2, "avionics": 5.1}},
         {"kits": [], "cargo": {"structural_parts": 22.5, "avionics": 13.5}},
         {"kits": [], "cargo": {"avionics": 36.0}}] + [{"kits": [], "cargo": {"structural_parts": 18.0, "avionics": 18.0}}] * 3


def blueprint_for(task, size="f"):
    return "mn_bank_v3" if task == "bank" else f"mn_{_KIND[task]}{'_s' if size == 's' else ''}_v3"


def program_for(task):
    return f"mine_{task}_v3"


def setup_actions(blueprint_names, program_names):
    """What must be registered once before the first ship is loaded. Free."""
    acts = [{"kind": "register_blueprint", "name": n, "frame": "frame_static", "modules": b["modules"]}
            for n, b in BLUEPRINTS.items() if n not in blueprint_names]
    return acts + [{"kind": "upload_site_autonomy", "name": n, "source": s} for n, s in PROGRAMS.items() if n not in program_names]


# ------------------------------------------------------------------ balance
def _work(parts, avionics, metal_free=0.0):
    """Recipe batches and ore per tick for this many tonnes of parts and avionics per tick."""
    b = {"parts": parts / 1.25, "avionics": avionics / 0.65}
    b["refine"] = 0.35 * b["avionics"] / 0.48
    b["smelt"] = max((1.4 * b["parts"] + 0.3 * b["avionics"] - 0.3 * b["refine"]) / 1.1, (0.3 * b["parts"] + 0.8 * b["avionics"]) / 0.55)
    b["ore"], b["rare"] = 3.2 * b["smelt"], 1.6 * b["refine"]
    return b


def mix(grades, buy_avionics=False, duty=0.5):
    """Modules of each task, in shares, that grow fastest together. Avionics count as free when they are bought."""
    out = {t: 1.05 * duty for t in TASKS}
    out["ore"] = 2.4 * duty * max(grades.get("regolith", 0.0), 1e-6)
    out["rare"] = 2.4 * duty * grades.get("rare_earths", 0.0)
    if out["rare"] <= 1e-6:
        buy_avionics = True
    tasks = [t for t in TASKS if not (buy_avionics and t in ("rare", "refine", "avionics"))]

    def grow(lam):
        n, rho = {t: 1.0 / len(tasks) for t in tasks}, 0.0
        for _ in range(60):
            p = a = 0.0
            for t in tasks:                                     # per module: a full blueprint shared over its working modules
                b = BLUEPRINTS[blueprint_for(t)]
                p += n[t] * b["bom"]["structural_parts"] / b["size"] * (lam + 1e-4)
                a += n[t] * b["bom"]["avionics"] / b["size"] * lam
            w = _work(p, 0.0 if buy_avionics else a)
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
    names, live = set(view.get("taken") or ()), []           # labels in use at the company's other sites: one label, one machine
    for a in view.get("assemblies") or ():
        role = _role(a.get("label"))
        names.add(a.get("label"))
        if not role or a.get("in_transit"):
            continue
        health = 1.0 if a.get("health") is None else float(a["health"])
        if health <= 0.05:
            mem["alarms"].append(f"{a['label']} is a wreck")
            continue
        bp = a.get("blueprint") if a.get("blueprint") in BLUEPRINTS else blueprint_for(role[0], role[1])
        live.append({"a": a, "id": _aid(a), "task": role[0], "bp": bp, "units": int(a.get("unit_count") or 1), "health": health})
    kits = [k for k in view.get("kits") or () if _role(k.get("label"))]
    names |= {k["label"] for k in kits}
    recent = {n: t for n, t in (mem.get("opened") or {}).items() if abs(tick - t) < 20}     # given out already, though an old view may not show it
    names |= set(recent)

    batches = []
    mem["spent"] = bool(mem.get("spent")) or any(SPENT_TEXT in str(x["a"].get("last_output_note")).lower() for x in live)
    first = _wake(view, live, kits, names, mem["spent"])
    if first:
        batches.append((first[:MAX_ACTIONS], f"Start {len(kits) if daylight(view) else 0} landed kits and set up {len(first)} controls"))
    fix = _repairs(live, stock)
    if fix:
        batches.append((fix, f"Repair {len(fix)} worn mine assemblies"))
    fabs = sum(BLUEPRINTS[x["bp"]]["fabs"] * x["units"] for x in live)
    if not fabs and not any(_role(k["label"])[0] in ("parts", "avionics") for k in kits):
        mem["alarms"].append("no fabricator at the site: send a factory kit")
    mem["trim"] = _trim(site, live, stock, mem, tick)
    room = build_cap(fabs, mem["cap_seen"])
    if room and daylight(view, "build"):
        room = charge_room(live, view.get("light"), site.get("dark_ticks"), room)
    grow, why = _grow(site, live, stock, names, room, mem["trim"], min(mem["unit_cap"], site.get("night_units", NIGHT_UNITS)), mem["spent"])
    weak = sorted({b for t in TASKS + ("bank",) for z in "sf" for b in [blueprint_for(t, z)] if not night_ok(b, site.get("dark_ticks"))})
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


def _modules(live):
    have = {t: 0.0 for t in TASKS}
    for x in live:
        if x["task"] in have:
            have[x["task"]] += BLUEPRINTS[x["bp"]]["size"] * x["units"]
    return have


def _trim(site, live, stock, mem, tick):
    """Slow correction of the two dig rates, because the law from grade to tonnes is not published.

    Ore piling up beyond ten ticks of use means the ground gives more than assumed. Ore at zero means little by
    itself; when the next stock down the line is empty too, the ground gives less."""
    trim = {"ore": 1.0, "rare": 1.0, **(mem.get("trim") or {})}
    dt = min(6, max(0, tick - mem.get("trim_tick", tick)))
    mem["trim_tick"] = tick
    have = _modules(live)
    short = {"ore": stock.get("metals", 0.0) < 1.4 * have["parts"],
             "rare": stock.get("refined_rare", 0.0) < 0.35 * have["avionics"] and stock.get("avionics", 0.0) < 0.04 * stock.get("structural_parts", 0.0)}
    grades = site.get("grades") or {}
    for t, c, eats in (("ore", "regolith", 3.2 * have["smelt"]), ("rare", "rare_earths", 1.6 * have["refine"])):
        if not have[t] or not eats:
            continue
        ticks = stock.get(c, 0.0) / eats
        step = 1.03 ** dt if ticks > 10.0 else (0.98 ** dt if ticks < 1.0 and short[t] else 1.0)
        most = min(20.0, max(1.0, 1.0 / max(grades.get(c) or 0.0, 0.01)))        # ore cannot be richer than pure
        trim[t] = round(min(most, max(0.2, trim[t] * step)), 4)
    return trim


def _grow(site, live, stock, names, cap, trim, unit_cap=MAX_UNITS, spent=False):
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
        last = "parts" if 2 * len(names) > MAX_SITE and not spent else "bank"
        k = min(room(blueprint_for(last)), cap)
        if k > 0:
            buy(last, blueprint_for(last), k)
    else:
        grades = site.get("grades") or {"regolith": 0.9, "rare_earths": 0.02}
        real = {"regolith": grades.get("regolith", 0.0) * trim["ore"], "rare_earths": grades.get("rare_earths", 0.0) * trim["rare"]}
        bought = stock.get("avionics", 0.0) > 8.0 + 2.0 * units
        want = {t: x for t, x in mix(real, bought).items() if x > 1e-9}
        for _ in range(12):
            if cap <= 0:
                break
            level = {t: have[t] / want[t] for t in want}
            for t, c, user, each in (("ore", "regolith", "smelt", 3.2), ("rare", "rare_earths", "refine", 1.6),
                                     ("smelt", "metals", "parts", 1.4), ("refine", "refined_rare", "avionics", 0.35)):
                if t in level and have[user] > 0:               # stock, in ticks of use, corrects the planned mix
                    ticks = stock.get(c, 0.0) / (each * have[user])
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
            hold = 0.0 if t in CORE[:3] and not have[t] else sum(BLUEPRINTS[blueprint_for(o, "s")]["bom"]["avionics"] for o in gaps)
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
