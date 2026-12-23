"""Tests for the mine simulator. Run:
    .venv/bin/python -m pytest tests/test_mine.py -q
"""
import math
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import lint_vm  # noqa: E402
import mine as M  # noqa: E402


def grown(place="kamo", grade="medium", ticks=250, trace=None, **kw):
    site = M.make_site(place, grade)
    lib = M.search(site)[1]
    kw = dict({"switch_units": 300, "ships": M.fleet(site, M.DEFAULT_LOADS), "cash": 0.0}, **kw)
    return M.run(site, lib, limit=ticks, target=float("inf"), trace=trace, **kw)[1]


class Balance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runs = {p: grown(p) for p in ("moon", "ridge", "kamo")}

    def test_every_commodity_balances(self):
        for cx in self.runs.values():
            self.assertLess(cx.mass_error(), 1e-6 * max(1.0, sum(cx.led["mined"].values())))

    def test_total_mass_in_equals_mass_out(self):
        """Ore and cargo = stock + installed units + repairs + vented + recipe slag, and slag is never negative."""
        for cx in self.runs.values():
            total = lambda k: sum(cx.led[k].values())
            slag = total("used") - total("made")
            self.assertGreaterEqual(slag, -1e-6)
            left = total("in") + total("mined") - total("built") - total("repaired") - total("vented") - slag
            self.assertAlmostEqual(left, cx.used(), delta=1e-6 * total("mined"))

    def test_energy_balances(self):
        for cx in self.runs.values():
            self.assertLess(abs(cx.energy_error()), 1e-9 * cx.energy["gen"])

    def test_installed_units_match_materials_spent(self):
        for cx in self.runs.values():
            want = sum(a.bp.bom["structural_parts"] * a.units for a in cx.asms)
            want -= M.small(cx.site)["parts"].bom["structural_parts"]          # the one kit that came by ship
            self.assertAlmostEqual(want, cx.led["built"]["structural_parts"], places=4)

    def test_it_grows_and_stays_cool_and_healthy(self):
        cx = self.runs["kamo"]
        self.assertGreater(sum(a.units for a in cx.asms), 20)
        for a in cx.asms:
            self.assertTrue(218.0 < a.temp < 345.0, (a.task, a.temp))
            self.assertGreater(a.health, 0.7)

    def test_who_outlasts_which_night(self):
        for place, sunset, dark, banks, lives in (("ridge", 54, 28, 0, False), ("ridge", 54, 28, 1, True), ("moon", 41, 41, 1, False), ("moon", 41, 41, 2, True)):
            cx = M.Complex(M.make_site(place), {}, start_tick=sunset)
            kit = M.rig("kit", F=2, S=2, R=1, B=banks)
            cx.asms.append(M.Assembly(kit, "parts", 1, batt=kit.batt))                 # full at sunset
            for _ in range(dark):
                cx.step()
            self.assertEqual(cx.asms[0].health > 0.7, lives, (place, banks))

    def test_stock_never_negative_nor_over_capacity(self):
        site = M.make_site("ridge", "high")
        lib = M.search(site)[1]
        mix = M.growth(site, lib)[1]

        def planner(cx, i):
            if i:
                self.assertGreaterEqual(min(cx.inv.values()), 0.0)
                self.assertLessEqual(cx.used(), cx.cap() + 1e-6)
                self.assertTrue(all(0.0 <= a.batt <= a.bp.batt + 1e-6 for a in cx.asms))
            if M.daylight(site, cx.tick, 18):
                M.plan_growth(cx, mix, mix, 50, M.small(site))
            self.assertGreaterEqual(cx.build_cap(), 0)

        M.run(site, lib, M.fleet(site, M.DEFAULT_LOADS), limit=170, target=float("inf"), planner=planner)


