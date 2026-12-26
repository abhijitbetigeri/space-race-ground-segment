"""ast_s_0034 has no ore left: what are its idle drills worth as scrap for repairs? The live planner on the machines as they stand, offline.

    python -m tools.recycle_0034 [--wear 1.9e-5] [--convert 800] [--jobs 4] [--case NAME ...]

Machines, health by job and stock are those of tick 159,727 (service log and mine report). Scrap gives 0.71 x dry mass x health, 60% metals;
a repair costs 0.50 of the parts and, below 0.66, 0.40 of the avionics; both from receipts. Factories make 1.25 t of parts from 1.4 t of
metals and 0.3 t of silicon, `convert` batches a tick at most. Value: 0.88 x list x health, stock left out. Contact is taken as given.
"""
import argparse
import json
from concurrent.futures import ProcessPoolExecutor

from company import longevity as L, mine as P
from tools import native_ore as N

BODY, START, END = "ast_s_0034", 159_800, L.CAMPAIGN_END
HEALTH = {"avionics": 0.951, "bank": 0.951, "metal": 0.975, "ore": 0.952, "parts": 0.952, "rare": 0.947, "refine": 0.976, "sili": 0.959}
UNITS = {"rare": (200, 120), "parts": (200,) * 15 + (1, 1), "avionics": (200,) * 5 + (112,), "refine": (200,) * 6 + (126,), "metal": (200,) * 13 + (1, 1), "sili": (200, 178), "bank": (200,) * 64 + (148,)}
STOCK = {"avionics": 43469.7, "pgms": 486544.2, "rare_earths": 52407.0, "refined_rare": 85995.7, "silicon": 52540.5, "structural_parts": 594.7}
GONE = ["metals", "pgms", "rare_earths", "regolith", "silicon"]
CASES = {"nothing scrapped": None, "4 drill groups": {"metal": 4}, "8 drill groups": {"metal": 8}, "all metal drills": {"metal": 13}, "all drills": {"metal": 13, "sili": 2, "rare": 2},
         "all drills and 3 of refine": {"metal": 13, "sili": 2, "rare": 2, "refine": 3},
         "banks, nozzle recipe": "banks"}


def site(groups):
    m = next(e["mine"] for e in json.loads((P.Path(P.__file__).parent / "config.json").read_text())["expeditions"] if e["name"] == "ast-mine-5")
    if groups == "banks":                                    # the rule approved for ast_m_0119; it needs the nozzle recipe, never run at this body
        return dict(m, node="site", grades=N.body(BODY)[1], refit={"groups": {}, "shops": {}, "recycle": {"cool": 1.4, "share": 0.12}})
    refit = {"groups": groups, "shops": {}} if groups else {"groups": {}}
    return dict(m, node="site", grades=N.body(BODY)[1], refit=refit)


