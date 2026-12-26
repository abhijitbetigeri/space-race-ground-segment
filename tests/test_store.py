"""A dug out mine whose store is full: what is worthless goes, silos are built, and no platinum metals are lost.
The numbers are those of ast_s_0026 at tick 156442, when 894 kt lay in room for 707 kt and every factory stood still."""
import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT)]
import lint_vm  # noqa: E402
from company import mine as P  # noqa: E402
from tests.test_refit import GRADES, asm  # noqa: E402

GONE = {"gone": ["regolith", "metals", "silicon", "rare_earths", "pgms"], "alloy": True}
STOCK = {"avionics": 27782.0, "metals": 52311.0, "pgms": 695057.0, "refined_rare": 29844.0, "regolith": 676.0, "silicon": 87999.0, "structural_parts": 133.0}
SITE = {"node": "site", "grades": GRADES, "dark_ticks": 28, "direct": ["metals", "silicon", "pgms"], "spare": 1.0, "night_units": 200,
        "refit": {"groups": {}, "silos": 200, "recycle": {"cool": 1.0, "share": 0.12}}}


def program(source):
    env = {}
    exec(source, env)
    return env["step_site"]


class Mine:
    """The store, the scrapper, the repair and the nozzle factories by the receipts of 24 December."""
    def __init__(self, silos=True, scrap_arrives=True, stock=STOCK):
        rows = [asm("bank", i, 0.40 + 0.0039 * i) for i in range(116)] + [asm("alloy", i, 0.8) for i in range(11)] + [asm(t, 1, 0.8, 1) for t in ("ore", "metal", "pgm")] + [asm("avionics", 1, 0.74, 118)]
        self.asm = {a["assembly_id"]: a for a in rows}
        self.stock, self.mem, self.tick, self.scrapped, self.arrives = dict(stock), dict(GONE), 1000, 0, scrap_arrives
        self.site = copy.deepcopy(SITE)
        self.site["refit"]["silos"] = 200 if silos else 0
        self.dump = program(P.PROGRAMS["mine_dump_v12"])
        self.vent, self.orders, self.alarms, self.vented, self.used_pgms = program(P.PROGRAMS["mine_vent_v12"]), [], [], {}, 0.0

    def room(self):
        return 32.0 + sum(P.BLUEPRINTS[a["blueprint"]]["store"] * a["unit_count"] for a in self.asm.values())

    def used(self):
        return sum(self.stock.values())

    def look(self, flux=0.8, change=None):
        view = {"tick": self.tick, "in_contact": True, "light": {"flux": flux, "change": change}, "inventory": dict(self.stock), "assemblies": copy.deepcopy(list(self.asm.values())), "kits": [], "programs": {}, "refusals": []}
        batches, self.mem = P.plan(self.site, view, self.mem)
        self.alarms += self.mem["alarms"]
        orders = [a for b, _ in batches for a in b]
        self.orders.append(orders)
        for a in orders:
            x = self.asm.get(a.get("assembly_id")) or next((y for y in self.asm.values() if y["label"] == a.get("assembly_id")), None)
            if a["kind"] == "scrap_assembly":
                t = 0.71 * P.BLUEPRINTS[x["blueprint"]]["mass_t"] * x["health"] * x["unit_count"] * self.arrives
                self.stock["metals"] += 0.6 * t
                self.stock["structural_parts"] += 0.4 * t
                self.scrapped += x["unit_count"]
                del self.asm[a["assembly_id"]]
            elif a["kind"] == "repair_assembly":
                gain = min(0.25, 1 - x["health"])
                self.stock["structural_parts"] -= 6.65 * gain * x["unit_count"]
                self.stock["avionics"] -= 0.73 * gain * x["unit_count"]
                x["health"] += gain
            elif a["kind"] in ("build_assembly", "expand_facility"):
                bp = a.get("blueprint_id") or x["blueprint"]
                n = a.get("add_units", 1)
                for c, q in P.BLUEPRINTS[bp]["bom"].items():
                    self.stock[c] -= q * n
                if x:
                    x["health"] = (x["health"] * x["unit_count"] + n) / (x["unit_count"] + n)
                    x["unit_count"] += n
                else:
                    new = dict(asm("bank", 0, 1.0, 1), assembly_id=f"new-{a['label']}", label=a["label"], blueprint=bp)
                    self.asm[new["assembly_id"]] = new
            elif a["kind"] == "bind_site_autonomy":
                x["site_autonomy_program_id"] = a["program_id"]
        for _ in range(3):
            self.step()

    def step(self):
        self.tick += 1
        room, used = self.room(), self.used()
        for x in self.asm.values():
            if x["health"] < 0.62 and "silo" not in x["label"]:             # its own controller repairs it, a twentieth of its health a tick
                gain = min(0.05, max(0.0, self.stock["structural_parts"]) / (6.65 * x["unit_count"]))
                self.stock["structural_parts"] -= 6.65 * gain * x["unit_count"]
                x["health"] += gain
            if x["site_autonomy_program_id"] in ("mine_vent_v12", "mine_dump_v12"):
                mem = x.setdefault("site_autonomy_mem", {})
                cmd = (self.dump if "dump" in x["site_autonomy_program_id"] else self.vent)({"bus_temp_k": 330.0, "storage_cap_t": room, "storage_used_t": used, **{"inv_" + c: q for c, q in self.stock.items()}}, mem)
                for c, t in cmd.get("vent", {}).items():
                    self.stock[c] -= t
                    self.vented[c] = self.vented.get(c, 0.0) + t
        if self.used() < self.room():                         # a full store stops the factories
            made = min(self.stock["metals"] / 1.2, self.stock["refined_rare"] / 0.2, 3.5 * sum(a["unit_count"] for a in self.asm.values() if "alloy" in a["label"]))
            for c, q in (("metals", -1.2), ("refined_rare", -0.2), ("pgms", -0.15), ("structural_parts", 1.25), ("avionics", 0.18)):
                self.stock[c] += q * made
            self.used_pgms += 0.15 * made

    def value(self):
        return sum(P.BLUEPRINTS[a["blueprint"]]["price"] * a["unit_count"] * a["health"] for a in self.asm.values())


