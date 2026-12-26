"""Tick simulator and blueprint search for a self-expanding mine.

    .venv/bin/python tools/mine.py leader     what could explain the leader's two numbers
    .venv/bin/python tools/mine.py search     best blueprints and growth rate per site and grade
    .venv/bin/python tools/mine.py mixed      one mixed blueprint against specialised ones
    .venv/bin/python tools/mine.py curves     tick at which value passes the target, per scenario
    .venv/bin/python tools/mine.py ships      what each ship should carry, and how many are worth sending
    .venv/bin/python tools/mine.py caps       effect of the build cap, by law and by bank unit
    .venv/bin/python tools/mine.py products   value per tonne mined, by product
    .venv/bin/python tools/mine.py driver     mass driver throughput and energy
    .venv/bin/python tools/mine.py sens       which inputs move the answer most

Module and recipe numbers come from docs-v2/catalog.json. Facts taken from the docs or from
our own stations are marked (doc) or (seen). Everything else is an assumption:

ASSUMPTIONS
  A1  Ore per tick = 2.4 t x extractors x units x duty x f(grade). The docs do not give f.
      "linear": f = g.   "saturating": f = min(1, 10 g).   Extraction has no warm-up.
  A2  Processors and fabricators run 1 recipe batch per module per tick at mastery 1.0
      (process_rate and fab_rate are 1.0). Mastery 0.38 + 0.155 per tick, cap 1.12 (doc),
      restarts when the recipe changes or the assembly stops. It multiplies inputs and outputs alike.
  A3  One assembly runs one recipe and one extract target at a time (one policy field each), and
      can dig and process in the same tick. Modules the chosen recipe does not need draw nothing.
  A4  Assemblies at one node share its inventory and storage (seen on our stations). Storage is
      32 t (outpost_base_storage_t) + the sum of cargo_capacity_t over all units.
  A5  Power is per assembly, not shared. Draw = frame, radiators and bays always, plus
      duty x (extractor + recipe module kW x energy_multiplier). Solar = 120 kW x flux. A battery loses 4.1% going in
      and 4.1% coming out, and a cold one is slow, not empty (stand). The idle draw is the catalogue's 3.5 kW; the
      stand's machine took 0.3 kW. The larger one stays until one of ours has been seen at rest in the dark.
  A6  Module heat is added to the bus as listed (x heat_multiplier for recipes), solar arrays make
      4 kW x flux each while the machine works. The bus warms and cools by `soak`: published leak and radiator law, heat
      capacity from the stand and from the factory lost at Malapert. A dark site is 95 K around (stand; it also fits the
      last readings from Malapert). Stowed loops reject nothing. `output` still uses the steady state by day.
      Throttle is linear from 345 K to 410 K; above 395 K health falls 28% per tick, below 218 K 30%.
      How leak and heat capacity grow with the units of an assembly is not known: in proportion, the worst case.
  A7  expand_facility and build_assembly take effect on the next tick, need a fabricator at the node and
      use exactly the BOM (doc, seen). Units built per tick at a node are capped (seen: 3 with one shipyard
      core and one fabricator). How the cap grows is not known, so it is a parameter `law`:
        "sum"       1 per fabricator, 2 per shipyard core     "one_plus"  1 + sum of fab_rate
        "x1.5"      1.5 x sum of fab_rate                     "fixed3"    always 3 (worst case)
  A8  Wear = 5.5e-5 x duty^2.6 per tick (doc constants) x wear_mult (5, dust and debris). Repair
      gives 25% health for 10% of the unit's parts (seen: about 1.1 t on an 11 t station).
  A9  Value = cash + 1.10 x catalog import_cost of the units (seen: matches our own score to 0.4%,
      with no discount for health) + stock x price x 0.85 at a hub or x 0.08 on the ground.
      Locally built units have cost_basis = import_cost (seen: $148,000 for a frame, 7 arrays, 1 radiator).
  A10 Lunar light: 82-tick cycle, half of it lit as 1.036 x sine, sampled from the public catalog
      on ticks 119769..119859. "ridge" is malapert_ridge: 54 of 82 ticks lit, sampled table.
      "kamo" is nea_kamooalewa in constant sun (0.94 to 1.06 in the samples, taken as 1.0). Ore reserves
      are unlimited unless Site.reserves is set; a body 100 m across may hold less than the mine needs.
  A11 Ground crew (company service) sends expansion orders every tick; light lag is ignored.
  A12 Mass driver speed is the periapsis speed of a transfer from the surface to 100 km (1,703 m/s);
      the hub catches the pod for free. A shot is limited by stored battery energy.
  A13 Ships land 36 t each, one every 80 ticks, the first at local sunrise. A kit must fit whole.
      A landed ship is scrapped for 36.3 t of metals and 24.2 t of parts as soon as there is room
      (seen on every heavy upper stage scrapped in orbit; on the Moon it is an assumption: `scrap`).
  A14 Growth uses only regolith and rare earths. Thorium and PGM deposits are never assumed.
"""
import ast
import json
import math
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "docs-v2" / "catalog.json"
if not CATALOG.exists():
    CATALOG = ROOT / "tests/fixtures/industry-catalog.json"
CAT = json.loads(CATALOG.read_text())
MOD = {m["kind"]: m for m in CAT["modules"]}
REC = {r["id"]: r for r in CAT["recipes"]}
PRICE = CAT["economy"]["market"]["base_prices"]
DISCOUNT = CAT["economy"]["market"]["orbital_earth_return_discount"]
H = 8.64                                  # hours per tick
WARM0, WARM1, WARMCAP = 0.38, 0.155, 1.12
WEAR = 5.5e-5
BASE_STORE = 32.0
DUG = 0.71                                  # of a clean drill, on average: it glazes over and cleaning costs whole ticks (stand)
INFRA, GROUND, HUB = 0.79, 0.08, 0.85       # units built in orbit scored 0.793 and 0.798 of its list price (receipts at ticks 121408, 121426); the docs say 1.10
MAX_UNITS, MAX_ASM = 10_000, 2_048        # units per stationary assembly (doc); spacecraft hold 500 (seen)
TARGET = 8.4e9
CASH, SHIP_COST = 490e6, 5e6
SHIP_T, SHIP_EVERY = 36.0, 80             # tonnes landed per ship, ticks between ships
SCRAP = {"metals": 33.3, "structural_parts": 22.2}       # measured on the first hull taken apart there
LAWS = ("sum", "one_plus", "x1.5", "fixed3")
BOM_KEYS = {"structural_parts": "fab_parts_t", "avionics": "fab_avionics_t", "refined_rare": "fab_rare_t",
            "thorium_isotopes": "fab_thorium_t", "pgms": "fab_pgms_t", "zero_g_semiconductors": "fab_semiconductors_t"}
DISCOUNTED = ("pgms", "refined_rare", "zero_g_semiconductors", "zblan_fiber", "zero_g_biopharma")
RECIPE = {"smelt": "smelt_regolith", "refine": "refine_rare_earths", "thorium": "enrich_thorium_fuel",
          "alloy": "alloy_niobium_nozzles", "parts": "fabricate_parts", "avionics": "fabricate_avionics"}
ORE = {"ore": "regolith", "rare": "rare_earths", "metal": "metals", "sili": "silicon", "pgm": "pgms"}      # the last three are dug as they are, where a body has them


def hub_price(c, mult=1.0):
    return PRICE[c] * mult * (DISCOUNT if c in DISCOUNTED else 1.0)


