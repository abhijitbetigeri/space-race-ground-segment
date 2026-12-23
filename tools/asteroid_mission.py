"""One mine seed on the heavy carrier we already fly, sent to a small body: can it get there, and can it pay by the end?

    .venv/bin/python -m tools.asteroid_mission [--tick 136520 | --live] [--lead 300] [--json]

Offline unless --live is given (one public read of the current tick). It places no orders and runs no stand.
Order of the table: worst case first. Everything it prints is simulated; what it rests on is listed here.

MEASURED (receipts of moon-mine-3, ticks 135790 and 135823; refuels of the waiting ships; the descent stand)
  M1 The server sizes one burn for the whole delta-v, arrival included, from the mass at departure. One dry mass
     (27.4 t) and the published exhaust speed reproduce the propellant of both receipts; the stand's dry mass is 27.43 t.
  M2 It adds a landing reserve and refuses more than 240 t: 33.5 t for an 84 h flight, 35.5 t for 108 h, both to the Moon.
  M3 Between Earth and Moon the charge is no Lambert figure: a Hohmann hop between mean radii, dearer when flown faster
     (astro._Hop, 0.3 %). The 1.2 and 1.42 once seen over a Lambert plan came from that. No flight around the Sun was ever charged.
  M4 A waiting ship loses hydrogen at 0.25 % (11 t aboard) to 0.40 % (32 t aboard) per tick; the published figure is 0.22 %.
OPEN
  O0 The charge on a flight around the Sun. Four cases: "doc" is the published Lambert transfer, "1.20" and "1.42" are that
     with a surcharge, "hop" is the rule of M3 applied to the orbit around the Sun.
  O1 How the landing reserve is computed for a body with almost no gravity, and whether it keeps growing with flight time.
  O2 Whether the tanks are emptied at departure, as M1 suggests. `late_burn` is the other possibility.
  O3 Ore, light and build limit on such a body. The mine is tests/test_mine_planner.py's server run by company/mine.py's planner.
"""
import argparse
import json
import math
import urllib.request

from company import astro, designs as D
from tests import test_mine_planner as twin

M, P = twin.M, twin.P
END, H, VE = 141_120, astro.TICK_H, D.STAGE_VE
SHIPS = {"heavy": (27.43, 240.0), "stretched": (33.43, 320.0)}   # dry t, tank t. The second is the largest upper stage the docs allow; never built
CARGO = {"avionics": 5.5, "silicon": 3.0}
KIT = P.SEED_KIT
PAYLOAD_T = KIT["mass_t"] + sum(CARGO.values())
LANDING_KMS = 0.06            # down 50 km inside the 2,400 s limit of a descent and stop again: 2 x 21 m/s, and a margin
LOX_LOSS = 0.0007             # per tick, measured: 0.125 t of 178 t
FACTOR = {"doc": 1.01, "1.20": 1.20, "1.42": 1.42, "hop": 1.01}   # charged over planned delta-v
LH2_LOSS = 0.0025, 0.0040     # per tick, seen with 11 t and with 32 t aboard. A coasting ship holds less than either
LAUNCH_USD, TANKERS = 0.72e6, 5                                  # moon-mine-3: $2.89M for one ship and three tankers
COST = LAUNCH_USD * (1 + TANKERS) + D.STATIONS[D.MINE_KIT]["list_usd"] + 1.2 * sum(D.PRICE[c] * t for c, t in CARGO.items())
UNIT_SCORE = 0.88             # of list price, measured on units built in orbit
TARGETS = ("nea_bennu", "nea_ryugu", "nea_kamooalewa", "nea_didymos", "nea_apophis", "nea_itokawa", "nea_eros", "nea_1986da",
           "mars_phobos", "mars_deimos", "belt_vesta", "belt_ceres", "belt_psyche", "belt_pallas", "mercury")
# regolith grade, rare earth grade, tonnes of ore, units built per tick. No grade of any small body was ever seen.
MINES = {"poor": (0.5, 0.004, 50_000.0, 1), "moon-like": (0.87, 0.16, 700_000.0, 3)}
DIM = 0.35, 150.0             # sunlight and ambient K of the mine that is simulated: the worst of all targets
STAY = 1000                   # an arrival with less time than this is not worth a row
STEP, STEP_H, DV_MAX = 20, 120, 8.0


