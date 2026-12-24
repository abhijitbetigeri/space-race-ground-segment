"""What would stop the first mine on a small body? Stress runs of the planner and the site controller. Simulated only: no network, no orders.

    PYTHONPATH=. .venv/bin/python tools/asteroid_survival.py sun | nights | hidden | link | fields | heat | rules | units

  sun      constant light at several strengths
  nights   a start in the dark, and a first night 5, 20 or 40 ticks after the landing, announced by the site
  hidden   the same nights when the catalogue keeps showing constant light, as it does for every small body
  link     no contact for 20 to 100 ticks, right after the landing and during growth
  fields   telemetry fields absent, null or odd, one at a time
  heat     bus temperature at full duty, for several unit counts
  rules    what the rules made for nights cost in constant light
  units    the limit of units per assembly over 2,000 ticks
  hull     how much of the landed stage must come back as parts, for several cargoes
  wait     a landing in a hidden night when the kit waits for the light its own ship reports

The planner is company/mine.py, the controller flight_sw/miner_v3.py, the simulator tools/mine.py, with its own assumptions (its docstring).
"""
import json
import math
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "tools")]
import tools.rank_bodies as R  # noqa: E402

M, P, twin = R.M, R.P, R.twin
BODY = json.loads((ROOT / "tests/fixtures/ast-c-0167.json").read_text())["ast_c_0167"]
FLUX = BODY["state_vector"]["irradiance_wm2"] / 1361.0
AMBIENT = BODY["ambient_temp_k"]
GRADES = {"regolith": 1.14, "rare_earths": 1.19}
ORES = {k: BODY["commodity_reserves_t"][k] for k in GRADES}
CARGO = {"structural_parts": 0.0, "avionics": 5.0, "silicon": 3.0}
SOURCE = (ROOT / "flight_sw/miner_v3.py").read_text()


def sun(flux=FLUX):
    return lambda t: flux


def nights(first, day=54, dark=28, flux=FLUX):
    """Light until tick `first`, then `dark` ticks without, then days and nights of these lengths."""
    def light(t):
        k = (t - first) % (day + dark)
        return flux if t < first or k >= dark else 0.0
    return light


def variant(*swaps):
    """A file with the controller after the given text replacements."""
    src = SOURCE
    for old, new in swaps:
        assert src.count(old) == 1, old
        src = src.replace(old, new)
    f = Path(tempfile.mkdtemp()) / "miner.py"
    f.write_text(src)
    return f


def run(light, ticks=400, dark=28, shown=None, silent=(), field=None, path=None, cap=3, units=None, told="site", patch=None, hold=None):
    """One mine from the landing on. `shown` is the catalogue's light when it differs from the true one; `told` "null" hides the coming
    change from the machines too; `silent` are ticks without contact; `field` edits the telemetry; `hold(tick, cx)` may stop the planner."""
    site = R.Ground("site", light, AMBIENT, GRADES)
    keep, R.CARGO = R.CARGO, CARGO
    srv = twin.Server(site, ships=1, manifest=[{"kits": [R.A.KIT], "cargo": CARGO}], pool=True, draw=1.5, path=path)
    R.CARGO = keep
    cx = srv.cx
    site.ores, site.mined = ORES, cx.led["mined"]
    if cap:
        cx.build_cap = lambda: (cap if cx.fabs() else 0) - cx.used_builds
    if told == "null":
        site.change = lambda t: None
    if field:
        inner = cx.telemetry

        def telemetry(*a):
            return field(inner(*a))
        cx.telemetry = telemetry
    where = {"node": "site", "grades": GRADES, "dark_ticks": dark}
    if units:
        where["night_units"] = units
    mem, out = {}, {"units": [], "hot": 0.0, "cold": 999.0, "first": None, "lost_at": None, "alarms": set()}
    for i in range(ticks):
        srv.arrive(i)
        view = srv.view()
        view["in_contact"] = i not in silent
        if shown is not None:
            view["light"] = {"flux": shown, "change": None}
        if patch:
            view = patch(view, cx)
        batches, mem = P.plan(where, view, mem)
        for acts, _ in batches:
            srv.apply(acts)
        cx.step()
        live = [a for a in cx.asms if a.health > 0.05]
        n = sum(a.units for a in live)
        out["units"].append(n)
        out["alarms"] |= set(mem.get("alarms") or ())
        if n and out["first"] is None:
            out["first"] = i
        if out["lost_at"] is None and any(a.health <= 0.05 for a in cx.asms):
            out["lost_at"] = i
        if live:
            out["hot"], out["cold"] = max(out["hot"], *(a.temp for a in live)), min(out["cold"], *(a.temp for a in live))
    out["lost"] = sum(a.units for a in cx.asms if a.health <= 0.05)
    out["asms"], out["health"] = len(cx.asms), min((a.health for a in cx.asms), default=None)
    return out