# ------------------------------------------------------------------ blueprints
class Blueprint:
    def __init__(self, name, **count):
        self.name, self.count = name, {k: v for k, v in count.items() if v}
        if not any(k.startswith("frame_") for k in self.count):
            self.count["frame_static"] = 1
        tot = lambda key: sum(MOD[k][key] * n for k, n in self.count.items())
        self.slots = sum(n for k, n in self.count.items() if not k.startswith("frame_"))
        self.mass, self.cost, self.store = tot("mass_t"), tot("import_cost"), tot("cargo_capacity_t")
        self.batt, self.reject = tot("storage_kwh"), tot("heat_reject_kw")
        self.bom = {c: tot(f) for c, f in BOM_KEYS.items() if tot(f) > 0}
        self.E, self.P, self.F = (self.count.get(k, 0) for k in ("extractor", "processor", "fabricator"))
        self.S, self.N = self.count.get("solar_array", 0), self.count.get("nuclear_core", 0)
        active = ("extractor", "processor", "fabricator", "solar_array", "nuclear_core", "mass_driver")
        self.base_kw = sum(MOD[k]["power_draw_kw"] * n for k, n in self.count.items() if k not in active)
        self.base_heat = sum(MOD[k]["heat_gen_kw"] * n for k, n in self.count.items() if k not in active) + 680.0 * self.N

    def load(self, recipe=None, dig=True):
        """(kW, heat kW, module count) at full duty."""
        kw = heat = 0.0
        n = 0
        if dig and self.E:
            kw, heat = 28.0 * self.E, 22.0 * self.E
        if recipe:
            r = REC[recipe]
            m = r["required_module"]
            n = self.count.get(m, 0)
            kw += MOD[m]["power_draw_kw"] * n * r["energy_multiplier"]
            heat += MOD[m]["heat_gen_kw"] * n * r["heat_multiplier"]
        return kw, heat, n

    def __repr__(self):
        short = {"extractor": "E", "processor": "P", "fabricator": "F", "solar_array": "S", "radiator": "R",
                 "battery_bank": "B", "nuclear_core": "N", "cargo_bay": "C", "mass_driver": "MD"}
        return " ".join(f"{n}{short.get(k, k)}" for k, n in self.count.items() if k != "frame_static")


def rig(name, E=0, P=0, F=0, S=0, R=0, B=0, N=0, C=0, MD=0):
    return Blueprint(name, extractor=E, processor=P, fabricator=F, solar_array=S, radiator=R, battery_bank=B,
                     nuclear_core=N, cargo_bay=C, mass_driver=MD)


# ------------------------------------------------------------------ sites
@dataclass
class Site:
    name: str
    light: object                          # phase tick -> flux
    ambient: float
    grades: dict
    model: str = "linear"                  # A1
    k: float = 10.0
    cycle: int = 82
    reserves: float = float("inf")

    def change(self, tick):
        """Ticks until the light starts or stops, as the site tells it, or None."""
        lit = self.light(tick) > 0
        return next((n for n in range(1, self.cycle + 1) if (self.light(tick + n) > 0) != lit), None)

    def f(self, ore):
        g = self.grades.get(ore, 0.0)
        return g if self.model == "linear" else min(1.0, self.k * g)


def lunar(t):
    return 1.036 * max(0.0, math.sin(2 * math.pi * (t % 82) / 82))


# Malapert ridge, flux against ticks after local sunrise (catalog samples, ticks 119785..119839; linear between them)
RIDGE = [(0, 0.20), (3, 0.327), (6, 0.451), (9, 0.577), (12, 0.697), (17, 0.869), (20, 0.946), (25, 1.018), (28, 1.024),
         (33, 0.972), (36, 0.905), (39, 0.817), (42, 0.710), (47, 0.509), (50, 0.385), (54, 0.22)]


def ridge(t):
    t = t % 82
    if t >= RIDGE[-1][0]:
        return 0.0
    for (a, fa), (b, fb) in zip(RIDGE, RIDGE[1:]):
        if a <= t < b:
            return fa + (fb - fa) * (t - a) / (b - a)
    return 0.0


GRADES = {
    "low": {"regolith": 0.91, "rare_earths": 0.004},
    "medium": {"regolith": 0.91, "rare_earths": 0.02},
    "high": {"regolith": 0.91, "rare_earths": 0.08},
}


def make_site(place="moon", grade="medium", model="linear", **kw):
    g = GRADES[grade] if isinstance(grade, str) else grade
    if place == "moon":
        return Site("moon", lunar, 240.0, g, model, **kw)
    if place == "ridge":
        return Site("ridge", ridge, 220.0, g, model, **kw)
    return Site("kamo", lambda t: 1.0, 215.0, g, model, **kw)       # near-Earth asteroid in constant sun


# ------------------------------------------------------------------ heat
def bus_temp(heat, cap, sink):
    """Steady bus temperature from the published radiator law, louver included."""
    if heat <= 0.0:
        return sink
    lo, hi = sink, 700.0
    for _ in range(26):
        t = 0.5 * (lo + hi)
        q = cap * min(1.0, max(0.045, (t - 268.0) / 18.0)) * (t ** 4 - sink ** 4) / 9.190e9
        lo, hi = (t, hi) if q < heat else (lo, t)
    return hi


def rejectable(cap, sink, t=335.0):
    return cap * (t ** 4 - sink ** 4) / 9.190e9


# The bus between steady states, and the battery. Read off the autonomy stand (data/autonomy_runs.jsonl).
DARK_K = 95.0                             # surroundings and sky of an airless night
LEAK, LEAK_T = 0.011, 0.00075             # kW/K through the insulation: fixed, and per tonne (doc)
SOAK, SOAK_T = 0.9, 0.175                 # kWh/K: 2.2 on the stand (7.4 t), 3.65 from the last readings of the factory lost at Malapert (15.7 t)
CELL_RATE = 0.35                          # most kW a battery gives, per kWh of capacity, while warm (stand)
ONE_WAY = 0.92 ** 0.5                     # a battery loses this much going in, and again coming out
STAND = {"tonnes": 7.4, "idle_kw": 0.3, "pump_kw": 1.5, "work_kw": 82.0, "work_heat": 64.0, "reject": 216.0, "batt": 850.0, "start": 700.0, "gen": 120.0}


def soak(temp, heat, tonnes, reject, env, sink, units=1):
    """Bus temperature after one tick, in the eight steps of the doc. `reject` is zero while the loops are stowed.

    Everything is per unit: `units` machines of one assembly share the fixed part of the leak."""
    leak = LEAK / units + LEAK_T * tonnes
    dt = H / 8 / (SOAK / units + SOAK_T * tonnes)
    for _ in range(8):
        out = 0.0
        if reject and temp > sink:
            out = reject * min(1.0, max(0.045, (temp - 268.0) / 18.0)) * (temp ** 4 - sink ** 4) / 9.190e9
        temp += max(-40.0, dt * (heat - leak * (temp - env) - out))
    return temp


def cell_kw(capacity, temp):
    """Most kW a battery gives. Cold cells are slow, not empty: the energy itself stays (stand, 225 K and 232 K)."""
    d = max(0.0, 238.0 - temp)
    return CELL_RATE * capacity / (1.0 + 0.22 * d + 0.045 * d * d)


def dark_kwh(bp, hold=250.0, idle_heat=0.0):
    """kWh the battery loses per dark tick, at worst: the catalogue's idle draw, and a heater that carries the whole leak.

    The stand's machine turned all its idle draw into heat (idle_heat 1). Nobody has seen ours do it."""
    leak = (LEAK + LEAK_T * bp.mass) * (hold - DARK_K)
    return H * (bp.base_kw + max(0.0, leak - idle_heat * bp.base_kw)) / ONE_WAY


SPARE_TICKS = 5                           # the night gate of rules/ wants the longest night and this much more