# ------------------------------------------------------------------ the ship
def fuel(dv, coast, case, ship="heavy", payload=PAYLOAD_T, landing=LANDING_KMS, loss=LH2_LOSS[0]):
    """Tonnes to load for a planned dv (km/s), or None if a tank cannot hold it. The landing share boils off on the way."""
    factor, (dry, tank) = FACTOR[case], SHIPS[ship]
    need = (dry + payload) * math.expm1(landing / VE)
    keep = {"lox": need * D.HYDROLOX["lox"] * math.exp(LOX_LOSS * coast), "lh2": need * D.HYDROLOX["lh2"] * math.exp(loss * coast)}
    cruise = (dry + payload + sum(keep.values())) * math.expm1(factor * dv / VE)
    load = {c: cruise * D.HYDROLOX[c] + keep[c] for c in keep}
    return dict(load, cruise=cruise, keep=sum(keep.values())) if all(load[c] <= tank * D.HYDROLOX[c] for c in load) else None


def reserve_room(dv, case, ship="heavy", payload=PAYLOAD_T):
    """The largest landing reserve (t) the server may ask for before it refuses this flight."""
    dry, tank = SHIPS[ship]
    r = math.exp(FACTOR[case] * dv / VE)
    return (tank - (dry + payload) * (r - 1)) / r


def late_burn(dv_dep, dv_arr, coast, case, ship="heavy", payload=PAYLOAD_T):
    """O2 the other way: can the tanks hold it if the arrival burn is flown from what is left after the coast?"""
    return fuel(dv_dep, coast, case, ship, payload, landing=FACTOR[case] * dv_arr + LANDING_KMS) is not None


def moon_reserve(payload=PAYLOAD_T, ship="heavy"):
    """What the server would keep back if it treated the target like the Moon: 35.5 t for 27.4 + 26.2 t."""
    return 35.5 / 53.6 * (SHIPS[ship][0] + payload)


# ------------------------------------------------------------------ the way
def routes(dest, first, last=END - STAY, cat=M.CAT):
    """[(arrival tick, departure, hours, dv)] on a coarse grid."""
    r, out = astro._Route(cat, "leo_freeflyer", dest), []
    for t in range(first, last, STEP):
        dep = r.a.state(t * H)
        for h in range(480, 24_001, STEP_H):
            arrive = t + math.ceil(h / H)
            if arrive > last:
                break
            dv = r.cost(t, h, dep)
            if dv < DV_MAX:
                out.append((arrive, t, h, dv))
    return out


def hop(dest, cat=M.CAT):
    """(dv, hours) of the slow flight if the server charges flights around the Sun as it does those to the Moon (astro._Hop)."""
    r, ends = astro._Route(cat, "leo_freeflyer", dest), []
    for end in (r.a, r.b):
        x, v = end.state(0.0)
        h = astro._cross(x, v)
        ends.append((-r.mu / (astro._norm(v) ** 2 - 2 * r.mu / astro._norm(x)), [q / astro._norm(h) for q in h]))
    (r1, n1), (r2, n2) = ends
    lo, hi, am = min(r1, r2), max(r1, r2), (r1 + r2) / 2
    inner = math.sqrt(r.mu * (2 / lo - 1 / am)) - math.sqrt(r.mu / lo)
    va, vc = math.sqrt(r.mu * (2 / hi - 1 / am)), math.sqrt(r.mu / hi)
    outer = math.sqrt(va * va + vc * vc - 2 * va * vc * astro._dot(n1, n2))
    climb = sum((math.sqrt(2) - 1) * math.sqrt(m / q) for end in (r.a, r.b) for m, q in end.wells)
    return inner + outer + climb, math.pi * math.sqrt(am ** 3 / r.mu) / 3600


def hop_routes(dest, first, last=END - STAY, cat=M.CAT):
    """Like `routes`, under the rule of `hop`. The departure tick does not matter, so it is always the first."""
    dv, slow = hop(dest, cat)
    out = []
    for h in range(480, int(slow) + STEP_H, STEP_H):
        cost, arrive = dv * (1 + astro.FAST_PENALTY * max(0.0, slow / h - 1)), first + math.ceil(h / H)
        if cost < DV_MAX and arrive <= last:
            out.append((arrive, first, h, cost))
    return out


def earliest(rows, case, ship="heavy", loss=LH2_LOSS[0]):
    return min((x for x in rows if fuel(x[3], x[0] - x[1], case, ship, loss=loss)), default=None)


# ------------------------------------------------------------------ the site
_FLUX = {}


