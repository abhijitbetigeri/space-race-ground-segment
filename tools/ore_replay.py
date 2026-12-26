"""What does the live planner make of a landing where rivals have taken some ores? Simulated, offline: it orders nothing.

    python -m tools.ore_replay methane-7 --land 160810 [--slow 1.42] [--jobs 2] [--loss metals_regolith ...] [--at 0 100] [--policy live strip ...]

Every policy meets the same body, landing stock, sunlight and losses. A loss empties its ores `at` ticks after the landing (0: before it).
Value: machines at 0.88 of list x health, and platinum metals in store at $3,360 per tonne, read at the deadline and 500 ticks later.
Not modelled: radio gaps, refusals of the real server, the gradual digging of a rival. Real mines grew 1.42 times slower than simulated
ones; `--slow 1.42` reads the same run that much earlier.
"""
import argparse
import json
import time
from concurrent.futures import ProcessPoolExecutor

PGM_USD = 3360
HULL = {"metals": 8.6, "structural_parts": 5.7}       # scrap of a landed methane ship, from receipts of mx-1, mx-4 and mx-5
LOSSES = {"intact": (), "metals_pgms": ("metals", "pgms"), "metals": ("metals",), "metals_regolith": ("metals", "regolith"),
          "all_three": ("metals", "regolith", "pgms"), "everything": ("metals", "regolith", "pgms", "rare_earths", "silicon")}
POLICIES = {"live": {}, "strip": {"rare_metals": 4000}, "strip_stock": {"rare_metals": 4000, "pgm_stock": 0.7},
            "nozzle_strip": {"rare_metals": 4000, "pgm_stock": 0.7, "nozzle_start": True},
            **{f"bare_{n}": {"rare_metals": n, "pgm_stock": 0.7, "nozzle_start": "bare"} for n in (50, 400, 1500, 4000)}}


def marks(land, deadline, slow, after=500):
    if deadline <= land:
        raise ValueError("the mine lands after the deadline")
    return [max(1, round((t - land) / slow)) for t in (deadline, deadline + after)]


def play(mission, land, loss, at, policy, deadline=161_280, slow=1.0, extra=None):
    from tests import measured_world as W
    from tools import asteroid_mission as A, native_ore as N
    spec = next(m for m in json.load(open("company/config.json"))["expeditions"] if m["name"] == mission)
    node, began = W.KNOWN[spec["body"]], time.time()
    cat = {"nodes": [*(n for n in N.M.CAT["nodes"] if n["id"] != node["id"]), node]}
    known = {}

    def light(t):
        k = (land + int(t)) // 10
        if k not in known:
            A._FLUX.clear()
            known[k] = A.flux(node["id"], 10 * k, cat)
        return known[k]
    ores = {o: float(node["ore_left_t"].get(o, 0.0)) for o in N.ORES}
    facts = json.load(open("tests/fixtures/launch-facts.json"))["bodies"]          # as scanned; the live service reads the same scan
    grades = spec["mine"].get("grades") or (facts.get(node["id"]) or {}).get("grades") or N.body(node["id"])[1]
    if not any(grades.values()):
        raise ValueError(f"no grades known for {node['id']}")
    grades = {o: grades.get(o, 0.0) for o in N.ORES}
    more = {k: v for k, v in {**spec["mine"], **POLICIES.get(policy, {}), **(extra or {})}.items() if k not in ("grades", "least_ore_t", "refit", "preserve")}
    more["direct"] = [o for o in more["direct"] if ores.get(o)]          # as the site was surveyed: the planner is not told of the loss
    reads = marks(land, deadline, slow)
    held, box, make, step = {}, [], N.Server, N.M.Complex.step

    def emptied():
        for o in LOSSES[loss]:
            ores[o] = 0.0

    class Server(make):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            box.append(self.cx)

    def dug(self, *a, **k):
        step(self, *a, **k)
        if self.tick >= at:
            emptied()

    def stop(i, out):
        if i + 1 in reads:
            held[i + 1] = (out[-1], box[0].inv.get("pgms", 0.0))
        return False
    old = N.CARGO, N.M.SCRAP, N.P.MAX_SITE
    N.CARGO, N.M.SCRAP, N.Server, N.M.Complex.step = dict(spec["cargo"]), dict(HULL), Server, dug
    if at <= 0:
        emptied()
    try:
        out, srv = N.run(ores, grades, ticks=max(reads), units=spec["mine"]["night_units"], switch=more.pop("switch_units"), look=3,
                         dark=more.pop("dark_ticks"), orbit=light, more=more, stop=stop)
    finally:
        N.CARGO, N.M.SCRAP, N.P.MAX_SITE = old
        N.Server, N.M.Complex.step = make, step
        A._FLUX.clear()
    return dict(loss=loss, at=at, policy=policy, slow=slow, machines=[held[r][0][0] for r in reads],
                total_usd_m=[round((held[r][0][1] + PGM_USD * held[r][1]) / 1e6, 1) for r in reads], pgms_t=[round(held[r][1]) for r in reads],
                refused=srv.over, wrecks=sum(a.health <= 0.05 for a in srv.cx.asms), mass_error=round(srv.cx.mass_error(), 3),
                short=round(min(0.0, *srv.cx.inv.values()), 3), s=round(time.time() - began))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mission")
    ap.add_argument("--land", type=int, required=True)
    ap.add_argument("--deadline", type=int, default=161_280)
    ap.add_argument("--slow", type=float, default=1.0)
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--loss", nargs="*", choices=list(LOSSES), default=list(LOSSES))
    ap.add_argument("--at", type=int, nargs="*", default=[0])
    ap.add_argument("--policy", nargs="*", choices=list(POLICIES), default=list(POLICIES))
    a = ap.parse_args(argv)
    cases = [(a.mission, a.land, o, t, p, a.deadline, a.slow) for o in a.loss for t in (a.at if LOSSES[o] else [10**9]) for p in a.policy]
    with ProcessPoolExecutor(a.jobs) as pool:
        for r in pool.map(play, *zip(*cases)):
            print(json.dumps(r), flush=True)


if __name__ == "__main__":
    main()
