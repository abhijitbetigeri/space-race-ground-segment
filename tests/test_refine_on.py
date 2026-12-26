"""Dug out mines spend what stood idle: refineries go past 10% of the store, and named idle machines pay for repairs."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT)]
import lint_vm  # noqa: E402
from company import mine as P  # noqa: E402
from tests.test_refit import GRADES, asm  # noqa: E402

GONE = {"gone": ["regolith", "metals", "silicon", "rare_earths", "pgms"], "spent": True}
STOCK = {"avionics": 44860.0, "pgms": 486544.0, "rare_earths": 52407.0, "refined_rare": 85996.0, "silicon": 48518.0}      # ast_s_0034, tick 172,661
CONFIG = json.loads((ROOT / "company" / "config.json").read_text())


def look(rows, on, gone=True):
    site = {"spare": 0.04, "node": "site", "grades": GRADES, "dark_ticks": 28, "direct": ["metals", "silicon", "pgms"], "refit": {"groups": {}, "shops": {}}, **({"refine_on": True} if on else {})}
    view = {"tick": 1000, "in_contact": True, "light": {"flux": 0.8, "change": None}, "inventory": dict(STOCK), "assemblies": rows, "kits": [], "programs": {}, "refusals": []}
    return P.plan(site, view, dict(GONE) if gone else {})


def bound(batches):
    return {a["assembly_id"]: a["program_id"] for b, _ in batches for a in b if a["kind"] == "bind_site_autonomy"}


def step(name):
    env = {"clamp": lambda x, a, b: max(a, min(b, x))}
    exec(P.PROGRAMS[name], env)
    return env["step_site"]


def telemetry(share, rare=52407.0, room=742000.0):
    return {"bus_temp_k": 300.0, "full_duty_draw_kw": 100.0, "battery_kwh": 2550.0, "battery_cap_kwh": 2550.0, "solar_gen_kw": 200.0, "ticks_to_lighting_change": None, "health": 0.8,
            "storage_cap_t": room, "storage_used_t": 0.9 * room, "inv_rare_earths": rare, "inv_refined_rare": share * room, "inv_pgms": 486544.0}


def works(name, **k):
    mem, run, cmd = {}, step(name), {}
    for _ in range(30):
        cmd = run(telemetry(**k), mem)
    return cmd.get("duty_cycle", 0.0) > 0.0 and cmd.get("recipe") == "refine_rare_earths"


class RefineOn(unittest.TestCase):
    ROWS = [asm("bank", 0, 0.97), asm("refine", 1, 0.8), asm("parts", 1, 0.8), asm("metal", 1, 0.8, 1)]

    def test_only_the_refineries_of_a_site_that_asks_get_the_new_controller(self):
        self.assertEqual({i for i, p in bound(look(self.ROWS, True)[0]).items() if p == "mine_refine_v16"}, {"asm-refine-1"})
        self.assertNotIn("mine_refine_v16", bound(look(self.ROWS, False)[0]).values())

    def test_a_tick_as_the_switch_keeps_a_mine_that_has_just_landed_on_the_old_one(self):
        for start, new in ((1001, False), (1000, True), (999, True)):
            view = {"tick": 1000, "in_contact": True, "light": {"flux": 0.8, "change": None}, "inventory": dict(STOCK), "assemblies": self.ROWS, "kits": [], "programs": {}, "refusals": []}
            site = {"spare": 0.04, "node": "site", "grades": GRADES, "dark_ticks": 28, "direct": ["metals", "silicon", "pgms"], "refine_on": start}
            self.assertEqual("mine_refine_v16" in bound(P.plan(site, view, dict(GONE))[0]).values(), new)

    def test_bound_once_and_not_again_at_the_next_look(self):
        rows = [dict(x, site_autonomy_program_id="mine_refine_v16") if "refine" in x["label"] else x for x in self.ROWS]
        self.assertNotIn("asm-refine-1", bound(look(rows, True)[0]))

    def test_the_old_controller_stops_at_a_tenth_and_the_new_one_goes_on_to_three(self):
        self.assertTrue(works("mine_refine_v14", share=0.09))
        self.assertFalse(works("mine_refine_v14", share=0.116))
        self.assertTrue(works("mine_refine_v16", share=0.116))
        self.assertFalse(works("mine_refine_v16", share=0.31))
        self.assertFalse(works("mine_refine_v16", share=0.116, rare=0.0))

    def test_the_limit_is_the_only_change_and_the_ship_computer_takes_it(self):
        old, new = P.PROGRAMS["mine_refine_v14"], P.PROGRAMS["mine_refine_v16"]
        self.assertEqual(new.replace('s["rr"] < 0.30', 's["rr"] < 0.10'), old)
        self.assertEqual(new.count('s["rr"] < 0.30'), 2)
        self.assertEqual(lint_vm.lint_source(new, "step_site"), lint_vm.lint_source(old, "step_site"))

    def test_the_room_holds_all_that_the_stock_can_give(self):
        """0.48 t of refined and 0.3 t of metals for 1.6 t: the store gets emptier, and the refined stay under the limit."""
        left = STOCK["refined_rare"] + 0.48 / 1.6 * STOCK["rare_earths"]
        self.assertLess(left, 0.30 * 703000.0)


class Config(unittest.TestCase):
    def test_which_mines_ask(self):
        self.assertEqual({e["dest"] for e in CONFIG["expeditions"] if (e.get("mine") or {}).get("refine_on")}, {"ast_s_0034", "ast_c_0038", "ast_c_0081"})


if __name__ == "__main__":
    unittest.main()
