"""The ore balance of tools/value_lp.py: recipes, whole designs, and the figures of the two earlier studies."""
import math
import unittest

from company import mine
from tools import value_lp as v

S, M, C = "ast_s_0026", "ast_m_0119", "ast_c_0225"
STANDARD = ("smelt_regolith", "refine_rare_earths", "fabricate_parts", "fabricate_avionics")


def dry(body):
    return {k: q for k, q in v.ores_of(body).items() if k != "water_ice"}


def balance(case, ores, designs, recipes, s):
    """Nothing is used that was not dug or made."""
    net = {}
    for (kind, x), q in s["x"].items():
        if kind == "dig":
            case.assertLessEqual(q, ores[x] * (1 + 1e-9))
            net[x] = net.get(x, 0.0) + q
        elif kind == "run":
            for c, t in v.REC[x]["outputs"].items():
                net[c] = net.get(c, 0.0) + t * q
            for c, t in v.REC[x]["inputs"].items():
                net[c] = net.get(c, 0.0) - t * q
        elif kind == "build":
            for c, t in v.bom(designs[x]).items():
                net[c] = net.get(c, 0.0) - t * q
    case.assertGreaterEqual(min(net.values()), -1.0)         # tonnes, of millions


class Recipes(unittest.TestCase):
    def test_no_recipe_makes_mass(self):
        for r, x in v.REC.items():
            made, used = sum(x["outputs"].values()), sum(x["inputs"].values())
            if not x["requires_co2_atmosphere"]:            # these two also take in the air
                self.assertLessEqual(made, used + 1e-9, r)

    def test_each_ground_recipe_balances_in_the_program(self):
        for r in v.METALLIC:
            x = v.REC[r]
            s = v.solve({c: 1000 * t for c, t in x["inputs"].items()}, {}, (r,), stock={c: 1.0 for c in x["outputs"]})
            self.assertAlmostEqual(s["x"][("run", r)], 1000.0, places=4)
            for c, t in x["outputs"].items():
                self.assertAlmostEqual(s["x"][("keep", c)], 1000 * t, places=4)

    def test_what_cannot_run_on_the_ground_is_left_out(self):
        self.assertEqual(set(v.REC) - set(v.METALLIC), {"fabricate_zero_g_semiconductors", "zblan_optical_fiber", "zero_g_biopharma",
                                                        "sabatier_methalox", "fischer_tropsch_rp1"})
        self.assertNotIn("carbonyl_pgm_refining", v.GROUND)
        self.assertNotIn("carbonyl_pgm_refining", v.recipes_of(C))


class Bodies(unittest.TestCase):
    def test_reproduces_the_rivals_study(self):
        """$4,032 (S) and $5,291 (M) are for mn_bank_v3 and count every tonne of the body, dug or not."""
        for body, known in ((S, 4032), (M, 5291)):
            ores = {k: q for k, q in dry(body).items() if k != "thorium_isotopes"}
            s = v.solve(ores, {"v3": v.V3}, v.OLD)
            self.assertAlmostEqual(s["value"] / sum(ores.values()), known, delta=3)
            self.assertGreater(s["value"] / s["dug"], 1.35 * known)     # per tonne really dug it is far more

    def test_reproduces_the_scoring_study(self):
        self.assertAlmostEqual(v.solve(dry(S), {"b": v.BANK}, v.OLD)["value"] / 1e9, 29.1, delta=0.1)
        self.assertAlmostEqual(v.solve(dry(S), {"b": v.BANK}, STANDARD)["value"] / 1e9, 23.6, delta=0.1)
        self.assertAlmostEqual(v.solve(dry(M), {"b": v.BANK}, v.OLD)["value"] / 1e9, 15.6, delta=0.1)

    def test_a_solution_balances(self):
        for body in (S, M, C):
            s = v.solve(dry(body), {"b": v.BANK}, v.recipes_of(body))
            balance(self, dry(body), {"b": v.BANK}, v.recipes_of(body), s)

    def test_silicon_is_not_dug_for_banks_on_an_s_body(self):
        self.assertNotIn(("dig", "silicon"), v.solve(dry(S), {"b": v.BANK}, v.OLD)["x"])

    def test_the_first_tonnes_are_the_best(self):
        worth = [v.solve(dry(S), {"b": v.BANK}, v.OLD, dug=q)["value"] / q for q in (1e6, 2e6, 3e6, 4e6)]
        self.assertEqual(worth, sorted(worth, reverse=True))


class Designs(unittest.TestCase):
    def test_no_static_design_beats_the_solar_bank(self):
        for body in (S, M):
            s = v.best(dry(body), flux=v.sun(body), recipes=v.recipes_of(body))
            balance(self, dry(body), s["designs"], v.recipes_of(body), s)
            self.assertAlmostEqual(s["value"] / v.solve(dry(body), {"b": v.BANK}, v.recipes_of(body))["value"], 1.0, places=3)

    def test_the_search_finds_what_trying_each_design_finds(self):
        ores = {k: math.inf for k in dry(S)}
        s = v.best(ores, dug=1e6, recipes=v.OLD)
        few = [d for _, d, _, _ in v.pool("frame_static", 0.70, 260.0, True)][::997]
        self.assertGreaterEqual(s["value"] * (1 + 1e-9), max(v.solve(ores, {"d": d}, v.OLD, dug=1e6)["value"] for d in few))

    def test_the_rest_check(self):
        self.assertTrue(v.feasible(v.BANK) and v.feasible(v.SUN) and v.feasible(v.V3) and v.feasible(v.DRIVER))
        self.assertFalse(v.feasible({"frame_static": 1, "solar_array": 12}))             # no pump: too hot if idle arrays warm the bus
        self.assertFalse(v.feasible({"frame_static": 1, "solar_array": 13}, strict="off"))
        self.assertFalse(v.feasible({"frame_static": 1, "mass_driver": 11, "solar_array": 1}))

    def test_the_designs_are_the_ones_the_mine_has(self):
        for name, d in (("mn_bank_v1", v.BANK), ("mn_bank_sun_v1", v.SUN), ("mn_bank_v3", v.V3), ("mn_factory_v3", v.DESIGN["factory"]),
                        ("mn_refinery_v3", v.DESIGN["refinery"]), ("mn_miner_v3", v.DESIGN["miner"])):
            b = mine.BLUEPRINTS[name]
            self.assertEqual(sorted(b["modules"]), sorted(m for m, n in d.items() if m != "frame_static" for _ in range(n)))
            for c, q in b["bom"].items():
                self.assertAlmostEqual(v.bom(d)[c], q, places=3)

    def test_the_night_gate_takes_the_sun_bank_and_not_the_bare_one(self):
        self.assertTrue(mine.night_ok("mn_bank_sun_v1", 0))
        self.assertFalse(mine.night_ok("mn_bank_v1", 0))


class Measured(unittest.TestCase):
    def test_waves(self):
        rows = [[t, {"co": {"physical": p, "belt": b}}] for t, p, b in ((0, 0, 0), (25, 0, 0), (50, 3e7, 5e3), (75, 7e7, 1e4), (100, 7e7, 1e4))]
        self.assertEqual(v.waves(rows, "co"), [(25, 75, 1e4, 7e7)])

    def test_least_squares(self):
        got = v.least_squares([(1.0, 2.0), (3.0, 1.0), (2.0, 5.0)], [8.0, 9.0, 19.0])
        self.assertAlmostEqual(got[0], 2.0)
        self.assertAlmostEqual(got[1], 3.0)


if __name__ == "__main__":
    unittest.main()
