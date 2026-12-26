"""The dug out mine on a hot orbit: factories are mended before banks, avionics are kept once the store has room, and the lay-up.
Numbers of ast_s_0026, ticks 157242-157402."""
import copy
import sys
import unittest
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent.parent)]
from company import mine as P  # noqa: E402
from tests.test_refit import asm  # noqa: E402
from tests.test_store import Mine, program  # noqa: E402

LIVE = {"avionics": 9000.0, "metals": 72000.0, "pgms": 429000.0, "refined_rare": 11500.0, "silicon": 5000.0, "structural_parts": 300.0}
VENTS = ("mine_vent_v12", "mine_dump_v12")


def site(stock=LIVE, **refit):
    m = Mine(stock=stock)
    for i in range(1, 11):
        del m.asm[f"asm-alloy-{i}"]
    for i in range(13):
        del m.asm[f"asm-bank-{i}"]
    m.asm["asm-alloy-0"]["health"] = 0.70
    m.asm["asm-silo-1"] = dict(asm("bank", 0, 1.0, 135), assembly_id="asm-silo-1", label="mn-silo-f-1", blueprint="mn_silo_v1")
    m.mem.update(recycled=[[900, 2647]], silos={"ok": True})
    m.site["refit"].update({"shops": {}, **refit})
    m.site["refit"].pop("recycle")
    return m


def first(m, flux, change=None):
    """The orders of one look; the world is not changed."""
    v = {"tick": m.tick, "in_contact": True, "light": {"flux": flux, "change": change}, "inventory": dict(m.stock), "assemblies": copy.deepcopy(list(m.asm.values())), "kits": [], "programs": {}, "refusals": []}
    batches, mem = P.plan(m.site, v, m.mem)
    return [a for b, _ in batches for a in b], mem


def settled(m, flux):
    """After the first look has bound the controllers."""
    for a in m.asm.values():
        task = P._role(a["label"])[0]
        a["site_autonomy_program_id"] = P.program_for({"parts": "alloy", "ore": "rare"}.get(task, task))
    return first(m, flux)


class Factories(unittest.TestCase):
    def test_a_group_with_more_radiators_comes_first_and_grows_with_the_parts(self):
        m = site()
        m.site["refit"].pop("shops")
        got = settled(m, 1.0)[0]
        self.assertEqual([(a["kind"], a.get("blueprint_id")) for a in got if a["kind"] not in ("set_policy", "bind_site_autonomy")], [("build_assembly", "mn_factory_v2")])
        self.assertIn("mine_alloy_v6", [a.get("program_id") for a in got])
        for _ in range(60):
            m.look(flux=1.0)
            self.assertGreater(min(m.stock.values()), -1e-6)
        new = [a for a in m.asm.values() if a["blueprint"] == "mn_factory_v2"]
        self.assertEqual([a["unit_count"] for a in new], [200])
        self.assertGreater(m.asm["asm-alloy-0"]["health"], 0.94)            # then the old ones, then the banks
        self.assertGreater(min(a["health"] for a in m.asm.values() if "-bank-" in a["label"]), 0.9)

    def test_no_new_group_at_night_in_the_heat_or_with_little_metal(self):
        new = lambda m, flux=1.0, change=None: [a for a in first(m, flux, change)[0] if a.get("blueprint_id") == "mn_factory_v2"]
        def world(**k):
            m = site(dict(LIVE, **k))
            m.site["refit"].pop("shops")
            for a in m.asm.values():
                a["site_autonomy_program_id"] = P.program_for({"parts": "alloy", "ore": "rare"}.get(P._role(a["label"])[0], P._role(a["label"])[0]))
            return m
        self.assertTrue(new(world()))
        self.assertFalse(new(world(), flux=1.5))
        self.assertFalse(new(world(), change=200))
        self.assertFalse(new(world(metals=20000.0)))
        self.assertFalse(new(world(avionics=3.0)))

    def test_banks_wait_until_the_factories_are_mended(self):
        m = site()
        self.assertEqual([a for a in settled(m, 1.0)[0] if a["kind"] == "repair_assembly"], [])      # 300 t are saved, not spent on a bank
        m.stock["structural_parts"] = 700.0
        self.assertEqual([a["assembly_id"] for a in settled(m, 1.0)[0]], ["asm-alloy-0"])

    def test_in_the_heat_with_little_metal_or_a_full_store_banks_come_first(self):
        banks = lambda m, flux: [a for a in settled(m, flux)[0] if a["kind"] == "repair_assembly" and "bank" in a["assembly_id"]]
        self.assertTrue(banks(site(dict(LIVE, structural_parts=400.0)), 1.6))
        self.assertTrue(banks(site(dict(LIVE, structural_parts=400.0, metals=5000.0)), 1.0))
        self.assertTrue(banks(site(dict(LIVE, structural_parts=400.0, refined_rare=100.0)), 1.0))
        self.assertTrue(banks(site(dict(LIVE, structural_parts=400.0, avionics=60.0)), 1.0))          # it could never be mended