class Store(unittest.TestCase):
    def stuck(self, dump):
        """Tick 157021: parts of the scrapped machines went into the banks' own repairs, 806 kt lie in room for 545."""
        m = Mine(stock={"avionics": 4590.0, "metals": 87650.0, "pgms": 695057.0, "refined_rare": 14000.0, "silicon": 5000.0, "structural_parts": 6.0})
        for x in [f"asm-bank-{i}" for i in range(13)] + [f"asm-alloy-{i}" for i in range(10)] + ["asm-avionics-1"]:
            del m.asm[x]
        for a in m.asm.values():
            a["health"] = 0.74 if "alloy" in a["label"] else 0.58 if "bank" in a["label"] else a["health"]
        m.asm["asm-silo-1"] = dict(asm("bank", 0, 1.0, 115), assembly_id="asm-silo-1", label="mn-silo-f-1", blueprint="mn_silo_v1")
        m.mem.update(recycled=[[900, 2647]], silos={"ok": True})
        m.site["refit"].update({"dump": True} if dump else {})
        return m

    def test_only_with_the_switch_do_platinum_metals_go_and_then_no_more_than_needed(self):
        m, kept = self.stuck(True), self.stuck(False)
        worth = lambda x: 0.88 * x.value() + 3360.0 * x.stock["pgms"]
        before = worth(m)
        for _ in range(60):
            m.look(flux=1.2)
            kept.look(flux=1.2)
            self.assertGreater(min(m.stock.values()), -1e-6)
        self.assertNotIn("pgms", kept.vented)
        self.assertEqual(kept.stock["pgms"], 695057.0)
        self.assertLess(m.vented["pgms"], 806000.0 - 0.97 * 545000.0)
        self.assertGreaterEqual(m.stock["pgms"], 419000.0 - m.used_pgms)
        self.assertAlmostEqual(m.vented["metals"], 87650.0 - 6.0 * 14000.0, delta=1.0)        # only what the refined rare earths cannot turn into nozzles
        self.assertGreater(worth(m), before + 4e8)
        self.assertGreater(min(a["health"] for a in m.asm.values() if "bank" in a["label"]), 0.94)

    def test_no_bank_is_scrapped_for_a_silo_unless_the_site_says_so(self):
        """A worn bank repairs itself from the store and would eat the parts before a silo is built."""
        m = Mine()
        m.site["refit"].pop("recycle")
        for _ in range(60):
            m.look(flux=1.2)
        self.assertEqual(sum(a["unit_count"] for a in m.asm.values() if "bank" in a["label"]), 116 * 200)
        self.assertGreaterEqual(sum(a["unit_count"] for a in m.asm.values() if "alloy" in a["label"]), 200)
        self.assertNotIn("pgms", m.vented)

    def test_one_assembly_is_scrapped_first_and_no_more_if_its_parts_do_not_arrive(self):
        m = Mine(scrap_arrives=False)
        for _ in range(60):
            m.look(flux=1.2)                                  # too hot for the other rule that scraps banks
        self.assertEqual(m.scrapped, 118)
        self.assertTrue(any("no more is scrapped" in a for a in m.alarms))
        good = Mine()
        while not good.scrapped:
            good.look()
        self.assertEqual(good.scrapped, 118)

    def test_no_banks_go_for_repairs_while_the_store_is_full(self):
        m = Mine()
        m.look(flux=0.8)
        self.assertTrue(any(a.get("program_id") == "mine_vent_v12" for a in m.orders[0]))
        self.assertEqual(m.scrapped, 0)
        old = Mine(silos=False)                               # nor without that rule: scrap would fill it further
        old.look(flux=0.8)
        self.assertEqual(old.scrapped, 0)
        room = Mine(silos=False, stock=dict(STOCK, pgms=300000.0))
        for i in range(11):
            room.asm[f"asm-alloy-{i}"]["health"] = 1.0        # worn factories would be mended first
        room.look(flux=0.8)
        self.assertGreater(room.scrapped, 0)

    def test_only_one_machine_throws_out(self):
        m = Mine()
        for _ in range(20):
            m.look()
            self.assertLessEqual(sum(a["site_autonomy_program_id"] == "mine_vent_v12" for a in m.asm.values()), 1)

    def test_a_mine_with_room_or_with_ore_is_left_alone(self):
        m = Mine(stock=dict(STOCK, pgms=100000.0, silicon=0.0))
        m.look()
        self.assertFalse(any(a.get("program_id") == "mine_vent_v12" or a.get("blueprint_id") == "mn_silo_v1" for a in m.orders[0]))
        n = Mine()
        n.mem = {"gone": ["regolith"], "alloy": True, "dug": {"metals": 1.0, "silicon": 1.0, "pgms": 1.0}}
        n.look()
        self.assertFalse(any(a.get("program_id") == "mine_vent_v12" or a.get("blueprint_id") == "mn_silo_v1" for a in n.orders[0]))

    def test_no_silo_where_there_is_a_night(self):
        m = Mine()
        for _ in range(30):
            m.look(change=200)
        self.assertFalse(any(a.get("blueprint_id") == "mn_silo_v1" for o in m.orders for a in o))


