"""What holds back production at one site. Pure: reads snapshots of world_state, orders nothing.

    diagnose(snapshots, spec=None)     snapshots oldest first; one is enough for a first answer

Answers name one constraint: power, thermal, materials, extraction, build_capacity, planner_inactive, none, unknown.
"confirmed" needs a direct measurement of the cause. "likely" fits every measurement but leaves a rival explanation,
which is listed. Evidence that contradicts itself gives "unknown" and the reason.

  * A wreck explains nothing about the machines that run. Its battery and its fault are left out.
  * Low power in the dark is a night. Low power in daylight is an outage.
  * A commodity that was not reported is unknown, never zero.
  * Stock that does not move may be idle machines or a balance of making and using. By itself it names no cause.
"""
import argparse
import json
from pathlib import Path
import re
import sqlite3

from company import mine
from tools import world_state as ws

VERSION = 1
DAY = .3                                     # sunlight above which a machine should run
FULL = .9                                    # power ratio of a machine that gets what it asks for
HOT, COLD = 345., 218.                       # throttled above, damaged below
ZERO = .05                                   # tonnes that count as none
STILL = 1e-3                                 # tonnes per tick that count as no change
BUILD_LIGHT = 18                             # ticks of light left that the planner wants before it builds
INPUTS = dict(structural_parts=("metals", "silicon"), avionics=("refined_rare", "silicon", "metals"),
              metals=("regolith",), silicon=("regolith",), refined_rare=("rare_earths",))
MINER = dict(regolith="ore", rare_earths="rare")
SPENT = re.compile(r"deplet|exhaust|no (?:ore|deposit|reserve)|reserves? (?:gone|empty)|(?<![\d.])0(?:\.0+)? ?t (?:remaining|left)", re.I)    # the rigs at malapert_ridge said "0.0 t remaining"
DESIGNS = sorted({mine.blueprint_for(t, z) for t in mine.TASKS for z in "sf"})
READ_DRILLS = ("Read the free theater page: last_output_note, last_power_ratio and policy.enabled of the {} machines, "
               "in daylight, and the stock of silicon.")


def sunlight(s):
    """'day', 'dim', 'night' or None at the tick of the observation, not at the tick of the light reading."""
    light = s["light"]
    flux, change = light.get("flux"), light.get("change")
    if flux is None or s["tick"] is None or light.get("tick") is None:
        return None
    age = s["tick"]-light["tick"]
    if age < -2 or (change is None and abs(age) > ws.ALIGNED):
        return None                                                     # the last change before a reading is not published
    if change is not None and age >= change:
        return "dim" if flux <= 0 else "night"                          # just past a sunrise or a sunset
    return "night" if flux <= 0 else "day" if flux >= DAY else "dim"


def names(rows):
    return [a["label"] or a["assembly"] for a in rows]


def shortage(stock):
    """({commodity: tonnes missing}, design, unreported) for the design nearest to being affordable."""
    best = None
    for n in DESIGNS:
        bom = mine.BLUEPRINTS[n]["bom"]
        blind = [c for c in bom if stock.get(c) is None]
        gap = {c: round(q-stock[c], 3) for c, q in bom.items() if c not in blind and q-stock[c] > 1e-6}
        rank = (len(gap), sum(gap.values()), sum(bom.values()))
        if best is None or rank < best[0]:
            best = rank, gap, n, blind
    return best[1:]


def faults(s):
    """Faults of running machines: (label, code, temp, power). An aggregate row does not say whose they are."""
    out = [(a["label"] or a["assembly"], f["code"], f["temp"], a["power_ratio"]) for a in s["assets"] if a["state"] == "active" for f in a["faults"]]
    left = s["units"].get("wrecked") or 0
    for f in sorted(s["faults"], key=lambda f: (f.get("since") is None, f.get("since"))):
        if left and (f.get("temp") or COLD) < COLD and not f.get("power_ratio"):
            left -= 1                                                    # the wreck still reports the fault that ended it
            continue
        out.append((None, "thermal_bus", f.get("temp"), f.get("power_ratio")))
    return out


def comparable(snaps):
    """The unbroken run of intervals that ends at the newest snapshot, and why it is not longer."""
    out, why = [], None
    for old, new in zip(snaps[-2::-1], snaps[:0:-1]):
        change, why = ws.interval(old, new)
        if why:
            break
        out.append((old, new, change))
    return out[::-1], why


