"""Can what our mines dug reach Earth? Free questions to the live world, each asked once in the life of the ledger.

Off unless the configuration has `export`; every part is optional:
    {"body": "ast_m_0119", "shots": ["eml4_shipyard", ...], "designs": true, "quote": {"to": ["leo_return", ...], "tof_hours": 10750.0, "keep_parts_t": 2000.0}}

Shots: the small driver that stands at the body since the trial of tick 156,080 fires 10 kg of platinum metals at each place named. Only places in
PLACES are allowed. The rules name three catch nodes; nothing says what an uncaught pod does, so elsewhere only nearly empty shells are asked, and
the crowding is read again just before the shot. Low Earth orbit is left out: it is crowded, and one shell of it has refused already.
Designs: four ships are registered, nothing is built. The receipts tell what an empty ship weighs and whether the cargo has a limit.

Quote: once the others are answered, one ship is built at the body from idle parts, with dry tanks, and told to fly to each place in `to` with 1 t of
platinum metals. It has no fuel and gets none, so it cannot leave; the refusal should tell whether a site can launch towards Earth at all and which
burn the server charges. First the design for 500 t, and a small one if the site cannot build that. No order here ever loads a tank, and a ship with
anything in its tanks, or with tanks that cannot be read, gets no order to fly.

One order at a time, and the next only after the answer of the last. No order costs cash. A question whose receipt was lost is not asked again.
The answers are in the log (`export`) and in the ledger under `export`.
"""
from __future__ import annotations

from .planners import REENTRY, aid
from .trials import LABEL

SHOT = {"pgms": 0.01}
KWH = 600.0                 # 10 kg at 16 km/s takes 573 kWh by the published law; the machine holds about 2,000
WAIT_TICKS, WATCH_TICKS, EVERY = 60, 2500, 10
PLACES = {"eml4_shipyard": 3.0, "eml2_halo": 3.0, "sel1_sentinel": 3.0, "meo_ring": 3.0,      # {place: highest collision_risk_pct at which we shoot}
          "lunar_gateway": 10.0, "llo_depot": 10.0, "low_mars_orbit": 10.0}                   # the catch nodes the rules name


def _ship(name, stage, cargo, **more):
    return dict({"kind": "design_parametric_vehicle", "name": name, "frame": "frame_launcher", "stages": [dict(stage, reusable=False)],
                 "heatshield": {"diameter_m": 20.0, "ablator_mass_t": 5.0, "lift_to_drag": 0.3, "has_chutes": True},
                 "solar_area_m2": 14.0, "radiator_area_m2": 12.0, "cargo_capacity_t": cargo}, **more)


KEROLOX = {"name": "H1", "propellant": "kerolox", "propellant_mass_t": 120.0, "engine_count": 6, "thrust_per_engine_kn": 1500.0, "nozzle_expansion_ratio": 20.0}
XENON = {"name": "X1", "propellant": "xenon_hall", "propellant_mass_t": 240.0, "engine_count": 12, "thrust_per_engine_kn": 0.05, "nozzle_expansion_ratio": 120.0}
DESIGNS = [_ship("px_kerolox_500_v1", KEROLOX, 500.0), _ship("px_kerolox_5000_v1", KEROLOX, 5000.0),
           _ship("px_xenon_500_v1", XENON, 500.0, solar_area_m2=2000.0, radiator_area_m2=500.0),
           _ship("px_xenon_5000_v1", XENON, 5000.0, solar_area_m2=2000.0, radiator_area_m2=500.0)]
BIG = "px_kerolox_500_v1"
SMALL = _ship("px_kerolox_40_v1", dict(KEROLOX, propellant_mass_t=30.0, engine_count=1, thrust_per_engine_kn=600.0), 40.0,
              heatshield={"diameter_m": 9.0, "ablator_mass_t": 1.5, "lift_to_drag": 0.3, "has_chutes": True})
SHIP, LOAD = "px-1", {"pgms": 1.0}
TANKS = ("fuel_lox_t", "fuel_lh2_t", "fuel_rp1_t", "fuel_lch4_t", "fuel_xenon_t")
BUILD_ROOM = {"structural_parts": 300.0, "avionics": 50.0}       # far more than any of these ships should take; what the mine keeps comes on top


