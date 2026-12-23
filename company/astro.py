#!/usr/bin/env python3
"""Deep-space route planner: ephemeris, Lambert transfers, windows, payload.

Units: km, km/s, hours for time of flight, ticks for departure. Everything is
computed locally from GET /v1/catalog; nothing here talks to the server unless
the CLI is run without --catalog (then: one public, unauthenticated GET).

    .venv/bin/python company/astro.py --catalog catalog.json
    .venv/bin/python company/astro.py --origin leo_freeflyer --dest nea_eros --dv-limit 9

Model (docs-v2/physics.md section 3)
  * Positions: Kepler elements with M = M0 + 360 * t / period, nested frames.
    Velocities: same ellipse, speed from vis-viva with the documented mu. This
    is what the server's own `state_vector` fields contain (periods are rounded,
    so it is not exactly the time derivative of position).
  * Frame: ordinary right-handed z-up. The server's `pos_km` is a display frame,
    (x, z, -y) of ours; see `to_server_frame`.
  * Transfer: the Lambert arc is solved around the closest common parent of the
    two nodes. An end that sits deeper in the tree (LEO on a trip to an
    asteroid) uses its body's state for the arc and pays the Oberth burn
    sqrt(v_inf^2 + v_esc^2) - v_circ from a circular orbit of the node's radius.
    An end that orbits the common parent directly pays the vector difference.
  * That holds between planets and asteroids. Inside one planet's system (low orbit
    to geostationary, to the Moon) the server's charges do not depend on where the
    nodes stand; see `_Hop`, which reproduces seven receipts within 0.5%.
  * Zero-revolution, prograde arcs only.
"""
from __future__ import annotations

import argparse
import functools
import json
import math
import sys
import urllib.request
from dataclasses import dataclass

CATALOG_URL = "https://space-race.durableintel.com/v1/catalog"
TICK_H = 8.64
AU_KM = 149_597_870.7
G0 = 9.80665
MU = {
    "sun": 1.32712440018e11,
    "earth": 398_600.4418,
    "moon": 4_904.8695,
    "mars": 42_828.37,
    "jupiter": 126_686_534.0,
    # Not in the documented constants; from the documented g0 and radius.
    "venus": 8.870e-3 * 6051.8 ** 2,
}
TOF_MIN_H, TOF_MAX_H = 1.0, 200_000.0  # server's accepted range


def _el(parent, a, e, inc, node, argp, m0, period):
    return {"parent": parent, "a": a, "e": e, "inc_deg": inc, "lon_asc_node_deg": node,
            "arg_periapsis_deg": argp, "mean_anomaly_0_deg": m0, "period_hours": period}


# The catalog publishes no elements for the parents themselves (its `earth` and
# `moon` nodes are surface points). These were recovered from the state vectors
# of catalogs at ticks 3407, 109633 and 119503 and reproduce all three to metres.
BODIES = {
    "earth": _el("sun", 1.00000261, 0.01671123, 0.00005, 348.73936, 114.20783, 357.51716, 8766.0),
    "moon": _el("earth", 384_400.0, 0.0549, 5.145, 125.08, 318.15, 135.27, 655.728),
    "venus": _el("sun", 0.723332, 0.006772, 3.39458, 76.68, 54.884, 50.115, 5392.8),
    "mars": _el("sun", 1.523679, 0.0934, 1.85, 49.558, 286.502, 19.373, 16487.5),
    "jupiter": _el("sun", 5.2029, 0.0484, 1.304, 100.464, 273.867, 20.02, 103966.0),
}
# Lagrange parents: (primary, body it follows, radius scale, lead angle deg).
# Also recovered from state vectors: the elements published for these nodes have
# e = 0, but the server scales the Moon's (or Earth's) true, eccentric position.
LAGRANGE = {
    "earth_moon_l1": ("earth", "moon", 0.8490, 0.0),
    "earth_moon_l2": ("earth", "moon", 1.1557, 0.0),
    "earth_moon_l4": ("earth", "moon", 1.0, 60.0),
    "earth_moon_l5": ("earth", "moon", 1.0, -60.0),
    "sun_earth_l1": ("sun", "earth", 0.989989, 0.0),
    # Unconfirmed: no catalog node uses it. Mirror image of L1.
    "sun_earth_l2": ("sun", "earth", 1.010011, 0.0),
}
PARENT = {"sun": None, "earth": "sun", "moon": "earth", "venus": "sun", "mars": "sun", "jupiter": "sun"}