def diagnose(snapshots, spec=None):
    snaps = sorted((s for s in snapshots if s["tick"] is not None), key=lambda s: s["tick"])
    snaps = [s for i, s in enumerate(snaps) if i+1 == len(snaps) or snaps[i+1]["tick"] != s["tick"]]
    last = snapshots[-1]
    out = dict(version=VERSION, node=last["node"], ticks=[snaps[0]["tick"], snaps[-1]["tick"]] if snaps else [None, None], constraint="unknown", status="unknown",
               affected=[], rate=None, supporting=[], contradicting=[], alternatives=[], next_measurement="", input=last["input"])
    yes, no = out["supporting"], out["contradicting"]

    def say(constraint, status, following, affected=(), other=()):
        out.update(constraint=constraint, status=status, next_measurement=following, affected=sorted(set(map(str, affected))))
        out["alternatives"] += other
        return out

    # ---- is there anything to judge?
    if not snaps:
        yes.append("No observation of the site.")
        return say("unknown", "unknown", "Read the free theater page of the site.")
    new = snaps[-1]
    out["input"] = new["input"]
    if any(s["node"] != new["node"] for s in snaps):
        no.append("The snapshots are of different sites.")
        return say("unknown", "unknown", "Compare snapshots of one site.")
    if not new["complete"]:
        no.append("The newest page is incomplete, so its counts are lower bounds.")
        return say("unknown", "unknown", "Read the remaining pages of the theater.")
    if new["sources"]["site"]["status"] == "stale":
        no.append(f"The newest observation is {new['sources']['site']['age']} ticks old.")
        return say("unknown", "unknown", "Read the free theater page again.")
    runs, why = comparable(snaps)
    since = runs[0][0]["tick"] if runs else new["tick"]-ws.ALIGNED
    if runs:
        ticks = sum(c["ticks"] for *_, c in runs)
        out["rate"] = round(sum(c["units"] for *_, c in runs)/ticks, 4)
        yes.append(f"{sum(c['units'] for *_, c in runs):+} running units in {ticks} ticks, {since} to {new['tick']}.")
    else:
        yes.append("One usable snapshot"+(f" ({why})" if why else "")+". A second one within "
                   f"{ws.COMPARABLE} ticks would show whether stock and machines still change.")

    # ---- do the records agree with each other?
    clash = [i["detail"] for i in new["issues"] if i["code"] in ("units differ", "machine absent")]
    for old, now, c in runs:
        ledger = now["sources"]["ledger"]["tick"]
        lost = (now["units"]["wrecked"] or 0)-(old["units"]["wrecked"] or 0)
        fewer = c["units"]+max(0, lost)
        if ledger is not None and ledger >= now["tick"]-2 and fewer != c["built"] and not (now["units"]["unknown"] or old["units"]["unknown"]):
            clash.append(f"{c['built']} units built on record and {fewer:+} observed, ticks {c['start']} to {c['end']}")
    if clash:
        no += clash
        return say("unknown", "unknown", "Read the free theater page and match every machine to its receipt.", other=["records that miss machines or losses"])

    # ---- what is known of the site now
    stock, sun = new["inventory"], sunlight(new)
    alive = [a for a in new["assets"] if a["state"] == "active"]
    wrecks = [a for a in new["assets"] if a["state"] == "wrecked"]
    if wrecks:
        yes.append(f"{', '.join(names(wrecks))} is a wreck; its battery and fault say nothing about the running machines.")
    if new["units"]["active"] is None or (new["units"]["unknown"] and not new["units"]["active"]):
        no.append("The health of the machines was not reported.")
        return say("unknown", "unknown", "Read the free theater page while the site is in contact.")
    if alive and not any(mine.BLUEPRINTS.get(a["blueprint"], {}).get("fabs") or a["role"] in ("parts", "avionics") for a in alive) or not new["units"]["active"]:
        yes.append("No working fabricator stands at the site.")
        return say("build_capacity", "confirmed", "None needed: a fabricator must arrive before anything is built.", names(wrecks))

    # ---- power and heat of running machines
    def weak(s):
        return {a["label"] or a["assembly"] for a in s["assets"] if a["state"] == "active" and a["power_ratio"] is not None and a["power_ratio"] < FULL}
    low, days = weak(new), [s for s in [old for old, *_ in runs]+[new] if sunlight(s) == "day"]
    hot = [f for f in faults(new) if f[2] is not None and f[2] > HOT]
    cold = [f for f in faults(new) if f[2] is not None and f[2] < COLD]
    unnamed = [f for f in faults(new) if f[0] is None and f[3] is not None and f[3] < FULL]
    if hot or cold and not low:
        who = [f[0] for f in hot+cold if f[0]]
        again = any(f[2] is not None and (f[2] > HOT or f[2] < COLD) for old, *_ in runs[-1:] for f in faults(old))
        yes.append(f"{len(hot+cold)} running machines at {min(f[2] for f in hot+cold):.0f} to {max(f[2] for f in hot+cold):.0f} K, outside {COLD:.0f} to {HOT:.0f} K.")
        return say("thermal", "confirmed" if again and who else "likely", "Read bus temperature, heater and coolant loop of these machines on the next free page.", who)
    if low and sun == "day":
        full = [a for a in alive if (a["label"] or a["assembly"]) in low and a["battery_kwh"] and a["blueprint"] in mine.BLUEPRINTS
                and a["battery_kwh"] >= .9*mine.BLUEPRINTS[a["blueprint"]]["battery_kwh"]*a["units"]]
        if full:
            no.append(f"{', '.join(names(full))} reports low power in daylight and a full battery.")
            return say("unknown", "unknown", "Read power ratio and battery of these machines again.", names(full), ["power", "a stale power reading"])
        held = len(days) > 1 and low & weak(days[-2])
        yes.append(f"{', '.join(sorted(low))} below {FULL:.0%} power in daylight"+(", also in the daylight snapshot before." if held else "."))
        return say("power", "confirmed" if held else "likely", "Read battery, array output and heater of these machines on the next free page.", low,
                   () if held else ["a short dip after sunrise"])
    if low and sun is None:
        no.append("Machines are short of power and the light at that tick is unknown, so a night cannot be told from an outage.")
        return say("unknown", "unknown", "Read the free catalog for solar_flux and ticks_to_lighting_change.", low, ["night", "power"])
    if low:
        yes.append("Low power in the dark is expected; no daylight reading shows an outage.")
    if unnamed:
        no.append(f"{len(unnamed)} running machine(s) reported power below {FULL:.0%} in the site totals, which do not say which.")
        out["alternatives"].append("power")

    # ---- construction: refusals, stock, attempts
    capped = [r for r in new["refusals"] if mine.CAP_TEXT.search(r["reason"]) and r["tick"] > since]
    gap, design, blind = shortage(stock)
    built = [b for b in new["builds"] if b["tick"] > since]
    tried = built or [r for r in new["refusals"] if r["tick"] > since]
    if capped and gap:
        no += [f"A refusal at tick {capped[-1]['tick']} names the build cap.", f"The stock at tick {new['tick']} would not pay for one more {design}."]
        return say("unknown", "unknown", "Read stock and refusals of the same tick.", other=["build_capacity", "materials"])
    if capped:
        cap = mine.CAP_TEXT.search(capped[-1]["reason"]).group(1)
        yes.append(f"{sum(r['units'] for r in capped)} units refused at tick {capped[-1]['tick']}: {cap} builds a tick; the stock pays for more.")
        return say("build_capacity", "confirmed", "None needed: the server named the cap.", [a for a in names(alive) if (ws.role(a) in ("parts", "avionics"))])
    if blind:
        no.append(f"{', '.join(blind)} was not reported; that is missing telemetry, not an empty store.")
        return say("unknown", "unknown", f"Read the site inventory for {', '.join(blind)}.", other=["materials", "extraction", "planner_inactive"])
    if gap:
        return short(out, say, new, runs, gap, design, stock, alive, days, built)

    # ---- the stock would pay for a unit
    yes.append(f"The stock pays for another {design}.")
    if built:
        yes.append(f"{sum(b['units'] for b in built)} units built since tick {since}, none refused.")
        return say("none", "confirmed", "Keep comparing free snapshots.")
    if new["planner"].get("cap_seen"):
        yes.append("The planner remembers a build cap, but nothing was refused in this period.")
        out["alternatives"].append("build_capacity")
    if sun in ("night", "dim") and not days:
        yes.append("Night: machines rest and nothing is built until there is light.")
        return say("none", "likely", "Compare again in daylight.")
    look, change = new["planner"].get("look"), new["light"].get("change")
    if sun is None or look is None or tried:
        still = runs and all(abs(q) <= STILL for *_, c in runs for q in c["stock_t_per_tick"].values())
        no.append(("Stock did not move. " if still else "")+"Idle machines and a balance of making and using look the same without the planner's last look and the light.")
        return say("unknown", "unknown", "Read the planner's last look, the light and the output notes of the machines.", other=["planner_inactive", "balanced production"])
    if new["tick"]-look > ws.ALIGNED:
        yes.append(f"The planner last looked at tick {look}, {new['tick']-look} ticks ago, and ordered nothing since {new['planner'].get('order')}.")
        return say("planner_inactive", "confirmed", "Read the free status board for a hold.")
    if sun != "day" or (change is not None and change-(new["tick"]-new["light"]["tick"]) < BUILD_LIGHT):
        yes.append(f"Less than {BUILD_LIGHT} ticks of light are left, so the planner may not build yet.")
        return say("none", "likely", "Compare again after the next sunrise.")
    yes.append(f"The planner looked at tick {look}, in daylight and with stock, and asked for no unit since {since}.")
    return say("planner_inactive", "likely", "Read the planner's reason: hold switch, unit limit, contact and stock it keeps back.", other=["stock kept back for a missing machine"])


