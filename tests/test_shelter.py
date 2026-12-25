"""Machines of a finished mine wait out the hot part of the orbit as kits, once one of them has come back whole."""
import unittest

from company import mine as P
from tests.test_refit import GRADES, asm

RULE = {"hot": 1.15, "cool": 1.0, "all": True}


class Site:
    """A site that packs and unpacks as the server says it does; `lose` breaks it."""
    def __init__(self, assemblies, lose=None, wear=0.0):
        self.asm, self.kits, self.mem, self.tick, self.lose, self.said = {a["label"]: a for a in assemblies}, {}, {"gone": ["regolith", "metals", "silicon", "rare_earths", "pgms"], "alloy": True}, 100, lose, []

    def look(self, flux, **rule):
        view = {"tick": self.tick, "in_contact": True, "light": {"flux": flux, "change": None}, "inventory": {}, "assemblies": list(self.asm.values()), "programs": {}, "refusals": [],
                "kits": [{"kit_id": "kit-" + n, "label": n} for n in self.kits]}
        batches, self.mem = P.plan({"node": "site", "grades": GRADES, "dark_ticks": 28, "direct": ["metals"], "refit": {"groups": {}}, "spare": 1.0, "shelter": dict(RULE, **rule)}, view, self.mem)
        acts = [a for b, _ in batches for a in b]
        by_id = {a["assembly_id"]: n for n, a in self.asm.items()}
        for a in acts:
            if a["kind"] == "repack_assembly" and self.lose != "refused":
                n = by_id[a["assembly_id"]]
                self.kits[n] = self.asm.pop(n)
            elif a["kind"] == "deploy_kit":
                x = self.kits.pop(a["kit_id"][4:])
                if self.lose == "units":
                    x = dict(x, unit_count=1)
                if self.lose == "health":
                    x = dict(x, health=x["health"] - 0.1)
                if self.lose != "all":
                    self.asm[a["label"]] = dict(x, label=a["label"])
        self.tick += 3
        self.said.append([a["kind"] for a in acts])
        return acts

    def units(self):
        return sum(a["unit_count"] for a in self.asm.values())


def mine():
    return [asm("bank", i, 0.97) for i in range(250)] + [asm("sili", 1, 0.61, 18), asm("alloy", 1, 0.66), asm("refine", 1, 0.9, 1)]


class Shelter(unittest.TestCase):
    def test_nothing_is_packed_while_it_is_cool_or_without_the_rule(self):
        s = Site(mine())
        for _ in range(4):
            self.assertNotIn("repack_assembly", [a["kind"] for a in s.look(1.1)])
        self.assertEqual(s.units(), Site(mine()).units())

    def test_one_small_group_goes_first_then_all_and_all_come_back(self):
        s, whole = Site(mine()), Site(mine()).units()
        self.assertEqual([a["assembly_id"] for a in s.look(1.3)], ["asm-sili-1"])
        self.assertEqual(s.look(1.3)[0], {"kind": "deploy_kit", "kit_id": "kit-mn-sili-f-1", "label": "mn-sili-f-1"})
        self.assertEqual(len(s.look(1.4)), P.MAX_ACTIONS)
        for _ in range(4):
            s.look(2.0)
        self.assertEqual((s.units(), len(s.kits)), (0, 253))
        self.assertEqual(s.look(1.1), [])                       # between the two limits nothing changes
        for _ in range(12):
            self.assertLessEqual(len(s.look(0.9)), 256)
        self.assertEqual((s.units(), len(s.kits)), (whole, 0))
        s.look(1.3)                                             # the next pass needs no second test
        self.assertGreater(len(s.kits), 100)

    def test_a_kit_that_loses_something_stops_it(self):
        for lose in ("units", "health", "all", "refused"):
            s = Site(mine(), lose)
            for _ in range(12):
                s.look(1.5)
            self.assertEqual(s.mem["shelter"]["proof"], "no", lose)
            self.assertLessEqual(sum(k == "repack_assembly" for look in s.said for k in look), 1, lose)
            self.assertEqual(sum("bank" in n for n in s.asm), 250, lose)

    def test_the_company_never_holds_too_many_kits(self):
        s = Site([asm("bank", i, 0.9) for i in range(700)])
        for _ in range(12):
            s.look(1.5)
        self.assertEqual(len(s.kits), P.MAX_KITS)

    def test_without_the_word_all_only_the_trial_flies(self):
        s = Site(mine())
        for _ in range(8):
            s.look(1.5, all=False)
        self.assertEqual((s.mem["shelter"]["proof"], len(s.kits), sum(k == "repack_assembly" for look in s.said for k in look)), ("ok", 0, 1))

    def test_the_trial_group_stays_stowed_for_the_hold(self):
        s = Site(mine())
        s.look(1.5, all=False, hold=40)
        for _ in range(13):                                     # 3 ticks a look
            self.assertEqual((s.look(1.5, all=False, hold=40), len(s.kits)), ([], 1))
        for _ in range(3):
            s.look(0.9, all=False, hold=40)                     # it comes back even if the heat is over by then
        self.assertEqual((s.mem["shelter"]["proof"], len(s.kits), s.units()), ("ok", 0, Site(mine()).units()))

    def test_unknown_light_changes_nothing(self):
        s = Site(mine())
        self.assertNotIn("repack_assembly", [a["kind"] for a in s.look(None)])
        for _ in range(6):
            s.look(1.5)
        n = len(s.kits)
        self.assertEqual((s.look(None), len(s.kits)), ([], n))