def longest_night(site):
    """Dark ticks in a row, over one light cycle."""
    run = best = 0
    for t in range(2 * site.cycle):
        run = 0 if site.light(t) > 0.0 else run + 1
        best = max(best, run)
    return min(best, site.cycle)


def with_banks(make, dark):
    """The rig make(B) with the fewest batteries that outlast the night at the worst draw, or None if no frame holds them."""
    for b in range(0 if not dark else 1, 12):
        bp = make(b)
        if bp.slots > 12:
            return None
        if bp.N or not dark or bp.batt >= (dark + SPARE_TICKS) * math.ceil(dark_kwh(bp)):
            return bp


def stand(src, scenario="lunar_night", ticks=72):
    """What the autonomy stand should answer for a site program, tick by tick. Only its night has a model."""
    if scenario != "lunar_night":
        return []
    ops = [0]
    vm = load(src, "stand", ops)
    m, mem, out = STAND, {}, []
    temp, batt, ratio, health, cmd = 278.0, m["start"], 1.0, 1.0, {}
    for i in range(ticks):
        flux, env = (0.35 - 0.0875 * i, 158.0 - 15.75 * i) if i < 4 else (0.0, DARK_K) if i < 68 else (0.65, 315.0)
        gen = m["gen"] * flux
        ops[0] = 0
        if health > 0.05:                                       # a wreck runs no program and draws no power
            cmd = vm["step_site"]({"tick": i, "solar_flux": flux, "env_temp_k": env, "bus_temp_k": temp, "solar_gen_kw": gen, "health": health,
                                   "base_draw_kw": m["work_kw"], "full_duty_draw_kw": m["work_kw"], "heat_gen_kw": m["work_heat"], "heat_reject_kw": 180.0,
                                   "battery_kwh": batt, "battery_cap_kwh": m["batt"], "storage_cap_t": 62.0, "last_power_ratio": ratio,
                                   "ticks_to_lighting_change": (4 if i < 4 else 68 if i < 68 else 150) - i}, mem)
        heater, duty = cmd.get("heater_kw", 0.0), cmd.get("duty_cycle", 0.0)
        duty = duty if duty >= 0.05 else 0.0
        pumps = bool(cmd.get("coolant_loop", 3))
        want = (max(m["idle_kw"], m["work_kw"] * duty) + heater + m["pump_kw"] * pumps) * H
        have = gen * H + min(batt * ONE_WAY, cell_kw(m["batt"], temp) * H)
        ratio = min(1.0, have / want) if health > 0.05 else 0.0
        net = gen * H - want * ratio
        if health > 0.05:
            batt = min(m["batt"], batt + net * ONE_WAY) if net >= 0.0 else max(0.0, batt + net / ONE_WAY)
        flow = m["reject"] * pumps * (1.0 if ratio > 0.0 else 0.1)
        temp = soak(temp, (max(m["idle_kw"], m["work_heat"] * duty) + heater) * ratio, m["tonnes"], flow, env, min(env, 275.0))
        health = max(0.0, health - (FREEZE if temp < 218.0 else 0.0) - (0.28 if temp > 395.0 else 0.0))
        out.append({"tick": i, "bus_temp_k": temp, "battery_kwh": batt, "heater_kw": heater, "power_ratio": ratio, "health": health, "ops": ops[0]})
    return out


# ------------------------------------------------------------------ steady growth
def output(bp, task, site):
    """Average useful batches (or tonnes dug at grade 1) per tick and unit, over one light cycle."""
    recipe = RECIPE.get(task)
    kw, heat, n = bp.load(recipe, dig=task in ORE)
    if not kw:
        return 0.0
    cool = rejectable(bp.reject, site.ambient) - bp.base_heat
    warm = total = 0.0
    streak = 0
    for lap in range(2):                                   # second lap: past the first warm-up
        total = 0.0
        for t in range(site.cycle):
            flux = site.light(t)
            gen = 120.0 * bp.S * flux + 320.0 * bp.N
            duty = max(0.0, min(1.0, (0.99 * gen - bp.base_kw) / kw, (cool - 4.0 * bp.S * flux) / heat))
            if duty <= 0.0:
                streak = 0
                continue
            warm = min(WARMCAP, WARM0 + WARM1 * streak) if recipe else 1.0
            streak += 1
            total += duty * warm
    return total / site.cycle * (n if recipe else 2.4 * DUG * bp.E)


def needs(bom, site, import_av=False):
    """Batches and ore per tick that make this much of each BOM material per tick."""
    parts, av = bom.get("structural_parts", 0.0), 0.0 if import_av else bom.get("avionics", 0.0)
    b = {"parts": parts / 1.25, "avionics": av / 0.65}
    rr = 0.35 * b["avionics"] + bom.get("refined_rare", 0.0)
    b["refine"], b["thorium"] = rr / 0.48, bom.get("thorium_isotopes", 0.0) / 0.35
    metals = 1.4 * b["parts"] + 0.3 * b["avionics"] - 0.3 * b["refine"] - 0.4 * b["thorium"]
    silicon = 0.3 * b["parts"] + 0.8 * b["avionics"]
    b["smelt"] = max(metals / 1.1, silicon / 0.55, 0.0)
    b["ore"] = 3.2 * b["smelt"] + 1.5 * b["thorium"]
    b["rare"] = 1.6 * b["refine"] + 2.0 * b["thorium"]
    return b


TASKS = ("ore", "rare", "smelt", "refine", "thorium", "parts", "avionics")


def growth(site, lib, import_av=False, wear=5.0, iters=36):
    """Largest balanced growth rate per tick and the unit mix that has it."""
    cap = {t: output(lib[t], t, site) * (site.f(ORE[t]) if t in ORE else 1.0) for t in TASKS if t in lib}
    if any(cap[t] <= 0 for t in ("ore", "smelt", "parts")):
        return 0.0, {}
    dead = {t for t, c in cap.items() if c <= 0}

    def radius(lam):
        n = {t: 1.0 for t in cap if t not in dead}
        rho = 0.0
        for _ in range(40):
            bom = {}
            for t, k in n.items():
                for c, x in lib[t].bom.items():
                    extra = 0.4 * WEAR * wear if c == "structural_parts" else 0.0
                    bom[c] = bom.get(c, 0.0) + k * x * (lam + extra)
            b = needs(bom, site, import_av)
            if any(b[t] > 0 and (t not in n) for t in TASKS):
                return float("inf"), n
            new = {t: b[t] / cap[t] for t in n}
            size = sum(new.values())
            prev, rho = rho, size / sum(n.values())
            n = {t: v / size for t, v in new.items()} if size else n
            if abs(rho - prev) < 1e-7:
                break
        return rho, n

    lo, hi = 0.0, 1.0
    if radius(1e-6)[0] >= 1.0:
        return 0.0, {}
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        lo, hi = (mid, hi) if radius(mid)[0] < 1.0 else (lo, mid)
    return lo, radius(lo)[1]


def options(task, site, slots=12, nuclear=False, keep=14, max_mass=1e9):
    """Balanced blueprints for one task, cheapest per unit of output first."""
    out = []
    dark = longest_night(site)
    kind = "E" if task in ORE else ("P" if task in ("smelt", "refine", "thorium") else "F")
    for a in range(1, slots):
        for r in range(1, slots - a):
            for n in ((0, 1, 2) if nuclear else (0,)):
                for s in range(0, slots - a - r - n + 1):
                    if s == 0 and n == 0:
                        continue
                    bp = with_banks(lambda b: rig(task, S=s, R=r, B=b, N=n, **{kind: a}), dark)
                    if bp is None or bp.slots > slots:
                        continue
                    y = output(bp, task, site)
                    if y <= 0.05 or bp.mass > max_mass:
                        continue
                    ore = needs(bp.bom, site)
                    work = sum(ore[t] for t in ("smelt", "refine", "parts", "avionics")) + ore["ore"] / 2.4 + \
                        ore["rare"] / 2.4 / max(site.f("rare_earths"), 0.02) + 30 * bp.bom.get("thorium_isotopes", 0.0)
                    out.append((work / y, bp))
    out.sort(key=lambda x: x[0])
    return [bp for _, bp in out[:keep]]


