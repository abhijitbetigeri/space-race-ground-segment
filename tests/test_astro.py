"""Tests for the route planner. Run:
    .venv/bin/python -m unittest tests/test_astro.py -v

The saved catalogs carry the server's own state vectors, so the ephemeris is
checked against the server without any request.
"""
import contextlib
import io
import json
import math
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "company"))
import astro as A  # noqa: E402

CATALOGS = [json.loads((ROOT / "tests/fixtures" / d).read_text()) for d in ("early-nodes.json", "industry-catalog.json")]
CAT = CATALOGS[1]
SUN, EARTH = A.MU["sun"], A.MU["earth"]


def dist(a, b):
    return A._norm(A._sub(a, b))


def energy(r, v, mu):
    return A._dot(v, v) / 2 - mu / A._norm(r)


def integrate(r, v, mu, t_end, tol=1e-12):
    """Adaptive Dormand-Prince 5(4) on r'' = -mu r / |r|^3. Shares no code with the solver."""
    C = [[], [1 / 5], [3 / 40, 9 / 40], [44 / 45, -56 / 15, 32 / 9],
         [19372 / 6561, -25360 / 2187, 64448 / 6561, -212 / 729],
         [9017 / 3168, -355 / 33, 46732 / 5247, 49 / 176, -5103 / 18656],
         [35 / 384, 0, 500 / 1113, 125 / 192, -2187 / 6784, 11 / 84]]
    E = [71 / 57600, 0, -71 / 16695, 71 / 1920, -17253 / 339200, 22 / 525, -1 / 40]
    L = math.hypot(*r)                       # work in units of the starting radius
    W = math.sqrt(mu / L)
    y, end, t = [x / L for x in r] + [x / W for x in v], t_end * W / L, 0.0

    def f(s):
        k = -1.0 / math.hypot(*s[:3]) ** 3
        return [s[3], s[4], s[5], k * s[0], k * s[1], k * s[2]]
    h, k0 = end * 1e-3, f(y)
    while end - t > 1e-14 * end:
        h = min(h, end - t)
        ks = [k0]
        for row in C[1:]:
            yn = [y[i] + h * sum(c * k[i] for c, k in zip(row, ks)) for i in range(6)]
            ks.append(f(yn))
        err = h * max(abs(sum(e * k[i] for e, k in zip(E, ks))) for i in range(6))
        if err <= tol:
            t, y, k0 = t + h, yn, ks[-1]
        h *= min(4.0, max(0.2, 0.9 * (tol / max(err, 1e-30)) ** 0.2))
    return [x * L for x in y[:3]], [x * W for x in y[3:]]


def random_problem(rng, mu_scale=1.0):
    """Endpoints with inner radius 1e4..1e9 km and up to 40 deg of tilt, tof 0.05..6 Hohmann times."""
    r = 10 ** rng.uniform(4, 9)

    def point(size):
        lon, lat = rng.uniform(0, math.tau), math.radians(rng.uniform(-20, 20))
        return (size * math.cos(lat) * math.cos(lon), size * math.cos(lat) * math.sin(lon), size * math.sin(lat))
    r1, r2 = point(r), point(r * 10 ** rng.uniform(-0.7, 0.7))
    mu = 10 ** rng.uniform(4, 11)
    th = math.pi * math.sqrt(((A._norm(r1) + A._norm(r2)) / 2) ** 3 / mu)
    return r1, r2, th * 10 ** rng.uniform(math.log10(0.05), math.log10(6)), mu


