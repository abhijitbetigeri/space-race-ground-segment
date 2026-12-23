"""Local twin of the atmospheric reentry phase (docs: physics 4.2 and 4.3), 0.5 s polar RK4.

    python tools/reentry.py flight_sw/reentry_v1.py [--cargo 20] [--fuel 6] [--sweep 1000]

Where the published rules are silent:
  R1 entry interface at 120 km, speed 1.03 v_circ, flight path -3.5 deg (the stand's defaults; altitude is a guess).
  R2 thrust acts against the air-relative velocity: the phase has no pitch command.
  R3 chutes, measured on the stand from 0 to 54 t of cargo: they open whatever the mass once the ship is below about
     72 m/s, and add drag until the total is 3,600 m2 of C_d*A (15.6 m/s at 42 t, 19.5 m/s at 75 t near the ground).
     The stand reported 12.5 g at 42 t, 10.2 g at 22 t; the load is read half way through the opening step.
  R4 one engine model, the ascent one, with the nozzle back-pressure loss.
The sweep varies each guess, so a pass does not hang on any single one of them.
"""
import argparse
import math
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import twin  # noqa: E402

G0, DT = 9.80665, 0.5


@dataclass
class Ship:
    dry_t: float = 10.0             # with the shield, the stand flies 14.1 t dry
    shield_t: float = 2.6
    shield_d_m: float = 9.0
    ablator_t: float = 1.5
    lift_to_drag: float = 0.3
    chutes: bool = True
    chute_area_m2: float = 3600.0
    chute_speed_ms: float = 72.0
    cargo_t: float = 20.0
    fuel_t: float = 6.0
    stage: twin.Stage = field(default_factory=lambda: twin.Stage("S2", "hydrolox", 240.0, 6, 600.0, 78.0))


@dataclass
class Case:
    alt_m: float = 120_000.0
    speed_ms: float = 1.03 * 7772.5
    fpa_deg: float = -3.5
    elevation_m: float = 1000.0
    rot_ms: float = 351.0
    rho: float = 1.0
    thrust: float = 1.0
    drag: float = 1.0
    wind_ms: float = 0.0
    lag: int = 0                    # commands arrive this many steps late
    drop: float = 0.0               # chance that one step's telemetry repeats the previous one
    seed: int = 0


