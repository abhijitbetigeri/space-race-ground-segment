"""Read-only cold-start and repair screen for Malapert. No simulation commands."""
import argparse
import json
import math
from pathlib import Path
import re
import sqlite3

from company import designs, fuel
from tools import mine

ROOT = Path(__file__).resolve().parents[1]
TICKS = 82
CUTOFF = 135930
PLAN_DV = 4.6
DARK_K = mine.DARK_K        # measured surroundings of the dark site, company/evidence.json
DAY_K = 195.                # assumed by day, colder than the catalogue's 220
SEED = dict(fabs=1, arrays=1)           # the kit of the fourth mission, with three banks


def factory(banks, fabs=2, arrays=2):
    return mine.rig("factory", F=fabs, S=arrays, R=1, B=banks)


def audit(path):
    """Aggregate matched receipts from a frozen copy of the company ledger."""
    db = sqlite3.connect(path.resolve().as_uri()+"?mode=ro&immutable=1", uri=True)
    count = 0
    lowest = None
    failures = []
    try:
        query = """select tick,actions,receipts from orders where tick<=?
                   and actions like '%repair_assembly%' order by tick"""
        for tick, batch, replies in db.execute(query, (CUTOFF,)):
            actions, receipts = json.loads(batch), json.loads(replies or "[]")
            if len(actions) != len(receipts):
                continue
            for a, r in zip(actions, receipts):
                if a.get("kind") != "repair_assembly":
                    continue
                text = r.get("summary") or ""
                m = re.search(r"to (\d+)% \(\+(\d+)%", text)
                if r.get("ok") is True and m:
                    prior = int(m[1])-int(m[2])
                    lowest = prior if lowest is None else min(prior, lowest)
                    count += 1
                m = re.search(r"at 'malapert_ridge' requires ([\d.]+) kWh power \(have ([\d.]+) kWh battery \+ ([\d.]+) kWh grid", text)
                if r.get("ok") is False and m:
                    failures.append(dict(order=tick, receipt=r.get("tick"), required=float(m[1]),
                                         battery=float(m[2]), grid=float(m[3])))
    finally:
        db.close()
    return dict(order_cutoff=CUTOFF, parsed_successes=count, lowest_inferred_percent=lowest,
                malapert_power_failures=failures, zero_health_eligible=None)


def cycle(banks, heater, phase=0, sunlight=1., usable=1., dark_extra=0, **kit):
    """Two ridge cycles. Solar surplus only feeds discretionary work after charging."""
    if (type(banks) is not int or banks<1 or type(phase) is not int or not 0<=phase<TICKS
            or not 0<=heater<=20 or not 0<usable<=1 or not 0<=sunlight<=1
            or type(dark_extra) is not int or not 0<=dark_extra<54):
        raise ValueError("invalid survival trial")
    rig = factory(banks, **kit)
    if rig.slots > mine.MOD["frame_static"]["slot_capacity"]:
        raise ValueError("frame full")
    cap = usable*rig.batt
    battery = 0.
    low = cap
    short = None
    deficit = 0.
    for elapsed in range(2*TICKS):
        step = (phase+elapsed)%TICKS
        flux = mine.ridge(step)*sunlight if step < 54-dark_extra else 0.
        power = 120*rig.S*flux
        demand = rig.base_kw+(heater if not flux else 0)
        net = mine.H*(power-demand)
        if net < -battery:
            deficit += -net-battery
            if short is None:
                short = elapsed
        battery = max(0., min(cap, battery+net*(.92 if net>0 else 1)))
        if elapsed>=TICKS:
            low = min(low, battery)
    return dict(banks=banks, slots=rig.slots, mass_t=round(rig.mass,2), capacity_kwh=cap,
                first_shortfall=short, deficit_kwh=round(deficit,2), minimum_kwh=round(low,2),
                reserve_pass=short is None and low>=max(15., .1*cap))


def loss(rig, bus, sink, stowed):
    """kW a warm bus gives off. Stowed coolant loops reject nothing, which is how miner_v2 spends the night."""
    louver = min(1., max(.045, (bus-268)/18))
    rad = 0. if stowed or bus<=sink else rig.reject*louver*(bus**4-sink**4)/9.190e9
    return rad+(.011+.00075*rig.mass)*(bus-sink)


def heat_floor(sink=DARK_K, target=238, stowed=True, banks=7, **kit):
    """Heater that holds the target through the night, with no credit for waste heat."""
    return math.ceil(max(0, loss(factory(banks, **kit), target, sink, stowed))*10)/10