class Kepler(unittest.TestCase):
    def test_round_trip(self):
        rng = random.Random(1)
        for i in range(20000):
            e = rng.random() if i % 2 else 1 - 10 ** rng.uniform(-9, -1)
            M = rng.uniform(-math.pi, math.pi) * (1 if i % 3 else 1e-6)
            E = A.solve_kepler(M, e)
            self.assertLessEqual(abs(E - e * math.sin(E) - M), 2e-15 * max(1, abs(M)), (M, e))

    def test_many_revolutions(self):
        self.assertAlmostEqual(A.solve_kepler(1.0 + 1000 * math.tau, 0.3), A.solve_kepler(1.0, 0.3), places=11)

    def test_state_is_a_kepler_orbit(self):
        rng = random.Random(2)
        for _ in range(500):
            a, e, T = 10 ** rng.uniform(4, 9), rng.uniform(0, 0.95), rng.uniform(1, 1e5)
            mu = 4 * math.pi ** 2 * a ** 3 / (T * 3600) ** 2
            inc = rng.uniform(0, 180)
            el = A._el("sun", a, e, inc, rng.uniform(0, 360), rng.uniform(0, 360), rng.uniform(0, 360), T)
            r, v = A.kepler_state(el, rng.uniform(0, 1e6), mu)
            self.assertAlmostEqual(energy(r, v, mu) / (-mu / (2 * a)), 1, places=9)
            h = A._cross(r, v)
            self.assertAlmostEqual(A._norm(h) / math.sqrt(mu * a * (1 - e * e)), 1, places=9)
            self.assertAlmostEqual(h[2] / A._norm(h), math.cos(math.radians(inc)), places=9)

    def test_propagation_matches_integrator(self):
        T, a = 24.0, 42164.0
        mu = 4 * math.pi ** 2 * a ** 3 / (T * 3600) ** 2
        el = A._el("earth", a, 0.6, 30, 40, 50, 60, T)
        (r0, v0), (r1, v1) = A.kepler_state(el, 5.0, mu), A.kepler_state(el, 14.0, mu)
        r, v = integrate(r0, v0, mu, 9 * 3600)
        self.assertLess(dist(r, r1), 1e-4)
        self.assertLess(dist(v, v1), 1e-8)


class ServerEphemeris(unittest.TestCase):
    def test_every_orbital_node_matches_server_state_vectors(self):
        checked = 0
        for cat in CATALOGS:
            t = cat["tick"] * A.TICK_H
            for n in cat["nodes"]:
                if A._is_ground(n):
                    continue
                s = n["state_vector"]
                r, v = A.node_state(cat, n["id"], t)
                self.assertLess(dist(A.to_server_frame(r), s["pos_km"]), 1e-3, n["id"])
                # The server reports velocity relative to the parent for satellites.
                rel = A.rel_state(n, t)[1]
                self.assertLess(min(dist(A.to_server_frame(q), s["vel_kms"]) for q in (v, rel)), 1e-7, n["id"])
                checked += 1
        self.assertGreater(checked, 60)

    def test_planets_in_catalog_agree_with_builtin_elements(self):
        for body in ("mars", "venus"):
            el = A.get_node(CAT, body)["orbital_elements"]
            for k, x in A.BODIES[body].items():
                self.assertEqual(x, el[k], (body, k))