def run(name, wear=1.9e-5, convert=800.0, end=END):
    light, where = N.path(BODY, START), site(CASES[name])
    asm = {}
    for job, sizes in UNITS.items():
        for i, n in enumerate(sizes, 1):
            bp = P.blueprint_for(job, "f")
            asm[f"{job}-{i}"] = {"assembly_id": f"{job}-{i}", "label": f"mn-{job}-f-{i}", "unit_count": n, "health": HEALTH[job], "blueprint": bp,
                                   "site_autonomy_program_id": P.program_for(job), "policy": {"enabled": True}, "last_output_note": "nominal"}
    stock, mem = dict(STOCK, metals=0.0), {"spent": True, "gone": GONE, "alloy": CASES[name] == "banks"}
    ahead = [0.0]
    for t in range(end - 1, START - 1, -1):
        ahead.append(ahead[-1] + L.wear(L.surroundings(light(t - START))))
    ahead.reverse()
    did, curve, out, fullest, odd = {"scrap": {}, "repair": 0, "build": 0}, {}, [], 0.0, {}
    worth = lambda: 0.88 * sum(P.BLUEPRINTS[a["blueprint"]]["price"] * a["unit_count"] * a["health"] for a in asm.values())
    for t in range(START, end):
        if t % 3 == 0:
            sun = light(t - START)
            view = {"tick": t, "in_contact": True, "light": {"flux": sun, "change": None}, "inventory": dict(stock), "assemblies": [dict(a) for a in asm.values()], "kits": [], "programs": {},
                    "refusals": [], "until": END, "loss_ahead": ahead[t - START]}
            batches, mem = P.plan(where, view, mem)
            for a in (a for b, _ in batches for a in b):
                x, k = asm.get(a.get("assembly_id")), a["kind"]
                bom = P.BLUEPRINTS[x["blueprint"]]["bom"] if x else None
                if k == "scrap_assembly":
                    got = 0.71 * P.BLUEPRINTS[x["blueprint"]]["mass_t"] * x["health"] * x["unit_count"]
                    stock["metals"] += 0.6 * got
                    stock["structural_parts"] += 0.4 * got
                    job = x["label"].split("-")[1]
                    did["scrap"][job] = did["scrap"].get(job, 0) + x["unit_count"]
                    did.setdefault("first", t), did.update(last=t)
                    del asm[x["assembly_id"]]
                elif k == "repair_assembly":
                    gain = min(0.25, 1 - x["health"])
                    need, thin = 0.5 * bom["structural_parts"] * gain * x["unit_count"], 0.4 * bom["avionics"] * gain * x["unit_count"] if x["health"] < 0.66 else 0.0
                    if need > stock["structural_parts"] or thin > stock["avionics"]:
                        odd["refused"] = odd.get("refused", 0) + 1
                        continue
                    stock["structural_parts"] -= need
                    stock["avionics"] -= thin
                    x["health"] += gain
                    did["repair"] += 1
                elif k in ("build_assembly", "expand_facility"):
                    did["build"] += a.get("add_units", 1)
                    odd[k] = odd.get(k, 0) + 1
                else:
                    odd[k] = odd.get(k, 0) + 1
                    if x and k == "bind_site_autonomy":
                        x["site_autonomy_program_id"] = a["program_id"]
        shops = sum(a["unit_count"] for a in asm.values() if "-parts-" in a["label"])
        eat = {"metals": 1.2, "pgms": 0.15, "refined_rare": 0.2} if CASES[name] == "banks" else {"metals": 1.4, "silicon": 0.3}
        n = min(convert if shops else 0.0, *(stock[c] / q for c, q in eat.items()))
        for c, q in eat.items():
            stock[c] -= q * n
        stock["structural_parts"] += 1.25 * n
        stock["avionics"] += 0.18 * n if CASES[name] == "banks" else 0.0
        for a in asm.values():
            a["health"] = max(0.0, a["health"] - wear)
        room = 32.0 + sum(P.BLUEPRINTS[a["blueprint"]]["store"] * a["unit_count"] for a in asm.values())
        fullest = max(fullest, sum(stock.values()) / room)
        assert min(stock.values()) > -1e-6
        if t in (START, 160_000, 161_280, 165_000, 168_000, end - 1):
            curve[t] = round(worth() / 1e9, 3)
    return dict(case=name, wear=wear, convert=convert, end_b=round(worth() / 1e9, 3), curve=curve, machines=sum(a["unit_count"] for a in asm.values()),
                low=round(min(a["health"] for a in asm.values()), 2), parts_left=round(stock["structural_parts"]), metals_left=round(stock["metals"]), store=round(fullest, 3), **did, other=odd)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--wear", type=float, nargs="*", default=[1.9e-5])
    ap.add_argument("--convert", type=float, nargs="*", default=[800.0])
    ap.add_argument("--case", nargs="*", default=list(CASES), choices=list(CASES))
    ap.add_argument("--end", type=int, default=END)
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args()
    with ProcessPoolExecutor(a.jobs) as pool:
        for f in [pool.submit(run, c, w, k, a.end) for w in a.wear for k in a.convert for c in a.case]:
            print(json.dumps(f.result()), flush=True)


if __name__ == "__main__":
    main()
