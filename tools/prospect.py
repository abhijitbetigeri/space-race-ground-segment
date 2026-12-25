"""Which small body should the next mine go to, when machines wear out in the heat? Offline; it orders nothing and asks no server.

    python -m tools.prospect                      the queue, with what each body would hold at the end (about 30 s)
    python -m tools.prospect --windows            every launch window, and what was dropped and why
    python -m tools.prospect --heat               orbit, temperatures and hot passes of every body
    python -m tools.prospect --check              the wear law against what our mine at ast_s_0026 really lost
    python -m tools.prospect --grow BODY LANDING  one run of the growth simulator on the true orbit, as a line for GROWTH
    options: --first 151100  --end 161280  --bodies a,b  --json

Flights are those of company/routes.py (the published Lambert transfer). The fuel rule is that of company/fuel.py with the weights read on
our two departures. The growth simulator is the one of the metal-1224 copy, which follows a body around the Sun; its results are kept in
GROWTH below, so that the queue needs no simulation.
"""
import argparse
import json
import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from company import astro, bodies, designs as D, routes  # noqa: E402

DATA = ROOT / "data/industry"
METAL = ROOT.parent / "metal-1224"
ORIGIN = "leo_freeflyer"
FIRST, END = 151_100, 161_280       # first departure that can still be decided (it was about tick 150,820 when this was written); end of the next epoch

# ---- heat -------------------------------------------------------------------------------------------------------------------------
SINK_K = 312.3                      # surroundings at 1 AU; they go with flux^0.25. Fitted at two bodies
BREAK_K, BREAK = 395.0, 0.28        # documented: thermal runaway, health lost per tick
THROTTLE_K = 345.0                  # documented: machines work less from here on
# Health a resting machine loses per tick, measured, at the middle of the temperatures it was read at. Between them log(loss) is a line.
WEAR = ((319.5, 8e-6), (349.0, 1.6e-4), (385.0, 5e-4), (390.0, 1e-3))
FLOOR = 2.0e-5                      # what the mine at ast_s_0026 lost per tick between its hot passes, whatever the cause (--check)
HARD = 1.1                          # it lost that much more in each of three whole hot passes than WEAR says (--check)
WRECK = 0.05                        # documented: at this health a machine is a wreck and counts for almost nothing

# ---- flight -----------------------------------------------------------------------------------------------------------------------
DRY_T, PAYLOAD_T, TANK_T = 27.35, 4.7 + 3.3 + 15.35, 240.0      # both departure receipts; avionics, silicon, seed kit
LEAK = 0.0057                       # of the hydrogen per tick in flight, measured on ast-mine-2
LAND_T = 0.5                        # tonnes that must still burn at the landing
TANK_MOST = 0.95                    # more than this is dropped. The service itself plans at most routes.ROOM = 0.90
HULL_WEAR = 4.95e-4                 # per tick: a fresh hull gives 36.3 t of metals, ours gave 31.1 and 31.2 t, 275 and 297 ticks after departure.
                                    # Both flights were alike: part of the loss may belong to the landing, and then long flights are better than this
UNPACK = 16                         # ticks from the landing to the scrapping of the hull, both times
HULL_LEAST = 0.82                   # what the first machines need
HOLD, PREPARE = 140, 60             # ticks: ship bought to departure (136 at ast-mine-2, 1505 at ast-mine-1, which missed a window); stand run and configuration
HOURS = (800, 5000, 100)

