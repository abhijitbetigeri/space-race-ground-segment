"""A small stand-in for the match server: money, hardware, receipts, and ways to fail."""
from __future__ import annotations

import json
import math

from company import astro, designs as D, mine


def bom_of(name):
    if name in mine.BLUEPRINTS:
        return mine.BLUEPRINTS[name]["bom"]
    return D.STATIONS[name]["bom"]


class FakeWorld:
    class Rejected(RuntimeError):
        pass

    def __init__(self, cash=4_000_000.0, weather="clear"):
        self.tick, self.cash, self.weather = 100, cash, weather
        self.asm = {"asm_starter_lifter_1": self._asm("asm_starter_lifter_1", "Starter Lifter Mk-I", "earth_jiuquan", D.STARTER_BP)}
        self.kits, self.inv, self.bps, self.fsw, self.ssw = {}, {}, {D.STARTER_BP: {"id": D.STARTER_BP, "name": "Starter Lifter Mk-I", "import_cost": 199_088.9}}, {}, {}
        self.pads = {"earth_jiuquan": {"dish_bandwidth_mbps": 150.0, "operational_tick": 0, "weather": {"clearance": "clear"}}}
        self.receipts, self.keys, self.n, self.log = [], {}, 0, []
        self.debris = {"leo_return": 0.0, "leo_freeflyer": 0.0}
        self.tier = "high_gain_pass"
        self.lose_receipts = 0          # drop the receipts of the next N batches
        self.cut_after_send = 0         # apply the next N batches, then fail the HTTP call
        self.cut_before_send = 0        # fail the next N calls before anything arrives
        self.stand_outcome = "success"
        self.min_tof = 1.0
        self.stands = 0
        self.min_cash = cash
        self.scan_packets = []
        self.asteroids = {"comet_234": {"id": "comet_234", "remaining_reserves_t": 4.06e6}}

    sunrise = None
    solar_factor, solar_keep = 1.0, 0.05        # what a flight around the Sun is charged over the plan, and kept for its landing per tonne

    def _solar(self, r, a):
        """A flight to coordinates on a small body: (node it ends on, refusal or None). Priced like the published transfer."""
        body = self.asteroids.get(a["target_body"])
        if not body or body["gravity_ms2"] >= 0.05 or not 0.5 <= a["tof_hours"] <= 45_000:
            return None, "no such target"
        if not str(self.fsw.get(r["flight_programs"].get("powered_descent"), {}).get("name") or r["flight_programs"].get("powered_descent")).startswith("descent_micro"):
            return None, "no powered_descent program that knows the grapple"
        dv = self.solar_factor * astro.transfer({"nodes": [self.orbits[r["node_id"]], dict(body, kind="asteroid", radius_km=0.3)]}, r["node_id"], body["id"],
                                                self.tick, a["tof_hours"]).dv_total
        dry = 27.43 + 11.0 * len(a.get("kits") or ()) + sum((a.get("cargo") or {}).values())
        keep = self.solar_keep * dry
        cruise = (dry + keep) * math.expm1(dv / D.STAGE_VE)
        aboard = r["fuel_lox_t"] + r["fuel_lh2_t"]
        self.charged = getattr(self, "charged", []) + [(self.tick, a["tof_hours"], cruise + keep, aboard)]
        if cruise + keep > 240.0:
            return None, (f"Lambert mission requires {cruise + keep:.1f}t propellant (cruise {cruise:.1f}t + arrival EDL reserve {keep:.1f}t, \u0394v {1000 * dv:.0f} m/s), "
                          "exceeding active tank capacity 240.0t \u2014 wait for optimal synodic window, use a slower tof_hours, or stage at an orbital depot")
        if cruise + keep > aboard:
            return None, f"insufficient propellant aboard: need {cruise + keep:.1f}t, have {aboard:.1f}t"
        return f"site:{body['id']}:{a['target_lat_deg']:.1f}:{a['target_lon_deg']:.1f}", None

    def _asm(self, i, label, node, bp):
        return {"assembly_id": i, "label": label, "node_id": node, "blueprint_id": bp, "health": 1.0, "in_transit": False,
                "flight_programs": {}, "site_autonomy_program_id": None, "hardware": {"bus_temp_k": 290.0},
                "fuel_lox_t": 0.0, "fuel_lch4_t": 0.0, "fuel_lh2_t": 0.0, "battery_kwh": 2550.0 if str(label).startswith("mn-") else 50.0}

    # ---- the interface of company.api.LiveApi
    def latest_seq(self):
        return len(self.receipts)

    def receipts_after(self, mark):
        return [r for r in self.receipts if r["tick"] > -mark] if mark < 0 else self.receipts[mark:]

    def pulse(self):
        return {"tick": self.tick, "home_weather": {"clearance": self.weather}, "orbital_compute_revenue_usd": 0, "beamed_power_revenue_usd": 0}

    def packets(self, kind, after=0):
        return [(i + 1, p) for i, p in enumerate(self.scan_packets) if i + 1 > after]

    def pulses(self, n=40):
        return [self.pulse()]

    def snapshot(self, max_age=0):
        self.advance()
        return json.loads(json.dumps({
            "tick": self.tick, "cash_usd": self.cash, "credit_debt": 0.0, "assemblies": self.asm, "payload_kits": self.kits,
            "discovered_asteroids": self.asteroids, "inventories": self.inv, "earth_pads": self.pads, "node_links": {n: {"tier": self.tier} for n in self.debris},
            "blueprints": self.bps, "flight_software": self.fsw, "site_autonomy_programs": self.ssw, "home_spaceport_id": "earth_jiuquan",
            "home_spaceport": {"manufacturing_cost_mult": 0.84, "propellant_cost_mult": 0.88}}))

    def catalog(self):
        return {"nodes": [dict({"id": n, "orbital_debris_t": d, "collision_risk_pct": 5.0}, **self.sun(n)) for n, d in self.debris.items()],
                "earth_spaceports": [{"id": "earth_jiuquan", "manufacturing_cost_mult": 0.84, "propellant_cost_mult": 0.88},
                                     {"id": "earth_cape_canaveral", "manufacturing_cost_mult": 1.0, "propellant_cost_mult": 1.0}]}

    def sun(self, node):
        """Always lit; with `sunrise` set, dark until that tick, then 54 ticks of light and 28 of night in turn."""
        if node not in ("malapert_ridge", "shackleton_rim"):
            return {}
        if self.sunrise is None:
            return {"solar_flux": 1.0, "ticks_to_lighting_change": None}
        if self.tick < self.sunrise:
            return {"solar_flux": 0.0, "ticks_to_lighting_change": self.sunrise - self.tick}
        phase = (self.tick - self.sunrise) % 82
        return {"solar_flux": 0.5 * (phase < 54), "ticks_to_lighting_change": (54 if phase < 54 else 82) - phase}

    def own_score(self, company_id):
        return {"net_economic_value": round(self.cash)}

    def macro(self):
        return {"orbital_compute": {"base_price_usd": 620.0, "tick_world_supply": 40.0, "demand_capacity": 150.0},
                "beamed_energy": {"base_price_usd": 480.0, "tick_world_supply": 13.0, "demand_capacity": 188.0}}

    def stand(self, body):
        self.stands += 1
        self.cash -= 2000
        return {"outcome": self.stand_outcome, "diagnostic": "fake"}

    def submit(self, actions, key):
        if self.cut_before_send > 0:
            self.cut_before_send -= 1
            raise ConnectionError("cut before the request arrived")
        if key in self.keys:
            return {"ok": True, "queued": 0, "deduplicated": True}
        self.keys[key] = actions
        self.tick += 1
        out = [self._apply(a) for a in actions]
        if self.lose_receipts > 0:
            self.lose_receipts -= 1
        else:
            self.receipts += out
        if self.cut_after_send > 0:
            self.cut_after_send -= 1
            raise ConnectionError("cut after the request arrived")
        return {"ok": True, "queued": len(actions), "deduplicated": False}

    # ---- the world
    def advance(self, n=1):
        for _ in range(n):
            self.tick += 1
            for box in [b for n, b in self.inv.items() if not n.startswith("earth")]:
                box["lh2"] = box.get("lh2", 0.0) * (1 - 0.0022)
                lost = getattr(self, "dodging", 0.0)            # tonnes per tick the stations burn, methane first, as at leo_freeflyer on 25 December
                for c in ("lch4", "lh2", "lox"):
                    q = min(lost, box.get(c, 0.0))
                    box[c], lost = box.get(c, 0.0) - q, lost - q
            for a in self.asm.values():
                if not str(a["node_id"]).startswith("earth"):
                    a["fuel_lh2_t"] *= 1 - getattr(self, "tank_leak", 0.0022)
                p = D.PRODUCTS.get((a.get("policy") or {}).get("recipe"))
                inv = self.inv.get(a["node_id"], {})
                if p and all(inv.get(c, 0) >= q for c, q in p["inputs"].items()):
                    for c, q in p["inputs"].items():
                        inv[c] -= q
                    inv["zero_g_biopharma"] = inv.get("zero_g_biopharma", 0.0) + p["output"]
                if a["in_transit"] and self.tick >= a["eta"]:
                    a["in_transit"] = False
                    for c, q in a.pop("cargo_aboard", {}).items():
                        self.inv.setdefault(a["node_id"], {})[c] = self.inv.get(a["node_id"], {}).get(c, 0.0) + q
                    for k in a.pop("kits_aboard"):
                        self.kits[k]["node_id"] = a["node_id"]

    def _r(self, ok, text, cid=None):
        self.log.append((ok, text))
        return {"ok": ok, "summary": text, "created_id": cid, "tick": self.tick}

    def _pay(self, usd):
        if usd > self.cash:
            return False
        self.cash -= usd
        self.min_cash = min(self.min_cash, self.cash)
        return True

    def _find(self, ref):
        return next((a for a in self.asm.values() if ref in (a["assembly_id"], a["label"])), None)

    def _apply(self, a):
        k = a["kind"]
        self.n += 1
        if k == "register_blueprint":
            self.bps[f"bp-{self.n}"] = {"id": f"bp-{self.n}", "name": a["name"], "import_cost": D.STATIONS.get(a["name"], {}).get("list_usd", 0)}
            return self._r(True, "registered", f"bp-{self.n}")
        if k == "design_parametric_vehicle":
            self.bps[f"bp-{self.n}"] = {"id": f"bp-{self.n}", "name": a["name"], "import_cost": 400_000.0}
            return self._r(True, "designed", f"bp-{self.n}")
        if k == "upload_flight_software":
            self.fsw[f"gnc-{self.n}"] = {"name": a["name"]}
            return self._r(True, "uploaded")
        if k == "upload_site_autonomy":
            self.ssw[f"edge-{self.n}"] = {"name": a["name"]}
            return self._r(True, "uploaded")
        if k in ("build_assembly", "expand_facility") and a.get("use_local_fabrication"):
            t = self._find(a.get("assembly_id"))
            name = a.get("blueprint_id") or self.bps[t["blueprint_id"]]["name"]
            node, units = a.get("node_id") or t["node_id"], a.get("add_units", 1)
            inv = self.inv.setdefault(node, {})
            if any(inv.get(c, 0.0) < q * units for c, q in bom_of(name).items()):
                return self._r(False, "missing materials")
            for c, q in bom_of(name).items():
                inv[c] -= q * units
            if t:
                t["battery_kwh"] *= (t.get("unit_count", 1) + units) / t.get("unit_count", 1)        # a sunny place: they charge at once
                t["unit_count"] = t.get("unit_count", 1) + units
            else:
                self.asm[f"asm-{self.n}"] = dict(self._asm(f"asm-{self.n}", a["label"], node, next(i for i, b in self.bps.items() if b["name"] == name)), unit_count=1)
            return self._r(True, "built from local stock")
        if k == "build_assembly":
            bp = next(b for b in self.bps.values() if a["blueprint_id"] in (b["id"], b["name"]))
            if not self._pay(bp["import_cost"] * (0.84 if a["node_id"] == "earth_jiuquan" else 1.0) * (1.08 if a.get("insured") else 1)):
                return self._r(False, "insufficient cash")
            if a.get("packed"):
                self.kits[f"kit-{self.n}"] = {"kit_id": f"kit-{self.n}", "label": a["label"], "node_id": a["node_id"], "blueprint_id": bp["id"]}
            else:
                self.asm[f"asm-{self.n}"] = self._asm(f"asm-{self.n}", a["label"], a["node_id"], bp["id"])
            return self._r(True, f"built {a['label']}")
        if k == "spot_trade":
            q, c = a["delta_tonnes"], a["commodity"]
            if q < 0:
                if self.inv.get(a["node_id"], {}).get(c, 0) + 1e-9 < -q:
                    return self._r(False, "not in stock")
                self.inv[a["node_id"]][c] += q
                self.cash += -q * D.PRODUCTS[c]["usd_per_t"]
                return self._r(True, f"sold {-q}")
            if c in ("refined_rare", "water_ice", "rare_earths", "regolith") and not getattr(self, "earth_sells_ores", False):
                return self._r(False, f"Earth spot market does not sell raw planetary ores ('{c}')")
            if q > 500 or not self._pay(D.PRICE[c] * 1.07 * math.exp(D.IMPACT[c] * q) * q * 0.88):
                return self._r(False, "trade refused")
            self.inv.setdefault(a["node_id"], {}).setdefault(c, 0.0)
            self.inv[a["node_id"]][c] += q
            return self._r(True, "bought")
        if k == "refuel_assembly":
            r = self._find(a["assembly_id"])
            for c in ("lox", "lch4", "lh2"):
                if self.inv.get(r["node_id"], {}).get(c, 0) + 1e-9 < a.get(f"{c}_tonnes", 0.0):
                    return self._r(False, f"insufficient {c}")
            if not r["node_id"].startswith("earth"):            # the server's checks on an upper stage
                lox, lh2 = (r[f"fuel_{c}_t"] + a.get(f"{c}_tonnes", 0.0) for c in ("lox", "lh2"))
                if lox > 205.68 + 1e-6 or lh2 > 34.32 + 1e-6:
                    return self._r(False, "exceeds tank capacity")
                if getattr(self, "strict_mix", False) and abs(lox / (lox + lh2) - 0.857) > 0.015:
                    return self._r(False, f"bipropellant LOX:Fuel mass ratio violation: LOX is {100 * lox / (lox + lh2):.1f}%")
            for c in ("lox", "lch4", "lh2"):
                self.inv[r["node_id"]][c] = self.inv[r["node_id"]].get(c, 0.0) - a.get(f"{c}_tonnes", 0.0)
                r[f"fuel_{c}_t"] += a.get(f"{c}_tonnes", 0.0)
            return self._r(True, "refueled")
        if k == "bind_flight_software":
            self._find(a["assembly_id"])["flight_programs"][a["phase"]] = a["program_id"]
            return self._r(True, "bound")
        if k == "launch_transit":
            r = self._find(a["assembly_id"])
            if a.get("target_body") in self.asteroids:
                node, refused = self._solar(r, a)
                if refused:
                    return self._r(False, refused)
                a = dict(a, destination_node=node)
            if a["destination_node"].startswith("earth"):
                if "atmospheric_reentry" not in r["flight_programs"] or a["tof_hours"] < self.min_tof:
                    return self._r(False, "return refused")
                for c, q in (a.get("cargo") or {}).items():
                    if self.inv.get(r["node_id"], {}).get(c, 0) + 1e-9 < q:
                        return self._r(False, "cargo not here")
                    self.inv[r["node_id"]][c] -= q
                r.update(node_id=a["destination_node"], in_transit=True, eta=self.tick + 2, kits_aboard=[], cargo_aboard=a.get("cargo") or {})
                return self._r(True, "RETURNING")
            if not r["node_id"].startswith("earth"):
                self.departures = getattr(self, "departures", []) + [(self.tick, a["destination_node"], a["tof_hours"])]
                if any(self.kits[k]["node_id"] != r["node_id"] for k in a["kits"]):
                    return self._r(False, "kit not here")
                if any(self.inv[r["node_id"]].get(c, 0.0) < q for c, q in (a.get("cargo") or {}).items()):
                    return self._r(False, "cargo not here")
                for c, q in (a.get("cargo") or {}).items():
                    self.inv[r["node_id"]][c] -= q
                r["cargo_aboard"] = dict(a.get("cargo") or {})
                r.update(node_id=a["destination_node"], in_transit=True, eta=self.tick + math.ceil(a["tof_hours"] / 8.64), kits_aboard=a["kits"])
                for kit in a["kits"]:
                    self.kits[kit]["node_id"] = "aboard"
                return self._r(True, "TRANSFER")
            if not r["fuel_lox_t"] or "ascent" not in r["flight_programs"]:
                return self._r(False, "not ready")
            site = r["node_id"]
            r.update(node_id=a["destination_node"], in_transit=True, eta=self.tick + 2, kits_aboard=a.get("kits", []), fuel_lox_t=12.0, fuel_lch4_t=0.0, fuel_lh2_t=2.0)
            if getattr(self, "strict_mix", False):              # seen live: 53 t left without a load, 8 t with a full one
                left = 53.0 - 45.0 / 54.0 * (sum((a.get("cargo") or {}).values()) + 15.7 * len(a.get("kits", [])))
                r.update(fuel_lox_t=0.857 * left, fuel_lh2_t=0.143 * left)
            for kit in a.get("kits", []):
                self.kits[kit]["node_id"] = "aboard"
            for c, q in (a.get("cargo") or {}).items():
                self.inv[site][c] -= q
                self.inv.setdefault(a["destination_node"], {}).setdefault(c, 0.0)
                self.inv[a["destination_node"]][c] += q
            return self._r(True, "ORBIT ACHIEVED")
        if k == "deploy_kit":
            kit = next((x for x in self.kits.values() if a["kit_id"] in (x["kit_id"], x["label"])), None)
            if not kit or kit["node_id"] == "aboard":
                return self._r(False, "no such kit here")
            del self.kits[kit["kit_id"]]
            i = f"asm-{self.n}"
            self.asm[i] = self._asm(i, a.get("label") or kit["label"], kit["node_id"], kit["blueprint_id"])
            return self._r(True, "deployed", i)
        if k == "scan_surface_swathe":
            t = self._find(a["assembly_id"])
            if not t or t["in_transit"]:
                return self._r(False, "no such probe")
            self.scan_packets.append({"cells": [{"body_id": a["body_id"], "lat_deg": a["center_lat_deg"], "lon_deg": a["center_lon_deg"], "grades":
                                                 {"regolith": 0.9, "rare_earths": 0.001 * len(self.scan_packets)}, "terrain_slope_deg": 5.0}]})
            return self._r(True, "scanned")
        if k == "scan_belt_sector":
            t = self._find(a["assembly_id"])
            if set(a) - {"kind", "assembly_id", "sector_band", "inclination_band"} or not t or t["battery_kwh"] < 12.0 or str(t["node_id"]).startswith("earth"):
                return self._r(False, "scan refused")
            i, self.belt_scans = f"ast_x{self.n}", getattr(self, "belt_scans", []) + [(self.tick, a["sector_band"], a["inclination_band"])]
            self.asteroids[i] = {"id": i, "spectral_class": "C", "remaining_reserves_t": 2.5e6, "commodity_reserves_t": {"regolith": 2.5e6}, "capturable": True}
            return self._r(True, "found 1")
        if k == "bind_site_autonomy":
            t = self._find(a["assembly_id"])
            if not t:
                return self._r(False, "no such assembly")
            t["site_autonomy_program_id"] = next(i for i, p in self.ssw.items() if a["program_id"] in (i, p["name"]))
            return self._r(True, "bound")
        if k == "scrap_assembly":
            t = self.asm.pop(a["assembly_id"], None)
            if not t:
                return self._r(False, "gone")
            inv = self.inv.setdefault(t["node_id"], {})
            inv["structural_parts"] = inv.get("structural_parts", 0) + (24.0 if D.is_rocket(t["label"]) and not str(t["node_id"]).startswith(("earth", "leo")) else 10.0)
            return self._r(True, "scrapped")
        if k == "repack_assembly":
            t = self.asm.pop(a["assembly_id"])
            self.kits[f"kit-{self.n}"] = {"kit_id": f"kit-{self.n}", "label": t["label"], "node_id": t["node_id"], "blueprint_id": t["blueprint_id"]}
            return self._r(True, "packed")
        if k == "repair_assembly":
            t = self._find(a["assembly_id"])
            t["health"] = min(1.0, t["health"] + 0.25)
            self.inv[t["node_id"]]["structural_parts"] -= 0.95
            return self._r(True, "repaired")
        if k == "transfer_propellant":
            src, dst = self._find(a["from_assembly_id"]), self._find(a["to_assembly_id"])
            for c, cap in (("lox", 205.68), ("lh2", 34.32)):
                q = a.get(f"{c}_tonnes", 0.0)
                if q > src[f"fuel_{c}_t"] + 1e-9 or dst[f"fuel_{c}_t"] + q > cap + 1e-6 or src["node_id"] != dst["node_id"]:
                    return self._r(False, "transfer refused")
            for c in ("lox", "lh2"):
                src[f"fuel_{c}_t"] -= a.get(f"{c}_tonnes", 0.0)
                dst[f"fuel_{c}_t"] += a.get(f"{c}_tonnes", 0.0)
            return self._r(True, "transferred")
        if k == "set_policy":
            self._find(a["assembly_id"])["policy"] = {"recipe": a.get("recipe"), "enabled": True}       # like the server: switching it off is accepted and ignored
            return self._r(True, "policy")
        if k == "build_earth_pad":
            if not self._pay(900_000):
                return self._r(False, "insufficient cash")
            p = self.pads.setdefault(a["spaceport_id"], {"dish_bandwidth_mbps": 0.0, "operational_tick": self.tick + 12, "weather": {"clearance": "clear"}})
            p["dish_bandwidth_mbps"] += 150.0
            return self._r(True, "pad")
        return self._r(False, f"unknown {k}")