# ---------------------------------------------------------------- vectors

def _add(a, b): return (a[0] + b[0], a[1] + b[1], a[2] + b[2])
def _sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def _dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def _norm(a): return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def to_server_frame(v):
    """Our z-up vector in the axis order of the server's pos_km / vel_kms."""
    return (v[0], v[2], -v[1])


# -------------------------------------------------------------- ephemeris

def solve_kepler(mean_anom, e):
    """Eccentric anomaly (rad, in [-pi, pi]) for an elliptic orbit, 0 <= e < 1."""
    m = math.remainder(mean_anom, math.tau)
    if m < 0:
        return -solve_kepler(-m, e)
    lo, hi = m, min(math.pi, m + e)  # the root always lies here
    x = min(hi, m + 0.85 * e)
    for _ in range(80):
        f = x - e * math.sin(x) - m
        if f > 0:
            hi = x
        else:
            lo = x
        nx = x - f / (1.0 - e * math.cos(x))
        if not lo <= nx <= hi:
            nx = 0.5 * (lo + hi)
        if abs(nx - x) <= 1e-15 * max(1.0, x):
            return nx
        x = nx
    return x


@functools.lru_cache(maxsize=4096)
def _rotation(node_deg, argp_deg, inc_deg):
    O, w, i = math.radians(node_deg), math.radians(argp_deg), math.radians(inc_deg)
    cO, sO, cw, sw, ci, si = math.cos(O), math.sin(O), math.cos(w), math.sin(w), math.cos(i), math.sin(i)
    return (cO * cw - sO * sw * ci, -cO * sw - sO * cw * ci,
            sO * cw + cO * sw * ci, -sO * sw + cO * cw * ci,
            sw * si, cw * si)


def _rotate(el, x, y):
    """Perifocal (x, y) to the parent frame."""
    rot = _rotation(el["lon_asc_node_deg"], el["arg_periapsis_deg"], el["inc_deg"])
    return (rot[0] * x + rot[1] * y, rot[2] * x + rot[3] * y, rot[4] * x + rot[5] * y)


def kepler_state(el, t_hours, mu, scale=1.0):
    """(r, v) in the parent frame from catalog-style elements; a * scale is km."""
    a, e = el["a"] * scale, el["e"]
    # Reduce the revolution count first: t / period reaches 1e6 for LEO.
    m = math.radians(el["mean_anomaly_0_deg"]) + math.tau * math.fmod(t_hours / el["period_hours"], 1.0)
    E = solve_kepler(m, e)
    c, s, b = math.cos(E), math.sin(E), math.sqrt(1.0 - e * e)
    k = math.sqrt(mu / a) / (1.0 - e * c)
    return _rotate(el, a * (c - e), a * b * s), _rotate(el, -k * s, k * b * c)


def body_rel_state(name, t_hours):
    """State of a named body relative to its own parent."""
    el = BODIES[name]
    scale = AU_KM if el["parent"] == "sun" else 1.0
    return kepler_state(el, t_hours, MU[el["parent"]], scale)


def get_node(cat, node_id):
    for n in cat["nodes"]:
        if n["id"] == node_id:
            return n
    raise KeyError(f"no node {node_id!r} in catalog")


def _center(node):
    """Body the node is attached to (what its rel_state is measured from)."""
    parent = node["orbital_elements"]["parent"]
    if parent in LAGRANGE:
        return LAGRANGE[parent][0]
    # Venus and Mars surface nodes list their planet's solar elements.
    if parent == "sun" and node.get("body_id") in BODIES:
        return node["body_id"]
    return parent


def _is_ground(node):
    return node["kind"] == "surface" or node["id"] == "earth"


def rel_state(node, t_hours):
    """(r, v) of a node relative to `_center(node)`.

    Ground nodes return the body's centre: their spin phase is not documented,
    and a transfer only needs the body.
    """
    el, center = node["orbital_elements"], _center(node)
    zero = (0.0, 0.0, 0.0)
    if _is_ground(node) or (el["parent"] == "sun" and center != "sun"):
        return zero, zero
    if el["parent"] in LAGRANGE:
        _, body, k, lead = LAGRANGE[el["parent"]]
        r, v = body_rel_state(body, t_hours)
        if lead:
            h = _cross(r, v)
            h = tuple(x / _norm(h) for x in h)
            c, s = math.cos(math.radians(lead)), math.sin(math.radians(lead))

            def turn(p):  # rotation in the body's orbital plane
                q = _cross(h, p)
                return tuple(c * p[i] + s * q[i] for i in range(3))
            r, v = turn(r), turn(v)
        return tuple(k * x for x in r), tuple(k * x for x in v)
    return kepler_state(el, t_hours, MU[center], AU_KM if center == "sun" else 1.0)


