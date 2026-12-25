"""Questions the documents leave open, each put to the live world once. A refusal is an answer too. None of them costs cash.

Off unless the configuration has `trials`; every part is optional and runs on its own:
    {"body": "ast_m_0119",
     "nuclear": true,                                       register NUCLEAR; nothing is built
     "driver": {"to": "leo_freeflyer", "cargo": {"pgms": 0.1}, "keeper": "site_fdir_v4", "keep_parts_t": 2000.0},
     "replicate": {"ticks": 50, "most_parts_t": 1000.0},    one factory at its present size, switched off again afterwards

     "nuclear_build": {"node": "leo_freeflyer", "keep_parts_t": 1500.0, "keep_avionics_t": 60.0}}     ask our yard there once to build it from stock

The bill of materials of NUCLEAR is not published. The refusal of the build names what is missing; with everything there, the ship is built and
waits as SHIP. The driver is built once and fires once. Replication ends after `ticks`, or as soon as the site has used `most_parts_t` of parts,
whoever used them. The answers are in the log (`trial`) and in the ledger under trial:<name>.
"""
from __future__ import annotations

from .planners import aid

DRIVER, LABEL = "md_trial_v1", "md-trial-1"
MODULES = ["mass_driver"] + ["solar_array"] * 2 + ["battery_bank"] * 2 + ["radiator"]
BOM = {"structural_parts": 10.9, "avionics": 1.68, "refined_rare": 0.65}
READY_KWH, CHARGE_TICKS, WATCH_TICKS, EVERY = 1500.0, 12, 60, 5       # 0.1 t to low orbit takes about 1,200 kWh (12 MWh per tonne)
NUCLEAR = {"kind": "design_parametric_vehicle", "name": "nuclear_ship_v1", "frame": "frame_launcher", "vacuum_only": True,
           "stages": [{"name": "N1", "propellant": "lh2_ntp", "propellant_mass_t": 320.0, "engine_count": 3, "thrust_per_engine_kn": 100.0,
                       "nozzle_expansion_ratio": 120.0, "reusable": False}],
           "solar_area_m2": 14.0, "radiator_area_m2": 12.0, "cargo_capacity_t": 40.0}
SHIP = "nx-1"
FACTORIES = ("mn-parts-", "mn-avionics-", "mn-alloy-")