def search(site, slots=12, nuclear=False, import_av=False, rounds=2, keep=10, max_mass=1e9):
    """Coordinate descent over the balanced blueprints of every task."""
    opt = {t: options(t, site, slots, nuclear, keep, max_mass) for t in TASKS if t != "thorium" or nuclear}
    lib = {t: o[0] for t, o in opt.items()}
    best = growth(site, lib, import_av, iters=20)[0]
    for _ in range(rounds):
        before = best
        for t, o in opt.items():
            for bp in o[1:]:
                trial = dict(lib, **{t: bp})
                g = growth(site, trial, import_av, iters=20)[0]
                if g > best + 1e-6:
                    best, lib = g, trial
        if best - before < 1e-6:
            break
    return best, lib


def mixed_growth(site, bp, import_av=False, wear=5.0):
    """Growth of one mixed blueprint: several assemblies of it, each held on one recipe."""
    out = {}
    for t in ("smelt", "refine", "parts", "avionics"):
        kw, heat, n = bp.load(RECIPE[t], dig=True)
        cool = rejectable(bp.reject, site.ambient) - bp.base_heat - 4.0 * bp.S
        share = sum(max(0.0, min(1.0, (118.8 * bp.S * site.light(x) - bp.base_kw) / kw, cool / heat))
                    for x in range(site.cycle)) / site.cycle
        out[t] = (share * n * 1.10, share * 2.4 * bp.E)
    if min(v[0] for v in out.values()) <= 0 or bp.E == 0:
        return 0.0
    bom = {c: x * (1 + (0.0)) for c, x in bp.bom.items()}
    b = needs(bom, site, import_av)                       # work per unit built
    units = sum(b[t] / out[t][0] for t in out)            # unit-ticks of recipe work
    dig = b["ore"] / site.f("regolith") + (b["rare"] / site.f("rare_earths") if b["rare"] else 0.0)
    units_dig = dig / min(v[1] for v in out.values())
    return 1.0 / max(units, units_dig) - 0.4 * WEAR * wear


def search_mixed(site, import_av=False):
    best = (0.0, None)
    dark = longest_night(site)
    for e in range(1, 8):
        for p in range(1, 6):
            for f in range(1, 6):
                for s in range(1, 8):
                    for r in range(1, 5):
                        bp = with_banks(lambda b: rig("mixed", E=e, P=p, F=f, S=s, R=r, B=b), dark)
                        if bp is None or bp.slots != 12:
                            continue
                        g = mixed_growth(site, bp, import_av)
                        if g > best[0]:
                            best = (g, bp)
    return best


# ------------------------------------------------------------------ simulator
VM_BUILTINS = {"abs": abs, "min": min, "max": max, "sum": sum, "len": len, "int": int, "float": float, "bool": bool,
               "round": round, "range": range, "clamp": lambda x, lo, hi: max(lo, min(hi, x)), "math": math,
               "sqrt": math.sqrt, "floor": math.floor, "ceil": math.ceil, "exp": math.exp, "log": math.log}
PROGRAM = ROOT / "flight_sw" / "miner_v6.py"
MOST_OPS = 1045                           # `load` counted this for the longest tick the stand has run, and about 1,450 for one it refused (its own limit is 2,400)


class Count(ast.NodeTransformer):
    """Calls _op() for every statement and expression that is evaluated."""

    def visit(self, node):
        name = node.func if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) else None
        self.generic_visit(node)
        if name:
            node.func = name
        if isinstance(node, ast.stmt) and not isinstance(node, ast.FunctionDef):
            return [ast.Expr(ast.Call(ast.Name("_op", ast.Load()), [ast.Constant(None)], [])), node]
        if isinstance(node, ast.expr) and isinstance(getattr(node, "ctx", None), (ast.Load, type(None))) and not isinstance(node, ast.Attribute):
            return ast.Call(ast.Name("_op", ast.Load()), [node], [])
        return node


def load(src, name, count=None):
    """The functions of a program, with only the VM builtins in scope. `count`, a list of one number, counts its operations.

    The flight computer hands a function copies: what it writes into a dict or list it was given is lost (stand)."""
    tree = ast.parse(src)
    own = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in own:
            n.args = [ast.Call(ast.Name("_copy", ast.Load()), [x], []) for x in n.args]
    if count is not None:
        tree = Count().visit(tree)

    def op(x):
        count[0] += 1
        return x

    env = {"__builtins__": dict(VM_BUILTINS, _op=op, _copy=lambda x: x.copy() if isinstance(x, (dict, list)) else x)}
    exec(compile(ast.fix_missing_locations(tree), name, "exec"), env)
    return env


def program(role, path=None):
    """step_site of the site program for one role, with only the VM builtins in scope."""
    if role in ("vent", "dump", "pgm", "strip"):                      # these run on programs of their own
        path = PROGRAM.with_name({"pgm": "miner_v7.py", "strip": "miner_v15.py"}.get(role, "valve_v1.py"))
    src = (path or PROGRAM).read_text().replace('return "auto"', f'return "{role}"', 1)
    return load(src, f"miner[{role}]")["step_site"]


NIGHT_K = 195.0                           # the last bus temperature of the factory lost at Malapert; its surroundings are at DARK_K
REPAIR_KWH = 15.0                         # a repair off Earth is refused without this much power (same receipt)
FREEZE = 0.30                             # health per tick once the battery cells crack (measured at Malapert, tick 135845)


@dataclass
class Assembly:
    bp: Blueprint
    task: str
    units: int
    streak: int = 0
    recipe: str = None
    batt: float = None                     # kWh per unit
    temp: float = 290.0
    health: float = 1.0
    mem: dict = field(default_factory=dict)
    draw: float = 0.0
    hgen: float = 0.0
    hrej: float = 0.0
    label: str = ""
    bound: bool = True                     # has a site program

    def __post_init__(self):
        self.batt = self.bp.batt * 0.9 if self.batt is None else self.batt