class Avionics(unittest.TestCase):
    def test_nothing_is_thrown_out_once_the_store_has_room(self):
        m = site()
        m.mem["vent"] = "asm-pgm-1"
        m.asm["asm-pgm-1"]["site_autonomy_program_id"] = "mine_dump_v12"
        self.assertLess(m.used(), P.VENT_REST * m.room())
        self.assertGreater(m.used(), 0.85 * m.room())
        orders, mem = first(m, 1.0)
        self.assertIsNone(mem["vent"])
        self.assertIn(("asm-pgm-1", "mine_pgm_v7"), [(a.get("assembly_id"), a.get("program_id")) for a in orders])
        m.look(flux=1.6)
        self.assertEqual(m.vented.get("avionics", 0.0), 0.0)

    def test_a_store_near_the_brim_still_gets_its_valve(self):
        m = site(dict(LIVE, pgms=456000.0))
        self.assertGreater(m.used(), P.VENT_START * m.room())
        self.assertTrue(any(a.get("program_id") in VENTS for a in first(m, 1.0)[0]))

    def test_while_platinum_metals_are_dug_the_valve_opens_early_as_before(self):
        m = site(dict(LIVE, pgms=400000.0))
        m.mem["gone"] = ["regolith", "metals", "silicon", "rare_earths"]
        m.mem["dug"] = {"pgms": 0.45}
        self.assertTrue(any(a.get("program_id") in VENTS for a in first(m, 1.0)[0]))