# ---- growth ----------------------------------------------------------------------------------------------------------------------
# Share of its best value a mine has reached, by ticks after landing. LATE is ast_s_0026 as it was (it rested through two hot passes);
# EARLY is a cool body: ast_c_0167 doubled every 30 ticks and was done after 549 with 9,600 machines, 120,000 need four doublings more.
LATE = ((474, 0.0), (539, 0.20), (611, 0.50), (683, 0.72), (753, 0.79), (1340, 0.80), (1477, 0.92), (1544, 0.98), (1675, 1.0))
EARLY = ((480, 0.0), (700, 1.0))
MATCH = {"ast_s_0026": (23.1, 21.3), "ast_c_0167": (1.44, 1.73)}       # $B, simulated on the true orbit and measured
LOW = MATCH["ast_s_0026"][1] / MATCH["ast_s_0026"][0]
DUG_OUT = {"ast_c_0167": "our first mine dug it out", "ast_s_0026": "our second mine dug it out"}       # the scan is older than both
# {body: {landing tick: ($B with the nozzle recipe, $B without)}}: --grow
GROWTH = {
    "ast_c_0048": {153_096: (1.173, 1.173), 159_026: (1.209, 1.209)},
    "ast_c_0084": {156_096: (1.218, 1.218)},
    "ast_c_0106": {155_160: (1.959, 1.959)},
    "ast_c_0150": {160_456: (0.349, 0.349)},
    "ast_c_0225": {153_446: (3.611, 3.611), 154_501: (3.48, 3.48)},
    "ast_m_0055": {153_001: (0.003, 0.002)},
    "ast_m_0119": {154_726: (12.498, 1.165)},
    "ast_m_0155": {157_616: (10.086, 0.942), 158_376: (10.061, 0.843), 159_146: (10.213, 0.948)},
    "ast_m_0183": {153_298: (1.503, 0.136)},
    "ast_s_0028": {151_776: (0.296, 0.245), 157_726: (0.304, 0.24)},
    "ast_s_0034": {156_316: (12.682, 10.204)},
    "ast_s_0063": {156_152: (24.632, 19.315)},
    "ast_s_0113": {152_765: (0.971, 0.785), 155_865: (0.97, 0.757), 158_936: (0.991, 0.763)},
    "ast_s_0116": {153_426: (3.181, 2.559), 160_566: (3.227, 2.569)},
    "ast_s_0130": {155_028: (0.282, 0.232), 159_237: (0.283, 0.234)},
    "ast_s_0138": {155_816: (0.282, 0.23), 159_616: (0.284, 0.226)},
    "ast_s_0143": {151_180: (21.136, 16.513)},
    "ast_s_0169": {152_576: (6.42, 4.972), 157_556: (6.21, 4.847)},
    "ast_s_0172": {157_296: (0.277, 0.232), 159_846: (0.285, 0.233)},
    "ast_s_0174": {157_671: (0.367, 0.297)},
    "ast_s_0180": {156_996: (1.646, 1.254)},
    "ast_s_0191": {157_826: (0.555, 0.437)},
}


def scanned(path=None):
    """{name: body} of the scan of tick 143,726, and the reserves left at tick 145,349 as a share of those of the scan."""
    found = json.loads(Path(path or DATA / "scanned-bodies.json").read_text())["discovered_asteroids"]
    later = json.loads((DATA / "reserves-145349.json").read_text())
    out = {}
    for k, b in found.items():
        was = sum((b.get("commodity_reserves_t") or {}).values())
        out[k] = dict(b, left=min(1.0, later[k][0] / was) if k in later and was else 1.0)
    return out


def distance(orbit, tick):
    """AU from the Sun."""
    return astro._norm(astro.kepler_state(orbit, tick * astro.TICK_H, astro.MU["sun"])[0])


def surroundings(au):
    """K at a distance from the Sun: SINK_K x flux^0.25, and flux is 1 / au^2."""
    return SINK_K / math.sqrt(au)


def temperature(orbit, tick):
    return surroundings(distance(orbit, tick))


def wear(kelvin, hard=False):
    """Health a resting machine loses in one tick; `hard` is the worse law, fitted to a whole mine."""
    if kelvin > BREAK_K:
        return BREAK
    loss = WEAR[0][1]
    for (a, x), (b, y) in zip(WEAR, WEAR[1:]):
        if kelvin > a:
            loss = x * (y / x) ** ((kelvin - a) / (b - a))
    return max(FLOOR, HARD * loss) if hard else loss