class Complex:
    """Every assembly at one node, one shared inventory, stepped once per tick."""

    def __init__(self, site, lib, seed=(), cargo=None, wear=5.0, basis="import", cash=0.0, bank=None, start_tick=0, law="sum",
                 idle_heat=1.0, idle_kw=None, path=None, pool=False, draw=1.0):
        self.pool = pool                                  # one charge for all machines, as at Malapert; see `share`
        self.draw = draw                                  # true draw at work over what the sensor reports (Malapert: 1.5)
        self.idle_kw = idle_kw                            # draw of a unit at rest; None is the catalogue's, the stand's machine took 0.3
        self.path = path                                  # another site program than PROGRAM
        self.idle_heat = idle_heat                        # share of the idle draw that warms the bus in the dark
        self.site, self.lib, self.wear, self.basis, self.cash = site, lib, wear, basis, cash
        self.bank_bp = bank
        self.tick = start_tick
        self.inv = {}
        self.asms = []
        self.reserves = site.reserves
        self.led = {k: {} for k in ("in", "mined", "made", "used", "built", "repaired", "vented", "thrown")}
        self.energy = {"gen": 0.0, "used": 0.0, "curtailed": 0.0, "loss": 0.0, "stored0": 0.0}
        self.hub = {}
        self.prog = {}
        self.law, self.used_builds = law, 0
        self.landed = start_tick
        self.wrecks = 0                                   # landed ships waiting to be scrapped
        for bp, task, units in seed:
            self.asms.append(Assembly(bp, task, units))
        self.energy["stored0"] = self.stored()
        for c, t in (cargo or {}).items():
            self.add(c, t, "in")

    # -- books
    def stored(self):
        return sum(a.batt * a.units for a in self.asms)

    def add(self, c, t, why):
        self.inv[c] = self.inv.get(c, 0.0) + t
        self.led[why][c] = self.led[why].get(c, 0.0) + t

    def take(self, c, t, why):
        have = self.inv.get(c, 0.0)
        if t > have * (1 + 1e-9) + 1e-9:
            raise ValueError(f"tick {self.tick}: {why} wants {t:.4f} t of {c}, have {have:.4f}")
        self.inv[c] = max(0.0, have - t)
        self.led[why][c] = self.led[why].get(c, 0.0) + t

    def cap(self):
        return BASE_STORE + sum(a.bp.store * a.units for a in self.asms)

    def used(self):
        return sum(self.inv.values())

    # -- expansion
    def affordable(self, bp):
        return int(min(self.inv.get(c, 0.0) / x for c, x in bp.bom.items()) + 1e-9)

    def fabs(self):
        return sum(a.bp.F * a.units for a in self.asms if a.health > 0.05)

    def build_cap(self):
        """Units this node may still build this tick (A7)."""
        f = self.fabs()
        cap = {"sum": f, "one_plus": 1 + f, "x1.5": int(1.5 * f), "fixed3": 3}[self.law] if f else 0
        return cap - self.used_builds

    def land(self, kits, cargo, scrap=True):
        """One ship: its kits start work, its cargo joins the stock, and the hull waits for the scrapper."""
        for bp, task, units in kits:
            same = next((a for a in self.asms if a.bp is bp and a.task == task), None)
            if same is None:
                same = Assembly(bp, task, 0, batt=0.0)
                self.asms.append(same)
            same.batt = same.batt * same.units / (same.units + units)          # machines are unpacked with empty batteries
            same.units += units
        for c, t in cargo.items():
            self.add(c, t, "in")
        self.wrecks += bool(scrap)
        self.landed = self.tick

    def scrap(self):
        """Scrap landed hulls. Waits three ticks for room, then takes what fits: the rest is lost."""
        while self.wrecks:
            fit = min(1.0, max(0.0, self.cap() - self.used()) / sum(SCRAP.values()))
            if fit < 1.0 and self.tick - self.landed < 3:
                break
            self.wrecks -= 1
            for c, t in SCRAP.items():
                self.add(c, t * fit, "in")

    def build(self, bp, task, units):
        """expand_facility, or build_assembly for a new blueprint. Exact BOM or an error."""
        if not self.fabs():
            raise ValueError("no fabricator at the node")
        if units > self.build_cap():
            raise ValueError(f"local fabricator/shipyard throughput cap at '{self.site.name}' insufficient for +{units} units "
                             f"({self.used_builds} used + {units} requested > {self.build_cap() + self.used_builds} builds/tick; "
                             "expand your fabricator/shipyard first!)")
        self.used_builds += units
        for c, x in bp.bom.items():
            if self.inv.get(c, 0.0) + 1e-9 < x * units:
                raise ValueError(f"short of {c}")
        while units > 0:
            home = next((a for a in self.asms if a.bp is bp and a.task == task and a.units < MAX_UNITS), None)
            if home is None:
                if len(self.asms) >= MAX_ASM:
                    raise ValueError("assembly limit")
                home = Assembly(bp, task, 0, batt=0.0)
                self.asms.append(home)
            k = min(units, MAX_UNITS - home.units)
            for c, x in bp.bom.items():
                self.take(c, x * k, "built")
            home.batt = home.batt * home.units / (home.units + k)      # new units arrive empty
            home.health = (home.health * home.units + k) / (home.units + k)
            home.units += k
            units -= k

    def share(self, kwh):
        """One charge for the whole site, as seen at Malapert: batteries fill, and empty, one assembly after another."""
        for a in self.asms:
            if a.health <= 0.05:
                continue
            if kwh >= 0.0:
                put = min(kwh, (a.bp.batt - a.batt) * a.units / ONE_WAY)
                a.batt += put * ONE_WAY / a.units
            else:
                put = -min(-kwh, a.batt * a.units * ONE_WAY)
                a.batt = max(0.0, a.batt + put / ONE_WAY / a.units)
            kwh -= put

    # -- one tick
    def telemetry(self, a, flux, cap, used):
        bp = a.bp
        kw, heat, _ = bp.load(a.recipe, dig=a.task in ORE)
        u = a.units
        t = {"tick": self.tick, "solar_flux": flux, "env_temp_k": self.site.ambient, "bus_temp_k": a.temp,
             "solar_gen_kw": 120.0 * bp.S * flux * u, "nuclear_gen_kw": 320.0 * bp.N * u, "base_draw_kw": (bp.base_kw + kw) * u,        # the full draw, as on the stand
             "full_duty_draw_kw": (bp.base_kw + kw) * u, "heat_gen_kw": a.hgen * u, "heat_reject_kw": a.hrej * u,
             "battery_kwh": a.batt * u, "battery_cap_kwh": bp.batt * u, "health": a.health, "recipe_streak": a.streak,
             "ticks_to_lighting_change": self.site.change(self.tick), "loop_a_kpa": 250.0, "loop_b_kpa": 250.0, "storage_used_t": used, "storage_cap_t": cap,
             "repair_parts_needed_t": 0.4 * (1 - a.health) * bp.bom["structural_parts"] * u}
        for c, x in self.inv.items():
            t["inv_" + c] = x
        for o in ("regolith", "water_ice", "rare_earths"):
            t["dep_" + o] = self.site.grades.get(o, 0.0)
        return t

    def step(self):
        site, flux = self.site, self.site.light(self.tick)
        cap = self.cap()
        self.used_builds = 0
        self.scrap()
        for a in self.asms:
            bp, u = a.bp, a.units
            if not a.bound or a.health <= 0.05:                       # not started yet, or a wreck
                continue
            if a.task not in self.prog:
                self.prog[a.task] = program(a.task, self.path)
            cmd = self.prog[a.task](self.telemetry(a, flux, cap, self.used()), a.mem)
            duty = max(0.0, min(1.5, cmd.get("duty_cycle", 0.0))) if cmd.get("enabled", True) else 0.0
            if a.task in RECIPE:
                if cmd.get("recipe") != a.recipe:
                    a.recipe, a.streak = cmd.get("recipe"), 0
            for c, t in cmd.get("vent", {}).items():
                self.take(c, min(t, self.inv.get(c, 0.0)), "vented")

            # work wanted, limited by inputs and by room
            digging = a.task in ORE
            kw, heat, n = bp.load(a.recipe, dig=digging)
            throttle = min(1.0, max(0.0, 1.0 - (a.temp - 345.0) / 65.0))
            duty *= throttle
            warm = min(WARMCAP, WARM0 + WARM1 * a.streak)
            if a.recipe and duty > 0:
                r = REC[a.recipe]
                most = min(self.inv.get(c, 0.0) / (x * n * u * warm) for c, x in r["inputs"].items())
                duty = min(duty, most)

            # energy, per unit
            gen = (120.0 * bp.S * flux + 320.0 * bp.N) * H
            heater = cmd.get("heater_kw", 0.0) / max(u, 1)
            base = bp.base_kw if self.idle_kw is None else self.idle_kw
            kw *= self.draw
            fixed, want = (base + heater) * H, duty * kw * H
            have = sum(b.batt * b.units for b in self.asms if b.health > 0.05) / u if self.pool else a.batt
            avail = gen + (have * ONE_WAY if self.pool else min(a.batt * ONE_WAY, cell_kw(bp.batt, a.temp) * H))
            if fixed + want > avail:
                duty *= max(0.0, avail - fixed) / want if want else 0.0
                want = duty * kw * H
            spent = min(avail, fixed + want)
            left = gen - spent
            if self.pool:
                self.share(left * u)
            elif left >= 0:
                store = min(left, (bp.batt - a.batt) / ONE_WAY)
                a.batt += ONE_WAY * store
                self.energy["loss"] += (1.0 - ONE_WAY) * store * u
                self.energy["curtailed"] += (left - store) * u
            else:
                a.batt = max(0.0, a.batt + left / ONE_WAY)
                self.energy["loss"] -= left * (1.0 / ONE_WAY - 1.0) * u
            self.energy["gen"] += gen * u
            self.energy["used"] += spent * u

            # production
            room = cap - self.used()
            if digging and duty > 0:
                ore = cmd.get("extract_target", ORE[a.task])
                dug = min(2.4 * DUG * bp.E * u * duty * site.f(ore), max(0.0, room), self.reserves)
                self.reserves -= dug
                self.add(ore, dug, "mined")
            if a.recipe:
                if duty > 0.01:
                    r = REC[a.recipe]
                    b = duty * warm * n * u
                    gain = sum(r["outputs"].values()) - sum(r["inputs"].values())
                    if gain > 0:
                        b = min(b, max(0.0, room) / gain)
                    for c, x in r["inputs"].items():
                        self.take(c, min(x * b, self.inv.get(c, 0.0)), "used")
                    for c, x in r["outputs"].items():
                        self.add(c, x * b, "made")
                    a.streak += 1
                else:
                    a.streak = 0

            # heat, wear, repair
            alive = min(1.0, avail / fixed) if fixed else 1.0          # an unpowered machine makes no heat of its own
            dark = flux <= 0.0
            idle = bp.base_heat + 4.0 * bp.S * flux if duty > 0.0 else self.idle_heat * base + 680.0 * bp.N     # an array at rest does not warm the bus (stand)
            a.hgen = (idle + heater) * alive + duty * heat
            loops = {0: 0.0, 1: 0.5, 2: 0.5, 3: 1.0}[cmd.get("coolant_loop", 3)]
            env = DARK_K if dark else site.ambient
            a.temp = soak(a.temp, a.hgen, bp.mass, bp.reject * loops * (1.0 if alive > 0.0 else 0.1), env, env, u)
            a.hrej = bp.reject * loops * max(0.0, a.temp ** 4 - env ** 4) / 9.190e9
            a.health -= WEAR * self.wear * duty ** 2.6 + (0.28 if a.temp > 395.0 else 0.0) + (FREEZE if a.temp < 218.0 else 0.0)
            if a.health < 0.75 and avail * u >= REPAIR_KWH:                                       # repair_assembly by order, or auto_repair
                p = 0.1 * bp.bom["structural_parts"] * u
                k = min(1.0, self.inv.get("structural_parts", 0.0) / p)
                self.take("structural_parts", p * k, "repaired")
                a.health = min(1.0, a.health + 0.25 * k)
        self.tick += 1

    # -- worth
    def unit_worth(self, bp):
        if self.basis == "import":
            return INFRA * bp.cost
        if self.basis == "bom":
            return INFRA * sum(PRICE[c] * x for c, x in bp.bom.items())
        return 0.0

    def infra(self):
        return sum(self.unit_worth(a.bp) * a.units for a in self.asms if a.health > 0.05)

    def value(self):
        ground = sum(GROUND * PRICE[c] * t for c, t in self.inv.items())
        hub = sum(HUB * hub_price(c) * t for c, t in self.hub.items())
        return self.cash + self.infra() + ground + hub

    def mass_error(self):
        """Tonnes unaccounted for, over every commodity."""
        bad = 0.0
        L = self.led
        for c in set(self.inv) | {c for book in L.values() for c in book}:
            g = lambda k: L[k].get(c, 0.0)
            net = g("in") + g("mined") + g("made") - g("used") - g("built") - g("repaired") - g("vented") - g("thrown")
            bad = max(bad, abs(net - self.inv.get(c, 0.0)))
        return bad

    def energy_error(self):
        e = self.energy
        return e["gen"] + e["stored0"] - e["used"] - e["curtailed"] - e["loss"] - self.stored()


