"""Fast sanity tests for the flight twin. Run:
    .venv/bin/python -m unittest tests/test_twin.py -v
"""
import math
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import lint_vm  # noqa: E402
import twin  # noqa: E402

SCRIPT = ROOT / "flight_sw" / "ascent_v1.py"


def _tmp_script(src):
    f = tempfile.NamedTemporaryFile("w", suffix=".py", delete=False)
    f.write(src)
    f.close()
    return f.name


class LintTests(unittest.TestCase):
    def test_flight_script_passes(self):
        errs, warns = lint_vm.lint_source(SCRIPT.read_text(), "step")
        self.assertEqual(errs, [])
        self.assertEqual(warns, [])

    def test_forbidden_constructs(self):
        bad = [
            "def step(telem, mem):\n    if mem is None:\n        return {}\n    return {}\n",
            "def step(telem, mem):\n    try:\n        x = 1\n    except Exception:\n        x = 2\n    return {}\n",
            "def step(telem, mem):\n    f = lambda x: x\n    return {}\n",
            "from math import sqrt\ndef step(telem, mem):\n    return {}\n",
            "import os\ndef step(telem, mem):\n    return {}\n",
            "def step(telem, mem):\n    x = 5\n    x //= 2\n    return {}\n",
            "def step(telem, mem):\n    x = 5\n    x **= 2\n    return {}\n",
            "def step(telem, mem):\n    global z\n    return {}\n",
            "def step(telem, mem):\n    assert True\n    return {}\n",
            "def step(telem, mem):\n    del mem['a']\n    return {}\n",
            "class A:\n    pass\ndef step(telem, mem):\n    return {}\n",
            "def step(telem, mem):\n    with open('x') as f:\n        pass\n    return {}\n",
            "def other(telem, mem):\n    return {}\n",
            "def step(telem, mem):\n    return {'x': print(1)}\n",
            "def step(telem, mem):\n    return {}\n" + "#" * 25000,
        ]
        for src in bad:
            self.assertTrue(lint_vm.lint_source(src, "step")[0], src[:60])

    def test_twin_refuses_bad_script(self):
        path = _tmp_script("def step(telem, mem):\n    try:\n        x = 1\n    except Exception:\n        x = 2\n    return {}\n")
        with self.assertRaises(ValueError):
            twin.load_script(path)