class Overfull(unittest.TestCase):
    """Ticks 157402-157617: five wrecked groups of banks were scrapped, and then 528,800 t lay in room for 528,424 t."""
    HELD = {"avionics": 4997.0, "metals": 78473.0, "pgms": 428979.0, "refined_rare": 11407.0, "silicon": 4933.0, "structural_parts": 9.0}

    def before(self, **stock):
        m = site(dict(self.HELD, **stock), silos=200)
        del m.asm["asm-avionics-1"]                           # 103 groups of banks, 135 silos and the factories remain
        return m

    def shut(self, **stock):
        m = self.before(**stock)
        for i in range(13, 18):
            del m.asm[f"asm-bank-{i}"]
        m.asm["asm-alloy-0"]["unit_count"] = 201
        m.mem["vent"] = "asm-ore-1"
        self.assertLess(abs(m.room() - 528424.0), 700.0)
        self.assertGreater(m.used(), m.room())
        return m

    def test_what_no_factory_can_use_goes_first_and_the_factories_run_again(self):
        m = self.shut()
        m.look(flux=1.7)                                      # its controller is bound here
        for _ in range(10):
            m.look(flux=1.7)
        self.assertIn("silicon", m.vented)
        self.assertLessEqual(set(m.vented), {"silicon", "metals", "avionics"})
        self.assertLessEqual(m.vented.get("metals", 0.0), self.HELD["metals"] - 6.0 * self.HELD["refined_rare"] + 1.0)
        self.assertGreater(m.used_pgms, 0.0)
        self.assertAlmostEqual(m.stock["pgms"] + m.used_pgms, self.HELD["pgms"], places=3)

    def test_refined_rare_earths_go_when_metals_are_the_shorter_input(self):
        run = program(P.PROGRAMS["mine_vent_v12"])
        t = lambda **k: {"storage_cap_t": 500000.0, "storage_used_t": 505000.0, **{"inv_" + c: q for c, q in dict(self.HELD, **k).items()}}
        vent = run(t(silicon=0.0, metals=6000.0, refined_rare=9000.0), {})["vent"]
        self.assertEqual(set(vent), {"refined_rare"})
        self.assertLessEqual(vent["refined_rare"], 8000.0)
        self.assertNotIn("vent", run(t(silicon=0.0, metals=6000.0, refined_rare=1000.0), {}))      # all of it is of use: only the switch helps
        self.assertEqual(set(program(P.PROGRAMS["mine_dump_v12"])(t(silicon=0.0, metals=6000.0, refined_rare=1000.0), {})["vent"]), {"pgms"})
        self.assertEqual(set(program(P.PROGRAMS["mine_dump_v12"])(t(), {})["vent"]), {"silicon"})
        self.assertNotIn("vent", run(t(pgms=0.0), {}))         # no nozzles without platinum metals: silicon and metals are needed
        self.assertNotIn("vent", run(dict(t(), storage_used_t=494000.0), {}))
        self.assertNotIn("vent", run(dict(t(), inv_metals=None), {}))

    def test_planner_and_controller_agree_on_what_may_go(self):
        run = program(P.PROGRAMS["mine_vent_v12"])
        for k in ({}, {"silicon": 0.0}, {"silicon": 0.0, "metals": 6000.0}, {"silicon": 0.0, "metals": 6.0 * 11407.0}, {"pgms": 0.0}):
            stock = dict(self.HELD, **k)
            vent = run({"storage_cap_t": 500000.0, "storage_used_t": 505000.0, **{"inv_" + c: q for c, q in stock.items()}}, {}).get("vent", {})
            may = P._spill(stock)
            self.assertEqual(bool(vent), bool(may), k)
            for c, q in vent.items():
                self.assertLessEqual(q, may[c] + 1e-6)

    def test_wrecks_stay_while_their_metal_would_fill_the_store(self):
        m = self.before(metals=72243.0)
        for i in range(13, 18):
            m.asm[f"asm-bank-{i}"]["health"] = 0.04
        scraps = lambda: [a["assembly_id"] for a in settled(m, 1.8)[0] if a["kind"] == "scrap_assembly"]
        self.assertEqual(scraps(), [])
        self.assertTrue(any("wrecks stay" in a for a in settled(m, 1.8)[1]["alarms"]))
        m.stock["metals"] = 60000.0
        some = len(scraps())
        self.assertTrue(0 < some <= 5)
        used = m.used() + some * 200 * 0.35 * 17.85
        room = 32.0 + sum(P.BLUEPRINTS[a["blueprint"]]["store"] * a["unit_count"] for a in m.asm.values() if a["health"] > 0.05)
        self.assertLessEqual(used, P.SCRAP_MOST * room)
        m.stock["metals"] = 20000.0
        self.assertEqual(len(scraps()), 5)

    def test_live_groups_count_with_the_room_they_take_along(self):
        m = self.before(metals=72243.0)
        m.site["refit"]["groups"] = {"bank": 200}
        gone = [m.asm[a["assembly_id"]] for a in settled(m, 1.8)[0] if a["kind"] == "scrap_assembly"]
        self.assertTrue(0 < len(gone) < 60)                   # 60 a look without the limit
        room = m.room() - sum(P.BLUEPRINTS[b["blueprint"]]["store"] * b["unit_count"] for b in gone)
        used = m.used() + sum(0.71 * P.BLUEPRINTS[b["blueprint"]]["mass_t"] * b["health"] * b["unit_count"] for b in gone)
        self.assertLessEqual(used, P.SCRAP_MOST * room)
        rows = [{"id": i, "bp": "mn_bank_v3", "units": 200, "health": 0.5} for i in range(20)]
        ok = P._fits(rows, (100000.0, 70000.0))
        self.assertTrue(0 < len(ok) < 20)
        self.assertEqual(P._fits(rows, None), rows)