def losses(orbit, first, last, hard=False, step=5):
    """Health lost by a resting machine since `first`, at every `step` ticks up to `last`."""
    total, out = 0.0, [(first, 0.0)]
    for t in range(first, last, step):
        n = min(step, last - t)
        total += n * wear(temperature(orbit, t + n / 2), hard)
        out.append((t + n, total))
    return out


def retained(orbit, first, last, hard=False, start=1.0):
    """Health left at `last` to a machine that had `start` at `first` and rested since. 0 for a wreck. The loss does not depend on the health."""
    h = start - losses(orbit, first, last, hard)[-1][1] if last > first else start
    return h if h > WRECK else 0.0


def passes(orbit, first, last, limit=THROTTLE_K, step=5):
    """[(from, to, hottest K)] with surroundings above `limit`."""
    out = []
    for t in range(first, last + 1, step):
        k = temperature(orbit, t)
        if k > limit:
            if out and out[-1][1] == t - step:
                out[-1] = (out[-1][0], t, max(out[-1][2], k))
            else:
                out.append((t, t, k))
    return out


# ---- flights ---------------------------------------------------------------------------------------------------------------------
def fuel(dv, ticks, payload=PAYLOAD_T, dry=DRY_T):
    """Tonnes at departure: company/fuel.departure_fuel with the measured dry mass, and a reserve that still burns LAND_T after `ticks`."""
    reserve = LAND_T * math.exp(LEAK * ticks)
    return reserve + 1.01 * (dry + payload + reserve) * math.expm1(D.DV_FACTOR * dv / D.STAGE_VE) + 0.3


def hull(ticks):
    """Health of the hull when it is taken apart, after a flight of so many ticks."""
    return 1.0 - HULL_WEAR * (ticks + UNPACK)


def keep(flight, most=TANK_MOST, least=HULL_LEAST):
    """Why a flight is dropped, or None."""
    if flight["share"] > most:
        return "fuel"
    return "hull" if flight["hull"] < least else None


def margin(flight):
    """The smaller of the two margins, fuel under the service's own limit and hull above what the machines need, each as a share of its range."""
    return min((routes.ROOM - flight["share"]) / routes.ROOM, (flight["hull"] - HULL_LEAST) / (1.0 - HULL_LEAST))


def option(dv, tick, hours):
    n = routes.arrival(0, hours)
    f = fuel(dv, n)
    return {"depart": tick, "land": tick + n, "dv": round(dv, 2), "fuel_t": round(f, 1), "share": f / TANK_T, "hull": hull(n)}


def windows(flights, step=routes.STEP):
    """Runs of departures with a flight that is kept: [{opens, closes, best, soonest}]. `best` has the widest margin on fuel and hull together."""
    by = {}
    for f in flights:
        if keep(f) is None:
            by.setdefault(f["depart"], []).append(f)
    out = []
    for t in sorted(by):
        if not out or t - out[-1]["closes"] > step:
            out.append({"opens": t, "closes": t, "all": []})
        out[-1]["closes"] = t
        out[-1]["all"] += by[t]
    for w in out:
        rows = w.pop("all")
        w["best"], w["soonest"] = max(rows, key=margin), min(rows, key=lambda f: (f["land"], f["share"]))
        w["decide"] = w["best"]["depart"] - HOLD - PREPARE
        w["decide_last"] = w["closes"] - HOLD - PREPARE
    return out


def nodes(found):
    from tools import asteroid_mission as A
    return {**{n["id"]: n for n in A.M.CAT["nodes"]}, **{k: bodies.node(b) for k, b in found.items()}}


def options(known, name, first, last, hours=HOURS):
    routes._TABLE.clear()
    return [option(dv, t, h) for dv, t, h in routes.flights(known, {"dest": name, "tof_hours": hours}, ORIGIN, first, last)]