class Lambert(unittest.TestCase):
    def test_vallado_example(self):
        v1, v2 = A.lambert((15945.34, 0, 0), (12214.83899, 10249.46731, 0), 76 * 60, EARTH)
        for got, want in zip(v1 + v2, (2.058913, 2.915965, 0, -3.451565, 0.910315, 0)):
            self.assertAlmostEqual(got, want, places=5)

    def test_random_arcs_arrive_when_integrated(self):
        rng, kinds = random.Random(3), {"ellipse": 0, "hyperbola": 0, "short": 0, "long": 0}
        for _ in range(250):
            r1, r2, tof, mu = random_problem(rng)
            v1, v2 = A.lambert(r1, r2, tof, mu)
            r, v = integrate(r1, v1, mu, tof)
            speed = max(A._norm(v1), A._norm(v2))
            # A dive close to the centre amplifies rounding, so scale by periapsis.
            en, h = energy(r1, v1, mu), A._cross(r1, v1)
            ecc = math.sqrt(max(0.0, 1 + 2 * en * A._dot(h, h) / mu ** 2))
            peri = A._dot(h, h) / mu / (1 + ecc)
            tol = 1e-8 * max(1.0, (A._norm(r1) / peri) ** 1.5)
            self.assertLess(dist(r, r2) / A._norm(r2), tol)
            self.assertLess(dist(v, v2) / speed, tol)
            self.assertGreater(h[2], 0)
            kinds["ellipse" if en < 0 else "hyperbola"] += 1
            kinds["short" if A._cross(r1, r2)[2] > 0 else "long"] += 1
        self.assertGreater(min(kinds.values()), 20, kinds)

    def test_energy_and_angular_momentum_conserved(self):
        rng = random.Random(4)
        for _ in range(5000):
            r1, r2, tof, mu = random_problem(rng)
            v1, v2 = A.lambert(r1, r2, tof, mu)
            scale = A._dot(v1, v1) / 2 + mu / A._norm(r1) + A._dot(v2, v2) / 2 + mu / A._norm(r2)
            self.assertLess(abs(energy(r1, v1, mu) - energy(r2, v2, mu)) / scale, 1e-11)
            h1, h2 = A._cross(r1, v1), A._cross(r2, v2)
            hs = A._norm(r1) * A._norm(v1) + A._norm(r2) * A._norm(v2)
            self.assertLess(dist(h1, h2) / hs, 1e-11)

    def test_flight_time_equation_against_plain_bisection(self):
        rng = random.Random(5)
        for _ in range(1500):
            lam = rng.uniform(-0.999, 0.999)
            x = rng.choice((rng.uniform(-0.95, 1), rng.uniform(1, 5), 1 + rng.uniform(-0.03, 0.03)))
            self.assertAlmostEqual(A._bisect_x(A._tof_x(x, lam), lam) / x, 1, delta=2e-9 / abs(x))

    def test_parabola_is_smooth(self):
        r1, r2 = (1.0, 0, 0), (0, 1.0, 0)
        s, c = (2 + math.sqrt(2)) / 2, math.sqrt(2)
        tp = math.sqrt(2) / 3 * (s ** 1.5 - (s - c) ** 1.5)     # Euler's parabolic time, mu = 1
        for k in (1 - 1e-6, 1 - 1e-12, 1.0, 1 + 1e-12, 1 + 1e-6):
            v1, _ = A.lambert(r1, r2, tp * k, 1.0)
            self.assertAlmostEqual(energy(r1, v1, 1.0), 0, delta=3 * abs(k - 1) + 1e-12)

    def test_rotation_and_retrograde(self):
        rng = random.Random(6)
        for _ in range(300):
            r1, r2, tof, mu = random_problem(rng)
            c, s = math.cos(1.1), math.sin(1.1)
            def turn(p): return (c * p[0] - s * p[1], s * p[0] + c * p[1], p[2])
            v1, _ = A.lambert(r1, r2, tof, mu)
            w1, _ = A.lambert(turn(r1), turn(r2), tof, mu)
            self.assertLess(dist(turn(v1), w1) / A._norm(v1), 1e-9)
            u1, _ = A.lambert(r1, r2, tof, mu, prograde=False)
            self.assertLess(A._cross(r1, u1)[2], 0)

    def test_bad_input(self):
        with self.assertRaises(A.LambertError):
            A.lambert((1, 0, 0), (-2, 0, 0), 1, 1)
        with self.assertRaises(A.LambertError):
            A.lambert((1, 0, 0), (0, 1, 0), 0, 1)


