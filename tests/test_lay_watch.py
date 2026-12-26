"""The lay-up of ast_s_0026 puts several times its limit into the store: it goes in steps, and ends when stock is missing."""
import json
import unittest
from pathlib import Path

from company import longevity, mine as P
from tests.test_worn_site import LIVE, site

RULE = {"from": 1000, "until": 5000, "share": 1.0}


def banks(m):
    return sum("-bank-" in a["label"] for a in m.asm.values())


def run(m, looks, after=lambda m: None):
    for _ in range(looks):
        m.look(flux=1.0)
        after(m)
    return m


def record(stock, due=0.0):
    return {"stock": {c: stock.get(c, 0.0) for c in ("pgms", "metals", "silicon", "refined_rare", *P.RAW)}, "due": due}


class Watch(unittest.TestCase):
    def test_it_goes_in_steps_and_nothing_healthy_stops_it(self):
        m = site(lay_up=RULE)
        left = [banks(m)]
        run(m, 60, lambda m: left.append(banks(m)))
        self.assertEqual(left[-1], 0)
        self.assertLessEqual(max(a - b for a, b in zip(left, left[1:])), P.LAY_STEP)
        self.assertNotIn("stop", m.mem["laid"])

    def test_the_step_is_a_setting(self):
        m = site(lay_up=dict(RULE, step=1))
        left = [banks(m)]
        run(m, 8, lambda m: left.append(banks(m)))
        self.assertEqual(max(a - b for a, b in zip(left, left[1:])), 1)

    def stops(self, harm, looks=60):
        m = site(lay_up=dict(RULE, step=1))
        run(m, 4)
        before = banks(m)
        self.assertGreater(before, 2)
        harm(m)
        run(m, 4)
        kept = banks(m)
        self.assertGreaterEqual(kept, before - 1)             # at most the step that was already under way
        run(m, looks)
        self.assertEqual(banks(m), kept)
        self.assertTrue(any("the store lost" in a for a in m.mem["alarms"]))
        return m

    def test_missing_platinum_metals_end_it_for_good(self):
        self.stops(lambda m: m.stock.update(pgms=m.stock["pgms"] - 5000.0))

    def test_missing_metals_end_it(self):
        self.stops(lambda m: m.stock.update(metals=0.0))

    def test_one_odd_reading_only_holds_it_back(self):
        m = run(site(lay_up=dict(RULE, step=1)), 4)
        real, kept = m.stock["pgms"], banks(m)
        m.stock["pgms"] = 0.0
        run(m, 1)
        m.stock["pgms"] = real
        self.assertGreaterEqual(banks(m), kept - 1)
        self.assertNotIn("stop", m.mem["laid"])
        run(m, 12)
        self.assertLess(banks(m), kept - 2)

    def test_a_new_from_starts_again(self):
        m = self.stops(lambda m: m.stock.update(pgms=m.stock["pgms"] - 5000.0), looks=2)
        m.site["refit"]["lay_up"] = dict(RULE, **{"from": 1001})
        kept = banks(m)
        run(m, 6)
        self.assertLess(banks(m), kept)

    def test_after_a_stop_the_banks_are_still_built_again(self):
        m = self.stops(lambda m: m.stock.update(pgms=m.stock["pgms"] - 5000.0), looks=2)
        m.tick = 5000
        before = sum(a["unit_count"] for a in m.asm.values() if "-bank-" in a["label"])
        run(m, 30)
        self.assertGreater(sum(a["unit_count"] for a in m.asm.values() if "-bank-" in a["label"]), before)


class Lost(unittest.TestCase):
    def lost(self, due=0.0, live=(), **now):
        return P._stock_lost(record(LIVE, due), live, dict(LIVE, **now))

    def test_what_recipes_use_is_not_lost(self):
        self.assertEqual(self.lost(refined_rare=11300.0, pgms=429000.0 - 150.0, metals=72000.0 - 1200.0), "")
        self.assertEqual(self.lost(silicon=4700.0, metals=72000.0 - 1400.0), "")

    def test_the_same_fall_without_its_partner_is(self):
        self.assertIn("pgms", self.lost(pgms=429000.0 - 150.0))
        self.assertIn("metals", self.lost(metals=72000.0 - 1400.0))

    def test_rounding_is_not_and_a_slow_leak_is(self):
        self.assertEqual(self.lost(pgms=429000.0 - 20.0), "")
        self.assertIn("pgms", self.lost(pgms=429000.0 - 60.0))        # from the start, however many looks it took

    def test_scrap_that_never_arrived_is(self):
        self.assertIn("metals", self.lost(due=1000.0))
        self.assertEqual(self.lost(due=1000.0, metals=72950.0), "")

    def test_ore_counts_unless_a_stack_works_on_it(self):
        was, now = record({"rare_earths": 900.0}), {"rare_earths": 100.0}
        stack = lambda duty: [{"task": "refine", "a": {"policy": {"duty_cycle": duty}}}]
        self.assertIn("rare_earths", P._stock_lost(was, stack(0.0), now))
        self.assertEqual(P._stock_lost(was, stack(0.8), now), "")

    def test_a_refused_order_is_not_waited_for_for_ever(self):
        x = {"id": "a1", "task": "bank", "a": {}}
        mem = {"alarms": [], "laid": dict(record(LIVE), **{"from": 1000, "open": {"a1": 500.0}, "sent": 1000})}
        self.assertFalse(P._lay_watch(RULE, [x], LIVE, mem, 1010)[0])
        go, laid = P._lay_watch(RULE, [x], LIVE, mem, 1020)
        self.assertTrue(go)
        self.assertEqual(laid["due"], 0.0)


