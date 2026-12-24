"""How many machines may share an assembly, and what a better night program is worth. Offline: reads the frozen frame.

    .venv/bin/python -m tools.colony_density

Machines work under load here: every tick finds inputs in the store and room for the output. Three things nobody has
measured decide the answer, so each is varied:
  idle_heat   share of a resting machine's draw that warms it (0, 0.5, 1)
  leak        "each": every unit of an assembly loses heat like a machine of its own, bar the small fixed part (the
              simulator's worst case); "shell": the assembly loses as much as one machine, whatever its size
  flux        full sunlight, or a quarter less
The live readings of the site's own nights are held against these laws in `evidence`.
Changes no limit: the planner's 50 units per assembly stay. Imports the test server: never import from the watcher.
"""
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache, partial
import json
import math
from pathlib import Path
import sqlite3
import tempfile
from unittest.mock import patch

from tools import colony_frame, lint_vm, mine_replay as mr

M, P, BPS = mr.M, mr.P, mr.twin.BPS
SIZES = (25, 50, 100, 150, 200)
ROLES = {"ore": "mn_miner_v3", "smelt": "mn_refinery_v3", "parts": "mn_factory_v3", "bank": "mn_bank_v3"}
HEATS, FLUXES, PLACES, LEAKS = (0., .5, 1.), (1., .75), ("ridge", "kamo"), ("each", "shell")
COLD, HOT, CHARGE = 238., 345., .10
START, TICKS = 5, 164                        # lands five ticks after sunrise with empty batteries; two whole nights follow
HEATER = 150.                                # kW an assembly may be told to heat, whatever its size (doc)
CAP = 2_048                                  # assemblies of one company (doc)
FAULT = 241.2                                # the live fault was seen from 240.3 to 241.1 K
LEAD = 89                                    # ticks from the start of a mission to its landing, as for moon-mine-4
SPACE = dict(smelt=dict(regolith=.45), parts=dict(metals=.14, silicon=.06), avionics=dict(refined_rare=.09, silicon=.10, metals=.10),
             refine=dict(rare_earths=.45))      # shares of the store kept filled


# ------------------------------------------------------------------ programs
def swap(src, *pairs):
    for old, new in pairs:
        if src.count(old) != 1:
            raise ValueError("the site program changed: review the edit")
        src = src.replace(old, new)
    return src


@lru_cache(None)
def source(name="current"):
    """miner_v2, or miner_v2 with three changes: the heat of the day is kept for the night, the heater knows how
    many machines it heats, and duty rises slowly near the throttle instead of swinging across it."""
    src = M.PROGRAM.read_text()
    if name == "current":
        return src
    return swap(src, ("""def rest(temp, gain):
""", """def rest(temp, gain, units, dark):
"""), ("""    if temp >= 300.0:
        cmd["coolant_loop"] = 3
    if temp < 245.0:
        cmd["heater_kw"] = min(150.0, clamp((250.0 - temp) * gain, 1.0, 40.0 * gain))
""", """    if temp >= 338.0 or (temp >= 300.0 and not dark):
        cmd["coolant_loop"] = 3     # at night the heat of the day stays in
    if temp < 245.0:
        cmd["heater_kw"] = min(150.0, clamp((250.0 - temp) * gain, 1.0, 40.0 * gain))
    if dark and units > 40.0 and temp < 290.0:
        cmd["heater_kw"] = 150.0    # the most an assembly may ask for is too little later on: begin early
"""), ("""    gain = mem.get("g", 0.5)
    if temp > 262.0:
        gain = 0.5
""", """    units = 1.0                 # every design in use carries three banks of 850 kWh
    if x[3] != None and x[3] > 2550.0:
        units = x[3] / 2550.0
    dark = x[4] != None and x[4] <= 0.0
    floor = 0.5 * units
    gain = max(mem.get("g", floor), floor)
    if temp > 262.0:
        gain = floor
"""), ("gain = min(2.0 * gain, 16.0)", "gain = min(2.0 * gain, 16.0 * units)"),
        ("    cmd = rest(temp, gain)\n", "    cmd = rest(temp, gain, units, dark)\n"),
        ("""            elif a < 150.0 or a < 0.8 * b:
                cmd["coolant_loop"] = 2
""", """            elif a < 150.0 or a < 0.8 * b:
                cmd["coolant_loop"] = 2
            elif left <= 4.0 and temp < 305.0 and x[4] > 0.0:
                cmd["coolant_loop"] = 1     # go into the night warm
"""), ("""        duty = duty * clamp(1.0 - (temp - 338.0) / 25.0, 0.0, 1.0)
""", """        duty = duty * clamp(1.0 - (temp - 338.0) / 25.0, 0.0, 1.0)
    if temp > 325.0:
        duty = min(duty, mem.get("u", 0.0) + 0.02)
    if temp > 336.0:
        duty = min(duty, 0.93 * mem.get("u", 0.0))
"""))