class Transfers(unittest.TestCase):
    def test_earth_mars_hohmann_textbook(self):
        """Circular coplanar orbits: v_inf 2.94 and 2.65 km/s, 3.6 km/s from low orbit, 259 days."""
        r1, r2 = A.AU_KM, 1.523679 * A.AU_KM
        tof, th = math.pi * math.sqrt(((r1 + r2) / 2) ** 3 / SUN), math.radians(179.99)
        v1, v2 = A.lambert((r1, 0, 0), (r2 * math.cos(th), r2 * math.sin(th), 0), tof, SUN)
        c1, c2 = math.sqrt(SUN / r1), math.sqrt(SUN / r2)
        i1 = dist(v1, (0, c1, 0))
        i2 = dist(v2, (-c2 * math.sin(th), c2 * math.cos(th), 0))
        self.assertAlmostEqual(tof / 86400, 258.9, delta=0.2)
        self.assertAlmostEqual(i1, 2.945, delta=0.005)
        self.assertAlmostEqual(i2, 2.649, delta=0.005)
        self.assertAlmostEqual(A.oberth(i1, EARTH, 6378 + 300), 3.59, delta=0.01)

    def test_real_mars_missions(self):
        """t = 0 is J2000, so real launch dates apply. Published launch C3: Mars 2020
        about 14.5 km2/s2, InSight about 8.2."""
        for depart_day, days, c3 in ((7515.5, 203.4, 14.5), (6698.5, 205.4, 8.2)):
            x = A.transfer(CAT, "leo_freeflyer", "low_mars_orbit", round(depart_day / 0.36), days * 24)
            self.assertAlmostEqual(x.v_inf_dep ** 2, c3, delta=1.5)

    def test_oberth_limits(self):
        r = 6778.0
        vc = math.sqrt(EARTH / r)
        self.assertAlmostEqual(A.oberth(0, EARTH, r), (math.sqrt(2) - 1) * vc, places=12)
        self.assertAlmostEqual(A.oberth(4, EARTH, r), 3.8968, delta=0.02)
        self.assertAlmostEqual(A.oberth(5, 1e-9, 1.0), 5, places=3)

    def test_burn_conventions(self):
        x = A.transfer(CAT, "leo_freeflyer", "nea_eros", CAT["tick"], 9000)
        self.assertEqual(x.dv_arr, x.v_inf_arr)                       # negligible gravity
        self.assertEqual(x.dv_dep, A.oberth(x.v_inf_dep, EARTH, 6938.0))
        self.assertEqual(x.dv_total, x.dv_dep + x.dv_arr)
        g = A.transfer(CAT, "geo_ring", "nea_eros", CAT["tick"], 9000)
        self.assertAlmostEqual(g.v_inf_dep, x.v_inf_dep, places=12)   # same heliocentric arc
        p = A.transfer(CAT, "geo_ring", "belt_psyche", CAT["tick"], 15000)
        self.assertTrue(0 < p.v_inf_arr - p.dv_arr < 0.13)            # Psyche: 0.11 km/s orbit
        m = A.transfer(CAT, "leo_freeflyer", "llo_depot", CAT["tick"], 100)
        self.assertEqual(m.dv_arr, A.oberth(m.v_inf_arr, A.MU["moon"], 1837.4))
        # Lunar orbit to deep space climbs out of the Moon, then out of the Earth.
        d = A.transfer(CAT, "llo_depot", "nea_eros", CAT["tick"], 9000)
        self.assertAlmostEqual(d.dv_dep, A.oberth(A.oberth(d.v_inf_dep, EARTH, 384400.0),
                                                  A.MU["moon"], 1837.4), places=12)

    def test_arrival_tick_matches_server_eta(self):
        # Receipt: departed T5958 with tof 5.27 h, "ETA T5959".
        self.assertEqual(A.transfer(CAT, "leo_equatorial", "geo_ring", 5958, 5.27).arrive_tick, 5959)

    def test_known_server_charge(self):
        """The server charged 3867 m/s at T5874, T5935 and T5958. The documented phased
        arc differs widely between them, so the server does not phase this hop."""
        phased = [A.transfer(CAT, "leo_equatorial", "geo_ring", t, 5.27).dv_total for t in (5874, 5935, 5958)]
        self.assertGreater(max(phased) - min(phased), 5)
        self.assertAlmostEqual(A.unphased_estimate(CAT, "leo_equatorial", "geo_ring"), 3.867, delta=0.001)

    def test_all_orbital_pairs_solve(self):
        rng = random.Random(7)
        ids = [n["id"] for n in CAT["nodes"] if not A._is_ground(n)]
        for _ in range(400):
            a, b = rng.sample(ids, 2)
            x = A.transfer(CAT, a, b, rng.randrange(100000, 130000), 10 ** rng.uniform(1, 4.5))
            self.assertTrue(math.isfinite(x.dv_total) and x.dv_dep > 0 and x.dv_arr > 0, (a, b))

    def test_bad_input(self):
        for args in (("geo_ring", "geo_ring", 0, 10), ("geo_ring", "nea_eros", 0, 0.5),
                     ("earth", "geo_ring", 0, 10)):
            with self.assertRaises(ValueError):
                A.transfer(CAT, *args)
        with self.assertRaises(KeyError):
            A.transfer(CAT, "geo_ring", "nowhere", 0, 10)


