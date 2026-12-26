"""Mines whose platinum metals rivals dig out: the planner with and without site["pgm_stock"]. Simulated, offline.

    python -m tools.pgm_trials [--ticks 600] [--jobs 8]

The metals are gone at the landing. Rivals take the platinum metals evenly until tick `empty`, and `rare` t of rare earths a tick.
Value: 0.88 of list for the machines (wear not taken off) and $3,360 for each tonne of platinum metals in the store."""
import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from tools import native_ore as N

SPECS = {x["name"]: x for x in json.loads((Path(__file__).parent.parent / "company/config.json").read_text())["expeditions"]}
ORE = {"methane-4": {"metals": 0.0, "pgms": 1_000_000.0, "rare_earths": 420_000.0, "regolith": 0.0, "silicon": 0.0},
       "methane-5": {"metals": 0.0, "pgms": 277_700.0, "rare_earths": 164_800.0, "regolith": 0.0, "silicon": 637_000.0}}
PGM_USD = 3360.0


def play(name, empty, rare, share, ticks, look=3, first_drill=None, soon=None):
    kept = N.P.PGM_FROM, N.P.PGM_SOON, N.P.MAX_SITE, N.CARGO, N.M.SCRAP
    begin, near = N.P.PGM_FROM, N.P.PGM_SOON = first_drill or N.P.PGM_FROM, soon or N.P.PGM_SOON
    spec, ore = SPECS[name], dict(ORE[name])
    N.CARGO, N.M.SCRAP = spec["cargo"], {"metals": 0.0, "structural_parts": 1e-6}
    step, first = N.M.Complex.step, ore["pgms"]

    def dug(self, *a, **k):
        step(self, *a, **k)
        ore["pgms"] = max(0.0, ore["pgms"] - first / empty) if self.tick < empty else 0.0
        ore["rare_earths"] = max(0.0, ore["rare_earths"] - rare)
    N.M.Complex.step = dug
    try:
        mine = {k: v for k, v in spec["mine"].items() if k in ("sun", "preserve", "refit", "spare", "nozzle_start", "rare_metals", "silos_from", "direct")}
        stock = []
        out, srv = N.run(ore, spec["mine"]["grades"], 0.9, ticks=ticks, units=500, switch=8000, nozzles=True, dark=28, look=look,
                         more={**mine, "pgm_stock": share}, stop=lambda i, o: stock.append(0) or False)
    finally:
        N.M.Complex.step = step
        N.P.PGM_FROM, N.P.PGM_SOON, N.P.MAX_SITE, N.CARGO, N.M.SCRAP = kept          # other tests share this process
    pgms = srv.cx.inv.get("pgms", 0.0)
    return {"mine": name, "empty": empty, "rare": rare, "share": share, "from": begin, "soon": near, "machines": [out[min(t, ticks) - 1][0] for t in range(100, ticks + 1, 100)],
            "machines_usd_m": round(out[-1][1] / 1e6, 1), "pgms_t": round(pgms), "total_usd_m": round((out[-1][1] + PGM_USD * pgms) / 1e6, 1),
            "parts_t": round(srv.cx.inv.get("structural_parts", 0.0)), "duplicates": bool(srv.duplicates)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ticks", type=int, default=600)
    ap.add_argument("--jobs", type=int, default=8)
    a = ap.parse_args(argv)
    cases = [(n, e, r, s, a.ticks, 3, f, q) for n, e, r in (("methane-4", 215, 300), ("methane-5", 60, 300), ("methane-5", 120, 300), ("methane-5", 180, 100), ("methane-5", 400, 100), ("methane-5", 10**6, 0))
             for s, f, q in ((0.0, 6, 200.0), *((s, f, q) for s in (0.35, 0.5, 0.7) for f in (4, 6, 10) for q in (200.0, 400.0)))]
    with ProcessPoolExecutor(a.jobs) as pool:
        for r in pool.map(play, *zip(*cases)):
            print("PGM", json.dumps(r), flush=True)


if __name__ == "__main__":
    main()
