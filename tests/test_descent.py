"""The Moon landing program and its twin. No network: the stand results are copied from data/stand_runs.jsonl.

    .venv/bin/python -m unittest tests.test_descent -v
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import descent  # noqa: E402
import lint_vm  # noqa: E402
import twin  # noqa: E402

SCRIPT = ROOT / "flight_sw" / "descent_v1.py"

# payload t, fuel t, slope deg -> touchdown m/s, delta-v m/s, fuel left t, flight time s, from unseeded stand runs
STAND = [
    ((0.0, 12.0, 3.8), (3.3159, 1740.478, 4.8880, 1720.5)),
    ((5.0, 12.0, 10.4), (3.3159, 1740.478, 3.2957, 1720.5)),
    ((15.0, 12.12, 8.8), (1.1807, 1744.238, 0.1689, 1721.5)),
    ((30.0, 19.56, 10.4), (0.8269, 1746.217, 0.2542, 1722.5)),
    ((50.0, 29.184, 10.4), (0.7602, 1744.659, 0.2094, 1721.5)),
    ((80.0, 43.92, 10.4), (1.6124, 1745.394, 0.3130, 1725.0)),
    ((94.2, 50.88, 3.8), (1.6124, 1746.099, 0.3461, 1728.0)),
]


class DescentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.step = staticmethod(twin.load_script(str(SCRIPT), strict=True))

    def fly(self, **kw):
        return descent.fly(self.step, descent.Case(**kw))

    def test_lint(self):
        self.assertEqual(lint_vm.lint_source(SCRIPT.read_text(), "step"), ([], []))

    def test_twin_repeats_the_stand(self):
        for (payload, fuel, slope), (td, dv, left, t) in STAND:
            with self.subTest(payload=payload):
                r = self.fly(payload_t=payload, fuel_t=fuel, slope_deg=slope)
                self.assertTrue(r["ok"], r["why"])
                self.assertAlmostEqual(r["touchdown"], td, places=2)
                self.assertAlmostEqual(r["dv"], dv, places=1)
                self.assertAlmostEqual(r["fuel_left_t"], left, places=3)
                self.assertEqual(r["t"], t)

    def test_diverts_only_from_steep_ground(self):
        flat, steep = self.fly(payload_t=30.0, fuel_t=21.0, slope_deg=26.0), self.fly(payload_t=30.0, fuel_t=21.0, slope_deg=40.0)
        self.assertEqual(flat["divert_t"], 0.0)
        self.assertTrue(steep["ok"], steep["why"])
        self.assertLessEqual(steep["slope"], 27.0)
        self.assertLess(steep["divert_t"], 1.0)

    def test_too_little_fuel_is_a_crash(self):
        r = self.fly(payload_t=30.0, fuel_t=18.0)
        self.assertFalse(r["ok"])
        self.assertIn("out of fuel", r["why"])

    def test_small_sweep(self):
        for seed in range(60):
            c = descent.shaken(seed)
            r = descent.fly(self.step, c)
            self.assertTrue(r["ok"], (seed, r["why"], c))
            self.assertLess(r["t"], 2000.0)


if __name__ == "__main__":
    unittest.main()
