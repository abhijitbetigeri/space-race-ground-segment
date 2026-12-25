"""Heat, retained health and launch windows of the bodies for the next mines.
    .venv/bin/python -m pytest tests/test_prospect.py -q
"""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from company import designs as D, fuel, routes  # noqa: E402
from tools import prospect as T  # noqa: E402

FOUND = T.scanned()
HOT, COOL = FOUND["ast_s_0026"]["orbital_elements"], FOUND["ast_s_0034"]["orbital_elements"]


def flight(depart=1000, land=1300, share=0.5, hull=0.9):
    return {"depart": depart, "land": land, "share": share, "hull": hull}


class Heat(unittest.TestCase):
    def test_surroundings_follow_the_fourth_root_of_the_flux(self):
        self.assertAlmostEqual(T.surroundings(1.0), 312.3)
        self.assertAlmostEqual(T.surroundings(0.5), 312.3 * 4 ** 0.25)

    def test_the_orbit_gives_the_temperatures_that_were_read(self):
        self.assertAlmostEqual(T.temperature(HOT, 145_919), 390, delta=2)
        self.assertAlmostEqual(T.temperature(FOUND["ast_c_0167"]["orbital_elements"], 145_277), 305, delta=2)

    def test_the_orbit_agrees_with_the_position_in_the_scan(self):
        for name, b in FOUND.items():
            self.assertAlmostEqual(T.distance(b["orbital_elements"], 143_726), b["state_vector"]["helio_r_au"], delta=0.01, msg=name)

    def test_hot_passes_come_once_an_orbit(self):
        got = T.passes(HOT, 150_700, 161_280)
        self.assertEqual(len(got), 12)
        for a, b in zip(got, got[1:]):
            self.assertAlmostEqual(b[0] - a[0], HOT["period_hours"] / 8.64, delta=6)
        self.assertTrue(all(385 < k < 395 for _, _, k in got))
        self.assertEqual(T.passes(COOL, 150_700, 161_280), [])


class Health(unittest.TestCase):
    def test_wear_goes_through_what_was_measured_and_never_falls_with_heat(self):
        for kelvin, loss in T.WEAR:
            self.assertAlmostEqual(T.wear(kelvin), loss, places=9)
        for hard in (False, True):
            rows = [T.wear(k, hard) for k in range(200, 420)]
            self.assertEqual(rows, sorted(rows))
        self.assertEqual(T.wear(395.1), 0.28)
        self.assertLess(T.wear(395.0), 0.01)

    def test_the_worse_law_is_worse(self):
        for k in range(200, 420, 5):
            self.assertGreaterEqual(T.wear(k, True), T.wear(k))

    def test_law_repeats_the_three_whole_passes_of_our_mine(self):
        for a, b, lost in ((147_513, 147_893, 0.143), (148_397, 148_771, 0.145), (149_286, 149_725, 0.146)):
            self.assertAlmostEqual(1 - T.retained(HOT, a, b, True), lost, delta=0.01)
            self.assertAlmostEqual(1 - T.retained(HOT, a, b), lost, delta=0.02)

    def test_retained_health(self):
        self.assertEqual(T.retained(COOL, 1000, 1000), 1.0)
        self.assertAlmostEqual(T.retained(COOL, 150_000, 151_000, start=0.5), T.retained(COOL, 150_000, 151_000) - 0.5)
        self.assertGreater(T.retained(COOL, 156_184, T.END, True), 0.85)
        self.assertEqual(T.retained(HOT, 150_700, T.END), 0.0)
        self.assertEqual(T.retained(FOUND["ast_m_0055"]["orbital_elements"], 150_700, T.END), 0.0)      # it passes the limit of 395 K

    def test_a_machine_built_later_has_worn_less(self):
        early, late = ((0, 0.0), (10, 1.0)), ((2000, 0.0), (2010, 1.0))
        self.assertLess(T.held(HOT, 150_700, 153_700, early)[0], T.held(HOT, 150_700, 153_700, late)[0])

    def test_what_is_not_built_by_the_end_does_not_count(self):
        self.assertEqual(T.held(COOL, 150_000, 150_400, T.EARLY), (0.0, 0.0))
        self.assertAlmostEqual(T.held(COOL, 150_000, 150_590, T.EARLY)[1], 0.5, delta=0.06)


class Flights(unittest.TestCase):
    def test_fuel_is_the_rule_of_the_service_with_other_weights(self):
        reserve = T.LAND_T * math.exp(T.LEAK * 300)
        want = fuel.departure_fuel(T.PAYLOAD_T, True, 5.0, reserve / (D.STAGE_DRY_T + T.PAYLOAD_T))
        self.assertAlmostEqual(T.fuel(5.0, 300, dry=D.STAGE_DRY_T), want, places=6)
        self.assertLess(T.fuel(5.0, 300), want)

    def test_hull_as_our_two_ships_had_it(self):
        self.assertAlmostEqual(T.hull(275 - T.UNPACK), 31.1 / 36.3, delta=0.01)
        self.assertAlmostEqual(T.hull(297 - T.UNPACK), 31.2 / 36.3, delta=0.01)

    def test_what_is_dropped(self):
        self.assertIsNone(T.keep(flight(share=0.95, hull=0.82)))
        self.assertEqual(T.keep(flight(share=0.951)), "fuel")
        self.assertEqual(T.keep(flight(hull=0.819)), "hull")

    def test_windows(self):
        got = T.windows([flight(1000), flight(1010, 1290, 0.6), flight(1020, share=0.96), flight(1030, share=0.7), flight(1040, hull=0.5)])
        self.assertEqual([(w["opens"], w["closes"]) for w in got], [(1000, 1010), (1030, 1030)])
        self.assertEqual((got[0]["best"]["depart"], got[0]["soonest"]["depart"]), (1000, 1010))
        self.assertEqual((got[0]["decide"], got[0]["decide_last"]), (800, 810))
        self.assertEqual(T.windows([flight(share=0.99)]), [])

    def test_every_window_of_a_real_body_keeps_the_limits(self):
        rows = T.windows(T.options(T.nodes(FOUND), "ast_s_0034", 155_400, 156_400))
        self.assertEqual(len(rows), 1)
        for f in (rows[0]["best"], rows[0]["soonest"]):
            self.assertLessEqual(f["share"], T.TANK_MOST)
            self.assertGreaterEqual(f["hull"], T.HULL_LEAST)
            self.assertLessEqual(f["dv"], routes.DV_MOST)

    def test_bodies_we_dug_out_are_not_offered(self):
        rows, dropped = T.queue(FOUND, names=["ast_c_0167", "ast_s_0026"])
        self.assertEqual((rows, len(dropped)), ([], 2))


if __name__ == "__main__":
    unittest.main()