# ---- value -----------------------------------------------------------------------------------------------------------------------
def held(orbit, land, end, curve, hard=False):
    """(share of the best value still held at `end`, the same without wear): each machine wears from the tick it was built."""
    lost = dict(losses(orbit, land, end, hard)) if end > land else {}
    if not lost:
        return 0.0, 0.0
    total, got, grown = lost[end], 0.0, 0.0
    for (a, x), (b, y) in zip(curve, curve[1:]):
        for i in range(10):
            t = land + round((a + (i + 0.5) * (b - a) / 10) / 5) * 5
            if t < end:
                h = 1.0 - (total - lost[t])
                grown += (y - x) / 10
                got += (y - x) / 10 * (h if h > WRECK else 0.0)
    return got, grown


def best_growth(name, land):
    rows = GROWTH.get(name)
    return rows[min(rows, key=lambda t: abs(t - land))] if rows else None


def value(name, orbit, land, end, left=1.0):
    """$B at `end`: low, high, and the same two if there were no heat; None if the growth was not simulated."""
    g = best_growth(name, land)
    if not g:
        return None
    # The recipe has worked for us on an S body. An M body lives on it from the start, for it has no silicon ore: the low case goes without
    sure = LOW * (g[0] if name.startswith("ast_s") else g[1])
    (a, x), (b, y) = held(orbit, land, end, LATE, True), held(orbit, land, end, EARLY)
    return {"low": left * sure * a, "high": left * g[0] * b, "low_cold": left * sure * x, "high_cold": left * g[0] * y}


def queue(found, first=FIRST, end=END, names=None):
    known, out, dropped = nodes(found), [], []
    for name in names or sorted(found):
        b = found[name]
        ore = b.get("commodity_reserves_t") or {}
        if name in DUG_OUT:
            dropped.append((name, DUG_OUT[name]))
            continue
        if not (ore.get("regolith") and ore.get("rare_earths")):
            dropped.append((name, "no regolith or no rare earths left"))
            continue
        flights, orbit = options(known, name, first, end - 500), b["orbital_elements"]
        ws = windows(flights)
        if not ws:
            fits = [f for f in flights if f["share"] <= TANK_MOST]
            least = min(flights, key=lambda f: f["share"], default=None)
            why = (f"only flights that wear the hull below {HULL_LEAST}: best {max(f['hull'] for f in fits):.2f}" if fits else
                   f"needs {least['share']:.0%} of the tank at least" if least else f"no flight under {routes.DV_MOST} km/s")
            dropped.append((name, why))
        for w in ws:
            f = w["best"]
            temps = [temperature(orbit, t) for t in range(f["land"], end + 1, 5)]
            w.update(body=name, ore_mt=sum(ore.values()) / 1e6, cool=min(temps), hot=max(temps), at_landing=temps[0],
                     health=(retained(orbit, f["land"], end, True), retained(orbit, f["land"], end)), usd=value(name, orbit, f["land"], end, b["left"]))
            out.append(w)
    return out, dropped


def middle(w):
    return (w["usd"]["low"] + w["usd"]["high"]) / 2 if w["usd"] else 0.0


def best_each(rows):
    """One window per body: the first to land of those within a tenth of its greatest value, for a missed one can then be flown later. Best body first."""
    out = {}
    for w in rows:
        out.setdefault(w["body"], []).append(w)
    picked = [min((w for w in ws if middle(w) >= 0.9 * max(map(middle, ws))), key=lambda w: w["best"]["land"]) for ws in out.values()]
    return sorted(picked, key=middle, reverse=True)


def show(rows):
    print("body         opens-closes    decide(last)     departs  lands   km/s  tank  hull  K after landing  health kept   value $B     no heat $B")
    for w in rows:
        f, u = w["best"], w["usd"]
        money = f"{u['low']:5.2f}-{u['high']:5.2f}  {u['low_cold']:5.2f}-{u['high_cold']:5.2f}" if u else "not simulated"
        print(f"{w['body']:11s}  {w['opens']}-{w['closes']}  {w['decide']}({w['decide_last']})  {f['depart']}  {f['land']}  {f['dv']:4.2f}  {f['share']:4.0%}{'*' if f['share'] > routes.ROOM else ' '} "
              f"{f['hull']:4.2f}  {w['cool']:3.0f}-{w['hot']:3.0f} ({w['at_landing']:3.0f})   {w['health'][0]:4.2f}-{w['health'][1]:4.2f}   {money}")


