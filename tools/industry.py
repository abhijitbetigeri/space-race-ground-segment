"""Offline asteroid mission economics. Run python -m tools.industry --help."""
import argparse
import json
import math
from collections import Counter
from dataclasses import asdict, dataclass

from company import astro
from rules import bridge
from tools import mine

CREDIT = 0.88       # share of list price a working static unit scores: 1.10 x salvage factor 0.8; $110,884 of $126,000 seen in orbit at tick 137001


@dataclass(frozen=True)
class Scenario:
    origin: str = "leo_freeflyer"
    dest: str = "belt_vesta"
    start: int = 119722
    depart: int = 122261
    hours: float = 11079.6
    horizon: int = 6000
    stage: str = "lh2_ntp"
    power: str = "solar"
    arrays: int = 8
    cash: int = 40000000
    reserved: int = 0
    stage_usd: int = 2000000
    lift_usd_t: float = 20000.0
    landing_usd: int = 500000
    support_t: float = 3.0
    dv_margin: float = 0.2
    overhead_usd_tick: int = 0
    rare_grade: float = 0.02
    reg_grade: float = 0.91
    reserves_t: float = 1000000.0
    flux_scale: float = 1.0
    max_units: int = 10000
    stride: int = 1
    slot: int = 0
    builds_per_tick: int = 1  # scenario assumption, not inferred from the LEO yard
    production_exponent: float = 1.0  # total active equivalents = units ** exponent
    wear_mult: float = 5.0
    fit_reserves: bool = False
    credit: float = CREDIT  # never measured on a surface

    def check(self):
        for key, value in asdict(self).items():
            if isinstance(value, str):
                continue
            if not math.isfinite(value) or value < 0:
                raise ValueError(f"invalid {key}")
        if self.depart < self.start or not self.hours or not self.horizon:
            raise ValueError("require departure >= start and positive flight time and horizon")
        if not 1 <= self.max_units <= mine.MAX_UNITS or max(self.rare_grade, self.reg_grade) > 1:
            raise ValueError("invalid grade or unit cap")
        if type(self.fit_reserves) is not bool:
            raise ValueError("invalid reserve policy")
        if type(self.builds_per_tick) is not int or self.production_exponent > 1:
            raise ValueError("use an integer build limit and production exponent in [0, 1]")
        if type(self.arrays) is not int or not 1 <= self.arrays <= 8:
            raise ValueError("invalid array count")
        if type(self.stride) is not int or type(self.slot) is not int or not 0 <= self.slot < self.stride:
            raise ValueError("invalid build slot")
        if self.stage not in ('lh2_ntp', 'hydrolox') or self.power not in ('solar', 'nuclear'):
            raise ValueError("unsupported stage or power source")


def blueprint(power, arrays=8):
    return mine.rig("seed", E=1, P=1, F=1, **(
        dict(S=arrays, R=1) if power == "solar" else dict(N=1, R=5)))


def requirements(bom, stock):
    """Reverse the recipe graph. Refineries also produce metals, reducing smelting."""
    need = Counter(bom)
    need.subtract(stock)
    batches = {}
    for task, products in [
        ("parts", ["structural_parts"]), ("avionics", ["avionics"]),
        ("thorium", ["thorium_isotopes"]), ("refine", ["refined_rare"]),
        ("smelt", ["metals", "silicon"]),
    ]:
        name = mine.RECIPE[task]
        r = mine.REC[name]
        n = max(need[c] / r["outputs"][c] for c in products)
        if n > 1e-9:
            batches[name] = n
            for sign, side in [(1, "inputs"), (-1, "outputs")]:
                for c, amount in r[side].items():
                    need[c] += sign * amount * n
    ore = {k: v for k, v in need.items() if v > 1e-8}
    if not ore.keys() <= {"regolith", "rare_earths"}:
        raise ValueError(f"unsupported supply chain {ore}")
    return ore, dict(reversed(list(batches.items())))


