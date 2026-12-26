"""The stand-in server with the flights around the Sun as they were measured on our two real departures.

A stage weighs 27.35 t. The server charges the whole mass that leaves, the reserve included, and burns oxygen and hydrogen 0.857 to 0.143:
ast-mine-2 left with 189.9 t for 5,785 m/s and paid 173.2 t. On the way 0.57% of the hydrogen is lost per tick; for the wait in orbit
the loss can be set (0.31 to 0.50% were read there). A ship that has less than
`land_t` left to burn when it arrives is lost with everything aboard."""
import json
import math
from pathlib import Path

from company import astro, bodies, designs as D
from tests.fake_world import FakeWorld

HERE = Path(__file__).parent / "fixtures"
ORBITS = {n["id"]: n for n in json.loads((HERE / "nodes.json").read_text())["nodes"]}
FILES = ("small-bodies", "ast-c-0167", "ast-s-0026", "ast-s-0169-now", "ast-m-0119", "ast-s-0034", "ast-m-0155", "ast-s-0116", "ast-m-0051", "ast-s-0202", "ast-m-0181", "ast-s-0092", "ast-m-0007", "ast-c-0208", "ast-c-0081", "ast-s-0040", "ast-s-0060", "ast-s-0080", "ast-s-0145", "ast-s-0151", "ast-m-0123", "ast-s-0030", "ast-s-0198", "ast-s-0234", "ast-s-0223", "ast-c-0038", "ast-s-0077", "ast-s-0073", "ast-c-0226", "ast-m-0115", "ast-s-0214", "ast-c-0072", "ast-s-0156", "ast-s-0140", "ast-s-0062", "ast-c-0144", "ast-m-0239", "ast-m-0066", "ast-s-0501", "ast-c-0259", "ast-v-0407", "ast-s-0380", "ast-c-0059", "ast-v-0342", "ast-s-0141", "ast-c-0125", "ast-v-0486", "ast-s-0260", "ast-c-0200", "ast-s-0133", "ast-s-0090", "ast-s-0096", "ast-s-0139", "ast-s-0024", "ast-s-0177", "ast-v-0339", "ast-s-0015", "ast-s-0068", "ast-s-0005", "ast-s-0013", "ast-m-0069", "ast-c-0046", "ast-s-0075", "ast-s-0054", "ast-c-0022", "ast-s-0132", "ast-m-0126", "ast-m-0395", "ast-s-0275", "ast-s-0097")
BODIES = {k: b for f in FILES for k, b in json.loads((HERE / f"{f}.json").read_text()).items()}
KNOWN = {**ORBITS, **{k: bodies.node(b) for k, b in BODIES.items()}}
DRY_T, LOSS = 27.35, 0.0057


def paid(lox, lh2, mass, dv):
    """(propellant the server takes, hydrogen left, oxygen left)."""
    k, total = math.expm1(dv / D.STAGE_VE), lox + lh2
    cruise = total - (total - k * mass) / (1 + k)
    return cruise, lh2 - 0.143 * cruise, lox - 0.857 * cruise


def burnable(lh2, lox, ticks, loss=LOSS):
    """Tonnes that still burn after a coast: only the hydrogen boils off, and oxygen alone does not burn."""
    return min(lh2 * math.exp(-loss * ticks) / 0.143, lox / 0.857)