def show(name, o):
    u = o["units"]
    marks = [k for k in (50, 100, 200, 300, 400, 600, 1000, 1500, 2000) if k <= len(u)]
    print(f"{name:46s} units {' '.join(f'{k}:{u[k - 1]}' for k in marks)} | lost {o['lost']} since {o['lost_at']} | bus {o['cold']:.0f}-{o['hot']:.0f} K"
          f" | assemblies {o['asms']} least health {o['health'] if o['health'] is None else round(o['health'], 2)}", *sorted(o["alarms"])[:1], flush=True)


def do_sun():
    for f in (FLUX, 0.4, 0.2):
        show(f"constant sun {f:.2f}", run(sun(f)))


def do_nights(**kw):
    name = "hidden" if kw else "told"
    for first in (0, 5, 20, 40):
        show(f"{name}: night of 28 from tick {first}", run(nights(first), **kw))
    show(f"{name}: night of 60 from tick 20", run(nights(20, 60, 60), **kw))
    show(f"{name}: 3 light, 3 dark", run(nights(3, 3, 3), **kw))


def do_hidden():
    do_nights(shown=FLUX)
    print("and the machines are not told of the change either")
    do_nights(shown=FLUX, told="null")


def do_link():
    for start, n in ((0, 20), (0, 100), (1, 20), (1, 100), (3, 100), (30, 100), (150, 100)):
        show(f"no contact from tick {start} for {n}", run(sun(), silent=range(start, start + n)))


def do_fields():
    show("reference", run(sun(), 200))
    names = ["bus_temp_k", "full_duty_draw_kw", "battery_kwh", "battery_cap_kwh", "solar_gen_kw", "nuclear_gen_kw", "ticks_to_lighting_change", "health",
             "storage_cap_t", "storage_used_t", "loop_a_kpa", "loop_b_kpa", "heat_gen_kw", "heat_reject_kw", "repair_parts_needed_t",
             "orbital_debris_t", "auger_glaze_mm", "edac_seu_count", "inv_regolith", "inv_lox"]
    for n in names:
        gone = run(sun(), 200, field=lambda t: {k: x for k, x in t.items() if k != n})
        null = run(sun(), 200, field=lambda t: dict(t, **{n: None}))
        print(f"{n:28s} absent: units {gone['units'][-1]} lost {gone['lost']} max {gone['hot']:.0f} K   null: units {null['units'][-1]} lost {null['lost']}", flush=True)
    for x in (0, -1, 8, 9, 999):
        o = run(sun(), 200, field=lambda t: dict(t, ticks_to_lighting_change=x))
        print(f"ticks_to_lighting_change = {x} in constant sun: units {o['units'][-1]} lost {o['lost']}", flush=True)