def _helio(center, t_hours):
    r = v = (0.0, 0.0, 0.0)
    while center != "sun":
        dr, dv = body_rel_state(center, t_hours)
        r, v, center = _add(r, dr), _add(v, dv), PARENT[center]
    return r, v


def node_state(cat, node_id, t_hours):
    """Heliocentric (r km, v km/s) of a catalog node at t_hours = tick * 8.64."""
    node = get_node(cat, node_id)
    r, v = rel_state(node, t_hours)
    R, V = _helio(_center(node), t_hours)
    return _add(R, r), _add(V, v)


# ---------------------------------------------------------------- Lambert

def _tof_x(x, lam):
    """Izzo's non-dimensional time of flight T(x), zero revolutions."""
    y = math.sqrt(1.0 - lam * lam * (1.0 - x * x))
    d = 1.0 - x * x
    if abs(1.0 - x) < 0.02:  # Battin's series: accurate through the parabola
        eta = y - lam * x
        s1 = 0.5 * (1.0 - lam - x * eta)
        q = term = 1.0
        j = 0
        while abs(term) > 1e-17 * abs(q) and j < 400:
            term *= (3.0 + j) * (1.0 + j) / (2.5 + j) * s1 / (j + 1.0)
            q += term
            j += 1
        q *= 4.0 / 3.0
        return 0.5 * (eta ** 3 * q + 4.0 * lam * eta)
    if d > 0:
        psi = math.atan2((y - x * lam) * math.sqrt(d), x * y + lam * d)
        return (psi / math.sqrt(d) - x + lam * y) / d
    psi = math.asinh((y - x * lam) * math.sqrt(-d))
    return (psi / math.sqrt(-d) - x + lam * y) / d


class LambertError(ValueError):
    pass


def lambert(r1, r2, tof_s, mu, prograde=True):
    """Zero-revolution Lambert (Izzo 2015). Returns (v1, v2) in km/s.

    prograde means positive angular momentum about +z, i.e. the direction every
    planet and asteroid in the catalog moves.
    """
    if tof_s <= 0:
        raise LambertError("time of flight must be positive")
    R1, R2, c = _norm(r1), _norm(r2), _norm(_sub(r2, r1))
    s = 0.5 * (R1 + R2 + c)
    ir1, ir2 = tuple(x / R1 for x in r1), tuple(x / R2 for x in r2)
    h = _cross(ir1, ir2)
    H = _norm(h)
    if H < 1e-11:
        raise LambertError("endpoints are collinear: the transfer plane is undefined")
    ih = tuple(x / H for x in h)
    lam = math.sqrt(max(0.0, 1.0 - c / s))
    if (ih[2] < 0) == prograde:  # the long way round
        lam = -lam
        ih = tuple(-x for x in ih)
    T = math.sqrt(2.0 * mu / s ** 3) * tof_s

    # First guess from the paper, then Householder; bisection if it misbehaves.
    lam2 = lam * lam
    T00 = math.acos(max(-1.0, min(1.0, lam))) + lam * math.sqrt(1.0 - lam2)
    T1 = 2.0 / 3.0 * (1.0 - lam ** 3)
    if T >= T00:
        x = (T00 / T) ** (2.0 / 3.0) - 1.0
    elif T <= T1:
        x = 2.5 * T1 * (T1 - T) / (T * (1.0 - lam ** 5)) + 1.0
    else:
        x = (T00 / T) ** (math.log(2.0) / math.log(T00 / T1)) - 1.0
    ok = False
    for _ in range(15):
        d = 1.0 - x * x
        if x <= -1.0 or abs(d) < 1e-9:
            break
        y2 = 1.0 - lam2 * d
        y = math.sqrt(y2)
        t = _tof_x(x, lam)
        f = t - T
        d1 = (3.0 * t * x - 2.0 + 2.0 * lam ** 3 * x / y) / d
        d2 = (3.0 * t + 5.0 * x * d1 + 2.0 * (1.0 - lam2) * lam ** 3 / (y * y2)) / d
        d3 = (7.0 * x * d2 + 8.0 * d1 - 6.0 * (1.0 - lam2) * lam ** 5 * x / (y * y2 * y2)) / d
        den = d1 * (d1 * d1 - f * d2) + d3 * f * f / 6.0
        if den == 0:
            break
        step = f * (d1 * d1 - 0.5 * f * d2) / den
        x -= step
        if abs(step) < 1e-13 * max(1.0, abs(x)):
            ok = x > -1.0
            break
    if not ok or abs(_tof_x(x, lam) - T) > 1e-9 * T:
        x = _bisect_x(T, lam)

    y = math.sqrt(1.0 - lam2 * (1.0 - x * x))
    gamma, rho = math.sqrt(mu * s / 2.0), (R1 - R2) / c
    sigma = math.sqrt(max(0.0, 1.0 - rho * rho))
    vr1 = gamma * ((lam * y - x) - rho * (lam * y + x)) / R1
    vr2 = -gamma * ((lam * y - x) + rho * (lam * y + x)) / R2
    vt = gamma * sigma * (y + lam * x)
    it1, it2 = _cross(ih, ir1), _cross(ih, ir2)
    return (tuple(vr1 * ir1[i] + vt / R1 * it1[i] for i in range(3)),
            tuple(vr2 * ir2[i] + vt / R2 * it2[i] for i in range(3)))


