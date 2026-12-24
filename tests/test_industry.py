"""No company client or network fixtures required."""
import math
import unittest
from unittest.mock import patch

from tools import industry as sim


class Industry(unittest.TestCase):
    def case(self, **args):
        with patch("socket.socket.connect", side_effect=AssertionError("network access")):
            return sim.simulate(sim.Scenario(**args))

    def test_copy_consumes_exact_bom(self):
        r = self.case(max_units=2)
        self.assertEqual(r["units"], 2)
        self.assertGreaterEqual(r["first_copy_tick"] - r["transfer"]["arrive_tick"],
                                r["rules"]["limits"]["trial_ticks"])
        for material, t in r["seed"]["bom_t"].items():
            self.assertAlmostEqual(r["ledger_t"]["built"][material], t)
        for ore, t in r["seed"]["ore_t"].items():
            self.assertAlmostEqual(r["ledger_t"]["mined"][ore], t)
        self.assertEqual(r["local_build_cash_usd"], 0)
        self.assertGreater(r["energy_kwh"]["used"], 0)
        self.assertLess(r["mass_error_t"], 1e-7)

    def test_drill_digs_the_measured_share(self):
        r = self.case(max_units=2, rare_grade=.02)
        for ore, grade in (("regolith", .91), ("rare_earths", .02)):
            ticks = r["seed"]["ore_t"][ore] / (2.4 * .71 * grade)
            self.assertGreaterEqual(r["work_ticks"]["extract"], ticks)
        self.assertLess(r["first_copy_tick"], self.slower(.5))

    def slower(self, share):
        with patch.object(sim.mine, "DUG", share):
            return self.case(max_units=2)["first_copy_tick"]

    def test_a_static_unit_scores_what_the_orbital_trial_scored(self):
        self.assertAlmostEqual(sim.CREDIT * 126000, 110884, delta=5)
        r, low = self.case(max_units=2), self.case(max_units=2, credit=.79)
        self.assertAlmostEqual(r["seed"]["local_appraisal_usd"]["import_cost"], .88 * 230000)
        self.assertAlmostEqual(r["nev_delta_usd"]["import_cost"] - low["nev_delta_usd"]["import_cost"], .09 * 2 * 230000)

    def test_refining_offsets_smelt_and_inventory_offsets_production(self):
        bp = sim.blueprint("solar")
        self.assertEqual(sim.requirements(bp.bom, bp.bom), ({}, {}))
        ore, batches = sim.requirements(bp.bom, {})
        self.assertAlmostEqual(ore["regolith"], 53.41672727)
        self.assertAlmostEqual(batches["fabricate_parts"] * 1.25, 16.1)
        nuclear = sim.blueprint("nuclear")
        self.assertAlmostEqual(sim.requirements(nuclear.bom, {})[1]["enrich_thorium_fuel"] * .35, 1.8)

    def test_no_build_before_delivery_or_when_overweight(self):
        for kwargs in [dict(horizon=100), dict(support_t=10), dict(stage="hydrolox")]:
            r = self.case(**kwargs)
            self.assertTrue(r["blocked"])
            self.assertEqual(r["units"], 0)
            self.assertIsNone(r["first_copy_tick"])

    def test_existing_reservations_and_floor(self):
        r = self.case(reserved=35000000)
        self.assertFalse(r["rules"]["reserve"]["allow"])
        self.assertEqual(r["units"], 0)

    def test_denied_expansion(self):
        with patch.object(sim.bridge, "launch_decision", side_effect=[
                dict(allow=True), dict(allow=False, reason="trial")]):
            r = self.case()
        self.assertEqual(r["stop"], "expansion: trial")
        self.assertEqual(r["units"], 1)

    def test_resource_limits(self):
        for kwargs, reason in [(dict(rare_grade=0), "missing rare_earths"),
                               (dict(flux_scale=0), "insufficient power"),
                               (dict(reserves_t=10), "deposit exhausted")]:
            r = self.case(**kwargs)
            self.assertEqual(r["stop"], reason)
            self.assertEqual(r["units"], 1)
            self.assertLessEqual(sum(r["ledger_t"]["mined"].values()), 10 + 1e-9)

    def test_material_and_energy_balance_at_scale(self):
        r = self.case(builds_per_tick=10000, horizon=7500)
        self.assertEqual(r["units"], 10000)
        self.assertLess(r["mass_error_t"], 1e-6)
        self.assertLess(abs(r["energy_error_kwh"]), 1e-9 * r["energy_kwh"]["gen"])
        self.assertIsNone(r["break_even_tick"]["zero"])
        self.assertLess(r["break_even_tick"]["import_cost"], r["break_even_tick"]["materials"])
        self.assertAlmostEqual(r["ledger_t"]["built"]["avionics"], 9999 * 2.64)

    def test_slow_growth_requires_repairs(self):
        r = self.case(rare_grade=.004)
        self.assertGreater(r["ledger_t"]["repaired"]["structural_parts"], 0)
        self.assertLess(r["mass_error_t"], 1e-6)
        self.assertEqual(r["stop"], "horizon")

    def test_costs_stop_at_cap(self):
        r = self.case(max_units=2, overhead_usd_tick=100)
        q = r["quote_usd"]
        self.assertEqual(r["commitment_usd"], math.ceil(sum(q.values())))
        elapsed = r["tick"] - r["transfer"]["arrive_tick"]
        self.assertAlmostEqual(r["modeled_cost_usd"], sum(q.values()) - q["operations"] + 100 * elapsed)

    def test_invalid_inputs(self):
        for args in [dict(reg_grade=2), dict(cash=-1), dict(hours=float("nan")),
                     dict(max_units=10001), dict(dest="leo_return")]:
            with self.assertRaises(ValueError):
                self.case(**args)

    def test_build_limit_and_mid_batch_cutoff(self):
        r = self.case()
        self.assertEqual(r["units"] - 1, r["work_ticks"]["construction"])
        self.assertAlmostEqual(r["ledger_t"]["built"]["structural_parts"], (r["units"] - 1) * 16.1)
        self.assertLess(r["units"], self.case(builds_per_tick=3)["units"])
        self.assertLess(r["mass_error_t"], 1e-6)
        self.assertEqual(r["tick"], r["scenario"]["start"] + r["scenario"]["horizon"])
        self.assertEqual(self.case(builds_per_tick=0)["units"], 1)

    def test_production_scaling_only_affects_multiple_units(self):
        fixed, limited, linear = [self.case(production_exponent=x) for x in (0, .5, 1)]
        self.assertEqual(fixed["first_copy_tick"], linear["first_copy_tick"])
        self.assertLess(fixed["units"], limited["units"])
        self.assertLess(limited["units"], linear["units"])
        for args in [dict(production_exponent=1.5), dict(builds_per_tick=-1), dict(builds_per_tick=.5)]:
            with self.assertRaises(ValueError):
                self.case(**args)

    def test_assays_filter_destination_and_direct_measurements(self):
        import sqlite3
        import tempfile
        from pathlib import Path
        from tools.validate_industry import assay_summary

        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / "archive.db"
            with sqlite3.connect(p) as db:
                db.executescript("""
                    CREATE TABLE assays(tick, node_id, direct_survey, deposits_json);
                    CREATE TABLE geoscan_cells(body_id);
                    INSERT INTO assays VALUES
                    (1,'moon',1,'{"rare_earths":0.5}'),
                    (2,'belt_vesta',1,'{"rare_earths":0}'),
                    (3,'belt_vesta',0,'{"rare_earths":0.9}');
                """)
            before = p.read_bytes()
            self.assertEqual(assay_summary(p, "belt_vesta")["latest_direct_by_ore"],
                             {"rare_earths": {"grade": 0, "tick": 2}})
            self.assertEqual(assay_summary(p, "belt_ceres")["latest_direct_by_ore"], {})
            self.assertEqual(before, p.read_bytes())