def transient(banks, phase, capacity_per_t, max_heater=20, initial=250., stowed=True, **kit):
    """Idle factory, cold night stress and ideal substep thermostat. Not a flight program."""
    if (type(banks) is not int or not 1<=banks<=7 or type(phase) is not int
            or not 0<=phase<TICKS or not 0<capacity_per_t<=1 or not 0<=max_heater<=20
            or not DAY_K<=initial<=345):
        raise ValueError("invalid thermal scenario")
    rig = factory(banks, **kit)
    thermal_mass = rig.mass*capacity_per_t
    bus = initial
    battery = 0.
    minimum = initial
    low = rig.batt
    dt = mine.H/8
    peak_heater = unserved = 0.
    first_freeze = None
    for i in range(2*TICKS*8):
        step = (phase+i//8)%TICKS
        flux = mine.ridge(step)*.75 if step<50 else 0.
        sink = DAY_K if flux else DARK_K
        shut = stowed and not flux
        # No useful waste heat. Re-evaluate battery access as cells cool.
        cold = max(0.,238-bus)
        accessible = rig.batt*.8/(1+.22*cold+.045*cold*cold)
        available = 120*rig.S*flux+min(battery,accessible)/dt
        demand = min(max_heater,max(0.,loss(rig,242,sink,shut)+(242-bus)*thermal_mass/dt))
        heater = min(demand,max(0.,available-rig.base_kw))
        peak_heater = max(heater,peak_heater)
        unserved += max(0.,rig.base_kw-available)*dt
        net = (120*rig.S*flux-min(rig.base_kw,available)-heater)*dt
        battery = max(0.,min(rig.batt*.8,battery+net*(.92 if net>=0 else 1)))
        # Backward Euler heat balance with a monotonic loss function.
        lo, hi = min(bus,sink), max(bus,sink)+heater*dt/thermal_mass
        for _ in range(25):
            temp = (lo+hi)/2
            if thermal_mass*(temp-bus)/dt+loss(rig,temp,sink,shut)>heater:
                hi = temp
            else:
                lo = temp
        bus = (lo+hi)/2
        minimum = min(minimum,bus)
        if bus<218 and first_freeze is None:
            first_freeze = i//8
        if i>=TICKS*8:
            low = min(low,battery)
    return dict(banks=banks, phase=phase, loops="stowed at night" if stowed else "open", assumed_kwh_t_k=capacity_per_t, min_k=round(minimum,2),
                freeze_tick=first_freeze, peak_heater_kw=round(peak_heater,2),
                unserved_bus_kwh=round(unserved,2), min_second_cycle_kwh=round(low,2),
                passed=minimum>=238 and unserved<1e-6 and low>=.08*rig.batt)


def payload_screen():
    """Compare landed mass at the 4.6 km/s planning limit. The cheapest flight to the lunar depot costs 4.57."""
    prices = json.loads((ROOT/"plan/solar-input.json").read_text())
    lift = prices["ports"]["leo_freeflyer"]["lift"]
    price = sum(prices["prices"][k]*v for k,v in designs.HYDROLOX.items())
    rows = []
    for banks, cargo in ((1,10.5),(3,10.5),(3,3),(3,0)):
        rig = factory(banks)
        payload = rig.mass+cargo
        burn = fuel.departure_fuel(payload,True,PLAN_DV)
        lifts = math.ceil(burn/fuel.TANKER_LOAD)
        rows.append(dict(banks=banks,cargo_t=cargo,payload_t=round(payload,2),
                         propellant_t=round(burn,3),tankers=lifts,kit_basis=rig.cost,
                         proxy_cost=round((1+lifts)*lift+rig.cost+price*burn)))
    return rows


def screen(heating, **kit):
    """One to seven banks through the plain night and the stressed one. `heating` gives the kW for a number of banks."""
    stress = dict(sunlight=.75, usable=.8, dark_extra=4)
    return [dict(heater_kw=heating(b), base=cycle(b, heating(b), **kit), stress=cycle(b, heating(b), **stress, **kit),
                 stress_start_phases=[p for p in range(31) if cycle(b, heating(b), p, **stress, **kit)["reserve_pass"]])
            for b in range(1,8)]


def report(evidence):
    heating = dict(none=lambda b: 0, stowed=lambda b: heat_floor(banks=b), open=lambda b: heat_floor(banks=b, stowed=False), fault=lambda b: 20)
    return dict(decision="hold", approved_usd=0, dark_k=DARK_K, payloads=payload_screen(), receipts=evidence,
                cases={name: screen(h) for name, h in heating.items()},
                seed=dict(screen=screen(lambda b: heat_floor(banks=b, **SEED), **SEED), transient=[transient(3,p,c,**SEED) for p in (0,14,54) for c in (.1,.2,.3)]),
                transient=[transient(b,p,c,stowed=s) for s in (True,False) for b in (1,2,3,4,5) for p in (0,54) for c in (.1,.2,.3)])


if __name__=="__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ledger", type=Path, help="Optional immutable backup for a new receipt audit")
    args = ap.parse_args()
    saved = ROOT/"plan/thermal-results.json"
    evidence = audit(args.ledger) if args.ledger else json.loads(saved.read_text())["receipts"]
    print(json.dumps(report(evidence), indent=2, allow_nan=False))
