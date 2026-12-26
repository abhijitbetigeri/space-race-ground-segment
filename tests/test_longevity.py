"""Keeping built machines worth something: the wear law, the reserve, the order of repairs, the alarm and the calendar of the next mines.
    .venv/bin/python -m pytest tests/test_longevity.py -q
"""
import json
import math
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from company import bodies, longevity as L, mine as P, mining, pipeline  # noqa: E402
from tools import longevity_sim as S, native_ore as N  # noqa: E402


def asm(task, n, health, units=200):
    return {"assembly_id": f"asm-{task}-{n}", "label": f"mn-{task}-f-{n}", "blueprint": P.blueprint_for(task), "unit_count": units, "health": health,
            "battery_kwh": 2550.0 * units, "site_autonomy_program_id": P.program_for(task), "policy": {"enabled": True}, "last_output_note": "nominal"}


SITE = {"node": "site", "grades": {"regolith": 1.19, "rare_earths": 0.97}, "dark_ticks": 28, "switch_units": 200, "night_units": 200, "preserve": {"below": 0.94}}


def look(assemblies, stock, loss=0.5, tick=100, until=5000, site=None):
    view = {"tick": tick, "in_contact": True, "light": {"flux": 1.0, "change": None}, "inventory": dict(stock), "assemblies": assemblies, "kits": [], "programs": {},
            "refusals": [], "loss_ahead": loss, "until": until}
    batches, mem = P.plan(dict(SITE, **(site or {})), view, {})
    acts = [a for b, _ in batches for a in b]
    return [a["assembly_id"] for a in acts if a["kind"] == "repair_assembly"], sum(a.get("add_units", 1) for a in acts if a["kind"] in ("expand_facility", "build_assembly")), mem


class Wear(unittest.TestCase):
    def test_goes_through_the_readings_and_never_falls_with_heat(self):
        for k, x in L.WEAR_AT:
            self.assertAlmostEqual(L.wear(k), x)
        rows = [L.wear(k) for k in range(200, 420)]
        self.assertEqual(rows, sorted(rows))
        self.assertEqual(L.wear(395.5), 0.28)

    def test_a_pass_of_the_hot_body_costs_what_was_measured(self):
        """Three whole passes took 13.4, 15.7 and 17.9% of what was left, about 3.0 of 23 $B at full health each."""
        self.assertAlmostEqual(L.loss_ahead(N.path("ast_s_0026", 0), 148_437, 148_919), 0.13, delta=0.02)

    def test_the_service_asks_for_the_whole_campaign_on_a_real_orbit(self):
        node = "site:ast_m_0119:0.0:0.0"
        nodes = {node: dict(bodies.node(json.loads(N.DATA.read_text())["discovered_asteroids"]["ast_m_0119"]), id=node)}
        told = mining.loss_ahead(nodes, node, 160_000)
        self.assertEqual(told, mining.loss_ahead(nodes, node, 160_000, 171_360))
        self.assertTrue(0.18 < told < 0.35)                  # 11,360 ticks at about 2e-5
        self.assertGreater(told, 5 * mining.loss_ahead(nodes, node, 160_000, 161_280))

    def test_the_adapter_reads_the_same_orbit_and_says_so_when_it_cannot(self):
        found = json.loads(N.DATA.read_text())["discovered_asteroids"]["ast_s_0026"]
        node = "site:ast_s_0026:0.0:0.0"
        nodes = {node: dict(bodies.node(found), id=node)}
        want = L.loss_ahead(N.path("ast_s_0026", 0), 146_000, 151_200)
        self.assertAlmostEqual(mining.loss_ahead(nodes, node, 146_000, 151_200), want, delta=0.03 * want)
        for bad in ({}, {node: {}}, {node: {"kind": "asteroid", "orbital_elements": {"a": 1.0}}}, {node: {"kind": "surface", "orbital_elements": {"lat_deg": 1.0}}}):
            self.assertIsNone(mining.loss_ahead(bad, node, 146_000), bad)