def affordable_batch(limit, bom, stock, reserves, repair_parts=0.):
    """Largest whole batch the remaining shared deposit can support after repairs."""
    def feasible(n):
        target = {k: q*n for k,q in bom.items()}
        target["structural_parts"] = target.get("structural_parts",0)+repair_parts
        ore,_ = requirements(target, stock)
        return sum(ore.values()) <= reserves+1e-9

    if feasible(limit):
        return limit
    low, high = 0, limit
    while low+1 < high:
        mid = (low+high)//2
        if feasible(mid):
            low = mid
        else:
            high = mid
    return low


def worth(stock):
    return sum(mine.PRICE[c] * t for c, t in stock.items())


def quote(s, bp, route, payload):
    fuel = ({"lh2": 1.0} if s.stage == "lh2_ntp" else {"lh2": 0.143, "lox": 0.857})
    mass = bp.mass + s.support_t + payload.dry_t + payload.propellant_t
    return dict(seed=bp.cost, stage=s.stage_usd, landing_and_support=s.landing_usd,
                propellant=payload.propellant_t * worth(fuel), lift=mass * s.lift_usd_t,
                operations=max(0, s.start + s.horizon - route.arrive_tick) * s.overhead_usd_tick)


def produce(cx, bp, target, flux, limits, exponent):
    """One shared task per tick. All identical units work in parallel."""
    a = cx.asms[0]
    ore, batches = requirements(target, cx.inv)
    # Keep only feedstock needed by this cycle. Dispose of excess coproducts explicitly.
    for c in ("lox", "silicon", "metals"):
        keep = sum(mine.REC[r]["inputs"].get(c, 0) * n for r, n in batches.items())
        if cx.inv.get(c, 0) > keep:
            cx.take(c, cx.inv[c] - keep, "vented")
    recipe = None
    if ore:
        task, remaining = next(iter(ore.items()))
        rate = mine.MOD["extractor"]["extraction_rate_t"] * mine.DUG * cx.site.f(task)
        if not rate or cx.reserves <= 1e-9:
            return "missing " + task if not rate else "deposit exhausted"
        remaining = min(remaining, cx.reserves, cx.cap() - cx.used())
        if remaining <= 1e-9:
            return "storage full"
    elif batches:
        recipe, remaining = next(iter(batches.items()))
        task = recipe
        if recipe != a.recipe:
            a.streak = 0
        rate = min(mine.WARMCAP, mine.WARM0 + mine.WARM1 * a.streak)
    else:
        return "rounding limit"
    a.recipe = recipe
    draw, heat, _ = bp.load(recipe, dig=bool(ore))
    gen = bp.S * 120 * flux + bp.N * 320
    duty = min(a.units ** (exponent - 1), remaining / (rate * a.units), (gen - bp.base_kw) / draw)
    if duty <= 0:
        return "insufficient power"
    a.temp = mine.bus_temp(bp.base_heat + 4 * bp.S * flux + heat * duty, bp.reject, cx.site.ambient)
    if not 218 <= a.temp < limits["retire_temp_k"]:
        return "thermal limit"
    amount = min(remaining, rate * duty * a.units)
    scale = a.units * mine.H
    spent = bp.base_kw + duty * draw
    cx.energy["gen"] += gen * scale
    cx.energy["used"] += spent * scale
    cx.energy["curtailed"] += (gen - spent) * scale
    if ore:
        cx.add(task, amount, "mined")
        cx.reserves -= amount
    else:
        for c, t in mine.REC[recipe]["inputs"].items():
            cx.take(c, amount * t, "used")
        for c, t in mine.REC[recipe]["outputs"].items():
            cx.add(c, amount * t, "made")
        a.streak += 1
    a.health -= mine.WEAR * cx.wear * duty ** 2.6
    cx.tick += 1
    return None