class MeasuredWorld(FakeWorld):
    land_t = 0.5
    lox_loss = 0.0              # of the oxygen, per tick: 0.0007 from the refuel receipts of three ships at the depot
    pace = 1                    # ticks from one look of the service to the next. 3 gives a lone tanker the 28 ticks from approval to done that
                                # three of them took on 24 December (29, 29, 31); at 1 it takes 15, and a chain that is too slow for the game passes
    charge_over = None          # 0.018 for the cheaper law of ast-mine-4's receipt: nothing is charged for the propellant kept back

    def __init__(self, tick, **k):
        super().__init__(**k)
        self.tick, self.orbits, self.asteroids = tick, ORBITS, json.loads(json.dumps(BODIES))
        self.landings, self.tank_leak, self.strict_mix, self.dodging, self.solar_factor = [], LOSS, True, 0.43, 0.998

    def snapshot(self, max_age=None):
        self.advance(self.pace - 1 if max_age is None else 0)       # a round of the service, or only a second look within one
        return super().snapshot(max_age)

    def catalog(self):
        c = super().catalog()
        return dict(c, nodes=[dict(ORBITS.get(n["id"], {}), **n) for n in c["nodes"]])

    def _solar(self, r, a):
        body = self.asteroids[a["target_body"]]
        if not str((self.fsw.get(r["flight_programs"].get("powered_descent")) or {}).get("name") or r["flight_programs"].get("powered_descent")).startswith("descent_micro"):
            return None, "no powered_descent program that knows the grapple"
        dv = self.solar_factor * astro.transfer({"nodes": [ORBITS[r["node_id"]], dict(body, kind="asteroid", radius_km=0.3)]}, r["node_id"], body["id"],
                                                self.tick, a["tof_hours"]).dv_total
        mass = DRY_T + 15.35 * len(a.get("kits") or ()) + sum((a.get("cargo") or {}).values())
        cruise, lh2, lox = paid(r["fuel_lox_t"], r["fuel_lh2_t"], mass, dv)
        aboard = r["fuel_lox_t"] + r["fuel_lh2_t"]
        if self.charge_over is not None:
            cruise = (1 + self.charge_over) * mass * math.expm1(dv / D.STAGE_VE)
            lh2, lox = r["fuel_lh2_t"] - 0.143 * cruise, r["fuel_lox_t"] - 0.857 * cruise
        self.charged = getattr(self, "charged", []) + [(self.tick, a["tof_hours"], cruise, aboard)]
        if aboard - cruise < 0.5 or min(lh2, lox) < 0:
            return None, f"insufficient propellant aboard: need {cruise + 0.5:.1f}t, have {aboard:.1f}t"
        r.update(fuel_lox_t=lox, fuel_lh2_t=lh2, coming=(body["id"], self.tick, aboard, dv, a["tof_hours"]))
        return f"site:{body['id']}:{a['target_lat_deg']:.1f}:{a['target_lon_deg']:.1f}", None

    def advance(self, n=1):
        for _ in range(n):
            for a in self.asm.values():
                if a.get("coming"):                             # the loss in orbit may be set lower than the one on the way
                    a["fuel_lh2_t"] *= (1 - LOSS) / (1 - self.tank_leak)
            for a in self.asm.values():
                if a.get("fuel_lox_t"):
                    a["fuel_lox_t"] *= 1 - self.lox_loss
            super().advance()
            for i, a in list(self.asm.items()):
                if a.get("coming") and not a["in_transit"]:
                    body, left, aboard, dv, hours = a.pop("coming")
                    t = burnable(a["fuel_lh2_t"], a["fuel_lox_t"], 0)
                    self.landings.append({"body": body, "sent": left, "down": self.tick, "dv": round(dv, 2), "hours": hours, "aboard_t": round(aboard, 1), "lh2_down": round(a["fuel_lh2_t"], 2), "burn_t": round(t, 2)})
                    if t < self.land_t:
                        self.kits = {k: x for k, x in self.kits.items() if x["node_id"] != a["node_id"]}
                        del self.asm[i]


def service(tmp_path, tick, cfg, loss=LOSS, any_body=True):
    """(world, company, ledger): the service as it runs live, only on money approved by name, with the depot as it stood on 24 December."""
    from tests.test_company import make
    w = MeasuredWorld(tick, cash=40_000_000.0)
    w.tank_leak = loss
    w.inv["leo_freeflyer"] = {"structural_parts": 2300.0, "avionics": 70.0, "lox": 60.0, "silicon": 0.7, "metals": 4100.0}
    w.pads["earth_cape_canaveral"] = dict(w.pads["earth_jiuquan"])
    w.inv["leo_return"] = dict(w.inv["leo_freeflyer"])
    w.asm = {f"yard{x}": w._asm(f"yard{x}", f"yd-9{x}", node, "x") for x, node in (("a", "leo_freeflyer"), ("b", "leo_return"))}
    c, led = make(w, tmp_path / "l.db")
    led.set("prototypes", {p["name"]: "done" for p in D.PROTOTYPES if "_sun_" not in p["name"]})      # registered live by 24 December; later ones still cost their ticks here
    led.set("ore_watch", {b: {"since": tick - 100, "ore": x["commodity_reserves_t"]} for b, x in w.asteroids.items()})        # it has watched them for a while
    if any_body:                                    # most flights here are about something else, and to bodies where others had dug
        cfg = dict(cfg, expeditions=[dict({"dug_ok": True}, **s) for s in cfg.get("expeditions") or []])
    c.cfg = dict({k: x for k, x in cfg.items() if k not in ("charge_probe", "product")}, experiment=None, probe=None, belt_scan=None, belt_scans_also=(),
                 parts_per_station_tick=4.0, propellant_per_station_tick=0.45)                # one yard stands for the hundred stations of a hub: supply flights as often as live
    c.review_growth, c.expedition.sleep = True, lambda s: w.advance()          # while the service waits for its tick, the world runs on
    return w, c, led