BANK = rig("bank_v1", S=11, R=1)          # the most appraised value per tonne of parts that still cools itself


BANKS = {"solar": BANK, "fabricator": rig("bank_f", F=11, R=1), "mass_driver": rig("bank_md", MD=11, R=1)}


def plan_growth(cx, mix_full, mix_import, switch_units, starters=None):
    """Reference planner: it knows the true grade. Builds what the balanced mix lacks most. Returns units built."""
    built = 0
    units = sum(a.units for a in cx.asms if a.task != "bank")
    if units >= switch_units:
        k = min(cx.affordable(cx.bank_bp), cx.build_cap())
        if k > 0:
            cx.build(cx.bank_bp, "bank", k)
        return k
    for _ in range(12):
        if cx.build_cap() <= 0:
            break
        bought = cx.inv.get("avionics", 0.0) > 8.0 + 2.0 * units        # imports still cover the next ticks of growth
        mix = mix_import if bought or not mix_full else mix_full
        have = {}
        for a in cx.asms:
            if a.task in cx.lib:
                have[a.task] = have.get(a.task, 0.0) + a.units * (a.bp.E + a.bp.P + a.bp.F)
        want = {t: x * (cx.lib[t].E + cx.lib[t].P + cx.lib[t].F) for t, x in mix.items() if x > 1e-9}
        level = {t: have.get(t, 0.0) / want[t] for t in want}
        flow = {t: have.get(t, 0.0) for t in TASKS}
        feeds = (("ore", "regolith", 3.2 * flow["smelt"]), ("rare", "rare_earths", 1.6 * flow["refine"]),
                 ("smelt", "metals", 1.4 * flow["parts"]), ("refine", "refined_rare", 0.35 * flow["avionics"]))
        for t, c, eats in feeds:                          # stock in ticks of use corrects the planned mix
            if t in level and eats > 0:
                level[t] *= max(0.8, min(1.6, 0.8 + 0.1 * cx.inv.get(c, 0.0) / eats))
        order = sorted(level, key=level.get)
        t = order[0]
        bp = cx.lib[t]
        if starters and t in starters and not have.get(t) and cx.affordable(bp) < 1:
            bp = starters[t]
        size = bp.E + bp.P + bp.F
        goal = 1.05 * level[order[1]] if len(order) > 1 else level[t] * 1.5
        k = max(1, math.ceil((goal - level[t]) * want[t] / size))
        k = min(k, cx.affordable(bp), cx.build_cap())
        if k <= 0:
            break
        cx.build(bp, t, k)
        built += k
    return built


# ------------------------------------------------------------------ ships
def small(site, E=4, P=2, F=2):
    """Small rigs for the first ticks, sized so that each carries its own power, cooling and night battery."""
    dark = longest_night(site)
    out = {}
    for task, kind, n in (("ore", "E", E), ("smelt", "P", P), ("parts", "F", F)):
        best = None
        for r in range(1, 4):
            for s in range(1, 8):
                bp = with_banks(lambda b: rig(task + "_s", S=s, R=r, B=b, **{kind: n}), dark)
                if bp is None:
                    continue
                y = output(bp, task, site)
                if (best is None or y / (bp.mass + 3) > best[0]):
                    best = (y / (bp.mass + 3), bp)
        out[task] = best[1]
    out["rare"], out["refine"], out["avionics"] = out["ore"], out["smelt"], out["parts"]
    return out