class Trials:
    name = "experiment"

    def __init__(self, ledger, dispatcher, log, api):
        self.l, self.d, self.log, self.api = ledger, dispatcher, log, api

    def step(self, v):
        spec = v.cfg.get("trials") or {}
        for name in ("nuclear", "nuclear_build", "driver", "replicate"):
            if not spec.get(name):
                continue
            old = self.l.get(f"trial:{name}") or {"phase": "start", "at": v.tick, "log": []}
            if old["phase"] == "done":
                continue
            st = getattr(self, "_" + name)(v, spec, dict(old, log=list(old["log"])))
            if st != old:
                self.l.set(f"trial:{name}", st)

    def _send(self, v, name, what, acts, why):
        """The result once the order is settled, else None: the same key goes out again and is never carried out twice."""
        r = self.d.send(key=f"trial-{name}-{what}", planner=self.name, actions=acts, tick=v.tick, reason=f"Trial {name}: {why}")
        if r.state not in ("done", "failed"):
            return None
        self.log("trial", name=name, step=what, state=r.state, result=r.summaries()[:3])
        return r

    def _site(self, v, spec):
        """Where our machines stand on that body, or None while it cannot be reached."""
        nodes = {str(a.get("node_id")) for a in v.assemblies if str(a.get("label")).startswith("mn-") and not a.get("in_transit")}
        node = next((n for n in sorted(nodes) if spec["body"] in n.split(":")), None)
        return node if node and v.in_contact(node) else None

    def _nuclear(self, v, spec, st):
        if NUCLEAR["name"] in v.blueprints:
            return dict(st, phase="done", answer="registered")
        r = self._send(v, "nuclear", "register", [NUCLEAR], "will the server take a nuclear ship design?")
        return st if r is None else dict(st, phase="done", answer=r.summaries()[:1])

    def _nuclear_build(self, v, spec, st):
        q = spec["nuclear_build"]
        node, yard = q["node"], any(a.get("node_id") == q["node"] and str(a.get("label")).startswith("yd-") and not a.get("in_transit") for a in v.assemblies)
        if NUCLEAR["name"] not in v.blueprints or not yard or not v.in_contact(node) or v.stock(node, "structural_parts") < q["keep_parts_t"] + 100.0 \
                or v.stock(node, "avionics") < q["keep_avionics_t"] + 10.0:
            return st
        r = self._send(v, "nuclear_build", "build", [{"kind": "build_assembly", "blueprint_id": NUCLEAR["name"], "node_id": node, "use_local_fabrication": True, "label": SHIP}],
                       f"which materials does the nuclear ship take at {node}?")
        return st if r is None else dict(st, phase="done", built=r.ok, answer=r.summaries()[:1])

    def _driver(self, v, spec, st):
        q, node = spec["driver"], self._site(v, spec)
        if node is None:
            return st
        unit, to = v.asm(LABEL), q["to"]
        if st["phase"] == "start":
            short = [c for c, t in BOM.items() if v.stock(node, c) < t + (q["keep_parts_t"] if c == "structural_parts" else 0.0)]
            short += [c for c, t in q["cargo"].items() if v.stock(node, c) < t]
            if short:
                return dict(st, short=short)
            acts = [] if DRIVER in v.blueprints else [{"kind": "register_blueprint", "name": DRIVER, "frame": "frame_static", "modules": MODULES}]
            acts += [{"kind": "build_assembly", "blueprint_id": DRIVER, "node_id": node, "use_local_fabrication": True, "label": LABEL},
                     {"kind": "bind_site_autonomy", "assembly_id": LABEL, "program_id": q["keeper"]}]
            r = self._send(v, "driver", "build", acts, f"one small mass driver at {node} from stock")
            return st if r is None else dict(st, phase="charge" if r.ok else "done", at=v.tick, answer=r.summaries()[:3])
        if st["phase"] == "charge":
            if unit is None or (float(unit.get("battery_kwh") or 0.0) < READY_KWH and v.tick - st["at"] < CHARGE_TICKS):
                return st if v.tick - st["at"] < 10 * CHARGE_TICKS else dict(st, phase="done", answer="the machine never appeared")
            before = {c: v.stock(to, c) for c in q["cargo"]}
            r = self._send(v, "driver", "fire", [{"kind": "fire_mass_driver", "assembly_id": aid(unit), "destination_node": to, "cargo": q["cargo"]}],
                           f"one shot of {q['cargo']} from {node} to {to}")
            return st if r is None else dict(st, phase="watch" if r.ok else "done", at=v.tick, before=before, answer=r.summaries()[:1])
        got = {c: round(v.stock(to, c) - st["before"][c], 3) for c in q["cargo"]}
        if v.tick - st["at"] < WATCH_TICKS and not all(got[c] > 0.5 * t for c, t in q["cargo"].items()):
            return st
        self.log("trial", name="driver", step="arrived", state="done", result=[f"{got} more at {to} {v.tick - st['at']} ticks after the shot"])
        return dict(st, phase="done", arrived=got)

    def _replicate(self, v, spec, st):
        q, node = spec["replicate"], self._site(v, spec)
        if node is None:
            return st
        parts = v.stock(node, "structural_parts")
        if st["phase"] == "start":
            able = [a for a in v.assemblies if a.get("node_id") == node and str(a.get("label")).startswith(FACTORIES) and not a.get("in_transit")
                    and a.get("site_autonomy_program_id") and float(a.get("health") or 0.0) >= 0.8]
            if not able:
                return st
            a = min(able, key=lambda a: (a.get("unit_count") or 1, str(a.get("label"))))
            units = int(a.get("unit_count") or 1)
            r = self._send(v, "replicate", "on", [{"kind": "configure_von_neumann", "assembly_id": aid(a), "enabled": True, "target_units": units}],
                           f"let {a.get('label')} ({units} units) launch seeds to other bodies")
            if r is None:
                return st
            return dict(st, phase="watch" if r.ok else "done", at=v.tick, unit=aid(a), parts=parts, bodies=self._bodies(v), answer=r.summaries()[:1])
        if st["phase"] == "watch":
            if not st["log"] or v.tick - st["log"][-1][0] >= EVERY:
                mine = v.asm(st["unit"]) or {}
                row = [v.tick, round(parts, 1), mine.get("unit_count"), self._seeds(v), sorted(set(self._bodies(v)) - set(st["bodies"])),
                       self.api.own_score(v.cfg["company_id"])]
                st["log"].append(row)
                self.log("trial", name="replicate", step="watch", state="open", result=row)
            if v.tick - st["at"] < q["ticks"] and st["parts"] - parts <= q["most_parts_t"]:
                return st
            st = dict(st, phase="off", tries=0)
        r = self._send(v, "replicate", f"off-{st['tries']}", [{"kind": "configure_von_neumann", "assembly_id": st["unit"], "enabled": False}], "switch it off again")
        if r is None:
            return st
        if not r.ok and st["tries"] < 5:
            return dict(st, tries=st["tries"] + 1)
        return dict(st, phase="done", off=r.ok, used_parts_t=round(st["parts"] - parts, 1))

    @staticmethod
    def _seeds(v):
        return sorted(str(x.get("label")) for x in [*v.assemblies, *v.kits] if str(x.get("label")).startswith("VN-Seed"))

    @staticmethod
    def _bodies(v):
        return sorted({str(a.get("node_id")) for a in v.assemblies if "ast_" in str(a.get("node_id")) or "comet_" in str(a.get("node_id"))})