def do_heat():
    """Every design at full duty and 1.5 times the reported draw and heat, no controller in the way, then under it."""
    for name in sorted({P.blueprint_for(t, z) for t in P.TASKS for z in "sf"} | {"mn_seed_v3"}):
        bp = twin.BPS[name]
        tasks = [t for t in P.TASKS if P._KIND[t] in name or (t in ("parts", "avionics") and "seed" in name)]
        row = []
        for u in (1, 10, 50, 1000):
            worst = 0.0
            for t in tasks:
                _, heat, _ = bp.load(M.RECIPE.get(t), dig=t in M.ORE)
                temp = 290.0
                for _ in range(60):
                    temp = M.soak(temp, bp.base_heat + 4.0 * bp.S * FLUX + 1.5 * heat, bp.mass, bp.reject, AMBIENT, AMBIENT, u)
                worst = max(worst, temp)
            row.append(f"{u}: {worst:.0f} K")
        need = max(1.5 * bp.load(M.RECIPE.get(t), dig=t in M.ORE)[0] for t in tasks) + bp.base_kw
        print(f"{name:20s} full duty, 1.5 x heat  {'  '.join(row)}   sun {120 * bp.S * FLUX:.0f} kW of {need:.0f} kW wanted", flush=True)


CHARGE = "- max(bcap - batt, 0.0) / (8.0 * max(left - 8.0, 1.0))"


def do_rules():
    show("as it is, planned night 28", run(sun(), 600))
    show("planner told of no night (dark_ticks 0)", run(sun(), 600, dark=0))
    free = variant((CHARGE, "- (max(bcap - batt, 0.0) / (8.0 * max(left - 8.0, 1.0)) if left < 14.0 else 0.0)"))
    show("controller: no charge share of the sun", run(sun(), 600, path=free))
    gate = variant(("if pct < 0.25 and bcap > 1.0:", "if pct < 0.02 and bcap > 1.0:"), ("elif pct < 0.5:", "elif pct < 0.02:"))
    show("controller: no charge gate", run(sun(), 600, path=gate))
    show("controller: neither", run(sun(), 600, path=variant((CHARGE, ""), ("if pct < 0.25 and bcap > 1.0:", "if pct < 0.02 and bcap > 1.0:"), ("elif pct < 0.5:", "elif pct < 0.02:"))))


def do_hull():
    whole, keep = dict(M.SCRAP), dict(CARGO)
    try:
        for more in ({}, {"avionics": 4.75, "silicon": 3.25}, {"silicon": 4.0}, {"silicon": 5.0}):
            CARGO.update(keep, **more)
            row = []
            for k in (1.09, 1.0, 0.94, 0.92, 0.9, 0.85, 0.8, 0.7, 0.6, 0.5):
                M.SCRAP = {c: q * k for c, q in whole.items()}
                row.append(f"{k}:{run(sun(), 300)['units'][-1]}")
            M.SCRAP = whole
            late = run(nights(0, 54, 10), 300, shown=FLUX, told="null")
            print(f"cargo {CARGO}: units at 300 by share of the hull  {' '.join(row)}   after ten dark ticks at the start: {late['units'][-1]}", flush=True)
    finally:
        M.SCRAP = whole
        CARGO.update(keep)


def do_wait():
    for dark in (5, 10, 14, 28, 60):
        for name, wait in (("unpacks at once", False), ("waits for the ship's reading", True)):
            def patch(view, cx):
                return dict(view, light={"flux": cx.site.light(cx.tick), "change": None}) if wait and view["kits"] else view
            show(f"dark for {dark} at landing, {name}", run(nights(0, 54, dark), 300, shown=FLUX, told="null", patch=patch))


def do_units():
    for cap in (3, None):
        for u in (50, 200, 10_000):
            show(f"builds {cap or 'one per fabricator'}, limit {u} units", run(sun(), 2000 if cap else 700, units=u, cap=cap))


if __name__ == "__main__":
    for word in sys.argv[1:] or ["sun"]:
        print(f"== {word}")
        globals()[f"do_{word}"]()