# shares of the free tonnes of a ship: (avionics, silicon, parts)
LOADS = {"avionics": (1.0, 0.0, 0.0), "avionics+silicon": (0.78, 0.22, 0.0), "half": (0.55, 0.22, 0.23),
         "parts": (0.25, 0.0, 0.75), "parts+silicon": (0.22, 0.22, 0.56), "even": (0.5, 0.0, 0.5)}


def ship(load, kits=()):
    free = SHIP_T - sum(bp.mass * n for bp, _, n in kits)
    if free < 0:
        raise ValueError("kits do not fit one ship")
    a, s, p = LOADS[load]
    return list(kits), {c: round(free * x, 1) for c, x in (("avionics", a), ("silicon", s), ("structural_parts", p)) if x}


def fleet(site, loads, factories=1, F=2):
    """Ships in order. The first `factories` ships each carry one small factory kit."""
    kit = small(site, F=F)["parts"]
    return [ship(x, [(kit, "parts", 1)] if i < factories else ()) for i, x in enumerate(loads)]


DEFAULT_LOADS = ("half",) + ("avionics+silicon",) * 5        # when hulls are scrapped
PLAIN_LOADS = ("parts",) * 3 + ("even",) * 3                  # when they are not


def daylight(site, t, ahead=10):
    """Is it light now and for the next ticks? New machines start with empty batteries."""
    return all(site.light(x) > 0 for x in range(t, t + ahead))


