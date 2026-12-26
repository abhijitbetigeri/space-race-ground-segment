"""After a hot pass a finished mine takes a few banks apart and repairs the others with them."""
import unittest

from company import mine as P
from tests.test_refit import GRADES, asm

RULE = {"cool": 1.0, "share": 0.12}
GONE = {"gone": ["regolith", "metals", "silicon", "rare_earths", "pgms"], "alloy": True}


class Mine:
    """Scrap, repair and nozzle factories by the receipts of 24 December."""
    def __init__(self, health=0.83, n=100, alloy=1, avionics=8000.0):        # platinum metals as far as the store has room for them
        self.asm = {a["assembly_id"]: a for a in [asm("bank", i, health) for i in range(n)] + [asm("alloy", i, 0.66) for i in range(alloy)]}
        self.stock, self.mem, self.tick, self.scrapped = {"pgms": 300000.0, "refined_rare": 38000.0, "structural_parts": 0.0, "avionics": avionics, "metals": 0.0}, dict(GONE), 1000, 0

    def look(self, flux=0.8, rule=RULE):
        view = {"tick": self.tick, "in_contact": True, "light": {"flux": flux, "change": None}, "inventory": dict(self.stock), "assemblies": [dict(a) for a in self.asm.values()], "kits": [], "programs": {}, "refusals": []}
        batches, self.mem = P.plan({"node": "site", "grades": GRADES, "dark_ticks": 28, "direct": ["metals"], "refit": {"groups": {}, **({"recycle": rule} if rule else {})}, "spare": 1.0}, view, self.mem)
        for a in (a for b, _ in batches for a in b):
            x = self.asm.get(a.get("assembly_id"))
            if a["kind"] == "scrap_assembly":
                t = 0.71 * 17.8 * x["health"] * x["unit_count"]
                self.stock["metals"] += 0.6 * t
                self.stock["structural_parts"] += 0.4 * t
                self.scrapped += 1
                del self.asm[a["assembly_id"]]
            elif a["kind"] == "repair_assembly":
                gain = min(0.25, 1 - x["health"])
                self.stock["structural_parts"] -= 6.65 * gain * x["unit_count"]
                self.stock["avionics"] -= 0.73 * gain * x["unit_count"]
                x["health"] += gain
        made = min(self.stock["metals"] / 1.2, 800.0)
        self.stock["metals"] -= 1.2 * made
        self.stock["structural_parts"] += 1.25 * made
        self.stock["avionics"] += 0.18 * made
        self.tick += 3

    def value(self):
        return sum(a["unit_count"] * a["health"] for a in self.asm.values() if "bank" in a["label"])


class Recycle(unittest.TestCase):
    def test_a_few_go_and_the_rest_are_whole_again(self):
        m = Mine()
        before = m.value()
        for _ in range(80):
            m.look()
            self.assertGreater(min(m.stock.values()), -1e-6)
        self.assertGreater(m.scrapped, 4)
        self.assertLessEqual(m.scrapped, 12)
        self.assertGreater(m.value(), 1.03 * before)
        self.assertGreater(min(a["health"] for a in m.asm.values() if "bank" in a["label"]), 0.94)

    def test_five_passes_keep_far_more_than_doing_nothing(self):
        m, idle = Mine(1.0), Mine(1.0)
        for _ in range(5):
            for x, rule in ((m, RULE), (idle, None)):
                for a in x.asm.values():
                    if "bank" in a["label"]:
                        a["health"] = max(0.0, a["health"] - 0.16)
                x.tick += 600
                for _ in range(80):
                    x.look(rule=rule)
        self.assertGreater(m.value(), 2.0 * idle.value())

    def test_never_while_hot_unknown_without_factories_or_when_healthy(self):
        for m, flux in ((Mine(), 1.5), (Mine(), None), (Mine(alloy=0), 0.8), (Mine(0.97), 0.8)):
            for _ in range(10):
                m.look(flux)
            self.assertEqual(m.scrapped, 0)

    def test_nothing_goes_when_avionics_for_the_repair_are_missing(self):
        m = Mine(avionics=0.0)
        for _ in range(10):
            m.look()
        self.assertEqual(m.scrapped, 0)

    def test_never_more_than_the_share_even_if_scrap_gives_nothing(self):
        m = Mine(0.6)
        for _ in range(150):
            m.look()
            m.stock.update(metals=0.0, structural_parts=0.0)
        self.assertLessEqual(m.scrapped, 12)

    def test_without_the_rule_nothing_changes(self):
        m = Mine()
        for _ in range(10):
            m.look(rule=None)
        self.assertEqual(m.scrapped, 0)
