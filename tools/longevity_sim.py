"""What would keeping the machines repaired have been worth? The mine on the true orbit of its body, offline.

    python -m tools.longevity_sim [BODY] [--start 145838] [--end 151200] [--case NAME ...]

tools/native_ore.py with three changes, because its simulator repairs by itself and so hides the fault that cost us $14.6B:
nothing is repaired without an order; a repair costs what the receipts say (company/longevity.py); and a machine at rest wears with
the temperature as read at ast_s_0026. Value is 0.88 of list x health. Contact, flights and costs are left out.
"""
import argparse
import json
import math
import time

from company import longevity as L
from tools import native_ore as N

M, P = N.M, N.P
START, SWITCH, UNITS, LOOK = 145_838, 8000, 1000, 3         # ast-mine-2 as it flew, but 1,000 machines per assembly in place of 200: the time goes with their number squared
CASES = {"as flown": {}, "repair first": {"preserve": {"below": 0.94}, "blind": True}, "repair and reserve": {"preserve": {"below": 0.94}},
         "hold": {"hold": {"units": 2000, "until": 149_600}}, "hold, repair and reserve": {"hold": {"units": 2000, "until": 149_600}, "preserve": {"below": 0.94}},
         "sun banks, repair and reserve": {"bank": "mn_bank_sun_v1", "dark_ticks": 0, "preserve": {"below": 0.94}},
         "sun banks, hold, repair and reserve": {"bank": "mn_bank_sun_v1", "dark_ticks": 0, "hold": {"units": 2000, "until": 149_600}, "preserve": {"below": 0.94}}}


class Server(N.Server):
    def one(self, a):
        if a["kind"] != "repair_assembly":
            return super().one(a)
        t = self.find(a["assembly_id"])
        if t.health <= L.WRECK:
            raise ValueError("a wreck cannot be repaired")
        gain = min(L.REPAIR_MOST, 1.0 - t.health)
        parts, thin = L.parts_for(t.units, t.bp.bom["structural_parts"], gain), L.REPAIR_AVIONICS * t.bp.bom["avionics"] * t.units * gain
        if parts > self.cx.inv.get("structural_parts", 0.0) or t.health < L.THIN and thin > self.cx.inv.get("avionics", 0.0):
            raise ValueError("repair is short of parts")
        self.cx.take("structural_parts", parts, "repaired")
        if t.health < L.THIN:
            self.cx.take("avionics", thin, "repaired")
        t.health += gain
        self.fixed = getattr(self, "fixed", 0) + 1


def run(name="ast_s_0026", start=START, end=None, case=None, look=LOOK, wear=1.0, ores=None, grades=None, units=UNITS):
    """Value by tick and the server. `wear` scales the wear at rest, for a stress test; the planner still expects 1."""
    end, case = end or L.epoch_end(start), dict(case or {})
    blind, light = case.pop("blind", False), N.path(name, start)
    found = N.body(name)
    ores, grades = ores or found[0], grades or found[1]
    if "hold" in case:
        case["hold"] = dict(case["hold"], until=case["hold"]["until"] - start)
    site = N.Orbit("site", light, 257.0, grades)
    srv = Server(site, ships=1, manifest=[{"kits": [N.A.KIT], "cargo": dict(N.CARGO)}])
    cx, mem, out, ahead = srv.cx, {}, [], [0.0]
    site.ores, site.mined, site.clock = ores, cx.led["mined"], lambda: cx.tick
    where = {"node": "site", "grades": grades, "dark_ticks": 28, "night_units": units, "switch_units": SWITCH, "bank": None,
             "direct": [o for o in ("metals", "silicon", "pgms") if ores.get(o, 0.0) > 0], **case}
    for t in range(end - start - 1, -1, -1):
        ahead.append(ahead[-1] + L.wear(L.surroundings(light(t))))
    ahead.reverse()
    keep, M.REPAIR_KWH, places, P.MAX_SITE = M.REPAIR_KWH, math.inf, P.MAX_SITE, 1500
    try:
        for i in range(end - start):
            srv.arrive(i)
            if i % look == 0:
                batches, mem = P.plan(where, dict(srv.view(), loss_ahead=0.0 if blind else ahead[i], until=end - start), mem)
                M.REPAIR_KWH = keep
                for acts, _ in batches:
                    srv.apply(acts)
                M.REPAIR_KWH = math.inf
            before = {id(a): a.health for a in cx.asms}
            cx.step()
            rest = wear * L.wear(L.surroundings(light(i)))
            for a in cx.asms:                               # the simulator wears a machine at rest like one at work; the readings are of the surroundings
                still = a.task == "bank" or mem.get("spent")
                a.health = max(0.0, (before.get(id(a), 1.0) if still else a.health) - rest)
            out.append((sum(a.units for a in cx.asms if a.health > L.WRECK), N.CREDIT * sum(a.units * a.bp.cost * a.health for a in cx.asms if a.health > L.WRECK)))
    finally:
        M.REPAIR_KWH, P.MAX_SITE = keep, places
    return out, srv, mem


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("body", nargs="?", default="ast_s_0026")
    ap.add_argument("--start", type=int, default=START)
    ap.add_argument("--end", type=int)
    ap.add_argument("--wear", type=float, default=1.0)
    ap.add_argument("--units", type=int, default=UNITS)
    ap.add_argument("--case", nargs="*", default=list(CASES), choices=list(CASES))
    a = ap.parse_args(argv)
    for c in a.case:
        t = time.time()
        out, srv, mem = run(a.body, a.start, a.end, CASES[c], wear=a.wear, units=a.units)
        v = [x for _, x in out]
        print(json.dumps({"case": c, "end_b": round(v[-1] / 1e9, 2), "peak_b": round(max(v) / 1e9, 2), "peak_tick": a.start + v.index(max(v)), "machines": out[-1][0],
                          "b_by_tick": {a.start + i: round(v[i] / 1e9, 2) for i in range(500, len(v), 500)}, "repairs": getattr(srv, "fixed", 0),
                          "repaired_kt": round(srv.cx.led["repaired"].get("structural_parts", 0) / 1e3, 1), "left_t": {k: round(q) for k, q in srv.cx.inv.items() if q > 1},
                          "short": srv.over, "refused": sorted({r[:50] for r in srv.refusals}), "mass_error": round(srv.cx.mass_error(), 2), "s": round(time.time() - t)}), flush=True)


if __name__ == "__main__":
    main()
