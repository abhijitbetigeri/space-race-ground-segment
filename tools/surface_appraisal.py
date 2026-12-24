"""What a surface machine scores and how many a tick were accepted, from recorded data. Offline, read-only.

    python -m tools.surface_appraisal --ledger company.db telemetry.json [more.json ...]

Appraisal: a telemetry snapshot gives list cost ("cost_basis") and health of every assembly next to the score's own
parts (infrastructure_value, fleet_value, depot_inventory_value). The shares are fitted to those totals and the
residual is printed, so a wrong rule shows. History rows only give the whole net value and cannot do this.

Throughput: accepted units per receipt tick, next to the fabricators that stood at the site before that tick.
Snapshots may hold credentials: only the fields named here are read, and none is written.
"""
import argparse
import json
import re
import sqlite3

from tools import mine as M

FLEET = ("solar_bank_v1", "scout_survey_v1")            # orbital designs scored under fleet_value; launchers are too
WRECK = .05
HUBS = ("leo_freeflyer", "leo_return")
FABS = dict(mn_seed_v3=1, mn_factory_s_v3=2, mn_factory_v3=4)
CAP = re.compile(r"at '(\w+)'.*?\+(\d+) units \((\d+) used \+ \d+ requested > (\d+) builds/tick")


def rows(d):
    a = d["assemblies"]
    return list(a.values()) if isinstance(a, dict) else a


def split(d):
    """Health-weighted list cost: orbital and surface infrastructure, fleet; and the list cost of wrecks."""
    out = dict(orbit=0., surface=0., fleet=0., wreck=0., surface_list=0.)
    for a in rows(d):
        bp, cost, h = d["blueprints"][a["blueprint_id"]], a["cost_basis"], a["health"]
        ground = not a["node_id"].startswith(("leo", "llo", "sso", "geo"))
        out["surface_list"] += cost * ground
        if h <= WRECK:
            out["wreck"] += cost
        elif bp["name"] in FLEET or bp["frame"] == "frame_launcher":
            out["fleet"] += cost * h
        else:
            out["surface" if ground else "orbit"] += cost * h
    return out


def appraisal(snaps):
    parts = [(split(d), d["score"]) for d in snaps]
    # least squares for infrastructure = a * orbit + b * surface, over snapshots without a stowed kit
    use = [(s["orbit"], s["surface"], v["infrastructure_value"]) for (s, v), d in zip(parts, snaps)
           if not (d.get("kits") or d.get("payload_kits"))]
    oo, ss, os_ = (sum(x[i] * x[j] for x in use) for i, j in ((0, 0), (1, 1), (0, 1)))
    oi, si = (sum(x[i] * x[2] for x in use) for i in (0, 1))
    det = oo * ss - os_ * os_
    a, b = (oi * ss - si * os_) / det, (si * oo - oi * os_) / det
    print(f"infrastructure = a x orbit + b x surface over {len(use)} snapshots: a {a:.5f}  b {b:.5f}")
    for d, (s, v) in zip(snaps, parts):
        left = v["infrastructure_value"] - .88 * (s["orbit"] + s["surface"])
        base = sum(M.PRICE.get(c, 0.) * t for n in HUBS for c, t in d["inventories"].get(n, {}).items())
        print(f"  tick {d['tick']}: infrastructure less 0.88 x list x health {left:12,.2f}   fleet less 0.80 x list x health "
              f"{v['fleet_value'] - .8 * s['fleet']:8,.2f}   wrecks' list ${s['wreck']:,.0f}   surface list ${s['surface_list']:,.0f}, "
              f"scored {.88 * s['surface'] / s['surface_list']:.3f} of it   stock less 0.22 x price at the hubs "
              f"{v['depot_inventory_value'] - .22 * base:,.1f}")


def throughput(path, since):
    db = sqlite3.connect(f"file:{path}?immutable=1", uri=True)
    q = "select tick, actions, receipts from orders where {} order by tick, key"
    print("refusals that state a cap:")
    for _, _, rc in db.execute(q.format("receipts like '%builds/tick%'")):
        for r in json.loads(rc):
            m = CAP.search(r["summary"])
            if m:
                print(f"  tick {r['tick']}: {m[1]} asked {m[2]}, cap {m[4]}")
    sites = {}
    for _, ac, rc in db.execute(q.format(f"planner='mine' and state='done' and tick>={int(since)}")):
        for a, r in zip(json.loads(ac), json.loads(rc)):
            if a["kind"] not in ("deploy_kit", "build_assembly", "expand_facility") or not r["ok"]:
                continue
            node = re.search(r" at (\w+)", r["summary"])[1]
            s = sites.setdefault(node, dict(design={}, ticks={}))
            design = a.get("blueprint_id") or s["design"].get(a.get("assembly_id")) or "mn_seed_v3"
            s["design"][r["created_id"]] = design
            s["ticks"].setdefault(r["tick"], []).append((a["kind"] == "deploy_kit", design, a.get("add_units", 1)))
    for node, s in sites.items():
        print(f"{node}: receipt tick, units accepted, factory machines and fabricator modules standing before it")
        units = modules = total = room = 0
        last = None
        for t, got in s["ticks"].items():
            if all(d not in FABS and kit for kit, d, _ in got):
                continue
            room += modules * (t - last) if last else 0
            n = sum(k for kit, _, k in got if not kit)
            total, last = total + n, t
            if n:
                print(f"  {t}  {n:2d}  {units:2d}  {modules:2d}")
            units += sum(k for _, d, k in got if d in FABS)
            modules += sum(k * FABS[d] for _, d, k in got if d in FABS)
        print(f"  {total} units; one per module and tick would have allowed {room} up to the last build")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("snapshots", nargs="*")
    p.add_argument("--ledger")
    p.add_argument("--since", type=int, default=0, help="skip mine orders before this tick, such as a kit that was wrecked before the run")
    a = p.parse_args()
    snaps = []
    for f in a.snapshots:
        with open(f) as h:
            snaps.append(json.load(h))
    if snaps:
        appraisal(sorted(snaps, key=lambda d: d["tick"]))
    if a.ledger:
        throughput(a.ledger, a.since)


if __name__ == "__main__":
    main()