def _bisect_x(T, lam):
    """T(x) falls monotonically on (-1, inf) for zero revolutions."""
    lo, hi = -1.0 + 1e-12, 1.0
    while _tof_x(hi, lam) > T:
        lo, hi = hi, hi * 2.0
        if hi > 1e9:
            raise LambertError("no zero-revolution solution at this time of flight")
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if _tof_x(mid, lam) > T:
            lo = mid
        else:
            hi = mid
        if hi - lo <= 1e-16 * max(1.0, abs(hi)):
            break
    return 0.5 * (lo + hi)


# --------------------------------------------------------------- transfers

# Parking altitudes (km) from the documented planetary table, used for ends that
# are ground nodes or whole bodies rather than a published orbit.
PARKING_ALT_KM = {
    "earth": 220.0, "moon": 100.0, "mars": 250.0, "venus": 300.0, "mercury": 150.0,
    "belt_ceres": 50.0, "belt_psyche": 25.0, "jupiter_io": 100.0, "jupiter_europa": 100.0,
    "jupiter_ganymede": 120.0, "jupiter_callisto": 120.0,
}
# Below this surface escape speed a body is treated as massless: burn = v_inf.
NEGLIGIBLE_VESC_KMS = 0.05


@dataclass(frozen=True)
class Transfer:
    origin: str
    dest: str
    depart_tick: int
    tof_hours: float
    arrive_tick: int       # first whole tick at or after arrival, as in the server's ETA
    v_inf_dep: float       # km/s, relative to the body (or node) left behind; inside one system, the Hohmann burn
    v_inf_arr: float
    dv_dep: float          # km/s
    dv_arr: float
    off_plane_deg: float   # departure asymptote vs. origin orbit plane; not charged

    @property
    def dv_total(self):
        return self.dv_dep + self.dv_arr


def _chain(center):
    out = [center]
    while PARENT[out[-1]]:
        out.append(PARENT[out[-1]])
    return out


def _own_gravity(node):
    """(mu, parking radius) of a node that is itself a body, or None if negligible."""
    g, R = node.get("gravity_ms2") or 0.0, node.get("radius_km") or 0.0
    if g <= 0 or _center(node) == node.get("body_id"):
        return None
    mu = g * 1e-3 * R * R
    if math.sqrt(2.0 * mu / R) < NEGLIGIBLE_VESC_KMS:
        return None
    return mu, R + PARKING_ALT_KM.get(node["id"], 50.0)


def oberth(v_inf, mu, r):
    """Burn between a circular orbit of radius r and a hyperbola with v_inf."""
    return math.sqrt(v_inf * v_inf + 2.0 * mu / r) - math.sqrt(mu / r)