class Export:
    name = "export"

    def __init__(self, ledger, dispatcher, log):
        self.l, self.d, self.log = ledger, dispatcher, log

    def step(self, v):
        spec = v.cfg.get("export")
        if not spec:
            return
        old = self.l.get("export") or {"answers": {}, "since": v.tick, "flying": {}}
        st = {"answers": dict(old["answers"]), "since": old["since"], "flying": dict(old["flying"])}
        self._ask(v, spec, st)
        self._watch(v, st)
        if st != old or self.l.get("export") is None:
            self.l.set("export", st)

    # -- one question
    def _ask(self, v, spec, st):
        for q in self._questions(spec, st["answers"]):
            if q not in st["answers"]:
                kind, what = q.split(":", 1)
                getattr(self, "_" + kind)(v, spec, st, q, what)
                return                                       # the next one waits for this one's answer

    @staticmethod
    def _questions(spec, answers):
        out = [f"shot:{p}" for p in dict.fromkeys(spec.get("shots") or [])] + ([f"design:{d['name']}" for d in DESIGNS] if spec.get("designs") else [])
        if not spec.get("quote"):
            return out
        built = lambda name: (answers.get(f"build:{name}") or {}).get("state") == "done"
        out.append(f"build:{BIG}")
        if f"build:{BIG}" in answers and not built(BIG):
            out += [f"design:{SMALL['name']}", f"build:{SMALL['name']}"]
        if built(BIG) or built(SMALL["name"]):
            out += [f"bind:{REENTRY}"] + [f"quote:{p}" for p in dict.fromkeys(spec["quote"]["to"])]
        return out

    def _answer(self, v, st, q, state, text):
        st["answers"][q] = {"tick": v.tick, "state": state, "text": text}
        st["since"] = v.tick                                 # patience counts anew for the next question
        self.log("export", question=q, state=state, answer=text)

    def _send(self, v, st, q, action, why):
        """True once it was carried out, False once it was not, None while that is open: the same key is never carried out twice."""
        r = self.d.send(key=f"export-{q}", planner=self.name, actions=[action], tick=v.tick, reason=f"Export: {why}")
        if r.state not in ("done", "failed"):
            return None
        self._answer(v, st, q, r.state, r.summaries())
        return r.ok

    # -- shots
    def _shot(self, v, spec, st, q, place):
        if place not in PLACES:
            return self._answer(v, st, q, "skipped", ["not a place we shoot at"])
        gun, node = v.asm(LABEL), v.nodes.get(place)
        site = str((gun or {}).get("node_id"))
        ready = gun is not None and spec["body"] in site.split(":") and not gun.get("in_transit") and node is not None \
            and float(gun.get("battery_kwh") or 0.0) >= KWH and v.stock(site, "pgms") >= 1.0 and v.in_contact(site)
        if self.l.order(f"export-{q}") is None:              # nothing was sent yet: here a shot can still be dropped
            if not ready:
                if v.tick - st["since"] >= WAIT_TICKS:
                    self._answer(v, st, q, "skipped", ["the driver, its charge, its cargo or the link was missing for too long"])
                return
            risk = node.get("collision_risk_pct")
            if type(risk) not in (int, float) or not 0.0 <= risk <= PLACES[place]:
                return self._answer(v, st, q, "skipped", [f"collision risk there reads {risk}, the limit is {PLACES[place]}"])
        elif gun is None:
            return self._answer(v, st, q, "unknown", ["the driver is gone and its receipt never came"])
        before = v.stock(place, "pgms")
        if self._send(v, st, q, {"kind": "fire_mass_driver", "assembly_id": aid(gun), "destination_node": place, "cargo": dict(SHOT)},
                      f"one shot of 10 kg from {site} to {place}"):
            st["flying"][place] = {"tick": v.tick, "before": before}

    def _watch(self, v, st):
        """A pod may be years on its way: look now and then, and say once when it is there or overdue."""
        if v.tick % EVERY:
            return
        for place, x in list(st["flying"].items()):
            got = v.stock(place, "pgms") - x["before"]
            if got > 0.5 * SHOT["pgms"] or v.tick - x["tick"] >= WATCH_TICKS:
                del st["flying"][place]
                self.log("export", question=f"arrival:{place}", state="done" if got > 0.0 else "overdue", answer=[f"{got:.4f} t after {v.tick - x['tick']} ticks"])

    # -- designs
    def _design(self, v, spec, st, q, name):
        if name in v.blueprints and self.l.order(f"export-{q}") is None:
            return self._answer(v, st, q, "done", ["already registered"])
        self._send(v, st, q, next(d for d in [*DESIGNS, SMALL] if d["name"] == name), "how heavy is such a ship, and is its cargo limited?")

    # -- the ship with dry tanks
    def _open(self, v, st, q, ready, missing):
        """True when the order may go out: at once if it is out already, else only when all is there. Gives the question up after a while."""
        if ready or self.l.order(f"export-{q}") is not None:
            return True
        if v.tick - st["since"] >= WAIT_TICKS:
            self._answer(v, st, q, "skipped", [missing])
        return False

    def _build(self, v, spec, st, q, name):
        gun = v.asm(LABEL)
        site = str((gun or {}).get("node_id"))
        ready = gun is not None and spec["body"] in site.split(":") and v.in_contact(site) and name in v.blueprints and v.asm(SHIP) is None \
            and all(v.stock(site, c) >= t + (spec["quote"]["keep_parts_t"] if c == "structural_parts" else 0.0) for c, t in BUILD_ROOM.items())
        if self._open(v, st, q, ready, "the site, its spare parts, the link or the design was missing for too long"):
            self._send(v, st, q, {"kind": "build_assembly", "blueprint_id": name, "node_id": site, "use_local_fabrication": True, "label": SHIP},
                       f"one {name} at {site} from idle parts, with dry tanks")

    def _ship(self, v, spec):
        """Our ship where it was built, with tanks that read empty, else None."""
        ship = v.asm(SHIP)
        if ship is None or ship.get("in_transit") or spec["body"] not in str(ship.get("node_id")).split(":") or not v.in_contact(ship["node_id"]):
            return None
        return ship if all(type(ship.get(k)) in (int, float) and ship[k] == 0.0 for k in TANKS) else None

    def _bind(self, v, spec, st, q, program):
        ship = self._ship(v, spec)
        if self._open(v, st, q, ship is not None and program in v.flight_sw, "no ship with dry tanks, or no re-entry program"):
            self._send(v, st, q, {"kind": "bind_flight_software", "assembly_id": SHIP, "phase": "atmospheric_reentry", "program_id": program},
                       "a flight to Earth may be refused for want of a program before its burn is quoted")

    def _quote(self, v, spec, st, q, place):
        ship = self._ship(v, spec)
        if self._open(v, st, q, ship is not None and v.stock(ship["node_id"], "pgms") >= LOAD["pgms"], "no ship with dry tanks in reach"):
            order = {"kind": "launch_transit", "assembly_id": SHIP, "destination_node": place, "cargo": dict(LOAD), "tof_hours": spec["quote"]["tof_hours"]}
            self._send(v, st, q, dict(order, entry_fpa_deg=-6.0) if place.startswith("earth") else order, f"what burn does a flight from {spec['body']} to {place} take?")
