"""Most scored value an asteroid's ore can become, over every module and every ground recipe. Offline material balance.

    python -m tools.value_lp                 tables: bodies, the richest tonne, designs we could register
    python -m tools.value_lp waves FILE      measured value per tonne of each mining wave, from a standings file
    python -m tools.value_lp own FILE LOG DB our own mine: share of list a bank scores, and value per tonne by tick

Not in the model: time, digging and refining rates, wear, the seed. So every figure is a ceiling, not a forecast.
The simplex and the balance follow research/scoring/lp.py; new here are the search over whole designs (column
generation: the ore prices of one solution choose the next design), the rest check, and a limit on the tonnes dug."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data/industry"
CAT = json.loads((DATA / "catalog.json").read_text())
BODIES = json.loads((DATA / "scanned-bodies.json").read_text())["discovered_asteroids"]
MOD = {m["kind"]: m for m in CAT["modules"]}
REC = {r["id"]: r for r in CAT["recipes"]}
PRICE = CAT["economy"]["market"]["base_prices"]
BOM = {"structural_parts": "fab_parts_t", "avionics": "fab_avionics_t", "refined_rare": "fab_rare_t", "pgms": "fab_pgms_t",
       "thorium_isotopes": "fab_thorium_t", "zero_g_semiconductors": "fab_semiconductors_t"}
CREDIT = 0.88                                   # share of list a machine scores; banks on the ground too (`own`)
OLD = ("smelt_regolith", "refine_rare_earths", "fabricate_parts", "fabricate_avionics", "alloy_niobium_nozzles")
# Ground recipes. Left out: the three that need orbit (vibration_sensitive), the two that need a CO2 atmosphere, and
# the one that needs a platinum deposit ("metallic asteroid only" in the catalogue): that one is for M bodies alone.
GROUND = tuple(r for r, x in REC.items() if not x["vibration_sensitive"] and not x["requires_co2_atmosphere"] and not x["requires_pgm_deposit"])
METALLIC = GROUND + ("carbonyl_pgm_refining",)
DIGGABLE = ("regolith", "water_ice", "rare_earths", "thorium_isotopes", "pgms", "metals", "silicon")     # set_policy extract_target, actions.md
STOCK = {"refined_rare": 0.12 * PRICE["refined_rare"], "metals": 0.08 * PRICE["metals"], "structural_parts": 0.08 * PRICE["structural_parts"],
         "avionics": 0.08 * PRICE["avionics"], "silicon": 0.08 * PRICE["silicon"]}      # $/t kept on the ground; pgms are given by hand
INDUSTRY = ("extractor", "processor", "fabricator", "shipyard_core")                     # at duty 0 they draw nothing (tools/mine.py)
TINY = 1e-3                                     # $ per tonne dug, so that no ore is dug for nothing
HOT = 345.0                                     # K, top of the nominal band (physics.md s5)


# ------------------------------------------------------------------ linear program
def simplex(A, b, c):
    """max c.x, A x <= b, x >= 0, with b >= 0. Returns x, value, duals."""
    m, n = len(A), len(c)
    T = [list(map(float, A[i])) + [1.0 if j == i else 0.0 for j in range(m)] + [float(b[i])] for i in range(m)]
    z, B = [-float(x) for x in c] + [0.0] * (m + 1), list(range(n, n + m))
    for it in range(20000):
        e = min(range(n + m), key=z.__getitem__) if it < 2000 else next((j for j in range(n + m) if z[j] < -1e-9), 0)
        if z[e] >= -1e-9:
            break
        rows = [(T[i][-1] / T[i][e], B[i], i) for i in range(m) if T[i][e] > 1e-9]
        if not rows:
            raise ValueError("unbounded")
        i = min(rows)[2]
        p = T[i][e]
        T[i] = [v / p for v in T[i]]
        for k in range(m):
            f = T[k][e]
            if k != i and f:
                T[k] = [v - f * w for v, w in zip(T[k], T[i])]
        f = z[e]
        z = [v - f * w for v, w in zip(z, T[i])]
        B[i] = e
    else:
        raise ValueError("no end")
    x = [0.0] * (n + m)
    for i, j in enumerate(B):
        x[j] = T[i][-1]
    return x[:n], z[-1], z[n:n + m]


def cost(d):
    return sum(MOD[m]["import_cost"] * n for m, n in d.items())


def bom(d):
    out = {c: sum(MOD[m][f] * n for m, n in d.items()) for c, f in BOM.items()}
    return {c: q for c, q in out.items() if q}


def solve(ores, designs, recipes=GROUND, stock=None, dug=None, have=None, credit=CREDIT):
    """Best use of `ores` (t). `dug`: most tonnes in all. `have`: stock already there. `stock`: $/t for what is kept.
    Works in kt and $M. Returns value in $, tonnes dug, amounts and the price of one more tonne of each commodity ($)."""
    stock, have = stock or {}, have or {}
    V = [("dig", o) for o in ores] + [("run", r) for r in recipes] + [("build", d) for d in designs] + [("keep", s) for s in stock]
    com = sorted({c for r in recipes for c in (*REC[r]["inputs"], *REC[r]["outputs"])} | set(ores) | set(BOM) | set(stock) | set(have))
    bills = {d: bom(m) for d, m in designs.items()}
    A, b = [], []
    for c in com:
        row = []
        for k, x in V:
            if k == "dig":
                row.append(-1.0 if x == c else 0.0)
            elif k == "run":
                row.append(REC[x]["inputs"].get(c, 0.0) - REC[x]["outputs"].get(c, 0.0))
            elif k == "build":
                row.append(bills[x].get(c, 0.0))
            else:
                row.append(1.0 if x == c else 0.0)
        A.append(row)
        b.append(have.get(c, 0.0) / 1e3)
    for o in ores:
        if ores[o] != math.inf:
            A.append([1.0 if v == ("dig", o) else 0.0 for v in V])
            b.append(ores[o] / 1e3)
    if dug is not None:
        A.append([1.0 if k == "dig" else 0.0 for k, _ in V])
        b.append(dug / 1e3)
    obj = [-TINY / 1e3 if k == "dig" else 0.0 if k == "run" else credit * cost(designs[x]) / 1e3 if k == "build" else stock[x] / 1e3 for k, x in V]
    x, value, dual = simplex(A, b, obj)
    amounts = {v: q * 1e3 for v, q in zip(V, x) if q > 1e-9}
    dug = sum(q for (k, _), q in amounts.items() if k == "dig")
    return {"value": value * 1e6 + TINY * dug, "dug": dug, "x": amounts,
            "price": {c: d * 1e3 for c, d in zip(com, dual)}}


# ------------------------------------------------------------------ designs
def rest(d, flux, sink, strict=True):
    """A machine at duty 0 in constant sun: kW made, kW drawn, steady bus temperature.
    strict: every module but the industrial ones draws and heats as the catalogue says, reactors too.
    False: only the frame, the pumps and the reactors do. "off": the reactors are cold as well, which nobody has seen."""
    draws = [(m, n) for m, n in d.items() if (m not in INDUSTRY if strict is True else m.startswith("frame") or m == "radiator")]
    made = sum(MOD[m]["power_gen_kw"] * n * (flux if m in ("solar_array", "solar_power_transmitter") else 1.0) for m, n in d.items())
    draw = sum(MOD[m]["power_draw_kw"] * n for m, n in draws)
    heat = sum(MOD[m]["heat_gen_kw"] * n for m, n in draws)
    if strict is False:
        heat += MOD["nuclear_core"]["heat_gen_kw"] * d.get("nuclear_core", 0)
    cap = sum(MOD[m]["heat_reject_kw"] * n for m, n in d.items())
    lo, hi = sink, 900.0
    for _ in range(40):                                     # physics.md s5: cap * louver * (T^4 - sink^4) / 9.19e9
        t = 0.5 * (lo + hi)
        out = cap * min(1.0, max(0.045, (t - 268.0) / 18.0)) * (t ** 4 - sink ** 4) / 9.190e9
        lo, hi = (t, hi) if out < heat else (lo, t)
    return made, draw, hi


def feasible(d, flux=0.70, sink=260.0, strict=True):
    frame = next(m for m in d if m.startswith("frame"))
    slots = sum(n for m, n in d.items() if m != frame)
    mass = sum(MOD[m]["mass_t"] * n for m, n in d.items() if m != frame)
    if slots > MOD[frame]["slot_capacity"] or mass > MOD[frame]["max_payload_mass_t"]:
        return False
    made, draw, temp = rest(d, flux, sink, strict)
    return made >= draw and temp <= HOT


_POOL = {}


def pool(frame, flux, sink, strict, battery=0):
    """All full designs of one frame with up to two kinds of module beside arrays, radiators and batteries, that pass `feasible`."""
    key = (frame, round(flux, 3), sink, strict, battery)
    if key not in _POOL:
        out, slots = [], MOD[frame]["slot_capacity"]
        kinds = [m for m in MOD if not MOD[m]["is_frame"] and m not in ("solar_array", "radiator", "battery_bank") and not MOD[m]["fab_semiconductors_t"]]
        for b in range(battery, battery + 2):
            for s in range(0, slots - b + 1):
                for r in range(0, slots - b - s + 1):
                    k = slots - b - s - r
                    fixed = {frame: 1, "solar_array": s, "radiator": r, "battery_bank": b}
                    if not k:
                        out.append(fixed)
                    for i, p in enumerate(kinds if k else ()):
                        out.append({**fixed, p: k})
                        out += [{**fixed, p: a, q: k - a} for q in kinds[i + 1:] for a in range(1, k)]
        out = [{m: n for m, n in d.items() if n} for d in out]
        _POOL[key] = [(name(d), d, CREDIT * cost(d), tuple(bom(d).items())) for d in out if feasible(d, flux, sink, strict)]
    return _POOL[key]


SHORT = {"solar_array": "solar", "battery_bank": "battery", "power_beamer": "beamer"}


def name(d):
    return " + ".join(f"{n} {SHORT.get(m, m)}" for m, n in sorted(d.items(), key=lambda x: (-x[1], x[0])) if not m.startswith("frame")) + \
        "".join(f" [{m}]" for m in d if m.startswith("frame") and m != "frame_static")


BANK = {"frame_static": 1, "solar_array": 11, "radiator": 1}


def best(ores, frames=("frame_static",), flux=0.70, sink=260.0, strict=True, battery=0, recipes=GROUND, stock=None, dug=None, have=None, most=None):
    """`solve` over every design of `pool`: add the designs worth more than their ore at the present prices until none is.
    most: keep only this many kinds of design (the ones with the most value), then solve again."""
    offers = [o for f in frames for o in pool(f, flux, sink, strict, battery)]
    known = {name(BANK): BANK} if not battery else {}
    known.update({n: d for n, d, _, _ in offers[:1]})
    while True:
        s = solve(ores, known, recipes, stock, dug, have)
        p = s["price"]
        gain = sorted(((v - sum(p[c] * q for c, q in b), n) for n, _, v, b in offers), reverse=True)
        new = [n for g, n in gain[:6] if g > 1.0 and n not in known]
        if not new:
            break
        table = {n: d for n, d, _, _ in offers if n in new}
        known.update(table)
    if most:
        used = sorted((v for v in s["x"] if v[0] == "build"), key=lambda v: -s["x"][v] * cost(known[v[1]]))[:most]
        s = solve(ores, {n: known[n] for _, n in used}, recipes, stock, dug, have)
    s["designs"] = {n: known[n] for k, n in s["x"] if k == "build"}
    return s


def ores_of(body):
    return {o: q for o, q in BODIES[body]["commodity_reserves_t"].items() if q > 1 and o in DIGGABLE}


def sun(body):
    """Sunlight at the far end of the orbit, as a share of that at 1 AU."""
    e = BODIES[body]["orbital_elements"]
    return (e["a"] * (1 + e["e"])) ** -2


# ------------------------------------------------------------------ measured waves
def waves(rows, company, gap=150, least=2e3):
    """[(first tick, last tick, tonnes dug, value gained)]: runs of digging, short pauses joined."""
    P = [(t, d[company].get("physical") or 0.0, d[company].get("belt") or 0.0) for t, d in rows if company in d]
    runs = []
    for (a, _, x), (c, _, y) in zip(P, P[1:]):
        if y - x > 0.5 * (c - a):
            if runs and a - runs[-1][1] <= gap:
                runs[-1][1] = c
            else:
                runs.append([a, c])
    at = {t: (p, b) for t, p, b in P}
    return [(a, c, at[c][1] - at[a][1], at[c][0] - at[a][0]) for a, c in runs if at[c][1] - at[a][1] > least]


def show(tag, s):
    x = s["x"]
    left = {k[1]: round(q / 1e3) for k, q in x.items() if k[0] == "dig"}
    print(f"  {tag:46s} ${s['value'] / 1e9:6.2f}B  dug {s['dug'] / 1e3:6.0f} kt  ${s['value'] / max(s['dug'], 1):6,.0f}/t  "
          + "; ".join(f"{q / 1e3:.1f}k x {n}" for (k, n), q in x.items() if k == "build"), "| dug kt", left)


def recipes_of(body):
    return METALLIC if BODIES[body]["spectral_class"] == "M" else GROUND


SUN = {"frame_static": 1, "solar_array": 10, "radiator": 1, "battery_bank": 1}      # mn_bank_sun_v1 in company/mine.py
DRIVER = {"frame_static": 1, "mass_driver": 8, "solar_array": 2, "radiator": 1, "battery_bank": 1}
V3 = {"frame_static": 1, "solar_array": 8, "radiator": 1, "battery_bank": 3}
# Our mine at ast_s_0026, tick 146555 (service log): units of each design, all v3
BUILT = {"bank": 85001, "factory": 5249, "refinery": 2204, "miner": 2500}
END = {"bank": 98247, "factory": 21524, "refinery": 2204, "miner": 2500}        # the same mine at the end, tick 147650
DESIGN = {"bank": V3, "factory": {"frame_static": 1, "fabricator": 4, "solar_array": 4, "radiator": 1, "battery_bank": 3},
          "refinery": {"frame_static": 1, "processor": 3, "solar_array": 4, "radiator": 1, "battery_bank": 3},
          "miner": {"frame_static": 1, "extractor": 5, "solar_array": 3, "radiator": 1, "battery_bank": 3}}


def blend(built, bank=None):
    """One average machine of a whole mine: fractions of modules, for the balance only."""
    out, n = {}, sum(built.values())
    for k, u in built.items():
        for m, c in (bank if bank and k == "bank" else DESIGN[k]).items():
            out[m] = out.get(m, 0.0) + c * u / n
    return out


LEFT = {"silicon": 451522.0, "refined_rare": 73209.0, "pgms": 201514.0}      # at ast_s_0026 from tick 147,650 on (service log)


def main():
    for body in ("ast_s_0026", "ast_m_0119", "ast_c_0225"):
        o, f, rec = ores_of(body), sun(body), recipes_of(body)
        dry = {k: q for k, q in o.items() if k != "water_ice"}
        all_of_it = sum(dry.values())
        print(f"\n== {body}: {all_of_it / 1e3:,.0f} kt without ice, sunlight {f:.2f}")
        show("mn_bank_v3 (8 solar 1 rad 3 battery)", solve(dry, {"v3": V3}, rec))
        show("mn_bank_sun_v1 (10 solar 1 rad 1 battery)", solve(dry, {"sun": SUN}, rec))
        show("8 driver 2 solar 1 rad 1 battery", solve(dry, {"driver": DRIVER}, rec))
        show("our mine's own blend of machines, v3", solve(dry, {"blend": blend(BUILT)}, rec))
        show("  the same with 11 + 1 banks", solve(dry, {"blend": blend(BUILT, BANK)}, rec))
        show("11 solar + 1 radiator, five recipes", solve(dry, {"bank": BANK}, OLD))
        s = solve(dry, {"bank": BANK}, rec)
        show("11 solar + 1 radiator, all recipes", s)
        print("      one more tonne is worth:", {c: round(p) for c, p in s["price"].items() if p > 1})
        for tag, kw in (("any static, strict", {}), ("  best single design", {"most": 1}), ("  with a battery (our night gate)", {"battery": 1}),
                        ("  with a battery, single design", {"battery": 1, "most": 1}),
                        ("any static, only frame and pumps draw", {"strict": False}), ("any static, reactors cold", {"strict": "off"}),
                        ("any frame, strict", {"frames": ("frame_static", "frame_mobile", "frame_orbital", "frame_launcher")}),
                        ("any static, stock kept, pgms at 0", {"stock": STOCK}), ("any static, stock kept, pgms at 0.12", {"stock": {**STOCK, "pgms": 3360.0}})):
            show(tag, best(dry, flux=f, recipes=rec, **kw))
        for part in (0.25, 0.5):
            show(f"bank only, {part:.0%} of the ore dug", solve(dry, {"bank": BANK}, rec, dug=part * all_of_it))
        for m in ("mass_driver", "nuclear_core", "comms_relay", "compute_cluster", "landing_pad", "fabricator", "thruster"):
            d = max((d for _, d, _, _ in pool("frame_static", f, 260.0, False) if d.get(m, 0) and len(d) <= 4), key=lambda d: (d[m], cost(d)), default=None)
            if d:
                show(f"mostly {m} (loose check)", solve(dry, {name(d): d}, rec))
    print("\n== the richest tonne: endless ore of the class")
    for cls, body in (("S", "ast_s_0026"), ("M", "ast_m_0119"), ("C", "ast_c_0225")):
        o = {k: math.inf for k in ores_of(body) if k != "water_ice"}
        show(f"{cls} v3 bank", solve(o, {"v3": V3}, recipes_of(body), dug=1e6))
        show(f"{cls} 11 + 1 bank", solve(o, {"bank": BANK}, recipes_of(body), dug=1e6))
        show(f"{cls} any static design", best(o, flux=sun(body), recipes=recipes_of(body), dug=1e6))
    print("\n== what was left at ast_s_0026")
    show("left over, nothing added", solve({}, {"bank": BANK}, have=LEFT))
    s = solve({"metals": math.inf}, {"bank": BANK}, have=LEFT)
    show("left over, with all the metals it could use", s)
    show("left over, with 100 kt of metals, any design", best({"metals": 1e5}, have=LEFT))
    print("      as stock at the measured shares (refined rare 0.12, silicon 0.08, pgms 0): $"
          f"{sum(STOCK.get(c, 0.0) * q for c, q in LEFT.items()) / 1e9:.2f}B")
    used = {c: sum(bom(DESIGN[k]).get(c, 0.0) * n for k, n in END.items()) for c in ("structural_parts", "avionics")}
    made = sum(CREDIT * cost(DESIGN[k]) * n for k, n in END.items())
    print(f"      all machines built there: ${made / 1e9:.2f}B new, from", {c: round(q / 1e3) for c, q in used.items()}, "kt")
    early = {c: sum(bom(DESIGN[k]).get(c, 0.0) * n for k, n in BUILT.items() if k != "bank") for c in used}
    keep = sum(CREDIT * cost(DESIGN[k]) * n for k, n in BUILT.items() if k != "bank")
    for tag, d in (("11 solar + 1 radiator", BANK), ("mn_bank_sun_v1", SUN), ("mn_bank_v3", V3)):
        s = solve({}, {tag: d}, have={c: used[c] - early[c] for c in used})
        print(f"      the plant of tick 146555, and {tag} from all the other parts: ${(keep + s['value']) / 1e9:.2f}B")


# ------------------------------------------------------------------ our own mine, measured
def least_squares(rows, y):
    """Coefficients b of rows.b = y by the normal equations."""
    n = len(rows[0])
    M = [[sum(r[i] * r[j] for r in rows) for j in range(n)] + [sum(r[i] * v for r, v in zip(rows, y))] for i in range(n)]
    for i in range(n):
        p = max(range(i, n), key=lambda k: abs(M[k][i]))
        M[i], M[p] = M[p], M[i]
        M[i] = [v / M[i][i] for v in M[i]]
        for k in range(n):
            if k != i:
                M[k] = [v - M[k][i] * w for v, w in zip(M[k], M[i])]
    return [r[-1] for r in M]


def own(standings, log, db, first=146196, lo=146370, hi=146700):
    import bisect
    import calendar
    import sqlite3
    import time
    clock = sqlite3.connect(f"file:{db}?mode=ro", uri=True).execute("select at, tick from history order by at").fetchall()
    kind = {"bank": "bank", "parts": "factory", "avionics": "factory", "alloy": "factory", "refine": "refinery", "smelt": "refinery"}
    seen = []
    for line in Path(log).read_text(errors="ignore").splitlines():
        if '"event": "mine"' in line and "ast_s_0026" in line:
            r = json.loads(line[line.index("{"):])
            at = calendar.timegm(time.strptime("2026-" + r["ts"], "%Y-%m-%d %H:%M:%S"))
            i = bisect.bisect(clock, (at, 0))
            if 0 < i < len(clock):
                (a, s), (b, t) = clock[i - 1], clock[i]
                work = {k: 0.0 for k in DESIGN}
                for label, n in r["units"].items():
                    work[kind.get(label.split("-")[1], "miner")] += n or 0
                seen.append((s + (t - s) * (at - a) / (b - a), work, r["stock"]))
    P = [(t, d["co-39291"]["physical"], d["co-39291"]["belt"]) for t, d in json.loads(Path(standings).read_text())]
    _, p0, b0 = next(x for x in P if x[0] >= first)
    rows, y = [], []
    for t, p, b in P:
        if first < t < 147700:
            i = bisect.bisect([s[0] for s in seen], t)
            (ta, ua, sa), (tb, ub, sb) = seen[i - 1], seen[i]
            w = (t - ta) / (tb - ta)
            mid = lambda x, z, k: (1 - w) * x.get(k, 0.0) + w * z.get(k, 0.0)
            bank = mid(ua, ub, "bank") * cost(V3)
            plant = sum(mid(ua, ub, k) * cost(DESIGN[k]) for k in DESIGN if k != "bank")
            stock = sum(STOCK[c] * mid(sa, sb, c) for c in STOCK)
            pg = mid(sa, sb, "pgms")
            print(f"  {t}  +${(p - p0) / 1e9:6.2f}B  dug {(b - b0) / 1e3:6.0f} kt  ${(p - p0) / max(b - b0, 1):6,.0f}/t   banks ${bank / 1e9:5.2f}B list, plant ${plant / 1e9:4.2f}B, pgms {pg / 1e3:4.0f} kt")
            if lo < t < hi:
                rows.append((bank, pg))
                y.append(p - p0 - 0.88 * plant - stock)
    share, pgm = least_squares(rows, y)
    err = [v - share * a - pgm * b for (a, b), v in zip(rows, y)]
    print(f"  fit of {len(rows)} readings, plant at 0.88: a solar bank on the ground scores {share:.3f} of list, pgms ${pgm:,.0f}/t; largest miss ${max(map(abs, err)) / 1e6:,.0f}M")
    alone = [(v / a) for (a, _), v in zip(rows, y)]
    print(f"  with pgms at 0 the bank share would be {min(alone):.3f} to {max(alone):.3f}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["waves"]:
        rows = json.loads(Path(sys.argv[2]).read_text())
        for co in sys.argv[3:] or ("co-37003", "co-39291", "co-36911", "co-36969", "co-38557"):
            print(co)
            for a, c, t, v in waves(rows, co):
                print(f"  {a}-{c}  {t / 1e3:8,.0f} kt  ${v / 1e9:7.2f}B  ${v / t:7,.0f}/t")
    elif sys.argv[1:2] == ["own"]:
        own(*sys.argv[2:5])
    else:
        main()