class _End:
    """One end of a transfer, reduced to what a sweep needs repeatedly."""

    def __init__(self, node, common):
        self.node = node
        center = _center(node)
        path = []                       # bodies below the common parent, outermost first
        for b in _chain(center):
            if b == common:
                break
            path.insert(0, b)
        self.body = path[0] if path else None
        self.wells = []                 # (mu, r) to climb, outermost first
        for i, b in enumerate(path):
            self.wells.append((MU[b], BODIES[path[i + 1]]["a"] if i + 1 < len(path)
                               else self._parking_radius(center)))
        own = _own_gravity(node)
        if own:
            self.wells.append(own)

    def _parking_radius(self, center):
        el = self.node["orbital_elements"]
        if _is_ground(self.node) or el["parent"] == "sun":
            return self.node["radius_km"] + PARKING_ALT_KM[center]
        return el["a"]

    def state(self, t_hours):
        return body_rel_state(self.body, t_hours) if self.body else rel_state(self.node, t_hours)

    def orbit(self):
        """(mean radius, unit normal) of this end's path around the common parent."""
        el, k = BODIES.get(self.body), 1.0
        if el is None:
            el = self.node["orbital_elements"]
            if el["parent"] in LAGRANGE:
                _, body, k, _ = LAGRANGE[el["parent"]]
                el = BODIES[body]
        h = _cross(*self.state(0.0))
        return el["a"] * k, tuple(x / _norm(h) for x in h)

    def burn(self, v_inf):
        for mu, r in self.wells:
            v_inf = oberth(v_inf, mu, r)
        return v_inf


# Extra cost of a hop flown faster than its Hohmann time. Fitted: two charges for the
# same route at 84 h and 108 h give 0.649 to 0.651.
FAST_PENALTY = 0.65


class _Hop:
    """Transfer inside one planet's system, as the server charges it.

    Hohmann between the two mean radii, the plane change combined with the burn at the
    outer one, plus v_esc - v_circ for each body climbed out of or into. A flight
    shorter than the Hohmann time costs 1 + 0.65 * (hohmann / tof - 1) times that. The
    departure tick does not enter. Flights longer than the Hohmann time are taken to
    cost the base; the longest one seen was 120 h against 119.6 h.
    """

    def __init__(self, a, b, mu):
        (r1, n1), (r2, n2) = a.orbit(), b.orbit()
        cos = max(-1.0, min(1.0, _dot(n1, n2)))
        lo, hi = min(r1, r2), max(r1, r2)
        am = 0.5 * (lo + hi)
        inner = math.sqrt(mu * (2.0 / lo - 1.0 / am)) - math.sqrt(mu / lo)
        va, vc = math.sqrt(mu * (2.0 / hi - 1.0 / am)), math.sqrt(mu / hi)
        outer = math.sqrt(max(0.0, va * va + vc * vc - 2.0 * va * vc * cos))
        self.v = (inner, outer) if r1 <= r2 else (outer, inner)
        self.burns = [v + sum((math.sqrt(2.0) - 1.0) * math.sqrt(m / r) for m, r in end.wells)
                      for v, end in zip(self.v, (a, b))]
        self.hours = math.pi * math.sqrt(am ** 3 / mu) / 3600.0

    def factor(self, tof):
        return 1.0 + FAST_PENALTY * max(0.0, self.hours / tof - 1.0)


class _Route:
    def __init__(self, cat, origin, dest):
        if origin == dest:
            raise ValueError("origin and destination are the same node")
        a, b = get_node(cat, origin), get_node(cat, dest)
        above_b = _chain(_center(b))
        self.common = next(c for c in _chain(_center(a)) if c in above_b)
        self.mu = MU[self.common]
        self.names = (origin, dest)
        self.a, self.b = _End(a, self.common), _End(b, self.common)
        if self.a.body is None and _is_ground(a) or self.b.body is None and _is_ground(b):
            raise ValueError("surface to orbit around the same body is a launch or landing, not a transfer")
        self.hop = _Hop(self.a, self.b, self.mu) if self.common != "sun" else None

    def vectors(self, tick, tof, dep=None):
        t = tick * TICK_H
        r1, v1 = dep or self.a.state(t)
        r2, v2 = self.b.state(t + tof)
        w1, w2 = lambert(r1, r2, tof * 3600.0, self.mu)
        return _sub(w1, v1), _sub(w2, v2)

    def cost(self, tick, tof, dep=None):
        if self.hop:
            return sum(self.hop.burns) * self.hop.factor(tof)
        try:
            i, o = self.vectors(tick, tof, dep)
        except LambertError:
            return math.inf
        return self.a.burn(_norm(i)) + self.b.burn(_norm(o))

    def solve(self, tick, tof):
        if self.hop:
            f = self.hop.factor(tof)
            return Transfer(*self.names, tick, tof, tick + math.ceil(tof / TICK_H - 1e-9),
                            *self.hop.v, *(f * x for x in self.hop.burns), 0.0)
        i, o = self.vectors(tick, tof)
        vi, vo = _norm(i), _norm(o)
        off = 0.0
        if self.a.body:
            r, v = rel_state(self.a.node, tick * TICK_H)
            h = _cross(r, v)
            if _norm(h) and vi:
                off = math.degrees(math.asin(min(1.0, abs(_dot(h, i)) / (_norm(h) * vi))))
        return Transfer(*self.names, tick, tof, tick + math.ceil(tof / TICK_H - 1e-9),
                        vi, vo, self.a.burn(vi), self.b.burn(vo), off)

    def hohmann_hours(self):
        """Half-period between the two radii at t = 0; only sets the search range."""
        r1, r2 = (_norm(e.state(0.0)[0]) for e in (self.a, self.b))
        return math.pi * math.sqrt(((r1 + r2) / 2.0) ** 3 / self.mu) / 3600.0