def fly(step, ship, c, trace=None):
    b = twin.Body()
    area = math.pi * (ship.shield_d_m / 2) ** 2
    r_n = max(0.5, 0.45 * ship.shield_d_m)
    f_vac = ship.stage.engines * ship.stage.thrust_vac_kn * 1000.0
    isp_vac = ship.stage.isp_vac()
    rng = random.Random(c.seed)
    atm = twin.Twin(site=twin.Site(elevation_m=c.elevation_m), cfg=twin.RunCfg(atm_disp=c.rho, live_wind_ms=abs(c.wind_ms), wind_disp=math.copysign(0.5, c.wind_ms)))
    v = c.speed_ms
    s = [b.radius_m + c.alt_m, v * math.sin(math.radians(c.fpa_deg)), v * math.cos(math.radians(c.fpa_deg)), ship.fuel_t * 1000.0, ship.ablator_t * 1000.0]
    base = (ship.dry_t + ship.shield_t + ship.cargo_t) * 1000.0
    mem, queue, last, t, peak_g, peak_q, g_now, x = {}, [], None, 0.0, 0.0, 0.0, 0.0, 0.0

    def air(r, vr, vt):
        rho, p, a = atm.atmosphere(r - b.radius_m)
        vat = vt - c.rot_ms * r / b.radius_m - (atm.wind(r - b.radius_m) if rho > 0 and c.wind_ms else 0.0)
        return rho, p, a, vat, math.hypot(vr, vat)

    opened = []

    def deriv(y, cmd):
        r, vr, vt, fuel, abl = y
        m = base + max(0.0, fuel) + max(0.0, abl)
        rho, p, a, vat, va = air(r, vr, vt)
        aoa = twin.clamp(cmd.get("aoa_cmd_deg", 0.0), -30.0, 30.0)
        cd = (1.35 + 0.95 * abs(aoa) / 30.0) * c.drag
        d0 = 0.5 * rho * va * va * cd * area
        open_ = 1.0 if opened else 0.0
        d = d0 + 0.5 * rho * va * va * ship.chute_area_m2 * open_
        lift = d0 * ship.lift_to_drag * aoa / 30.0 * math.cos(math.radians(cmd.get("bank_deg", 0.0)))
        eta = max(0.2, 1.0 - twin.clamp(p / 101325.0 * (0.045 + 0.0072 * ship.stage.eps), 0.0, 0.72))
        th = cmd.get("throttle", 0.0) or 0.0
        f = 0.0
        if th > 0 and fuel > 0:
            f = f_vac * eta * c.thrust * twin.clamp(th, 0.32, 1.0) * twin.clamp(cmd.get("active_engines", ship.stage.engines), 1, ship.stage.engines) / ship.stage.engines
        u = (vr / va, vat / va) if va > 1e-6 else (-1.0, 0.0)
        fr, ft = -(d + f) * u[0] + lift, -(d + f) * u[1]
        q = b.k_sg * math.sqrt(rho / r_n) * va ** 3
        if va > 9500:
            q += 1.6e4 * (rho / 0.002) ** 1.2 * ((va - 8500.0) / 1800.0) ** 5 * min(4.0, r_n)
        burn = (q - 140000.0) * area / 1.8e7 if q > 140000.0 and abl > 0 else 0.0
        return (vr, fr / m - b.mu / r ** 2 + vt * vt / r, ft / m - vr * vt / r, -f / (isp_vac * eta * G0), -burn), math.hypot(fr, ft) / (m * G0), q

    while t < 3000.0:
        r, vr, vt, fuel, abl = s
        rho, p, a, vat, va = air(r, vr, vt)
        alt = r - b.radius_m
        if ship.chutes and not opened and alt < 6000.0 and va < ship.chute_speed_ms:
            opened.append(t)
        m = base + max(0.0, fuel) + max(0.0, abl)
        eta = max(0.2, 1.0 - twin.clamp(p / 101325.0 * (0.045 + 0.0072 * ship.stage.eps), 0.0, 0.72))
        telem = {"phase": "atmospheric_reentry", "t": t, "alt_m": alt, "r_m": r, "body_radius_m": b.radius_m, "body_mu_m3_s2": b.mu, "body_g_ms2": b.g0,
                 "local_g_ms2": b.mu / r ** 2, "v_radial_ms": vr, "v_tangential_ms": vt, "v_surface_ms": math.hypot(vr, vt - c.rot_ms * r / b.radius_m),
                 "v_air_ms": va, "g_load": g_now, "mass_t": m / 1000.0, "stage_fuel_t": max(0.0, fuel) / 1000.0, "engine_count": ship.stage.engines,
                 "single_engine_thrust_kn": f_vac * eta / ship.stage.engines / 1000.0, "max_thrust_kn": f_vac * eta / 1000.0, "isp_eff_s": isp_vac * eta,
                 "ablator_remaining_t": max(0.0, abl) / 1000.0, "mach": va / a, "dyn_pressure_pa": 0.5 * rho * va * va, "chute_max_mass_t": 14.0, "min_throttle": 0.32}
        if last is not None and rng.random() < c.drop:
            telem = last
        last = telem
        queue.append(step(dict(telem), mem) or {})
        cmd = queue.pop(0) if len(queue) > c.lag else {}
        k1, g1, q1 = deriv(s, cmd)
        k2, _, _ = deriv([y + DT / 2 * k for y, k in zip(s, k1)], cmd)
        k3, _, _ = deriv([y + DT / 2 * k for y, k in zip(s, k2)], cmd)
        k4, g4, q4 = deriv([y + DT * k for y, k in zip(s, k3)], cmd)
        new = [y + DT / 6 * (a1 + 2 * a2 + 2 * a3 + a4) for y, a1, a2, a3, a4 in zip(s, k1, k2, k3, k4)]
        new[3], new[4] = max(0.0, new[3]), max(0.0, new[4])
        g_now, t = deriv(new, cmd)[1], t + DT
        mid = deriv([(y + z) / 2 for y, z in zip(s, new)], cmd)[1]
        peak_g, peak_q = max(peak_g, g_now, mid), max(peak_q, q1, q4)
        if trace is not None:
            trace.append((t, alt, va, vr, g_now, fuel / 1000, cmd.get("throttle", 0.0), cmd.get("active_engines", 0)))
        res = {"t": t, "peak_g": peak_g, "peak_q": peak_q, "fuel_left_t": new[3] / 1000, "ablator_left_t": new[4] / 1000, "mass_t": m / 1000}
        if max(g_now, mid) > 14.5:
            return dict(res, ok=False, why=f"load {max(g_now, mid):.1f} g")
        if new[4] <= 0 and max(q1, q4) > 220000.0:
            return dict(res, ok=False, why="heat shield burned through")
        if new[0] > b.radius_m + 400_000:
            return dict(res, ok=False, why="skipped out")
        if new[0] <= b.radius_m:
            w = (alt / max(1e-6, r - new[0]))
            vs = math.hypot(vr + w * (new[1] - vr), (vt + w * (new[2] - vt)) - c.rot_ms)
            return dict(res, ok=vs <= 8.0, touchdown=vs, why="landed" if vs <= 8.0 else f"hit the ground at {vs:.1f} m/s")
        s = new
    return {"ok": False, "why": "still flying after 3000 s", "peak_g": peak_g, "peak_q": peak_q, "t": t, "fuel_left_t": s[3] / 1000}