@lru_cache(None)
def path(name):
    if name == "current":
        return M.PROGRAM
    f = Path(tempfile.mkdtemp(prefix="colony-density-"))/f"{name}.py"
    f.write_text(source(name))
    return f


# ------------------------------------------------------------------ one assembly
def law(leak):
    real = M.soak
    if leak == "each":
        return real

    def shell(temp, heat, tonnes, reject, env, sink, units=1):
        """The whole assembly loses heat like one machine; its heat capacity still grows with every unit."""
        with patch.object(M, "LEAK", M.LEAK+M.LEAK_T*tonnes), patch.object(M, "LEAK_T", 0.):
            return real(temp, heat, tonnes, reject, env, sink, units)
    return shell


def night(task, units, idle_heat, flux=1., place="ridge", leak="each", program="current", start=START, ticks=TICKS, bp=None, trace=False):
    """One assembly at work through its days and nights. `made` is tonnes per unit over the last 82 ticks."""
    bp = bp or BPS[ROLES[task]]
    site = M.make_site(place, {"regolith": .83, "rare_earths": .16})
    sun = site.light
    site.light = lambda t: sun(t)*flux
    cx = M.Complex(site, {}, [(bp, task, units)], idle_heat=idle_heat, start_tick=start, path=path(program))
    a = cx.asms[0]
    a.batt = 0.
    low = high = a.temp
    charge, made, over, rows = 1., 0., 0, []
    total = lambda: sum(cx.led["mined"].values())+sum(cx.led["made"].values())
    with patch.object(M, "soak", law(leak)):
        for i in range(ticks):
            store = cx.cap()
            cx.inv = {c: q*store for c, q in SPACE.get(task, {}).items()}
            before = total()
            cx.step()
            made += total()-before if i >= ticks-82 else 0.
            low, high, over = min(low, a.temp), max(high, a.temp), over+(a.temp >= HOT)
            if sun(cx.tick-1) <= 0 or (place == "kamo" and i >= 82):
                charge = min(charge, a.batt/bp.batt)
            if trace:
                rows.append((a.temp, a.mem.get("h", 0.), a.batt/bp.batt, a.health))
    alive = a.health > .05
    out = dict(task=task, units=units, idle_heat=idle_heat, flux=flux, place=place, leak=leak, program=program, low_k=round(low, 1), high_k=round(high, 1),
               charge=round(charge, 3), made=round(made/units, 1), health=round(a.health, 3), alive=alive, hot_ticks=over,
               survives=alive and low >= COLD and charge >= CHARGE and high < 395., passes=alive and low >= COLD and charge >= CHARGE and high < HOT)
    return dict(out, trace=rows) if trace else out


def _night(job):
    return night(**job)


def _grow(job):
    return growth(**job)


