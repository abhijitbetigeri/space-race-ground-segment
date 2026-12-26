"""What is a deposit worth when the drills also take native metal and silicon? Simulated, offline.

    python -m tools.native_ore BODY [--ticks 1500] [--builds 3|12|0] [--units 50] [--switch 20000] [--both]

The planner is company/mine.py, the controller flight_sw/miner_v5.py, the simulator tools/mine.py. Every ore has its own reserve from the
scan. --builds 0 is one build per fabricator and tick. Values are 0.88 of list for each machine; wear is not taken off, costs neither.
"""
import argparse
import json
import time
from pathlib import Path

from company import bodies
from tools import asteroid_mission as A, rank_bodies as R

M, P, twin = R.M, R.P, R.twin
DATA = Path(__file__).resolve().parent.parent / "data/industry/scanned-bodies.json"
ORES = ("regolith", "rare_earths", "metals", "silicon", "pgms")
CREDIT = 0.88
SINK_K = 312.3
BANK_WEAR = 1.4e-5        # per tick, read on 7,352 banks at ast_c_0167 (ticks 144760-144780); the simulator wears them like a drill at full work
CARGO = A.CARGO


class Ground(M.Site):
    ores, mined = None, None

    def left(self, ore):
        return self.ores.get(ore, 0.0) - (self.mined or {}).get(ore, 0.0)

    def f(self, ore):
        return 0.0 if self.left(ore) <= 0.0 else super().f(ore)


class Orbit(Ground):
    """A body on its way round the Sun. Its surroundings are at SINK_K x flux^0.25: 390 K was read at ast_s_0026 (tick 145919), 305 K at ast_c_0167 (145277)."""
    clock = None

    @property
    def ambient(self):
        return self.__dict__["ambient"] if self.clock is None else SINK_K * max(0.01, self.light(self.clock())) ** 0.25

    @ambient.setter
    def ambient(self, x):
        self.__dict__["ambient"] = x


def heat_wear(temp):
    """Health a machine at rest loses per tick near the damage limit. Read at ast_s_0026, ticks 145917-145950: 0.0010 at 386-391 K, 0.0005 at 384-386 K."""
    return 0.001 * min(1.0, max(0.0, (temp - 380.0) / 6.0))


class Server(twin.Server):
    """Drills say which ore has run out, as the game's do."""
    def view(self):
        v = super().view()
        for a, x in zip(v["assemblies"], self.cx.asms):
            ore = M.ORE.get(x.task)
            a["last_output_note"] = "nominal" if not ore else f"{ore} reserves depleted" if self.cx.site.left(ore) <= 0.0 else f"+{10.0 * x.units:.2f}t {ore}" if x.streak or x.batt > 0 else "nominal"
            if x.recipe == "alloy_niobium_nozzles" and x.streak:
                a["last_output_note"] = f"{x.recipe} x{x.units}.00"
        v["left"] = {o: max(0.0, self.cx.site.left(o)) for o in ORES}
        return v


def run(ores, grades, flux=0.7, ambient=257.0, ticks=1500, builds=0, units=50, switch=20_000, direct=True, places=1500, stop=None, look=1, nozzles=False, alloy=None, bank=None, dark=0, orbit=None, more=None):
    site = Orbit("site", lambda t: flux, ambient, grades) if orbit is None else Orbit("site", orbit, ambient, grades)
    srv = Server(site, ships=1, manifest=[{"kits": [A.KIT], "cargo": dict(CARGO)}])
    cx, mem, out = srv.cx, {}, []
    site.ores, site.mined = ores, cx.led["mined"]
    if orbit is not None:
        site.clock = lambda: cx.tick
    if builds:
        cx.build_cap = lambda: (builds if cx.fabs() else 0) - cx.used_builds
    where = {"node": "site", "grades": grades, "dark_ticks": dark, "night_units": units, "switch_units": switch}
    if direct:
        where["direct"] = [o for o in ("metals", "silicon", *(("pgms",) if nozzles else ())) if ores.get(o, 0.0) > 0]
        where.update({} if alloy is None else {"alloy": alloy})
    where.update({"bank": bank} if bank else {})
    where.update(more or {})
    P.MAX_SITE = places
    for i in range(ticks):
        srv.arrive(i)
        if i % look == 0:
            batches, mem = P.plan(where, srv.view(), mem)
            for acts, _ in batches:
                srv.apply(acts)
        cx.step()
        if orbit is not None:
            for a in cx.asms:
                a.health -= heat_wear(a.temp)
                if a.task == "bank" and 0.05 < a.health and a.temp < 338.0:
                    a.health += M.WEAR - BANK_WEAR
        n = sum(a.units for a in cx.asms if a.health > 0.05)
        out.append((n, CREDIT * sum(a.units * a.bp.cost * (1.0 if orbit is None else a.health) for a in cx.asms if a.health > 0.05), len(cx.asms)))
        if stop and stop(i, out):
            break
    return out, srv


def body(name):
    s = json.loads(DATA.read_text())
    x = s["discovered_asteroids"][name]
    g = bodies.grades(s["intel"], name)
    return {o: x["commodity_reserves_t"].get(o, 0.0) for o in ORES}, {o: g.get(o, 0.0) for o in ORES}


def path(name, start):
    """Sunlight at the body by ticks after `start`, 1 at the Earth's distance."""
    s = json.loads(DATA.read_text())["discovered_asteroids"]
    cat = {"nodes": [*M.CAT["nodes"], bodies.node(s[name])]}
    known = {}

    def light(t):
        k = (start + int(t)) // 10
        if k not in known:
            A._FLUX.clear()
            known[k] = A.flux(name, 10 * k, cat)
        return known[k]
    return light


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("body")
    ap.add_argument("--ticks", type=int, default=1500)
    ap.add_argument("--builds", type=int, default=0)
    ap.add_argument("--units", type=int, default=50)
    ap.add_argument("--switch", type=int, default=20_000)
    ap.add_argument("--flux", type=float, default=0.7)
    ap.add_argument("--old", action="store_true", help="regolith and rare earths only")
    ap.add_argument("--nozzles", action="store_true", help="platinum metals and the alloy_niobium_nozzles recipe too")
    ap.add_argument("--alloy", type=float, help="share of the parts made by that recipe")
    ap.add_argument("--dark", type=int, default=0, help="the night the mine is told to plan for")
    ap.add_argument("--bank", help="design of the last phase, such as mn_bank_sun_v1")
    a = ap.parse_args(argv)
    ores, grades = body(a.body)
    t = time.time()
    out, srv = run(ores, grades, a.flux, ticks=a.ticks, builds=a.builds, units=a.units, switch=a.switch, direct=not a.old, nozzles=a.nozzles, alloy=a.alloy, bank=a.bank, dark=a.dark)
    marks = [n for n in (100, 200, 300, 400, 500, 750, 1000, 1500, 2000, 3000, 4000, 5000) if n <= len(out)]
    print(json.dumps({"body": a.body, "native": not a.old, "nozzles": a.nozzles, "alloy": a.alloy, "builds": a.builds or "per fabricator", "units": a.units, "switch": a.switch,
                      "machines": {n: out[n - 1][0] for n in marks}, "usd_m": {n: round(out[n - 1][1] / 1e6) for n in marks}, "assemblies": out[-1][2],
                      "dug_kt": {k: round(v / 1000) for k, v in srv.cx.led["mined"].items()}, "refused": srv.over, "mass_error": round(srv.cx.mass_error(), 3), "s": round(time.time() - t)}), flush=True)


if __name__ == "__main__":
    main()