class PhysicsTests(unittest.TestCase):
    def test_vehicle_matches_server_snapshot(self):
        v = twin.Vehicle()
        self.assertAlmostEqual(v.stages[0].dry_mass_t(), 31.6272, places=3)
        self.assertAlmostEqual(v.stages[1].dry_mass_t(), 9.9887, places=3)
        self.assertAlmostEqual(v.stages[0].isp_vac(), 356.558, places=2)
        self.assertAlmostEqual(v.stages[1].isp_vac(), 463.791, places=2)
        tw = twin.Twin(v)
        total_dry = sum(tw.dry_kg) / 1000.0 + v.fairing_mass_t + v.bus_mass_t
        self.assertAlmostEqual(total_dry, 47.4433, places=3)
        self.assertAlmostEqual(tw.mass_kg() / 1000.0, 47.4433 + 520.0, places=3)

    def test_atmosphere_and_rotation(self):
        tw = twin.Twin(site=twin.Site(elevation_m=0.0))
        rho, p, a = tw.atmosphere(0.0)
        self.assertAlmostEqual(rho, 1.225, places=6)
        self.assertAlmostEqual(p, 101325.0, places=3)
        self.assertAlmostEqual(a, math.sqrt(401.8 * 288.0), places=6)
        self.assertEqual(tw.atmosphere(110_000.0)[0], 0.0)
        self.assertGreater(tw.atmosphere(109_000.0)[0], 0.0)
        # elevation shifts the atmosphere: 8 m pad is slightly thinner
        self.assertLess(twin.Twin().atmosphere(0.0)[0], 1.225)
        self.assertAlmostEqual(twin.Twin().v_rot, 465.1 * math.cos(math.radians(2.996)), places=6)

    def test_sea_level_thrust_and_wind(self):
        tw = twin.Twin(site=twin.Site(elevation_m=0.0))
        f, isp = tw.engine(101325.0)
        eta = 1.0 - (0.045 + 0.0072 * 16.0)
        self.assertAlmostEqual(f, 9 * 890e3 * eta, places=3)
        self.assertAlmostEqual(isp, 356.558 * eta, places=2)
        self.assertEqual(tw.wind(11_500.0), 0.0)                 # unseeded, no live wind
        tw2 = twin.Twin(cfg=twin.RunCfg(live_wind_ms=20.0), site=twin.Site(elevation_m=0.0))
        self.assertAlmostEqual(tw2.wind(11_500.0), 20.0, places=6)
        tw3 = twin.Twin(cfg=twin.RunCfg(live_wind_ms=20.0, wind_disp=-1.0), site=twin.Site(elevation_m=0.0))
        self.assertAlmostEqual(tw3.wind(11_500.0), -20.0 * 0.9, places=6)

    def test_circular_orbit_is_conserved(self):
        tw = twin.Twin()
        b = tw.body
        tw.stage_idx = 1
        tw.r = b.radius_m + 220_000.0
        tw.vr = 0.0
        tw.vt = math.sqrt(b.mu / tw.r)
        r0 = tw.r
        ctl = {"throttle": 0.0, "pitch_rad": 0.0, "engines_frac": 1.0}
        for _ in range(2000):
            tw._rk4(ctl)
        self.assertLess(abs(tw.r - r0), 1.0)
        apo, peri, ecc, _ = twin.apsides(b, tw.r, tw.vr, tw.vt)
        self.assertAlmostEqual(apo, 220_000.0, delta=5.0)
        self.assertAlmostEqual(peri, 220_000.0, delta=5.0)
        self.assertLess(ecc, 1e-6)

    def test_vacuum_mass_flow(self):
        # Stage 2 at full throttle in vacuum: mdot = F / (Isp * g0)
        tw = twin.Twin()
        tw.stage_idx = 1
        tw.fairing_attached = False
        tw.r = tw.body.radius_m + 300_000.0
        tw.vt = math.sqrt(tw.body.mu / tw.r)
        m0 = tw.mass_kg()
        ctl = {"throttle": 1.0, "pitch_rad": 0.0, "engines_frac": 1.0}
        for _ in range(100):
            tw._rk4(ctl)
        m1 = tw.mass_kg()
        burned = m0 - m1
        self.assertAlmostEqual(burned, 1160e3 / (463.791 * 9.80665) * 50.0, delta=1.0)


class FlightTests(unittest.TestCase):
    def test_nominal_reaches_orbit(self):
        res = twin.run_flight(SCRIPT)
        self.assertEqual(res["outcome"], "success", res["reason"])
        self.assertGreaterEqual(res["periapsis_km"], 180.0)
        self.assertLess(res["ecc"], 0.02)
        self.assertLess(res["peak_q_pa"], 0.8 * 54_000.0)
        self.assertLess(res["peak_g"], 8.0)
        self.assertFalse(res["fairing_attached"])
        self.assertEqual(res["stage_idx"], 1)

    def test_heavy_seeded_windy_without_auto_seco(self):
        cfg = twin.RunCfg(seed=11, live_wind_ms=25.0, target_alt_m=400_000.0, auto_seco=False,
                          omit_telem=("body_mu_m3_s2", "apoapsis_m", "periapsis_m"))
        res = twin.run_flight(SCRIPT, twin.Vehicle(payload_t=10.0), cfg=cfg)
        self.assertEqual(res["outcome"], "success", res["reason"])
        self.assertEqual(res["reason"], "script SECO")
        self.assertGreaterEqual(res["periapsis_km"], 180.0)

    def test_no_stage_sep_never_reaches_orbit(self):
        path = _tmp_script("def step(telem, mem):\n    return {'throttle': 1.0, 'pitch_deg': 90.0}\n")
        res = twin.run_flight(path, cfg=twin.RunCfg(t_max_s=900.0))
        self.assertNotEqual(res["outcome"], "success")
        self.assertEqual(res["stage_idx"], 0)
        self.assertEqual(res["prop_left_t"][0], 0.0)
        self.assertEqual(res["prop_left_t"][1], 110.0)

    def test_early_fairing_jettison_is_a_rud(self):
        path = _tmp_script(
            "def step(telem, mem):\n"
            "    return {'throttle': 1.0, 'pitch_deg': 90.0, 'fairing_jettison': telem['alt_m'] > 3000.0}\n")
        res = twin.run_flight(path)
        self.assertEqual(res["outcome"], "rud_max_q", res["reason"])


if __name__ == "__main__":
    unittest.main()