def transfer(cat, origin, dest, depart_tick, tof_hours):
    """Transfer leaving at depart_tick * 8.64 h, which is the tick of the receipt, not of the order."""
    if not TOF_MIN_H <= tof_hours <= TOF_MAX_H:
        raise ValueError(f"tof_hours must be within {TOF_MIN_H}..{TOF_MAX_H}")
    return _Route(cat, origin, dest).solve(depart_tick, tof_hours)


def unphased_estimate(cat, origin, dest):
    """Total dv (km/s) between two orbits of one body, flown in the Hohmann time or slower."""
    a, b = get_node(cat, origin), get_node(cat, dest)
    if _center(a) != _center(b) or _center(a) == "sun":
        raise ValueError("only for two orbits of the same planet or moon")
    return sum(_Route(cat, origin, dest).hop.burns)


@dataclass(frozen=True)
class Windows:
    best: list            # distinct local minima, cheapest first
    fastest: Transfer | None   # shortest time of flight with dv_total <= dv_limit
    dv_limit: float | None
    by_departure: list    # cheapest option at each sampled departure tick
    tick_range: tuple
    tof_range: tuple

    def cut_off(self, x):
        """True if x sits on the edge of the search box, so it may improve beyond it."""
        return x.depart_tick in self.tick_range or x.tof_hours in self.tof_range