def spread(call, jobs, workers):
    if workers < 2:
        return [call(j) for j in jobs]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(call, jobs, chunksize=max(1, len(jobs)//(8*workers))))


def grid(program="current", leaks=("each",), workers=1):
    return spread(_night, [dict(task=t, units=u, idle_heat=h, flux=x, place=p, leak=k, program=program)
                           for k in leaks for t in ROLES for u in SIZES for h in HEATS for x in FLUXES for p in PLACES], workers)


def largest(task, idle_heat, program="current", flux=.75, leak="each", bp=None, most=1_000, test="survives"):
    """Units an assembly may hold, by halving, and stay above 238 K with a tenth of its charge. With test="alive": and lose no machine.
    0 when one machine fails already."""
    good = lambda u: night(task, u, idle_heat, flux, leak=leak, program=program, bp=bp)[test]
    if good(most):
        return most
    lo, hi = 0, most
    while hi-lo > 1:
        mid = (lo+hi)//2
        lo, hi = (mid, hi) if good(mid) else (lo, mid)
    return lo


def variants(task="ore"):
    """The miner with one part changed. Slots stay within twelve."""
    c = dict(BPS[ROLES[task]].count)
    c.pop("frame_static")
    change = {"as built": {}, "one more battery": dict(battery_bank=1), "one more radiator": dict(radiator=1), "one more array": dict(solar_array=1), "one battery less": dict(battery_bank=-1)}
    work = {"ore": "extractor", "smelt": "processor", "parts": "fabricator"}[task]
    out = {}
    for name, d in change.items():
        n = {k: c.get(k, 0)+d.get(k, 0) for k in {*c, *d}}
        while sum(n.values()) > 12:
            n[work] -= 1
        out[name] = M.Blueprint(name, **n)
    return out


# ------------------------------------------------------------------ the site's own nights
def readings(frame):
    """Faults of running machines at night: [tick, dark ticks, [(since sunset, temp, heater), ...]]."""
    db = sqlite3.connect((frame["directory"]/"decisions.db").resolve().as_uri()+"?mode=ro", uri=True)
    try:
        rows = db.execute("select decision from decisions order by tick").fetchall()
    finally:
        db.close()
    down = max((m["landed"] for m in frame["site"]["missions"] if m["builds"]), default=math.inf)
    out = {}
    for raw, in rows:
        got = ((json.loads(raw).get("research") or {}).get("ice") or {}).get("site") or {}
        r = got.get("recovery") or {}
        if got.get("tick", 0) < down or r.get("flux") != 0. or r.get("light_change") is None:
            continue
        dark = 28-r["light_change"]+1                                   # the reading is a few ticks newer than the light: see `slack`
        out[got["tick"]] = dict(tick=got["tick"], dark=dark, faults=[dict(since=f["since"], temp=f["temp"], heater=f["heater"]) for f in r.get("thermal", [])
                                                                    if f["temp"] and f["temp"] > 218. and f.get("power_ratio")])
    return [out[t] for t in sorted(out)]


def fleet(site, tick):
    """{(design, role): [units, ...]} of the working machines on record at a tick."""
    size, name = {}, {}
    for a in site["assets"]:
        if a["state"] == "active":
            built = [b for b in site["builds"] if b["assembly"] == a["assembly"]]
            n = sum(b["units"] for b in built if b["tick"] <= tick) if built else 1
            if n:
                size[a["assembly"]], name[a["assembly"]] = n, (a["blueprint"] or "mn_seed_v3", a["role"])
    return [(*name[k], n) for k, n in size.items()]


def expected(rows, dark, idle_heat, leak):
    """Faults and the largest heater command the model gives for these machines after so many dark ticks."""
    faults, heater, worst = 0, 0., None
    for design, role, units in rows:
        run = night(role, units, idle_heat, leak=leak, start=0, ticks=54+dark, bp=BPS[design], trace=True)
        temp, heat, *_ = run["trace"][-1]
        faults += temp < FAULT
        if heat > heater:
            heater, worst = heat, units
    return dict(faults=faults, heater_kw=round(heater, 1), units=worst)


def evidence(frame):
    """Which law of heat loss fits the nights already seen. Readings name no machine, so this supports a law and proves none."""
    out, size = [], 0
    for r in readings(frame):
        rows = fleet(frame["site"], r["tick"])
        size = max([size]+[n for *_, n in rows])
        if len(rows) < 3 or r["tick"] > (frame["site"]["attempts"]["last"] or 0):     # later nights: the machines had no work and entered the dark cold
            continue
        seen = dict(faults=len(r["faults"]), heater_kw=round(max((f["heater"] for f in r["faults"]), default=0.), 1))
        out.append(dict(tick=r["tick"], dark=r["dark"], assemblies=len(rows), largest=max(n for *_, n in rows), seen=seen,
                        model={f"{k}, idle heat {h:g}": expected(rows, r["dark"], h, k) for k in LEAKS for h in HEATS}))
    gap = {}
    for o in out:
        for k, m in o["model"].items():
            gap[k] = gap.get(k, 0.)+abs(m["faults"]-o["seen"]["faults"])/o["assemblies"]+abs(math.log((m["heater_kw"]+1)/(o["seen"]["heater_kw"]+1)))
    steady = [f["heater"] for r in readings(frame) for f in r["faults"] if r["tick"]-f["since"] >= 15]
    alone = [round((M.LEAK+M.LEAK_T*BPS[n].mass)*(241.-M.DARK_K), 2) for n in ("mn_seed_v3", "mn_refinery_s_v3", "mn_miner_s_v3")]
    return dict(nights=out, steady_heater_kw=[round(x, 1) for x in steady], one_machine_loses_kw=[min(alone), max(alone)], largest_seen=size, fit=sorted(((k, round(v/len(out), 2)) for k, v in gap.items()), key=lambda x: x[1]) if out else [])


# ------------------------------------------------------------------ does it matter?
def growth(ground, ticks, units=P.NIGHT_UNITS, program="current", idle_heat=1.):
    with patch.object(P, "NIGHT_UNITS", units), patch.object(M, "PROGRAM", path(program)), patch.object(M, "Complex", partial(M.Complex, idle_heat=idle_heat)):
        r = mr.replay(ground, ticks)
    return {k: r[k] for k in ("units", "lost", "assemblies", "listed", "stock_usd", "start_usd", "mined")}


def next_site(frame, reserve=math.inf):
    """A new site with the yield measured at Malapert, its own deposit and nothing lying there."""
    from tools import mine_calibration
    g = mine_calibration.ground_of(frame["calibration"])
    return g.but(regolith_t=math.inf, rare_t=math.inf, shared_t=reserve, stock=())


def slots(frame):
    stations = sum(len(h["stations"]) for h in frame["board"]["hubs"])
    return dict(cap=CAP, orbit=stations, site=len(frame["site"]["assets"]), free=CAP-stations-len(frame["site"]["assets"]))


def rank(rows, credit, free):
    """Surviving value per slot of the worst case that counts, by design and size."""
    out = []
    for t in ROLES:
        for u in SIZES:
            mine = [r for r in rows if r["task"] == t and r["units"] == u and r["place"] == "ridge" and r["leak"] == "each"]
            sure = min(r["health"] > .05 for r in mine)
            out.append(dict(task=t, units=u, per_slot_usd=round(credit*u*BPS[ROLES[t]].cost*sure), all_slots_usd=round(credit*u*BPS[ROLES[t]].cost*sure*free),
                            survives=sum(r["survives"] for r in mine), passes=sum(r["passes"] for r in mine), of=len(mine),
                            low_k=min(r["low_k"] for r in mine), charge=min(r["charge"] for r in mine)))
    return sorted(out, key=lambda r: (-r["survives"], -r["per_slot_usd"]))


def analyse(frame, workers=2):
    credit = frame["calibration"]["credit"]
    now, better = [grid(p, workers=workers) for p in ("current", "warm")]
    room, left = slots(frame), frame["remaining"]-LEAD
    plan = {"50": {}, "100": dict(units=100), "warm": dict(program="warm"), "50 cold": dict(idle_heat=0.), "100 cold": dict(units=100, idle_heat=0.), "warm cold": dict(program="warm", idle_heat=0.),
            "50 poor": dict(ground=next_site(frame, 2_050.)), "warm poor": dict(ground=next_site(frame, 2_050.), program="warm")} if left > 0 else {}
    runs = dict(zip(plan, spread(_grow, [dict(dict(ground=next_site(frame), ticks=left), **kw) for kw in plan.values()], workers)))
    sizes = {t: {p: {f"idle heat {h:g}": dict(warm_enough=largest(t, h, p), no_loss=largest(t, h, p, test="alive")) for h in HEATS} for p in ("current", "warm")} for t in ROLES}
    parts = {n: {f"idle heat {h:g}": largest("ore", h, bp=bp) for h in (0., .5)} for n, bp in variants("ore").items()}
    big = runs.get("50")
    dug = sum(big["mined"].values()) if big else None
    need = room["free"]*P.NIGHT_UNITS
    binding = dict(slots=room, units_to_fill=need, tonnes_per_unit=round(dug/big["units"], 1) if big else None,
                   reserve_to_fill_t=round(need*dug/big["units"]) if big else None, units_now=frame["site"]["units"]["active"],
                   best_case=big, binds=bool(runs) and big["assemblies"] >= room["free"])
    lap = lambda rows, **kw: {t: next(r["made"] for r in rows if r["task"] == t and all(r[k] == v for k, v in dict(dict(units=50, idle_heat=.5, flux=1., place="ridge"), **kw).items())) for t in ROLES}
    return dict(tick=frame["tick"], credit=credit["value"], rank=rank(now, credit["low"], room["free"]), rank_warm=rank(better, credit["low"], room["free"]),
                largest=sizes, variants=parts, binding=binding, evidence=evidence(frame), growth=runs,
                output=dict(current=lap(now), warm=lap(better)), constant=[r for r in now if r["place"] == "kamo" and not r["survives"]],
                hot=dict(current=sum(r["hot_ticks"] for r in now), warm=sum(r["hot_ticks"] for r in better)))


# ------------------------------------------------------------------ options
def study(frame, workers=2, found=None):
    a = found or analyse(frame, workers)
    credit, g, b = frame["calibration"]["credit"], a["growth"], a["binding"]
    worth = lambda r, c: c*r["listed"]+r["stock_usd"]-r["start_usd"]
    diff = lambda x, y, c: worth(g[x], c)-worth(g[y], c)
    laws = [("heat a resting machine makes", "inferred"), ("heat loss of an assembly of many units", "inferred"), ("ore reserve of a next site", "assumed")]
    page = "The free theater page once in the last ten dark ticks: bus temperature, heater command, battery and unit count of each assembly, above all the 20-unit miner."
    seen = f"largest assembly seen through a night at Malapert: {a['evidence']['largest_seen']} units"
    out = []
    if g:
        full, half = credit["value"], .5*credit["value"]
        gain, loss = diff("100", "50", full), diff("100 cold", "50 cold", full)
        out.append(colony_frame.option(
            "density-100", "industrial density", "Raise the limit from 50 to 100 units per assembly, on top of a next site", feasible=None,
            delta=(min(0., gain, loss), 0., max(0., gain)), uses=["next lunar site"],
            reasons=[f"Worth nothing by itself: it only changes a next site, and Malapert's {b['units_now']} machines hold no more than {a['evidence']['largest_seen']} units each.",
                     f"Slots do not bind: {b['slots']['free']} are free and even unlimited ore fills {b['best_case']['assemblies']} by tick {frame['end']}.",
                     f"If a resting machine makes no heat, {g['100 cold']['lost']:,} machines freeze at 100 and {g['50 cold']['lost']:,} at 50."],
            stresses={"unlimited ore, resting machines warm themselves": gain, "the same at half the hardware credit": diff("100", "50", half),
                      "unlimited ore, resting machines make no heat": loss, "deposit like Malapert": 0.},
            break_even=dict(units=b["units_to_fill"], reserve_t=b["reserve_to_fill_t"]), assumptions=laws, next_measurement=page, evidence=[seen],
            detail=dict(largest=a["largest"], binding=b, rank=a["rank"])))
        rich, cold, poor = diff("warm", "50", full), diff("warm cold", "50 cold", full), diff("warm poor", "50 poor", full)
        ends = sorted((rich, cold, poor, 0.))
        out.append(colony_frame.option(
            "warm-night", "renewable energy scheduling", "Enter the night warm and size the heater to the assembly", feasible=None, delta=(ends[0], poor if ends[0] <= poor <= ends[-1] else 0., ends[-1]),
            uses=["site program"], stresses={"unlimited ore, resting machines warm themselves": rich, "unlimited ore, resting machines make no heat": cold, "deposit like Malapert": poor, "no ore arrives": 0.},
            reasons=["Output per light cycle stays within one percent, so it is worth nothing while no ore arrives. Its use is a wider margin in the cold case.",
                     "A new program needs a run on the paid stand before it may be bound."],
            break_even=dict(note="pays only by saving machines, if a resting machine makes little heat"), assumptions=laws[:2]+[("the program behaves on the flight computer as in the simulator", "assumed")],
            next_measurement=page, evidence=[seen], detail=dict(output=a["output"], largest={t: a["largest"][t] for t in ROLES})))
    return out


if __name__ == "__main__":
    f = colony_frame.load()
    result = analyse(f)
    print(json.dumps(dict(options=study(f, found=result), analysis=result), indent=1, allow_nan=False))