class Reserve(unittest.TestCase):
    def test_a_machine_is_never_built_from_parts_that_repairs_need(self):
        bank = P.BLUEPRINTS[P.blueprint_for("bank")]["bom"]["structural_parts"]
        fleet = [asm("parts", 1, 1.0), asm("smelt", 1, 1.0), asm("bank", 1, 1.0)]
        for loss in (0.0, 0.1, 0.5, 1.5):
            for parts in (0.0, 500.0, 3000.0, 9000.0):
                _, built, mem = look(fleet, {"structural_parts": parts, "avionics": 9e4}, loss)
                self.assertTrue(built == 0 or parts - built * bank >= mem["reserve_t"], (loss, parts, built))
        self.assertGreater(look(fleet, {"structural_parts": 9000.0, "avionics": 9e4}, 0.0)[1], look(fleet, {"structural_parts": 9000.0, "avionics": 9e4}, 0.5)[1])

    def test_the_proved_rule_has_the_last_word(self):
        with patch.object(P.bridge, "decide_many", side_effect=lambda kind, q: [{"allow": kind != "reserve", "reason": "insufficient"}] * len(q)):
            self.assertEqual(P._spare(SITE, [], {"structural_parts": 9e4}, 0.1, {"alarms": []}), 0)

    def test_an_unknown_orbit_keeps_the_fixed_share_and_says_so(self):
        fleet = [asm("parts", 1, 1.0), asm("smelt", 1, 1.0), asm("bank", 1, 1.0)]
        stock = {"structural_parts": 2600.0, "avionics": 9e4}
        self.assertEqual(look(fleet, stock, None, site={"spare": 1.0})[1], 0)
        self.assertTrue(any("unknown" in a for a in look(fleet, stock, None)[2]["alarms"]))

    def test_off_unless_asked_and_not_while_the_mine_still_multiplies(self):
        fleet = [asm("parts", 1, 0.9), asm("smelt", 1, 0.9)]
        stock = {"structural_parts": 9e3, "avionics": 9e4}
        self.assertEqual(look(fleet, stock, site={"preserve": None})[0], [])
        self.assertEqual(look(fleet, stock, site={"switch_units": 9999})[0], [])
        self.assertEqual(len(look(fleet, stock)[0]), 2)


class Repairs(unittest.TestCase):
    ROW = {"units": 200, "health": 0.8, "parts": 13.0, "avionics": 1.8, "price": 195e3, "works": False}

    def rows(self, **by):
        return [dict(self.ROW, id=i, **x) for i, x in by.items()]

    def test_working_machines_then_value_per_tonne_then_no_avionics(self):
        rows = self.rows(thin={"health": 0.5}, plain={}, rich={"price": 300e3}, plant={"works": True, "price": 1e3})
        self.assertEqual(L.repairs(rows, {"structural_parts": 1e6, "avionics": 1e6}, 0.94, 99)[0], ["plant", "rich", "plain", "thin"])

    def test_never_more_than_the_stock_and_wrecks_are_left(self):
        rows = self.rows(a={}, b={"health": 0.3}, c={"health": 0.04}, d={"health": 0.95})
        for parts in (0.0, 200.0, 270.0, 700.0):
            ids, used = L.repairs(rows, {"structural_parts": parts, "avionics": 1.0}, 0.94, 99)
            self.assertLessEqual(used["structural_parts"], parts)
            self.assertFalse({"b", "c", "d"} & set(ids))             # b lacks avionics
        self.assertEqual(ids, ["a"])

    def test_what_is_kept_is_spent_before_the_period_ends(self):
        fleet = [asm("parts", 1, 1.0), asm("smelt", 1, 1.0), asm("bank", 1, 0.96)]
        stock = {"structural_parts": 900.0, "avionics": 9e4}
        self.assertEqual(look(fleet, stock, 0.0, tick=4000)[0], [])
        self.assertEqual(look(fleet, stock, 0.0, tick=4950)[0], ["asm-bank-1"])
        self.assertEqual(look(fleet, stock, 0.0, tick=5050)[0], [])


class Watch(unittest.TestCase):
    def test_a_fast_fall_is_told_and_a_slow_one_is_not(self):
        self.assertAlmostEqual(L.fell([[10, 100.0], [60, 99.0]], 90.0, 100), 0.1)
        self.assertIsNone(L.fell([[10, 100.0], [60, 99.0]], 98.0, 100))
        self.assertIsNone(L.fell([[10, 100.0]], 50.0, 500))
        self.assertIsNone(L.fell([], 0.0, 5))

    def test_the_report_adds_up(self):
        view = {"assemblies": [asm("bank", 1, 0.5), asm("bank", 2, 0.02), asm("parts", 1, 1.0)]}
        rows = P.rows_of(view)
        r = L.report(rows, {"structural_parts": 100.0}, 0.2)
        full = sum(x["units"] * x["price"] for x in rows)
        self.assertEqual((r["machines"], r["wrecks"]), (400, 200))
        self.assertAlmostEqual(r["lost_usd"] + r["health"] * full, full, delta=0.002 * full)
        self.assertLess(r["covered"], 1.0)
        json.dumps(r)
        self.assertIsNone(L.report(rows, {}, None)["covered"])

    def test_the_planner_goes_on_without_health_and_warns_once(self):
        class Ledger(dict):
            notes = []
            set = dict.__setitem__

            def note(self, *a):
                self.notes.append(a)

        class V:
            tick, nodes = 1000, {}

        said, led = [], Ledger()
        m = mining.MiningPlanner(led, None, lambda *a, **k: said.append((a, k)))
        view = lambda h: {"assemblies": [asm("bank", 1, h)], "inventory": {}, "loss_ahead": None}
        m._watch(V, "n", "mine:n", view(0.9))
        V.tick = 1050
        m._watch(V, "n", "mine:n", view(None))
        self.assertEqual(led["mine:n:report"]["tick"], 1000)
        m._watch(V, "n", "mine:n", view(0.6))
        V.tick = 1052
        m._watch(V, "n", "mine:n", view(0.6))
        self.assertEqual((len(said), len(led.notes)), (1, 1))
        self.assertAlmostEqual(led["mine:n:report"]["fell"], 0.333, places=3)