def best_windows(cat, origin, dest, from_tick, horizon_ticks, tof_range=None,
                 dv_limit=None, dv_limit_factor=None, top=5, tick_step=5, tof_steps=100):
    """Search departures in [from_tick, from_tick + horizon_ticks].

    tof_range is (min, max) hours; by default 0.1 to 5 Hohmann times. The grid
    finds the basins, then each is refined to one tick and 0.1 h. The limit for
    `fastest` is dv_limit km/s, or dv_limit_factor times the cheapest dv_total.
    A best window on the edge of the search box is a cut-off, not a true minimum:
    see Windows.cut_off.
    """
    route = _Route(cat, origin, dest)
    if tof_range is None:
        th = route.hohmann_hours()
        tof_range = (0.1 * th, 5.0 * th)
    lo, hi = max(TOF_MIN_H, tof_range[0]), min(TOF_MAX_H, tof_range[1])
    if not lo < hi or horizon_ticks < 0:
        raise ValueError("empty search range")
    end = from_tick + horizon_ticks
    ticks = list(range(from_tick, end + 1, tick_step))
    if route.hop:              # costs the same at every tick
        ticks = [from_tick]
    elif ticks[-1] != end:
        ticks.append(end)
    ratio = (hi / lo) ** (1.0 / (tof_steps - 1))
    tofs = [lo * ratio ** j for j in range(tof_steps - 1)] + [hi]
    grid = []
    for t in ticks:
        dep = route.a.state(t * TICK_H)
        grid.append([route.cost(t, tof, dep) for tof in tofs])

    def refine(t, tof, c):
        dt, dh = tick_step, tof * (ratio - 1.0)
        while dt or dh > 0.1:
            for nt, nh in ((t + dt, tof), (t - dt, tof), (t, tof + dh), (t, tof - dh),
                           (t + dt, tof - dh), (t - dt, tof + dh), (t + dt, tof + dh), (t - dt, tof - dh)):
                nt, nh = min(end, max(from_tick, nt)), min(hi, max(lo, nh))
                nc = route.cost(nt, nh)
                if nc < c:
                    t, tof, c = nt, nh, nc
                    break
            else:
                # Ticks are whole: hold a one-tick step until tof has converged.
                dt = dt // 2 if dt > 1 or dh <= 0.1 else dt
                dh = dh / 2.0 if dh > 0.1 else dh
        return c, t, tof

    found = []
    for i, row in enumerate(grid):
        for j, c in enumerate(row):
            near = (grid[p][q] for p in range(max(0, i - 1), min(len(grid), i + 2))
                    for q in range(max(0, j - 1), min(len(row), j + 2)))
            if c < math.inf and c <= min(near):
                found.append(refine(ticks[i], tofs[j], c))
    found.sort()
    best = []
    for c, t, tof in found:
        if all(abs(t - b.depart_tick) > 2 * tick_step or abs(tof - b.tof_hours) > 0.03 * tof for b in best):
            best.append(route.solve(t, tof))
    by_dep = [route.solve(t, tofs[row.index(min(row))]) for t, row in zip(ticks, grid) if min(row) < math.inf]

    if dv_limit is None and dv_limit_factor and best:
        dv_limit = dv_limit_factor * best[0].dv_total
    fastest = None
    if dv_limit is not None:
        def quickest(t, row):
            """Shortest tof at tick t within the limit; row holds its costs."""
            j = next((k for k, c in enumerate(row) if c <= dv_limit), None)
            if j is None:
                return None
            good = tofs[j]
            if j:
                bad = tofs[j - 1]
                while good - bad > 0.01:
                    mid = 0.5 * (good + bad)
                    good, bad = (mid, bad) if route.cost(t, mid) <= dv_limit else (good, mid)
            return good, t
        options = [q for q in (quickest(t, r) for t, r in zip(ticks, grid)) if q]
        options += [(b.tof_hours, b.depart_tick) for b in best if b.dv_total <= dv_limit]
        if options:
            t0 = min(options)[1]
            for t in range(max(from_tick, t0 - tick_step), min(end, t0 + tick_step) + 1):
                q = quickest(t, [route.cost(t, tof) for tof in tofs])
                if q:
                    options.append(q)
            tof, t = min(options)
            fastest = route.solve(t, tof)
    return Windows(best[:top], fastest, dv_limit, by_dep, (from_tick, end), (lo, hi))


# ----------------------------------------------------------------- payload

ISP_BASE = {"kerolox": 342.0, "methalox": 378.0, "hydrolox": 455.0, "lh2_ntp": 880.0, "xenon_hall": 2900.0}
TANK_FRAC = {"kerolox": 0.042, "methalox": 0.048, "hydrolox": 0.075, "lh2_ntp": 0.115, "xenon_hall": 0.110}


@dataclass(frozen=True)
class Stage:
    propellant: str
    tank_t: float                  # propellant capacity, which sizes the dry mass
    thrust_kn: float               # total vacuum thrust
    engines: int = 1
    eps: float = 120.0             # nozzle expansion ratio, 8..120
    vacuum_built: bool = False
    reusable: bool = False
    other_dry_t: float = 0.0       # frame, fairing, solar arrays: not in the stage floor

    @property
    def isp_s(self):
        n = min(1.0, max(0.0, math.log(self.eps / 8.0) / math.log(15.0)))
        return ISP_BASE[self.propellant] * (0.91 + 0.13 * n)

    @property
    def dry_t(self):
        """Documented dry-mass floor of the stage alone."""
        F = self.thrust_kn
        if self.propellant == "lh2_ntp":
            m_eng = 3.2 + F / 95.0
        elif self.propellant == "xenon_hall":
            m_eng = 0.8 + 0.45 * F
        else:
            m_eng = max(F / 1150.0, 0.08 * self.engines)
        m_reuse = min(4.5, 0.6 + 0.012 * self.tank_t) if self.reusable else 0.0
        tank = self.tank_t * TANK_FRAC[self.propellant] * (0.82 if self.vacuum_built else 1.0)
        return max(0.6, tank + m_eng + 0.004 * (self.eps - 8.0) + m_reuse + 0.45)


def sep_thrust_kn(power_kw, isp_s):
    """Documented jet-power thrust cap of xenon_hall."""
    return 2.0 * 0.65 * power_kw / (isp_s * G0)


@dataclass(frozen=True)
class Payload:
    payload_t: float        # delivered beside the stage; negative = cannot make the trip
    propellant_t: float
    dry_t: float
    initial_t: float
    burn_hours: float       # at full thrust; compare with tof_hours for low thrust