def short(out, say, new, runs, gap, design, stock, alive, days, built):
    """The bill of the next machine is not covered. Follow the missing tonnes up the chain to the first empty store."""
    yes, no = out["supporting"], out["contradicting"]
    lacking = max(gap, key=gap.get)
    yes.append(f"The nearest design, {design}, lacks "+", ".join(f"{q:g} t {c}" for c, q in gap.items())+f"; {stock[lacking]:g} t {lacking} on hand.")
    if built:
        yes.append(f"{sum(b['units'] for b in built)} units built since tick {runs[0][0]['tick'] if runs else new['tick']-ws.ALIGNED}.")
    chain, queue, empty, blind = [], [lacking], [], []
    while queue:
        c = queue.pop(0)
        chain.append(c)
        for x in INPUTS.get(c, ()):
            q = stock.get(x)
            if x in chain or x in queue:
                continue
            (blind if q is None else empty if q <= ZERO else []).append(x)
            if q is None or q <= ZERO:                                  # look behind an empty or unseen store, not behind a full one
                queue.append(x)
    ores = [c for c in empty if c in MINER]
    if blind:
        no.append(f"{', '.join(blind)} is not reported, so a shortage there cannot be excluded.")
    if not ores:
        if not blind and not empty:
            yes.append("Its inputs are in stock: "+", ".join(f"{stock[c]:g} t {c}" for c in INPUTS[lacking])+".")
        return say("materials", "confirmed" if runs and not blind else "likely", f"Compare the stock of {lacking} and its inputs over the next free snapshots.",
                   [a["label"] for a in alive if a["role"] in ("parts" if lacking == "structural_parts" else "avionics", "smelt")],
                   ["extraction"] if blind else ())

    ore = ores[0]
    yes.append(f"{ore} is measured at zero.")
    drills = [a for a in alive if a["role"] == MINER[ore]]
    if not drills:
        yes.append(f"No running machine digs {ore}.")
        return say("extraction", "confirmed" if new["detail"] == "machines" else "likely", "None needed: the site has no drill for this ore.")
    # The stretch over which the ore was measured at zero.
    held = []
    for old, now, c in runs[::-1]:
        if old["inventory"].get(ore) is None or old["inventory"][ore] > ZERO:
            break
        held.append(c)
    below = [c for c in chain+blind+empty if c != ore]
    moving = {c: r["stock_t_per_tick"][c] for r in held for c in below if r["stock_t_per_tick"].get(c, 0) > STILL}
    used = {c: r["stock_t_per_tick"][c] for r in held for c in ("metals", "silicon", "structural_parts", "avionics") if abs(r["stock_t_per_tick"].get(c, 0)) > STILL}
    start = held[-1]["start"] if held else None
    lit = [s for s in days if start is not None and s["tick"] >= start]
    if not held or not lit:
        no.append("One reading of zero may be ore smelted as fast as it is dug." if not held else "The ore was at zero in the dark only, when no drill works.")
        return say("materials", "likely", READ_DRILLS.format(MINER[ore]), names(drills), ["extraction", "balanced production"])
    if moving:
        no.append("Stock behind the ore still grows ("+", ".join(f"{c} {q:+.3f} t a tick" for c, q in moving.items())+"), so ore still arrives.")
        return say("materials", "likely", READ_DRILLS.format(MINER[ore]), names(drills), ["extraction slower than use"])
    if used or any(r["built"] for r in held):
        no.append("Stock is still being used, so the store may be empty because the furnaces keep up.")
        return say("extraction", "likely", READ_DRILLS.format(MINER[ore]), names(drills), ["balanced production"])
    ticks = sum(r["ticks"] for r in held)
    yes.append(f"No {ore} for {ticks} ticks with daylight in them, while nothing made from it was used or refilled: none arrives.")
    yes.append(f"{sum(a['units'] for a in drills)} units that dig it are not wrecked.")

    # ---- why does none arrive? Only the drills themselves can say.
    reach = [a for a in drills if a["basis"] == "telemetry"]
    off = [a for a in reach if a["enabled"] is False]
    spent = [a for a in reach if a["note"] and SPENT.search(a["note"])]
    fit = [a for a in reach if (a["power_ratio"] or 0) >= FULL and a["enabled"] is not False]
    if spent and len(spent) == len(drills) and not off:
        yes.append(f"The drills report it themselves: \"{spent[0]['note']}\".")
        return say("extraction", "confirmed", "None needed for the cause. The size of the deposit is what was dug.", names(drills))
    if off and len(off) == len(drills):
        yes.append("Every drill is switched off by its policy.")
        return say("planner_inactive", "confirmed", "Read why the policy is off.", names(off))
    if spent or (fit and len(fit) == len(drills) and sunlight(new) == "day"):
        no.append("Some drills report a spent deposit and others do not." if spent else "Every drill reports full power in daylight and no trouble, yet no ore arrives.")
        return say("unknown", "unknown", "Read the output notes of the drills on two pages in daylight.", names(drills), ["deposit spent", "drills idle"])
    no.append("No output note or power reading of the drills: a spent deposit and idle drills look the same from here.")
    return say("extraction", "likely", READ_DRILLS.format(MINER[ore]), names(drills), ["deposit spent", "drills idle: switched off, unpowered or clogged"])