def flux(dest, tick, cat=M.CAT):
    """Sunlight over that at 1 AU. The catalogue's solar_flux of these bodies is exactly this, without night."""
    k = (dest, int(tick) // 10)
    if k not in _FLUX:
        _FLUX[k] = (astro.AU_KM / astro._norm(astro.node_state(cat, dest, k[1] * 10 * H)[0])) ** 2
    return _FLUX[k]


def blackout(dest, a, b, cat=M.CAT):
    """Ticks without contact: the body behind the Sun and within 3.5 degrees of it, seen from Earth."""
    n = 0
    for t in range(a, b, 5):
        e, x = astro._helio("earth", t * H)[0], astro.node_state(cat, dest, t * H)[0]
        to, sun = astro._sub(x, e), tuple(-q for q in e)
        c = astro._dot(to, sun) / astro._norm(to) / astro._norm(sun)
        n += 5 * (c > math.cos(math.radians(3.5)) and astro._norm(to) > astro._norm(e))
    return n


def idle_heater_kw(name, ambient, hold=245.0):
    """Heater power that keeps an idle machine at `hold` with its loops stowed: published radiator and insulation losses."""
    bp = twin.BPS[name]
    leak = (0.011 + 0.00075 * bp.mass) * (hold - ambient)
    return max(0.0, leak + bp.reject * 0.045 * (hold ** 4 - ambient ** 4) / 9.190e9 - bp.base_heat)


def mine(light, ambient, ticks, kind, dark=0):
    """The service's own planner and registered designs on one seed. `worth` is the list value of what stands there, tick by tick."""
    reg, rare, ore, builds = MINES[kind]
    site = M.Site("site", light, ambient, {"regolith": reg, "rare_earths": rare}, reserves=ore)
    srv = twin.Server(site, ships=1, manifest=[{"kits": [KIT], "cargo": CARGO}])
    cx, mem, worth, quiet = srv.cx, {}, [], 0
    cx.build_cap = lambda: (builds if cx.fabs() else 0) - cx.used_builds
    where = {"node": "site", "grades": site.grades, "dark_ticks": dark}
    for i in range(ticks):
        srv.arrive(i)
        batches, mem = P.plan(where, srv.view(), mem)
        for acts, _ in batches:
            srv.apply(acts)
        before = dict(cx.inv)
        cx.step()
        worth.append(sum(a.units * a.bp.cost for a in cx.asms if a.health > 0.05))
        quiet = quiet + 1 if not batches and cx.reserves < 1.0 and cx.inv == before else 0
        if quiet > 100:                                   # the ore is gone and every machine stands idle: nothing changes any more
            break
    return {"units": sum(a.units for a in cx.asms if a.health > 0.05), "worth": worth, "ore_t": ore - cx.reserves, "tonnes_off": cx.mass_error()}


def nev(got, ticks):
    return round(UNIT_SCORE * got["worth"][min(ticks, len(got["worth"])) - 1] - COST)


# ------------------------------------------------------------------ the table
def study(tick, lead=300, targets=TARGETS):
    first = tick + lead
    grown = {k: mine(lambda t: DIM[0], DIM[1], END - first, k) for k in MINES}      # one run serves all: the planner does not know the end
    out = []
    for dest in targets:
        node, rows, hops = astro.get_node(M.CAT, dest), routes(dest, first), hop_routes(dest, first)
        row = {"target": dest, "ambient_k": node["ambient_temp_k"], "least_dv": round(min((x[3] for x in rows + hops), default=math.inf), 2), "flights": {}}
        for name, ship in [(c, "heavy") for c in FACTOR] + [("1.42 big", "stretched")]:
            case = name.split()[0]
            known = hops if case == "hop" else rows
            x, cold = earliest(known, case, ship), earliest(known, case, ship, LH2_LOSS[1])
            if x is None:
                continue
            arrive, depart, hours, dv = x
            f = fuel(dv, arrive - depart, case, ship)
            leg = None if case == "hop" else astro.transfer(M.CAT, "leo_freeflyer", dest, depart, hours)
            light = [flux(dest, t) for t in range(arrive, END, 50)]
            row["flights"][name] = {
                "depart": depart, "hours": hours, "arrive": arrive, "left": END - arrive, "left_if_leaky": END - cold[0] if cold else 0, "dv": round(dv, 2),
                "charged_dv": round(dv * FACTOR[case], 2), "fuel_t": round(f["cruise"] + f["keep"], 1),
                "reserve_room_t": round(max(reserve_room(r[3], case, ship) for r in known), 1),
                "late_burn_ok": leg and late_burn(leg.dv_dep, leg.dv_arr, arrive - depart, case, ship),
                "last_departure": None if leg is None else max(r[1] for r in rows if fuel(r[3], r[0] - r[1], case, ship)),
                "sun": [round(min(light), 2), round(max(light), 2)], "blackout": blackout(dest, arrive, END),
                "nev_usd": {k: nev(grown[k], END - arrive) for k in MINES}}
        out.append(row)
    return sorted(out, key=worst_first, reverse=True)


def worst_first(row):
    """Ticks left at the site over all cases and both hydrogen losses, worst first; a case that cannot fly counts as none."""
    return sorted(row["flights"][c][k] if c in row["flights"] else 0 for c in FACTOR for k in ("left", "left_if_leaky"))


def moon(tick, lead=300):
    """The same ship, seed and mines on malapert_ridge, whose night, grades and delta-v are measured."""
    left = END - tick - lead - 13
    return {k: nev(mine(M.ridge, 220.0, left, k, dark=28), left) for k in MINES}


def probe(dest, tick, lead=20):
    """The longest departure that no ship of ours can fly under any case. The refusal states the charged delta-v and the landing reserve.

    The empty stage alone would need 1.3 tanks, so nothing can leave by accident."""
    r, (base, slow), best = astro._Route(M.CAT, "leo_freeflyer", dest), hop(dest), None
    for h in range(240, 24_001, 240):
        plan = {"doc": r.cost(tick + lead, h), "hop": base * (1 + astro.FAST_PENALTY * max(0.0, slow / h - 1))}
        if SHIPS["heavy"][0] * math.expm1(min(plan.values()) / VE) > 1.3 * SHIPS["heavy"][1]:
            best = {"dest": dest, "depart": tick + lead, "tof_hours": h, "expect": {k: round(v, 2) for k, v in plan.items()}}
    return best


def now():
    with urllib.request.urlopen("https://space-race.durableintel.com/v1/leaderboard", timeout=30) as r:
        return json.load(r)["tick"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tick", type=int, default=136_520)
    ap.add_argument("--live", action="store_true", help="read the current tick")
    ap.add_argument("--lead", type=int, default=300)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    tick = now() if a.live else a.tick
    rows, home = study(tick, a.lead), moon(tick, a.lead)
    if a.json:
        print(json.dumps({"tick": tick, "cost_usd": COST, "rows": rows, "malapert_ridge": home, "probe": probe(rows[0]["target"], tick)}, indent=1))
        return
    print(f"tick {tick}, first departure {tick + a.lead}, payload {PAYLOAD_T:.1f} t, cost ${COST / 1e6:.1f}M; NEV change by {END}, $M, for a poor and a moon-like deposit")
    print(f"reserve room: the most the server may keep back for landing on the cheapest flight. As for the Moon it would be {moon_reserve():.0f} t")
    print("target         flight    depart  hours  arrive  left  dv plan/charged  fuel t  left at 0.4%  reserve room  late burn   sunlight  blackout  last departure   poor  moon-like")
    for r in rows:
        if not r["flights"]:
            print(f"{r['target']:14s} no departure" + (f": at least {r['least_dv']:.2f} km/s planned" if r["least_dv"] < DV_MAX else f": over {DV_MAX:.0f} km/s planned"))
        for name, c in r["flights"].items():
            burn = {None: "?", True: "fits", False: "no"}[c["late_burn_ok"]]
            print(f"{r['target']:14s} {name:8s}  {c['depart']}  {c['hours']:5d}  {c['arrive']}  {c['left']:4d}  {c['dv']:6.2f} / {c['charged_dv']:5.2f}  {c['fuel_t']:6.0f}  {c['left_if_leaky'] or 'no flight':>12}  {c['reserve_room_t']:12.1f}  "
                  f"{burn:>9s}  {c['sun'][0]:.2f}-{c['sun'][1]:.2f}  {c['blackout']:8d}  {c['last_departure'] or 'any':>14}  {c['nev_usd']['poor'] / 1e6:5.0f}  {c['nev_usd']['moon-like'] / 1e6:9.0f}")
    print("malapert_ridge, same seed: " + ", ".join(f"{k} {v / 1e6:.0f}" for k, v in home.items()))
    print("free probe, refused in every case; km/s to expect:", probe(rows[0]["target"], tick))


if __name__ == "__main__":
    main()