def payload(dv, stage, propellant_t=None):
    """Mass delivered through `dv` km/s by one stage burning propellant_t (default: full tank)."""
    prop = stage.tank_t if propellant_t is None else propellant_t
    if dv <= 0 or not 0 < prop <= stage.tank_t:
        raise ValueError("need dv > 0 and 0 < propellant <= tank")
    ve = stage.isp_s * G0
    m0 = prop / -math.expm1(-dv * 1000.0 / ve)
    dry = stage.dry_t + stage.other_dry_t
    return Payload(m0 - prop - dry, prop, dry, m0, prop * ve / stage.thrust_kn / 3600.0)


# Reference stages for comparison, not game blueprints. The xenon stage assumes
# 1 MWe of installed power, whose mass is NOT in its dry mass.
STAGES = {
    "hydrolox": Stage("hydrolox", 110.0, 200.0, vacuum_built=True),
    "lh2_ntp": Stage("lh2_ntp", 60.0, 110.0, vacuum_built=True),
    "xenon_hall": Stage("xenon_hall", 20.0, sep_thrust_kn(1000.0, 2900.0 * 1.04), vacuum_built=True),
}


# --------------------------------------------------------------------- CLI

ORIGINS = ("leo_return", "leo_freeflyer", "geo_ring")
DESTS = ("nea_apophis", "nea_bennu", "nea_ryugu", "nea_eros", "belt_psyche")


def load_catalog(path=None):
    if path:
        with open(path) as f:
            return json.load(f)
    with urllib.request.urlopen(CATALOG_URL, timeout=30) as r:
        return json.load(r)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Lambert transfer windows for the space-race catalog")
    ap.add_argument("--catalog", help="saved /v1/catalog JSON (default: fetch it once)")
    ap.add_argument("--origin", action="append", help="repeatable; default: " + ", ".join(ORIGINS))
    ap.add_argument("--dest", action="append", help="repeatable; default: " + ", ".join(DESTS))
    ap.add_argument("--from-tick", type=int, help="default: the catalog's tick")
    ap.add_argument("--horizon", type=int, default=700, help="ticks (default 700)")
    ap.add_argument("--tof", type=float, nargs=2, metavar=("MIN", "MAX"), help="hours")
    ap.add_argument("--dv-limit", type=float,
                    help="km/s for the fastest option (default: 1.25 x each route's cheapest)")
    ap.add_argument("--top", type=int, default=2, help="windows per route")
    a = ap.parse_args(argv)
    cat = load_catalog(a.catalog)
    t0 = cat["tick"] if a.from_tick is None else a.from_tick
    print(f"catalog tick {cat['tick']}; departures T{t0}..T{t0 + a.horizon}; dv in km/s; "
          f"payload in t per full reference stage")
    print(f"{'route':<29}{'':<9}{'depart':>7}{'arrive':>7}{'tof_h':>9}{'dv_dep':>7}{'dv_arr':>7}{'total':>7}"
          f"{'vinf_d':>7}{'vinf_a':>7}{'offpl':>6}" + "".join(f"{s:>11}" for s in STAGES))
    for d in a.dest or DESTS:
        for o in a.origin or ORIGINS:
            tof = tuple(a.tof) if a.tof else None
            w = best_windows(cat, o, d, t0, a.horizon, tof, a.dv_limit, 1.25, top=a.top)
            rows = [(f"best {i + 1}" + ("*" if w.cut_off(x) else ""), x)
                    for i, x in enumerate(w.best) if x.dv_total <= 2.0 * w.best[0].dv_total]
            if w.fastest:
                rows.append((f"<{w.dv_limit:.2f}", w.fastest))
            for label, x in rows:
                print(f"{o + ' > ' + d:<29}{label:<9}{x.depart_tick:>7}{x.arrive_tick:>7}{x.tof_hours:>9.1f}"
                      f"{x.dv_dep:>7.3f}{x.dv_arr:>7.3f}{x.dv_total:>7.3f}{x.v_inf_dep:>7.3f}{x.v_inf_arr:>7.3f}"
                      f"{x.off_plane_deg:>6.1f}" + "".join(f"{payload(x.dv_total, s).payload_t:>11.1f}"
                                                           for s in STAGES.values()))
    print("* cut off by the search range: still improving at its edge.  <x: shortest flight under x km/s.\n"
          "offpl: degrees between the departure asymptote and the origin orbit's plane (not charged).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