# ------------------------------------------------------------------ earlier points from the local caches
def earlier(records, tick, units, wrecks, stock, light=None):
    """The records as they stood at an earlier tick, for a point whose totals are known."""
    battery = (records["observation"] or {}).get("factory_battery_kwh")
    return dict(records, now=tick, page=None, light=light or {}, planner={}, ledger_tick=min(tick, records.get("ledger_tick") or tick),
                orders=[o for o in records.get("orders") or [] if o[1] < tick], alarms=[a for a in records.get("alarms") or [] if a[0] <= tick],
                expeditions=[e for e in records.get("expeditions") or [] if (e.get("down") or 0) <= tick],
                observation=dict(node=records["node"], tick=tick, units=units, wrecks=wrecks, stock=stock, factory_battery_kwh=battery))


def series(directory, records, ticks=200):
    """Snapshots before the newest one: the watcher's journal, and the pair of readings behind the last interval."""
    obs, points = records.get("observation") or {}, {}
    base = mine.BLUEPRINTS["mn_factory_s_v1"]["bom"]                     # the journal keeps the gap to this bill, not the stock
    path = Path(directory)/"decisions.db"
    if path.exists():
        db = sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)
        try:
            rows = db.execute("select decision from decisions where tick>?", (records["now"]-ticks,)).fetchall()
        finally:
            db.close()
        for raw, in rows:
            site = ((json.loads(raw).get("research") or {}).get("ice") or {}).get("site") or {}
            rec = site.get("recovery")
            if rec and site["tick"] < obs.get("tick", 0):
                stock = {c: base[c]-q for c, q in rec["parts_gap"].items() if q > 0}      # no gap says only "enough"
                points[site["tick"]] = (site["units"], rec["wrecks"], stock, dict(tick=site["tick"], flux=rec["flux"], change=rec["light_change"]))
    step = obs.get("interval")
    if step and "net_stock_t_per_tick" in step:
        tick = obs["tick"]-step["ticks"]
        stock = {c: max(0., q-step["net_stock_t_per_tick"][c]*step["ticks"]) for c, q in obs["stock"].items() if c in step["net_stock_t_per_tick"]}
        near = next((p[3] for t, p in points.items() if abs(t-tick) <= 1), None)
        points[tick] = (obs["units"]-step["unit_change"], obs["wrecks"], stock, near)
    return [ws.build(earlier(records, t, *p)) for t, p in sorted(points.items())]


if __name__ == "__main__":
    from tools import build_audit
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=Path(__file__).resolve().parents[1]/"data/industry")
    parser.add_argument("--ledger", type=Path)
    args = parser.parse_args()
    found = ws.collect(args.data, args.ledger or build_audit.latest())
    print(json.dumps(diagnose(series(args.data, found)+[ws.build(found)]), indent=2, allow_nan=False))