class Calendar(unittest.TestCase):
    def test_most_urgent_first_without_the_taken_and_the_missed(self):
        q = [{"body": "a", "last": 900}, {"body": "b", "last": 500}, {"body": "c", "last": 99}, {"body": "d", "last": 450}]
        got = pipeline.ahead(q, 100, [{"dest": "d"}])
        self.assertEqual([(x["body"], x["state"]) for x in got], [("b", "due"), ("a", "open")])
        self.assertEqual([(x["body"], x["state"]) for x in pipeline.ahead(q, 421)], [("d", "late"), ("b", "late"), ("a", "due")])

    def test_growth_is_steady_only_with_a_mine_growing_and_another_coming(self):
        q = [{"body": "a", "last": 900, "lands": 1200}, {"body": "b", "last": 800, "lands": 1100}]
        up, flat = {"s": [[400, 10.0], [500, 11.0]]}, {"s": [[300, 5.0], [400, 11.0], [500, 11.0]]}
        go = lambda tracks, missions=(): (lambda r: (r["state"], r["next"]))(pipeline.steady(tracks, q, 500, missions))
        self.assertEqual(go(up, [{"dest": "a"}]), ("steady", None))
        self.assertEqual(go(up), ("no next mine", "b"))
        self.assertEqual(go(flat, [{"dest": "a"}]), ("waiting", None))
        self.assertEqual(go(flat), ("gap", "b"))
        self.assertEqual(pipeline.steady({}, q, 1300, [{"dest": "a"}])["state"], "gap")        # landed long ago is not coming

    def test_the_pace_is_net_and_a_short_record_gives_none(self):
        self.assertEqual(pipeline.pace([[0, 100.0], [500, 300.0], [1500, 200.0], [1600, None]], 1600), {"per_1000": None, "peak": 300.0, "below_peak": 0.333})
        self.assertEqual(pipeline.pace([[1000, 100.0], [1500, 200.0]], 1500)["per_1000"], 200)
        self.assertIsNone(pipeline.pace([], 5))

    def test_the_file_is_sound_and_a_missing_one_does_no_harm(self):
        for q in pipeline.candidates():
            self.assertLessEqual(q["decide"], q["last"])
            self.assertLess(q["decide"], q["departs"])
            self.assertLess(q["departs"], q["lands"])
        self.assertEqual(pipeline.candidates("/nowhere.json"), [])


class Simulated(unittest.TestCase):
    """A small copy of the hot body: a hundredth of its ore, one hot pass."""
    def test_the_same_ore_keeps_more_value(self):
        ores, grades = N.body("ast_s_0026")
        ores = {k: v / 100 for k, v in ores.items()}
        with patch.object(S, "SWITCH", 300):
            run = lambda c: S.run(end=S.START + 2200, case=S.CASES[c], ores=ores, grades=grades, units=50)
            (old, a, _), (new, b, _) = run("as flown"), run("repair and reserve")
        self.assertGreater(new[-1][1], 1.15 * old[-1][1])
        self.assertEqual(b.over, 0)
        for srv in (a, b):
            self.assertLess(srv.cx.mass_error(), 1.0)



class IdleDrills(unittest.TestCase):
    def test_scrapped_drills_of_ast_s_0034_let_the_repairs_outrun_the_wear(self):
        from tools import recycle_0034 as R
        a, b = (R.run(c, end=R.START + 1500) for c in ("nothing scrapped", "all metal drills"))
        self.assertEqual(set(b["scrap"]), {"metal"})
        self.assertLessEqual(b["store"], P.SCRAP_MOST)
        self.assertGreater(b["low"], a["low"])
        self.assertGreater(b["repair"], 50)

if __name__ == "__main__":
    unittest.main()