def shaken(ship, seed, wind=0.0):
    """One randomised case: every guess and every tolerance moves at once."""
    r = random.Random(seed)
    s = replace(ship, dry_t=ship.dry_t * r.uniform(0.95, 1.1), shield_t=ship.shield_t * r.uniform(0.8, 1.6), cargo_t=ship.cargo_t * r.uniform(0.0, 1.0),
                lift_to_drag=ship.lift_to_drag * r.uniform(0.7, 1.0), fuel_t=ship.fuel_t * r.uniform(0.9, 1.0),
                chute_area_m2=ship.chute_area_m2 * r.uniform(0.85, 1.2), chute_speed_ms=r.uniform(64, 80))
    c = Case(alt_m=r.uniform(100e3, 125e3), speed_ms=r.uniform(7600, 8250), fpa_deg=r.uniform(-4.5, -2.5), elevation_m=r.choice([0.0, 5.0, 1000.0, 2200.0]),
             rot_ms=r.uniform(0.0, 465.0), rho=r.uniform(0.94, 1.06), thrust=r.uniform(0.96, 1.03), drag=r.uniform(0.8, 1.2), wind_ms=r.uniform(-wind, wind),
             lag=r.choice([0, 0, 0, 1]), drop=r.choice([0.0, 0.0, 0.05]), seed=seed)
    return s, c


def _one(a):
    path, ship, seed, wind = a
    s, c = shaken(ship, seed, wind)
    return seed, fly(twin.load_script(path), s, c), s, c


def sweep(path, ship, n, wind=0.0, workers=4):
    with ProcessPoolExecutor(workers) as ex:
        return list(ex.map(_one, [(path, ship, i, wind) for i in range(n)], chunksize=20))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("script")
    ap.add_argument("--cargo", type=float, default=20.0)
    ap.add_argument("--fuel", type=float, default=6.0)
    ap.add_argument("--shield-d", type=float, default=9.0)
    ap.add_argument("--sweep", type=int, default=0)
    ap.add_argument("--wind", type=float, default=0.0, help="largest live wind in the sweep, m/s")
    a = ap.parse_args()
    ship = Ship(cargo_t=a.cargo, fuel_t=a.fuel, shield_d_m=a.shield_d)
    tr = []
    print("nominal", {k: round(v, 2) if isinstance(v, float) else v for k, v in fly(twin.load_script(a.script), ship, Case(), tr).items()})
    if a.sweep:
        out = sweep(a.script, ship, a.sweep, a.wind)
        bad = [o for o in out if not o[1]["ok"]]
        print(f"{len(out) - len(bad)}/{len(out)} landed; least fuel left {min(o[1]['fuel_left_t'] for o in out):.2f} t; peak load {max(o[1]['peak_g'] for o in out):.1f} g")
        for seed, r, s, c in bad[:5]:
            print(" ", seed, r["why"], f"fuel {r['fuel_left_t']:.2f} t", s.cargo_t, c)
        return 1 if bad else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