def run(site, lib, ships, every=SHIP_EVERY, scrap=True, switch_units=20_000, law="sum", target=TARGET, limit=2500,
        cash=None, basis="import", wear=5.0, bank=BANK, trace=None, start_tick=0, starters=None, planner=None):
    """Land the ships one by one, grow, then bank. Returns (ticks from first landing to target or None, complex).

    `planner(cx, i)` replaces the reference planner when given."""
    full = growth(site, lib, wear=wear)[1]
    imp = growth(site, lib, import_av=True, wear=wear)[1]
    cash = CASH - SHIP_COST * len(ships) if cash is None else cash
    cx = Complex(site, lib, (), {}, wear=wear, basis=basis, cash=cash, bank=bank, start_tick=start_tick, law=law)
    starters = starters or small(site)
    waiting = []
    for i in range(limit):
        if i % every == 0 and i // every < len(ships):
            waiting.append(ships[i // every])
        sunny = daylight(site, cx.tick)
        while waiting and (sunny or planner):              # a machine unpacked in the dark freezes
            cx.land(*waiting.pop(0), scrap=scrap)
            cx.scrap()
        if planner:
            planner(cx, i)
        elif daylight(site, cx.tick, 18):
            plan_growth(cx, full, imp, switch_units, starters)
        cx.step()
        if trace is not None and i % trace[0] == 0:
            trace[1].append((i, sum(a.units for a in cx.asms), cx.value()))
        if cx.value() >= target:
            return i + 1, cx
    return None, cx


def best_loads(site, lib, n=6, goal=None, choices=tuple(LOADS), rounds=1, **kw):
    """Coordinate descent over what each ship carries: fewest ticks to $150M of plant (ships still matter then)."""
    goal = goal or 150e6
    loads = list((DEFAULT_LOADS if kw.get("scrap", True) else PLAIN_LOADS)[:n])
    test = lambda x, lim: run(site, lib, fleet(site, x), target=goal, limit=lim, cash=0.0, switch_units=10 ** 9, **kw)
    t, cx = test(loads, 900)
    best = (t or 900, -cx.value())
    for _ in range(rounds):
        for i in range(n):
            for c in choices:
                if c == loads[i]:
                    continue
                trial = loads[:i] + [c] + loads[i + 1:]
                t, cx = test(trial, best[0])
                score = (t or best[0], -cx.value())
                if score < best:
                    best, loads = score, trial
    return best[0], loads


def best_switch(site, lib, ships, grid=(8000, 15000, 25000), **kw):
    """Coarse search of when to stop growing and start banking. Returns (ticks, switch, complex)."""
    best = (10 ** 9, None, None)
    for s in grid:
        t, cx = run(site, lib, ships, switch_units=s, **dict(kw, limit=min(kw.get("limit", 3000), best[0])))
        if t and t < best[0]:
            best = (t, s, cx)
    return best


# ------------------------------------------------------------------ side questions
def leader():
    total, assets = 2_728_000, 8_379_765_947.42
    print(f"assets per tonne extracted ${assets / total:,.2f}")
    caps = {}
    for e in range(0, 13):
        for c in range(0, 13 - e):
            for p in range(0, 13 - e - c):                 # processor or fabricator, 10 t each
                caps.setdefault(24 + 8 * e + 38 * c + 10 * p, f"{e}E {c}C {p}P/F")
    fits = [(total // cap, cap, d) for cap, d in sorted(caps.items()) if total % cap == 0 and total // cap <= 20_000]
    print("storage-limited, whole units:", "; ".join(f"{n} units x {c} t ({d})" for n, c, d in fits) or "none")
    print("10,000 units would need", total / 10_000, "t each: no blueprint, capacities are whole tonnes")
    for f in (0.11, 0.22, 0.31, 0.44, 0.62, 0.88):
        print(f"  reserve-limited: {f:.2f} x {total / f:,.0f} t")
    print("one commodity at a hub, multiplier needed:",
          {c: round(assets / total / (HUB * hub_price(c)), 2) for c in ("rare_earths", "metals", "silicon", "structural_parts",
                                                                       "thorium_isotopes", "pgms", "refined_rare")})
    print("one commodity on the ground, multiplier needed:",
          {c: round(assets / total / (GROUND * PRICE[c]), 2) for c in ("thorium_isotopes", "pgms", "refined_rare", "avionics")})
    b = needs(BANK.bom, make_site())
    raw = b["ore"] + b["rare"]
    print(f"infrastructure: one {BANK!r} unit takes {raw:.1f} t of ore and is worth ${INFRA * BANK.cost:,.0f}: "
          f"${INFRA * BANK.cost / raw:,.0f} per tonne mined; {assets / (INFRA * BANK.cost):,.0f} units = the leader's assets")


def products(site=None):
    """Value per tonne of ore mined and per extractor-tick, for each thing a mine can end up as."""
    site = site or make_site()
    rows = []

    def row(name, usd, reg, rare):
        dug = reg + rare
        ext = reg / 2.4 / site.f("regolith") + (rare / 2.4 / site.f("rare_earths") if rare else 0.0)
        rows.append((usd / ext, name, usd / dug, ext))

    hub = lambda c: HUB * hub_price(c)
    row("raw regolith at hub", hub("regolith"), 1, 0)
    row("raw rare_earths at hub", hub("rare_earths"), 0, 1)
    row("metals + silicon at hub", 1.1 * hub("metals") + 0.55 * hub("silicon"), 3.2, 0)
    row("metals + silicon + lox at hub", 1.1 * hub("metals") + 0.55 * hub("silicon") + 1.12 * hub("lox"), 3.2, 0)
    row("refined_rare at hub", 0.48 * hub("refined_rare"), 0, 1.6)
    row("thorium (enriched) at hub", 0.35 * hub("thorium_isotopes"), 1.5, 2.0)
    for c, bom in (("structural_parts", {"structural_parts": 1.0}), ("avionics", {"avionics": 1.0})):
        b = needs(bom, site)
        row(c + " at hub", hub(c), b["ore"], b["rare"])
        row(c + " on the ground", GROUND * PRICE[c], b["ore"], b["rare"])
    for kind in ("solar_array", "radiator", "extractor", "processor", "fabricator", "cargo_bay", "landing_pad",
                 "propellant_tank", "sensor_suite", "comms_relay", "mass_driver", "nuclear_core"):
        bp = Blueprint(kind, **({kind: 12} if kind == "radiator" else {kind: 11, "radiator": 1}))
        b = needs(bp.bom, site)
        row(f"built {kind}", INFRA * bp.cost, b["ore"], b["rare"])
    return sorted(rows, reverse=True)


def driver(bp, site, v=1703.0):
    """(tonnes per tick and unit, kWh per tonne)."""
    e = 0.5 * 1000.0 * v * v / (3.6e6 * 0.62)
    flux = sum(site.light(t) for t in range(site.cycle)) / site.cycle
    lit = [t for t in range(site.cycle) if site.light(t) > 0]
    per = [min(25.0 * bp.count.get("mass_driver", 0), bp.batt / e, max(0.0, (120 * bp.S * site.light(t) - bp.base_kw) * H * 0.92 / e))
           for t in lit]
    return sum(per) / site.cycle, e


def hub_store(c, usd=TARGET - CASH):
    """Tonnes of a product worth `usd` at a price-multiplier-1 hub, and the orbital silos (8 bays) that hold it."""
    t = usd / (HUB * hub_price(c))
    silo = Blueprint("silo", frame_static=0, frame_orbital=1, cargo_bay=8)
    n = t / silo.store
    return t, n, n * silo.mass


# ------------------------------------------------------------------ command line
def describe(bp, task, site):
    kw, heat, _ = bp.load(RECIPE.get(task), dig=task in ORE)
    peak = max(site.light(t) for t in range(site.cycle))
    hot = bus_temp(bp.base_heat + 4 * bp.S * peak + heat, bp.reject, site.ambient)
    return (f"{task:9s} {bp!r:18s} {bp.mass:5.1f} t  power {bp.base_kw + kw:5.0f}/{120 * bp.S * peak + 320 * bp.N:5.0f} kW  "
            f"heat {bp.base_heat + 4 * bp.S * peak + heat:5.0f}/{rejectable(bp.reject, site.ambient):5.0f} kW ({hot:.0f} K)  "
            f"BOM {bp.bom['structural_parts']:.1f} parts {bp.bom['avionics']:.2f} avionics  ${bp.cost:,.0f}")


def main(argv):
    what = argv[1] if len(argv) > 1 else "search"
    if what == "leader":
        leader()
    elif what == "search":
        for place in ("moon", "kamo"):
            for g in GRADES:
                for model in ("linear", "saturating"):
                    site = make_site(place, g, model)
                    lam, lib = search(site)
                    mix = growth(site, lib)[1]
                    print(f"\n{place} {g} {model}: growth {lam:.4f}/tick, time constant {1 / lam if lam else 0:.0f} ticks, "
                          f"with bought avionics {1 / growth(site, lib, True)[0]:.0f}")
                    if model == "linear":
                        for t, bp in lib.items():
                            print("  ", f"{mix.get(t, 0):.3f}", describe(bp, t, site))
    elif what == "mixed":
        for place in ("moon", "kamo"):
            for g in GRADES:
                site = make_site(place, g)
                lam, _ = search(site)
                m, bp = search_mixed(site)
                print(f"{place} {g}: specialised {1 / lam:.0f} ticks, mixed {1 / m if m > 0 else float('inf'):.0f} ticks ({bp!r})")
    elif what == "curves":
        n = int(argv[2]) if len(argv) > 2 else 6
        for place in ("ridge", "moon"):
            for g in GRADES:
                for model in ("linear", "saturating"):
                    site = make_site(place, g, model)
                    lib = search(site)[1]
                    out = []
                    for scrap in (True, False):
                        t, s, cx = best_switch(site, lib, fleet(site, ((DEFAULT_LOADS if scrap else PLAIN_LOADS) * 2)[:n]), scrap=scrap)
                        out.append(f"{t if cx else '>3000':>5}")
                    print(f"{place:5s} {g:6s} {model:10s} {n} ships: hull scrapped {out[0]}, not scrapped {out[1]} ticks", flush=True)
    elif what == "ships":
        for scrap in (True, False):
            for place, g in (("ridge", "medium"), ("ridge", "low"), ("moon", "medium")):
                site = make_site(place, g)
                lib = search(site)[1]
                t, loads = best_loads(site, lib, scrap=scrap)
                print(f"\n{place} {g} scrap {scrap}: $150M of plant after {t} ticks", flush=True)
                for i, (kits, cargo) in enumerate(fleet(site, loads)):
                    print(f"  ship {i + 1}: {[f'{bp!r} {bp.mass:.1f} t' for bp, _, _ in kits]} {cargo}")
                for n in (1, 2, 3, 4, 6, 8):
                    x = (loads + ["avionics+silicon"] * 8)[:n]
                    row = [best_switch(site, lib, fleet(site, x), grid=(20000,), scrap=scrap, every=e)[0] for e in (80, 40)]
                    print(f"  {n} ships: {row[0]} ticks to target, {row[1]} if they land 40 ticks apart", flush=True)
    elif what == "caps":
        site = make_site("ridge", "medium")
        lib = search(site)[1]
        for law in LAWS:
            for name, bank in BANKS.items():
                t, s, cx = best_switch(site, lib, fleet(site, DEFAULT_LOADS), law=law, bank=bank, grid=(50, 300, 8000, 20000), limit=9000)
                print(f"{law:9s} bank {name:12s} {t if cx else '>9000':>6} ticks (switch {s})", flush=True)
    elif what == "products":
        for g in GRADES:
            print(g)
            for per_ext, name, per_t, _ in products(make_site("moon", g)):
                print(f"  {name:32s} ${per_t:8,.0f} per t mined   ${per_ext:8,.0f} per extractor-tick")
    elif what == "driver":
        for place in ("moon", "kamo"):
            site = make_site(place)
            best = max((driver(rig("catapult_v1", MD=m, S=s, B=b, R=1), site)[0] / (m * 4.2 + s * 0.85 + b * 2 + 5), m, s, b)
                       for m in range(1, 4) for s in range(1, 10) for b in range(0, 10) if m + s + b + 1 <= 12)
            bp = rig("catapult_v1", MD=best[1], S=best[2], B=best[3], R=1)
            t, e = driver(bp, site)
            print(f"{place}: {bp!r} {bp.mass:.1f} t throws {t:.2f} t per tick at {e:.0f} kWh/t (lunar speed)")
        for c in ("thorium_isotopes", "avionics", "structural_parts", "metals"):
            t, n, m = hub_store(c)
            print(f"  ${TARGET - CASH:,.0f} of {c}: {t:,.0f} t, {n:,.0f} silos in orbit ({m:,.0f} t of silo)")
    elif what == "sens":
        place = argv[2] if len(argv) > 2 else "ridge"
        site = make_site(place, "medium")
        lib = search(site)[1]
        ships = fleet(site, DEFAULT_LOADS)
        show = lambda name, r: print(f"  {name:44s} {r[0] if r[2] else '>3000'}", flush=True)
        go = lambda st=site, lb=lib, **kw: best_switch(st, lb, ships, grid=(15000, 25000), **kw)
        show(f"base: {place}, medium, linear, 6 ships", go())
        show("hulls not scrapped", best_switch(site, lib, fleet(site, PLAIN_LOADS), scrap=False))
        show("wear x 10", go(wear=50.0))
        show("first landing at sunset", go(start_tick=54 if place == "ridge" else 41))
        for rare in (0.001, 0.002, 0.004, 0.01, 0.05, 0.1):
            s2 = make_site(place, {"regolith": 0.91, "rare_earths": rare})
            show(f"rare earths {rare}", go(s2, search(s2)[1]))
        s2 = make_site(place, {"regolith": 0.45, "rare_earths": 0.02})
        show("regolith 0.45", go(s2, search(s2)[1]))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