class LiveSettings(unittest.TestCase):
    """What company/config.json says for ast_s_0026, played on a mine that is dug out and holds far more than its limit."""
    def setUp(self):
        spec = json.loads((Path(__file__).resolve().parent.parent / "company/config.json").read_text())
        self.rule = next(e for e in spec["expeditions"] if e.get("dest") == "ast_s_0026")["mine"]["refit"]["lay_up"]

    def play(self, tick, looks=60):
        m = site(lay_up=self.rule, silos=0)
        m.tick, m.mem["recycled"] = tick, []
        m.mem["laid"] = dict(record(LIVE), **{"from": 161290, "open": {}, "sent": 161700})       # what the last lay-up left behind
        return run(m, looks)

    def test_the_banks_come_apart_at_once_and_nothing_is_thrown_out(self):
        m = self.play(self.rule["from"])
        self.assertEqual(banks(m), 0)
        self.assertEqual(m.vented, {})
        self.assertNotIn("stop", m.mem["laid"])

    def test_they_are_built_again_between_the_last_two_hot_passes_with_time_to_spare(self):
        self.assertGreater(self.rule["until"], 180_789)         # above 349 K: 180,549-180,789, and again from 181,439
        self.assertLessEqual(self.rule["until"], 181_440 - 120)
        m = self.play(self.rule["from"])
        parts = m.stock["structural_parts"]
        m.tick = self.rule["until"]
        run(m, 40)
        self.assertGreater(sum(a["unit_count"] for a in m.asm.values() if "-bank-" in a["label"]), 0.9 * parts / P.BLUEPRINTS["mn_bank_sun_v1"]["bom"]["structural_parts"])
    def wear_out(self, rule, passes=10, loss=0.14, stock=None):
        """The lay-up with that many hot passes; the lowest health of the silos and the mine at the end."""
        m = site(lay_up=rule, silos=0)
        m.tick, m.mem["recycled"] = rule["from"], []
        m.asm["asm-silo-1"]["health"] = 0.539
        run(m, 40)
        m.stock.update(stock or {})
        m.step, low = lambda: setattr(m, "tick", m.tick + 1), 1.0
        for _ in range(passes):
            for a in m.asm.values():
                a["health"] = max(0.0, a["health"] - loss)
            low = min(low, m.asm["asm-silo-1"]["health"] if "asm-silo-1" in m.asm else 0.0)
            run(m, 4)
        return low, m

    def test_the_silos_never_become_wrecks(self):
        for loss in (0.11, 0.14, 0.18):
            low, m = self.wear_out(self.rule, loss=loss)
            self.assertGreater(low, longevity.WRECK, loss)
            self.assertEqual(m.vented, {})
            self.assertGreater(min(a["health"] for a in m.asm.values() if "-alloy-" in a["label"]), 0.5)

    def test_without_the_setting_they_wear_out_as_before(self):
        self.assertLessEqual(self.wear_out({k: v for k, v in self.rule.items() if k != "silos"})[0], longevity.WRECK)

    def test_factories_come_before_silos_when_parts_are_short(self):
        m = site(lay_up=self.rule, silos=0)
        for a in m.asm.values():
            a["health"] = 0.2 if "silo" in a["label"] else 0.7
        live = [{"id": i, "units": a["unit_count"], "health": a["health"], "bp": a["blueprint"], "task": P._role(a["label"])[0], "a": a} for i, a in m.asm.items() if "-bank-" not in a["label"]]
        shop = max((x for x in live if x["task"] == "alloy"), key=lambda x: x["units"])
        silo = next(x for x in live if x["task"] == "silo")
        need = longevity.parts_for(shop["units"], P.BLUEPRINTS[shop["bp"]]["bom"]["structural_parts"], longevity.REPAIR_MOST)
        mem = {"alarms": [], "laid": dict(record(LIVE), **{"from": self.rule["from"], "open": {}, "sent": 0})}
        acts, _ = P._lay_up(m.site, m.site["refit"], [shop, silo], [], dict(LIVE, structural_parts=need + 1.0, avionics=9000.0), set(), mem, self.rule["from"] + 50, False)
        self.assertEqual([a["assembly_id"] for a in acts], [shop["id"]])

if __name__ == "__main__":
    unittest.main()