def grow(name, land, ticks=1500, seconds=50):
    """[$B with the recipe, $B without, ticks to 95% of the first] on the simulator of metal-1224, which is only read."""
    code = ("import sys,time,json; sys.dont_write_bytecode=True; sys.path.insert(0,sys.argv[1])\n"
            "from tools import native_ore as N\n"
            "name,land,out=sys.argv[2],int(sys.argv[3]),[]\n"
            "ores,g=N.body(name)\n"
            "for noz in (True,False):\n"
            f"    t=time.time(); r,_=N.run(ores,g,ticks={ticks},units=1000,nozzles=noz,orbit=N.path(name,land),stop=lambda i,o: time.time()-t>{seconds / 2} or (i>500 and o[-1][0]==o[-300][0]>100))\n"
            "    v=[x[1] for x in r]; m=max(v); out+=[round(m/1e9,3),next(i for i,x in enumerate(v) if x>=.95*m)]\n"
            "print(json.dumps(out))")
    p = subprocess.run([sys.executable, "-B", "-c", code, str(METAL), name, str(land)], capture_output=True, text=True, cwd=METAL, check=True)
    return json.loads(p.stdout.splitlines()[-1])


def check():
    """The mine at ast_s_0026: value above the $1.7B that stood elsewhere, read from the company's own record, against the law."""
    orbit, seen = scanned()["ast_s_0026"]["orbital_elements"], ((147513, 23.06), (147893, 20.02), (148397, 19.78), (148771, 16.68), (149286, 16.44), (149725, 13.32), (150168, 12.20), (150613, 8.45))
    top = seen[0][1] - 1.75
    for (a, x), (b, y) in zip(seen, seen[1:]):
        lost = losses(orbit, a, b)[-1][1]
        print(f"{a}-{b}: hottest {max(temperature(orbit, t) for t in range(a, b)):.0f} K, lost {(x - y) / top:.3f} of the best value, the law says {lost:.3f} (the hard law {losses(orbit, a, b, True)[-1][1]:.3f})")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--first", type=int, default=FIRST)
    ap.add_argument("--end", type=int, default=END)
    ap.add_argument("--bodies", default="")
    for x in ("windows", "heat", "check", "json"):
        ap.add_argument(f"--{x}", action="store_true")
    ap.add_argument("--grow", nargs=2, metavar=("BODY", "LANDING"))
    a = ap.parse_args(argv)
    if a.check:
        return check()
    if a.grow:
        return print(json.dumps([*a.grow, *grow(a.grow[0], int(a.grow[1]))]), flush=True)
    found = scanned()
    names = [x for x in a.bodies.split(",") if x] or None
    if a.heat:
        for k in names or sorted(found):
            o = found[k]["orbital_elements"]
            t = [temperature(o, x) for x in range(150_700, a.end + 1, 5)]
            hot = passes(o, 150_700, a.end)
            print(f"{k:11s} {o['a'] * (1 - o['e']):.3f}-{o['a'] * (1 + o['e']):.3f} AU  {min(t):.0f}-{max(t):.0f} K  period {o['period_hours'] / astro.TICK_H:4.0f}  kept {retained(o, 150_700, a.end, True):.2f}-{retained(o, 150_700, a.end):.2f}  "
                  f"above {THROTTLE_K:.0f} K: " + (", ".join(f"{x}-{y}" for x, y, _ in hot) or "never"))
        return None
    rows, dropped = queue(found, a.first, a.end, names)
    if a.json:
        return print(json.dumps({"rows": rows, "dropped": dropped}))
    show(sorted(rows, key=lambda w: (w["body"], w["opens"])) if a.windows else best_each(rows))
    for name, why in dropped:
        print(f"{name:11s}  dropped: {why}")
    return None


if __name__ == "__main__":
    main()