class WindowSearch(unittest.TestCase):
    def test_no_dense_grid_point_beats_the_search(self):
        for o, d, t0 in (("leo_freeflyer", "nea_bennu", 119503), ("geo_ring", "belt_psyche", 119503),
                         ("leo_return", "nea_eros", 112000)):
            lo, hi, H = 2000.0, 20000.0, 300
            w = A.best_windows(CAT, o, d, t0, H, (lo, hi), dv_limit_factor=1.3)
            route = A._Route(CAT, o, d)
            tofs = [lo + 100 * i for i in range(181)]
            dense = [(route.cost(t, tof), tof) for t in range(t0, t0 + H + 1, 4) for tof in tofs]
            self.assertLessEqual(w.best[0].dv_total, min(dense)[0] + 1e-6)
            self.assertEqual([b.dv_total for b in w.best], sorted(b.dv_total for b in w.best))
            self.assertLessEqual(w.fastest.dv_total, w.dv_limit)
            self.assertLessEqual(w.fastest.tof_hours, min(tof for c, tof in dense if c <= w.dv_limit) + 0.1)
            for b in w.best + [w.fastest] + w.by_departure:
                self.assertTrue(t0 <= b.depart_tick <= t0 + H and lo <= b.tof_hours <= hi)

    def test_default_range_is_wide_enough(self):
        for d in A.DESTS:
            for t0 in (109633, 119503):
                w = A.best_windows(CAT, "leo_freeflyer", d, t0, 700, tick_step=20)
                self.assertNotIn(w.best[0].tof_hours, w.tof_range, d)
                wide = A.best_windows(CAT, "leo_freeflyer", d, t0, 700, (300, 60000), tick_step=20, tof_steps=150)
                self.assertAlmostEqual(w.best[0].dv_total, wide.best[0].dv_total, delta=0.002, msg=d)

    def test_earth_mars_synodic_window(self):
        w = A.best_windows(CAT, "leo_freeflyer", "low_mars_orbit", 119503, 2200, tick_step=10)
        b = w.best[0]
        self.assertTrue(3.5 < b.dv_dep < 4.1 and 1.9 < b.dv_arr < 2.9, b)
        self.assertTrue(180 < b.tof_hours / 24 < 420, b)

    def test_impossible_limit(self):
        w = A.best_windows(CAT, "geo_ring", "nea_eros", 119503, 20, dv_limit=0.5, tof_steps=20)
        self.assertIsNone(w.fastest)

    def test_cli(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            A.main(["--catalog", str(ROOT / "tests/fixtures/industry-catalog.json"), "--origin", "geo_ring",
                    "--dest", "nea_bennu", "--horizon", "20"])
        self.assertIn("geo_ring > nea_bennu", out.getvalue())


class PayloadMass(unittest.TestCase):
    def test_dry_mass_and_isp_match_server_blueprint(self):
        """Values the server computed for bp_starter_lifter_mk1."""
        up = A.Stage("hydrolox", 110.0, 2 * 580.0, 2, 78.0)
        s1 = A.Stage("methalox", 410.0, 9 * 890.0, 9, 16.0, reusable=True)
        self.assertAlmostEqual(up.dry_t, 9.988695652173911, places=12)
        self.assertAlmostEqual(s1.dry_t, 31.62721739130435, places=12)
        self.assertAlmostEqual(up.isp_s, 463.79071745549703, places=10)
        self.assertAlmostEqual(s1.isp_s, 356.55777733915437, places=10)

    def test_rocket_equation_round_trip(self):
        rng = random.Random(8)
        for _ in range(500):
            s, dv = rng.choice(list(A.STAGES.values())), rng.uniform(0.1, 15)
            p = A.payload(dv, s, s.tank_t * rng.uniform(0.05, 1))
            back = s.isp_s * A.G0 * math.log(p.initial_t / (p.payload_t + p.dry_t)) / 1000
            self.assertAlmostEqual(back, dv, places=9)
            self.assertAlmostEqual(p.initial_t, p.payload_t + p.dry_t + p.propellant_t, places=9)
            self.assertLess(A.payload(dv + 0.1, s, p.propellant_t).payload_t, p.payload_t)

    def test_dry_mass_floor(self):
        self.assertEqual(A.Stage("hydrolox", 0.1, 0.1, eps=8.0).dry_t, 0.6)

    def test_bad_input(self):
        for dv, prop in ((0, None), (3, 0), (3, 1e6)):
            with self.assertRaises(ValueError):
                A.payload(dv, A.STAGES["hydrolox"], prop)


if __name__ == "__main__":
    unittest.main()