class LayUp(unittest.TestCase):
    RULE = {"from": 1000, "until": 5000, "share": 1.0, "step": 60}     # the steps are in test_lay_watch.py

    def test_all_goes_into_the_store_and_comes_back(self):
        m = site(lay_up=self.RULE)
        full = sum(a["unit_count"] for a in m.asm.values() if "bank" in a["label"])
        for _ in range(12):
            m.look(flux=1.0)
        self.assertFalse(any("-bank-" in a["label"] for a in m.asm.values()))
        self.assertGreater(m.used(), m.room())
        self.assertEqual(m.vented, {})                        # overfull on purpose
        self.assertTrue(any("-alloy-" in a["label"] and a["unit_count"] > 1 for a in m.asm.values()))
        parts, thin = m.stock["structural_parts"], m.stock["avionics"]
        for _ in range(5):
            m.look(flux=1.0)
        self.assertGreater(m.stock["structural_parts"], 0.98 * parts)
        m.tick = 5000
        for _ in range(60):
            m.look(flux=0.8)
        new = sum(a["unit_count"] for a in m.asm.values() if "-bank-" in a["label"])
        bom = P.BLUEPRINTS["mn_bank_sun_v1"]["bom"]
        self.assertGreater(new, 0.9 * min(parts / bom["structural_parts"], thin / bom["avionics"]))
        self.assertLess(new, full)
        self.assertGreater(min(m.stock.values()), -1e-6)

    def test_the_factories_that_build_again_are_mended_all_the_time(self):
        """Each pass takes 10 to 14 points of health; what is kept must not depend on controllers that repair themselves: here they do not."""
        m = site(lay_up=self.RULE)
        for _ in range(12):
            m.look(flux=1.0)
        m.step = lambda: setattr(m, "tick", m.tick + 1)
        parts = m.stock["structural_parts"]
        for _ in range(10):
            for a in m.asm.values():
                a["health"] = max(0.0, a["health"] - 0.13)
            for _ in range(4):
                m.look(flux=1.0)
        self.assertGreater(min(a["health"] for a in m.asm.values() if "-alloy-" in a["label"]), 0.65)
        self.assertGreater(m.stock["structural_parts"], 0.8 * parts)

    def test_without_a_larger_share_the_limit_on_scrapped_banks_holds(self):
        m = site(lay_up={"from": 1000, "until": 5000})
        m.mem["recycled"] = []
        before = sum(a["unit_count"] for a in m.asm.values() if "bank" in a["label"])
        for _ in range(30):
            m.look(flux=1.0)
        self.assertLessEqual(m.scrapped, 0.12 * before)
        self.assertGreater(m.scrapped, 0)

    def test_not_before_its_time_not_with_nights_not_without_the_rule(self):
        scraps = lambda m, **k: [a for a in first(m, 1.6, **k)[0] if a["kind"] == "scrap_assembly"]
        early = site(lay_up=dict(self.RULE, **{"from": 1001}))
        self.assertEqual(scraps(early), [])
        self.assertEqual(scraps(site(lay_up=self.RULE), change=200), [])
        self.assertEqual(scraps(site()), [])
        self.assertTrue(scraps(site(lay_up=self.RULE)) or first(site(lay_up=self.RULE), 1.6)[0])

    def test_banks_stay_when_no_factory_would_be_left(self):
        m = site(lay_up=self.RULE)
        for a in m.asm.values():
            if "bank" not in a["label"] and "silo" not in a["label"]:
                a["health"] = 0.2
        orders, mem = first(m, 1.0)
        self.assertFalse([a for a in orders if a["kind"] == "scrap_assembly"])
        self.assertTrue(any("no factory" in x for x in mem["alarms"]))


if __name__ == "__main__":
    unittest.main()