class Spending(unittest.TestCase):
    def setUp(self):
        self.site = M.make_site()
        self.fac = M.rig("factory", F=2, S=2, R=1, B=1)
        self.cx = M.Complex(self.site, {}, [(self.fac, "parts", 1)], {"structural_parts": 20.0, "avionics": 1.0})

    def factories(self, n):
        self.cx.asms[0].units = n

    def test_build_refuses_what_is_not_there(self):
        before = dict(self.cx.inv)
        with self.assertRaises(ValueError):
            self.cx.build(M.BANK, "bank", 1)               # avionics short
        self.assertEqual(before, self.cx.inv)
        self.assertEqual(self.cx.affordable(M.BANK), 0)

    def test_build_takes_the_exact_bom(self):
        self.cx.add("avionics", 5.0, "in")
        self.cx.build(M.BANK, "bank", 1)
        self.assertAlmostEqual(self.cx.inv["structural_parts"], 20.0 - M.BANK.bom["structural_parts"])
        self.assertAlmostEqual(self.cx.inv["avionics"], 6.0 - M.BANK.bom["avionics"])

    def test_nothing_is_built_without_a_fabricator(self):
        cx = M.Complex(self.site, {}, [(M.rig("miner", E=4, S=3, R=1, B=1), "ore", 1)], {"structural_parts": 99.0, "avionics": 9.0})
        with self.assertRaises(ValueError):
            cx.build(M.BANK, "bank", 1)

    def test_unit_cap_opens_a_second_assembly(self):
        self.cx.add("structural_parts", 2e5, "in")
        self.cx.add("avionics", 2e4, "in")
        self.factories(6000)
        self.cx.build(M.BANK, "bank", 10_500)
        self.assertEqual([a.units for a in self.cx.asms if a.task == "bank"], [10_000, 500])

    def test_build_cap_follows_the_law_and_is_shared_within_a_tick(self):
        self.cx.add("structural_parts", 500.0, "in")
        self.cx.add("avionics", 50.0, "in")
        for law, most in (("sum", 2), ("one_plus", 3), ("x1.5", 3), ("fixed3", 3)):
            self.cx.law, self.cx.used_builds = law, 0
            with self.assertRaisesRegex(ValueError, rf"> {most} builds/tick"):
                self.cx.build(M.BANK, "bank", most + 1)
            self.cx.build(M.BANK, "bank", most)
            with self.assertRaisesRegex(ValueError, rf"{most} used \+ 1 requested > {most} builds/tick"):
                self.cx.build(M.BANK, "bank", 1)
            self.cx.step()
            self.assertEqual(self.cx.build_cap(), most)

    def test_reserves_run_out(self):
        site = M.make_site("kamo", "high", reserves=100.0)
        rig = M.rig("miner", E=8, S=2, R=1)
        cx = M.Complex(site, {}, [(rig, "ore", 1)], {})
        for _ in range(20):
            cx.step()
        self.assertLessEqual(sum(cx.led["mined"].values()), 100.0 + 1e-9)


class Ships(unittest.TestCase):
    def test_every_ship_carries_36_t(self):
        site = M.make_site("ridge")
        for loads in (M.DEFAULT_LOADS, M.PLAIN_LOADS):
            for kits, cargo in M.fleet(site, loads):
                mass = sum(bp.mass * n for bp, _, n in kits) + sum(cargo.values())
                self.assertAlmostEqual(mass, M.SHIP_T, delta=0.2)

    def test_a_kit_that_does_not_fit_is_refused(self):
        with self.assertRaises(ValueError):
            M.ship("parts", [(M.rig("big", E=8, S=3, R=1), "ore", 2)])

    def test_scrap_waits_for_room_then_takes_what_fits(self):
        site = M.make_site("ridge")
        kit = M.small(site)["parts"]
        cx = M.Complex(site, {}, (), {})
        cx.land([(kit, "parts", 1)], {"avionics": 22.0})
        room = cx.cap() - 22.0
        self.assertLess(room, sum(M.SCRAP.values()))
        cx.scrap()
        self.assertEqual((cx.wrecks, cx.inv.get("metals", 0.0)), (1, 0.0))
        cx.tick += 3
        cx.scrap()
        self.assertEqual(cx.wrecks, 0)
        self.assertAlmostEqual(cx.used(), cx.cap())

    def test_ships_arrive_on_schedule(self):
        site = M.make_site("ridge")
        ships = M.fleet(site, M.DEFAULT_LOADS)
        for ticks, n in ((1, 1), (80, 1), (84, 2), (420, 6)):       # the second lands in the dark and is unpacked at sunrise
            cx = grown("ridge", ticks=ticks, scrap=False)
            self.assertAlmostEqual(cx.led["in"].get("avionics", 0.0), sum(c.get("avionics", 0.0) for _, c in ships[:n]))