def simulate(s, *, support_delivery=None):
    s.check()
    node = astro.get_node(mine.CAT, s.dest)
    if node["kind"] != "asteroid":
        raise ValueError("destination must be an asteroid")
    bp = blueprint(s.power, s.arrays)
    route = astro.transfer(mine.CAT, s.origin, s.dest, s.depart, s.hours)
    payload = astro.payload(route.dv_total + s.dv_margin, astro.STAGES[s.stage])
    costs = quote(s, bp, route, payload)
    if support_delivery is not None:
        depart, hours = support_delivery
        if depart < s.start or abs(depart-s.depart) < 14:
            raise ValueError("support launch conflict")
        leg = astro.transfer(mine.CAT,s.origin,s.dest,depart,hours)
        other = astro.payload(leg.dv_total+s.dv_margin, astro.STAGES[s.stage])
        if other.payload_t < s.support_t or other.burn_hours > hours or leg.arrive_tick > route.arrive_tick:
            raise ValueError("support must fit and arrive before seed")
        # Support cargo and landing are already priced on the primary manifest.
        costs["support_stage"] = (s.stage_usd + s.landing_usd + s.lift_usd_t*(other.dry_t+other.propellant_t)
                                  + other.propellant_t*worth({"lh2":1} if s.stage=="lh2_ntp" else {"lh2":.143,"lox":.857}))
    bill = math.ceil(sum(costs.values()))
    gate = bridge.reserve_decision(cash=s.cash, reserved=s.reserved, cost=bill)
    facts = dict(cash_after=max(0, s.cash - s.reserved - bill),
                 debris_kg=math.ceil(node["orbital_debris_t"] * 1000),
                 risk_permille=math.ceil(node["collision_risk_pct"] * 10), repair_on_site=False)
    launch = bridge.launch_decision(**facts, units_in_orbit=0, trial_passed=False)
    ore, batches = requirements(bp.bom, {})
    slack = payload.payload_t - bp.mass - (0 if support_delivery else s.support_t)
    out = dict(scenario=asdict(s), catalog_tick=mine.CAT["tick"], transfer=asdict(route),
               dv_kms=route.dv_total, payload=asdict(payload), spare_t=slack,
               seed=dict(modules=bp.count, mass_t=bp.mass, bom_t=bp.bom, ore_t=ore,
                         batches=batches, bom_base_usd=worth(bp.bom), ore_base_usd=worth(ore)),
               quote_usd=costs, commitment_usd=bill, rules=dict(reserve=gate, launch=launch),
               units=0, first_copy_tick=None, blocked=[])
    for label, decision in out["rules"].items():
        if not decision["allow"]:
            out["blocked"].append(label + ": " + decision["reason"])
    if slack < 0:
        out["blocked"].append("payload exceeded")
    if payload.burn_hours > s.hours:
        out["blocked"].append("burn longer than transfer")
    end = s.start + s.horizon
    if route.arrive_tick > end:
        out["blocked"].append("arrival outside horizon")
    if out["blocked"]:
        return out

    def sunlight(tick):
        position, _ = astro.node_state(mine.CAT, s.dest, tick * astro.TICK_H)
        return s.flux_scale * (astro.AU_KM / math.hypot(*position)) ** 2

    site = mine.Site(s.dest, sunlight, node["ambient_temp_k"],
                     dict(regolith=s.reg_grade, rare_earths=s.rare_grade), reserves=s.reserves_t)
    cx = mine.Complex(site, {}, [(bp, "seed", 1)], wear=s.wear_mult, start_tick=route.arrive_tick)
    a = cx.asms[0]
    limits = bridge.limits()
    trial_end = cx.tick + limits["trial_ticks"]
    prices = dict(import_cost=bp.cost, materials=worth(bp.bom), zero=0)
    breakeven = dict.fromkeys(prices)
    milestones = []
    upfront = sum(costs.values()) - costs["operations"]
    min_flux = max_flux = sunlight(cx.tick)
    peak = a.temp
    work_ticks = Counter()
    pending = 0
    stop = "horizon"
    # Stage all raw inputs before processing. Leave 8% of storage for repair stock.
    raw_per_copy = sum(ore.values())
    out["rules"]["limits"] = limits
    out["seed"]["local_appraisal_usd"] = {k: s.credit * v for k, v in prices.items()}
    while True:
        elapsed = cx.tick - route.arrive_tick
        paid = upfront + elapsed * s.overhead_usd_tick
        stock = mine.GROUND * worth(cx.inv)
        delta = {k: s.credit * (bp.cost + (a.units - 1) * price) + stock - paid
                 for k, price in prices.items()}
        for k, gain in delta.items():
            if gain < 0:
                breakeven[k] = None
            elif breakeven[k] is None:
                breakeven[k] = cx.tick
        if a.units == s.max_units or cx.tick >= end:
            if a.units == s.max_units:
                stop = "unit cap"
            break
        if a.health * 1000 <= limits["retire_health_permille"]:
            stop = "health limit"
            break
        copies = pending or min(a.units, s.max_units - a.units, int(0.92 * cx.cap() / raw_per_copy))
        if not copies:
            stop = "storage full"
            break
        repair_parts = 0.
        if a.health < 0.75:
            parts = 0.1 * bp.bom["structural_parts"] * a.units
            if cx.inv.get("structural_parts", 0) >= parts:
                cx.take("structural_parts", parts, "repaired")
                a.health = min(1, a.health + 0.25)
            else:
                repair_parts = parts
        if s.fit_reserves:
            copies = affordable_batch(copies,bp.bom,cx.inv,cx.reserves,repair_parts)
            if not copies:
                stop = "insufficient reserves for one copy"
                break
        target = {k: t * copies for k, t in bp.bom.items()}
        target["structural_parts"] += repair_parts
        if all(cx.inv.get(k, 0) + 1e-9 >= v for k, v in target.items()):
            if cx.tick < trial_end:
                cx.tick = min(end, trial_end)
                continue
            if cx.tick % s.stride != s.slot:
                cx.tick += 1
                continue
            if not s.builds_per_tick:
                stop = "no construction capacity"
                break
            if not pending:
                decision = bridge.launch_decision(**facts, units_in_orbit=a.units,
                                                  trial_passed=a.health >= 0.5)
                out["rules"]["expansion"] = decision
            if not out["rules"]["expansion"]["allow"]:
                stop = "expansion: " + out["rules"]["expansion"]["reason"]
                break
            # Exact BOM is charged only for the slice completed on this tick.
            # This scheduler advances its own clock instead of calling Complex.step().
            cx.used_builds = 0
            built = min(copies, s.builds_per_tick, cx.build_cap())
            if not built:
                stop = "no construction capacity"
                break
            pending = copies - built
            cx.build(bp, "seed", built)
            work_ticks["construction"] += 1
            cx.tick += 1
            if pending and cx.tick < end:
                continue
            milestones.append(dict(tick=cx.tick, units=a.units, energy_kwh=cx.energy["used"],
                                   mined_t=sum(cx.led["mined"].values())))
            continue
        flux = sunlight(cx.tick)
        min_flux, max_flux = min(min_flux, flux), max(max_flux, flux)
        reason = produce(cx, bp, target, flux, limits, s.production_exponent)
        if not reason:
            work_ticks[a.recipe or "extract"] += 1
        peak = max(peak, a.temp)
        if reason:
            stop = reason
            break
    out.update(stop=stop, units=a.units, tick=cx.tick, milestones=milestones,
               first_copy_tick=milestones[0]["tick"] if milestones else None,
               work_ticks=work_ticks, health=a.health, peak_k=peak, flux_range=[min_flux, max_flux], ledger_t=cx.led, inventory_t=cx.inv,
               energy_kwh=cx.energy, mass_error_t=cx.mass_error(), energy_error_kwh=cx.energy_error(),
               modeled_cost_usd=paid, nev_delta_usd=delta, break_even_tick=breakeven,
               cost_per_active_unit_usd=paid / a.units, local_build_cash_usd=0)
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    for key, value in asdict(Scenario()).items():
        if key=="fit_reserves":
            p.add_argument("--fit-reserves", action="store_true", help="shrink batches to remaining ore")
            continue
        p.add_argument("--" + key.replace("_", "-"), default=value, type=type(value), help=key.replace("_", " "))
    try:
        result = simulate(Scenario(**vars(p.parse_args())))
    except (ValueError, KeyError, astro.LambertError) as exc:
        p.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