class Controller(unittest.TestCase):
    def setUp(self):
        self.run_ = program(P.PROGRAMS["mine_vent_v12"])

    def test_lint(self):
        for n in ("mine_vent_v12", "mine_dump_v12"):
            self.assertEqual(lint_vm.lint_source(P.PROGRAMS[n], "step_site"), ([], []))

    def test_never_more_than_the_surplus_even_with_readings_a_tick_old(self):
        inv, room = dict(STOCK, silicon=400000.0), 1000000.0
        old = dict(inv)
        for _ in range(80):
            cmd = self.run_({"storage_cap_t": room, "storage_used_t": sum(old.values()), **{"inv_" + c: q for c, q in old.items()}}, {})
            old = dict(inv)
            for c, t in cmd.get("vent", {}).items():
                self.assertGreaterEqual(t, 0.0)
                inv[c] = max(0.0, inv[c] - t)
        self.assertGreater(sum(inv.values()), 0.84 * room)
        self.assertLess(sum(inv.values()), 0.86 * room)

    def test_floors_and_missing_readings(self):
        full = {"storage_cap_t": 100.0, "storage_used_t": 10.0 ** 7, **{"inv_" + c: q for c, q in STOCK.items()}}
        vent = self.run_(full, {})["vent"]
        for c, t in vent.items():
            self.assertLessEqual(t, STOCK[c] - P.SURPLUS[c])
        self.assertEqual(set(vent) - set(P.SURPLUS), set())
        for bad in ({}, {"storage_cap_t": None}, {"storage_cap_t": 0.0, "storage_used_t": 5.0}, {"storage_cap_t": 9.0, "storage_used_t": None}, {"bus_temp_k": None}):
            self.assertNotIn("vent", self.run_(bad, {}))
        self.assertNotIn("vent", self.run_({"storage_cap_t": 9.0, "storage_used_t": 99.0, "inv_silicon": None}, {}))


if __name__ == "__main__":
    unittest.main()