class Physics(unittest.TestCase):
    def test_recipes_do_not_create_mass(self):
        for r in M.REC.values():
            if not r["requires_co2_atmosphere"]:
                self.assertLessEqual(sum(r["outputs"].values()), sum(r["inputs"].values()) + 1e-9, r["id"])

    def test_bus_temperature_solves_the_radiator_law(self):
        t = M.bus_temp(300.0, 365.0, 240.0)
        self.assertAlmostEqual(365.0 * (t ** 4 - 240.0 ** 4) / 9.190e9, 300.0, delta=0.5)

    def test_blueprints_fit_the_frame_and_balance(self):
        for place in ("moon", "kamo"):
            site = M.make_site(place)
            for task, bp in M.search(site)[1].items():
                self.assertLessEqual(bp.slots, 12)
                self.assertGreater(M.output(bp, task, site), 0)

    def test_simulated_growth_is_close_to_the_steady_solution(self):
        site = M.make_site("kamo", "medium")
        lam = M.growth(site, M.search(site)[1])[0]
        log = []
        grown(ticks=360, trace=(1, log), switch_units=10 ** 9, ships=M.fleet(site, ("half",)))
        seen = math.log(log[350][2] / log[270][2]) / 80
        self.assertTrue(0.6 * lam < seen <= 1.05 * lam, (seen, lam))

    def test_mass_driver_energy(self):
        _, e = M.driver(M.rig("c", MD=1, S=6, R=1, B=4), M.make_site())
        self.assertAlmostEqual(e, 0.5 * 1000 * 1703 ** 2 / (3.6e6 * 0.62), places=6)


class Program(unittest.TestCase):
    SRC = (ROOT / "flight_sw" / "miner_v2.py").read_text()
    ROLES = ("ore", "rare", "smelt", "refine", "thorium", "parts", "avionics", "throw", "bank", "auto")

    def test_lints_without_warnings(self):
        self.assertEqual(lint_vm.lint_source(self.SRC, "step_site"), ([], []))

    def test_survives_missing_sensors_and_stays_in_range(self):
        for role in self.ROLES:
            cmd = M.program(role)({}, {})
            self.assertTrue(0.0 <= cmd["duty_cycle"] <= 1.5)

    def test_latch_up_is_cleared_first(self):
        cmd = M.program("ore")({"sel_latched": True, "solar_gen_kw": 500.0}, {})
        self.assertTrue(cmd["avionics_power_cycle"])
        self.assertEqual(cmd["duty_cycle"], 0.0)

    def test_night_is_idle_and_cold_is_heated(self):
        cmd = M.program("smelt")({"solar_gen_kw": 0.0, "bus_temp_k": 240.0, "inv_regolith": 50.0, "storage_cap_t": 100.0}, {})
        self.assertEqual(cmd["duty_cycle"], 0.0)
        self.assertEqual(cmd["coolant_loop"], 0)
        self.assertGreater(cmd["heater_kw"], 0.0)

    def test_does_not_evade_without_debris(self):
        self.assertNotIn("evade_conjunction", M.program("ore")({"collision_risk_pct": 9.0, "orbital_debris_t": 0.0}, {}))

    def test_operation_budget(self):
        """No tick costs more than the longest one the stand has run: out of operations, the computer holds full power."""
        rng = random.Random(1)
        stocks = ("regolith", "rare_earths", "metals", "silicon", "lox", "refined_rare", "structural_parts", "avionics")
        for role in self.ROLES[:-1]:                             # "auto" is a few operations longer and is not uploaded
            count = [0]
            step = M.load(self.SRC.replace('return "auto"', f'return "{role}"', 1), role, count)["step_site"]
            for _ in range(200):
                t = {"solar_gen_kw": 400.0, "full_duty_draw_kw": 380.0, "battery_kwh": 800.0, "battery_cap_kwh": 850.0, "storage_cap_t": 62.0,
                     "heat_gen_kw": 300.0, "heat_reject_kw": 290.0, "bus_temp_k": rng.choice((240.0, 290.0, 339.0)), "health": 0.5,
                     "auger_glaze_mm": 1.0, "solar_dust_coat": 0.1, "stack_fouling": 0.1, "edac_seu_count": 1, "loop_a_kpa": 140.0,
                     "loop_b_kpa": 140.0, "orbital_debris_t": 1.0, "collision_risk_pct": 2.0}
                t.update({"inv_" + c: rng.choice((0.0, 0.01, 0.5, 3.0, 9.0, 20.0)) for c in stocks})
                count[0] = 0
                step(t, {"r": rng.choice((None, "fabricate_parts", "smelt_regolith")), "n": rng.choice((0, 99)), "u": 1.0, "h": 1.0, "t": 250.0})
                self.assertLessEqual(count[0], M.MOST_OPS, role)


if __name__ == "__main__":
    unittest.main()
