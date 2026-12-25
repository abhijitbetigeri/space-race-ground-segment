"""The last phase of a worn mine: wrecks and a stated number of machines are scrapped, banks are repaired, nothing is built."""
import unittest

from company import mine as P

GRADES = {"regolith": 1.19, "metals": 1.0, "silicon": 1.0, "pgms": 1.0, "rare_earths": 0.97}


def asm(task, n, health, units=200):
    return {"assembly_id": f"asm-{task}-{n}", "label": f"mn-{task}-f-{n}", "blueprint": P.blueprint_for(task), "unit_count": units, "health": health,
            "battery_kwh": 2550.0 * units, "site_autonomy_program_id": P.program_for("alloy" if task == "parts" else task), "policy": {"enabled": True}, "last_output_note": "hibernating"}


def look(assemblies, stock, refit, mem=None, tick=100, spare=0.0):
    site = {"spare": spare, "node": "site", "grades": GRADES, "dark_ticks": 28, "direct": ["metals", "silicon", "pgms"], "refit": refit}
    view = {"tick": tick, "in_contact": True, "light": {"flux": 1.1, "change": None}, "inventory": stock, "assemblies": assemblies, "kits": [], "programs": {}, "refusals": []}
    return P.plan(site, view, {"gone": ["regolith", "metals", "silicon", "rare_earths"], "alloy": True, **(mem or {})})


def acts(batches):
    return [(a["kind"], a.get("assembly_id")) for b, _ in batches for a in b]


SITE = [asm("refine", 1, 0.0), asm("alloy", 1, 0.0), *[asm("parts", i, 0.43) for i in range(3)], *[asm("bank", i, 0.23) for i in range(4)], asm("bank", 9, 0.97)]


class Refit(unittest.TestCase):
    def test_wrecks_go_and_no_more_live_ones_than_stated(self):
        got, mem = look(SITE, {}, {"groups": {"parts": 1}})
        self.assertEqual(sorted(i for k, i in acts(got) if k == "scrap_assembly"), ["asm-alloy-1", "asm-parts-0", "asm-refine-1"])
        again, _ = look(SITE[2:], {}, {"groups": {"parts": 1}}, mem, 110)
        self.assertEqual([x for x in acts(again) if x[0] == "scrap_assembly"], [])
        only, _ = look(SITE, {}, {"groups": {}})
        self.assertEqual(len([x for x in acts(only) if x[0] == "scrap_assembly"]), 2)

    def test_repairs_stay_within_the_stock_and_nothing_is_built(self):
        got, _ = look(SITE[2:], {"structural_parts": 700.0, "avionics": 80.0}, {"groups": {}})
        self.assertEqual(len([x for x in acts(got) if x[0] == "repair_assembly"]), 2)
        self.assertNotIn("asm-bank-9", [i for _, i in acts(got)])
        self.assertFalse({"build_assembly", "expand_facility"} & {k for k, _ in acts(got)})

    def test_spare_parts_become_banks_once_every_bank_is_fresh(self):
        fresh = [asm("alloy", 1, 0.9), *[asm("bank", i, 0.97) for i in range(3)]]
        got, _ = look(fresh, {"structural_parts": 2000.0, "avionics": 300.0}, {"groups": {}})
        self.assertTrue({"build_assembly", "expand_facility"} & {k for k, _ in acts(got)})
        got, _ = look([*fresh, asm("bank", 8, 0.5)], {"structural_parts": 200.0, "avionics": 300.0}, {"groups": {}})
        self.assertEqual(acts(got), [])

    def test_a_share_of_the_parts_is_kept_back_from_new_banks(self):
        fresh, stock = [asm("alloy", 1, 0.9), *[asm("bank", i, 0.97) for i in range(3)]], {"structural_parts": 2000.0, "avionics": 300.0}
        built = lambda spare: sum(a.get("add_units", 1) for b, _ in look(fresh, stock, {"groups": {}}, spare=spare)[0] for a in b if a["kind"] in ("build_assembly", "expand_facility"))
        self.assertGreater(built(0.0), built(0.1))
        self.assertGreater(built(0.1), 0)
        self.assertEqual(built(1.0), 0)

    def test_drills_stay_while_there_is_ore_worth_digging(self):
        site = [asm("pgm", 1, 0.6), asm("parts", 1, 0.4)]
        got, _ = look(site, {}, {"groups": {"pgm": 5}})
        self.assertNotIn(("scrap_assembly", "asm-pgm-1"), acts(got))
        got, _ = look(site, {}, {"groups": {"pgm": 5}}, {"gone": ["regolith", "metals", "silicon", "rare_earths", "pgms"]})
        self.assertIn(("scrap_assembly", "asm-pgm-1"), acts(got))

    def test_not_while_ore_is_left_and_not_unasked(self):
        got, _ = look(SITE, {}, {"groups": {"parts": 1}}, {"gone": []})
        self.assertNotIn("scrap_assembly", {k for k, _ in acts(got)})
        got, _ = look(SITE, {}, None)
        self.assertNotIn("scrap_assembly", {k for k, _ in acts(got)})


if __name__ == "__main__":
    unittest.main()
