"""Local twin of the powered_descent phase on an airless body (docs: physics 4.1 and 4.3), 0.5 s polar RK4.

    python tools/descent.py fly   flight_sw/descent_v1.py [--payload 30] [--fuel 25] [--trace]
    python tools/descent.py least flight_sw/descent_v1.py [--payloads 0,5,15,30,50,80]
    python tools/descent.py sweep flight_sw/descent_v1.py [-n 600]
    python tools/descent.py stand flight_sw/descent_v1.py --cases '[{"payload_mass_t": 30, "fuel_fraction": 0.1}]' --max-runs 1

`stand` is the only command that uses the network: $2,000 of game money per run. It logs to data/stand_runs.jsonl like
tools/stand.py, never repeats a run, and stops when the file holds DESCENT_CAP descents.

Measured on the stand (lifter_heavy_v1):
  D1 it starts at 100 km in a circular orbit: v_t 1,633.849 m/s, v_r 0. The surface-relative speed is v_t - 4.62.
  D2 only the second stage flies, with 240 t x fuel_fraction of propellant. Its dry mass is 9.432 t + 0.075 t per tonne
     loaded: the stand builds a smaller tank for a smaller load, although the docs say the dry mass is kept.
     The full-size stage would be 27.43 t. Isp 463.79 s.
  D3 the flight is cut off as a failure at 2,400 s, so the 3,480 s half-orbit transfer does not fit.
  D4 below 800 m a divert command D (m/s) lowers the slope by 0.369 D degrees per second, not below 2 degrees, and burns
     m D / (320 g0) per second. `dv` here is engine thrust only.
  D5 the acceleration from thrust uses the mass at the start of the step. With that the twin repeats the stand digit for
     digit (touchdown speed, delta-v, fuel left, time).
"""
import argparse
import hashlib
import json
import math
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import twin  # noqa: E402

G0, DT, T_MAX = 9.80665, 0.5, 2400.0
MU, R_BODY, ROT = 4.9048695e12, 1_737_400.0, 4.62
TANK_T, DRY_T, TANK_FRAC = 240.0, 9.4324, 0.075
FULL_DRY_T = DRY_T + TANK_FRAC * TANK_T      # the same stage with its full-size tank
STAGE = twin.Stage("S2", "hydrolox", TANK_T, 6, 600.0, 78.0)
LOG = ROOT / "data" / "stand_runs.jsonl"
DESCENT_CAP = 25
DIVERT_DEG, DIVERT_ISP, SLOPE_MIN, SLOPE_MAX = 0.3692, 320.0, 2.0, 28.0
PAYLOADS = (0.0, 5.0, 15.0, 30.0, 50.0, 80.0)


@dataclass(frozen=True)
class Body:
    """A small body. Published: gravity, the touchdown limit and that the grapple must be armed below 40 m on it.
    Not published: the radius of a scanned body, the height the descent starts from, and its rotation."""
    id: str
    g_ms2: float
    radius_m: float
    rot_ms: float = 0.05

    @property
    def mu(self):
        return self.g_ms2 * self.radius_m ** 2

    @property
    def limit(self):
        return 7.5 if self.g_ms2 >= 0.05 else min(4.5, max(1.2, 0.45 * math.sqrt(2 * self.g_ms2 * self.radius_m)))


def dry_of(fuel_t):
    return DRY_T + TANK_FRAC * fuel_t


@dataclass
class Case:
    payload_t: float = 0.0
    fuel_t: float = 24.0
    dry_t: float = 0.0              # 0: what the stand gives this fuel load
    alt_m: float = 100_000.0
    dvr_ms: float = 0.0             # start speed against the circular orbit at alt_m
    dvt_ms: float = 0.0
    thrust: float = 1.0
    thrust_known: bool = True       # telemetry shows the real thrust, or the nominal one
    isp: float = 1.0
    slope_deg: float = 10.4
    boulders: float = 0.46
    body: object = None             # None: the Moon


def fly(step, c, trace=None):
    body = c.body or Body("moon", MU / R_BODY ** 2, R_BODY, ROT)
    R, mu, rot, limit, micro = body.radius_m, MU if c.body is None else body.mu, body.rot_ms, body.limit, body.g_ms2 < 0.05
    f_vac = STAGE.engines * STAGE.thrust_vac_kn * 1000.0
    isp = STAGE.isp_vac() * c.isp
    ve = isp * G0
    r = R + c.alt_m
    y = (r, 0.0, c.dvr_ms, math.sqrt(mu / r) + c.dvt_ms, c.fuel_t * 1000.0)
    base = ((c.dry_t or dry_of(c.fuel_t)) + c.payload_t) * 1000.0
    mem, t, dv, peak_g, slope, side_t, armed = {}, 0.0, 0.0, 0.0, c.slope_deg, 0.0, False
    shown = f_vac * (c.thrust if c.thrust_known else 1.0) / 1000.0
    while t < T_MAX:
        r, th, vr, vt, fuel = y
        m = base + fuel
        vh = vt - rot
        telem = {"phase": "powered_descent", "body_id": body.id, "t": t, "alt_m": r - R, "r_m": r, "body_radius_m": R, "body_mu_m3_s2": mu,
                 "body_g_ms2": 1.625 if c.body is None else body.g_ms2, "local_g_ms2": mu / r ** 2, "rot_vel_ms": rot, "v_radial_ms": vr, "v_tangential_ms": vt, "v_rel_tangential_ms": vh,
                 "v_surface_ms": math.hypot(vr, vh), "mass_t": m / 1000.0, "stage_fuel_t": fuel / 1000.0, "engine_count": STAGE.engines, "min_throttle": 0.32,
                 "max_thrust_kn": shown, "single_engine_thrust_kn": shown / STAGE.engines, "isp_eff_s": isp, "max_touchdown_speed_ms": limit,
                 "terrain_slope_deg": slope, "boulder_hazard": c.boulders}
        cmd = step(telem, mem) or {}
        armed = r - R < 40.0 and cmd.get("anchor_grapple") is True
        thr = cmd.get("throttle", 0.0) or 0.0
        f = 0.0
        if thr > 0.0 and fuel > 0.0:
            k = min(STAGE.engines, max(1, int(cmd.get("active_engines", STAGE.engines))))
            f = f_vac * c.thrust * min(1.0, max(0.32, thr)) * k / STAGE.engines
        p = math.radians(min(180.0, max(-180.0, cmd.get("pitch_deg", 90.0))))
        fr, ft, mdot = f * math.sin(p), f * math.cos(p), -f / ve

        def deriv(s):
            return (s[2], s[3] / s[0] - rot / R, fr / m - mu / s[0] ** 2 + s[3] ** 2 / s[0], ft / m - s[2] * s[3] / s[0], mdot)

        k1 = deriv(y)
        k2 = deriv([a + DT / 2 * b for a, b in zip(y, k1)])
        k3 = deriv([a + DT / 2 * b for a, b in zip(y, k2)])
        k4 = deriv([a + DT * b for a, b in zip(y, k3)])
        new = [a + DT / 6 * (p1 + 2 * p2 + 2 * p3 + p4) for a, p1, p2, p3, p4 in zip(y, k1, k2, k3, k4)]
        new[4] = max(0.0, new[4])
        dv += f / m * DT
        peak_g = max(peak_g, f / m / G0)
        if trace is not None:
            trace.append((t, r - R, vr, vh, m / 1000.0, thr, cmd.get("active_engines", 0) if thr else 0, cmd.get("pitch_deg", 90.0)))
        side = min(12.0, max(0.0, cmd.get("divert_cmd_ms", 0.0) or 0.0))
        if side > 0.0 and r - R < 800.0 and new[4] > 0.0:
            slope = max(min(slope, SLOPE_MIN), slope - DIVERT_DEG * side * DT)
            lost = min(new[4], (base + new[4]) * side * DT / (DIVERT_ISP * G0))
            new[4] -= lost
            side_t += lost / 1000.0
        t += DT
        y = new
        if y[0] <= R:
            vs = math.hypot(y[2], y[3] - rot)
            ok = vs <= limit and slope <= SLOPE_MAX and (armed or not micro)
            why = "landed" if ok else f"tipped over on a slope of {slope:.0f} deg" if vs <= limit and slope > SLOPE_MAX else "bounced off: no grapple" if vs <= limit else ("out of fuel, " if y[4] <= 0.0 else "") + f"hit the ground at {vs:.1f} m/s"
            return {"ok": ok, "why": why, "touchdown": vs, "slope": slope, "t": t, "fuel_left_t": y[4] / 1000.0, "used_t": c.fuel_t - y[4] / 1000.0, "divert_t": side_t, "dv": dv, "peak_g": peak_g}
        if y[0] > R + 400_000.0:
            break
    return {"ok": False, "why": f"not down after {t:.0f} s", "touchdown": 999.0, "slope": slope, "t": t, "fuel_left_t": y[4] / 1000.0, "used_t": c.fuel_t - y[4] / 1000.0, "divert_t": side_t, "dv": dv, "peak_g": peak_g}


def least_fuel(step, payload, dry_t=0.0, reserve_t=0.01, **kw):
    """Smallest fuel load that lands with the engines still fed, to 10 kg. Every larger load up to 3 percent more must land too."""
    f = top = round(1.05 * fuel_for(payload, dry_t), 2)
    while f > 0.0:
        r = fly(step, Case(payload_t=payload, fuel_t=f, dry_t=dry_t, **kw))
        if not r["ok"] or r["fuel_left_t"] < reserve_t:
            return round(f + 0.01, 2)
        f = round(f - max(0.01, 0.3 * (r["fuel_left_t"] - 0.01 * f)), 2)
    return top


def fuel_for(payload, dry_t=0.0, dv=1760.0):
    """Fuel for `dv` by the rocket equation. On the stand the dry mass grows with the fuel load."""
    k = math.exp(dv / (STAGE.isp_vac() * G0)) - 1.0
    return k * (dry_t + payload) if dry_t else k * (DRY_T + payload) / (1.0 - TANK_FRAC * k)


def shaken(seed):
    r = random.Random(seed)
    payload = r.uniform(0.0, 80.0) if r.random() < 0.7 else r.choice(PAYLOADS)
    dry = r.choice([DRY_T + 1.0, FULL_DRY_T]) * r.uniform(0.97, 1.1)
    need = fuel_for(payload, dry)
    return Case(payload_t=payload, dry_t=dry, fuel_t=min(TANK_T, need * r.choice([r.uniform(1.02, 1.1), r.uniform(1.1, 2.0), r.uniform(2.0, 5.0)])),
                alt_m=100_000.0 + r.uniform(-15_000.0, 15_000.0), dvr_ms=r.uniform(-15.0, 15.0), dvt_ms=r.uniform(-15.0, 15.0),
                thrust=r.uniform(0.99, 1.01), thrust_known=r.random() < 0.5, slope_deg=r.uniform(0.0, 40.0), boulders=r.random())


def small(seed):
    """A small body and a ship, both within what is not known about them."""
    r = random.Random(seed)
    g = 10 ** r.uniform(-4.3, -2.2)
    radius = 10 ** r.uniform(1.7, 4.0)
    body = Body("ast", g, radius, r.uniform(-0.8, 0.8) * math.sqrt(g * radius))         # spun any faster it would fly apart
    fuel = r.uniform(12.0, 60.0)
    return Case(payload_t=r.uniform(26.0, 60.0), fuel_t=fuel, dry_t=r.choice([0.0, FULL_DRY_T]), alt_m=10 ** r.uniform(3.3, 5.0), dvr_ms=r.uniform(-2.0, 2.0), dvt_ms=r.uniform(-2.0, 2.0),
                thrust=r.uniform(0.99, 1.01), thrust_known=r.random() < 0.5, slope_deg=r.uniform(0.0, 40.0), boulders=r.random(), body=body)


def _one(a):
    path, seed = a
    c = shaken(seed)
    return seed, fly(twin.load_script(path), c), c


def sweep(path, n, workers=3):
    with ProcessPoolExecutor(workers) as ex:
        return list(ex.map(_one, [(path, i) for i in range(n)], chunksize=10))


def stand(path, cases, blueprint, max_runs):
    sys.path.insert(0, str(ROOT))
    from ground_segment.client import SpaceRaceClient
    src = Path(path).read_text()
    rows = [json.loads(line) for line in LOG.open()] if LOG.exists() else []
    past, total, api, runs = {x["key"] for x in rows}, sum(x["phase"] == "descent" for x in rows), SpaceRaceClient(), 0
    for case in cases:
        body = {"blueprint_id": blueprint, "phase": "powered_descent", "script": src, **case}
        key = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:16]
        if key in past:
            print("already run:", case)
            continue
        if runs >= max_runs or total + runs >= DESCENT_CAP:
            print("run limit reached")
            break
        runs += 1
        res = api.flight_stand(body)
        with LOG.open("a") as f:
            f.write(json.dumps({"key": key, "blueprint": blueprint, "phase": "descent", "script": Path(path).name, "case": case, "result": res}) + "\n")
        last = (res.get("telemetry") or [{}])[-1]
        print(json.dumps({"case": case, "outcome": res["outcome"], "td": res.get("touchdown_speed_ms"), "dv": res.get("delta_v_expended_ms"), "left": res.get("propellant_remaining_t"),
                          "used": res.get("propellant_used_t"), "t": res.get("flight_time_s"), "g": res.get("peak_g_load"), "why": res.get("diagnostic"), "events": res.get("events"), "last": last}))


def show(r):
    return {k: round(v, 3) if isinstance(v, float) else v for k, v in r.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["fly", "least", "sweep", "stand"])
    ap.add_argument("script")
    ap.add_argument("--payload", type=float, default=0.0)
    ap.add_argument("--fuel", type=float, default=0.0, help="t; 0 means 5 percent more than 1,760 m/s needs")
    ap.add_argument("--payloads", default=",".join(f"{p:g}" for p in PAYLOADS))
    ap.add_argument("--trace", action="store_true")
    ap.add_argument("-n", type=int, default=600)
    ap.add_argument("--cases", default="[]")
    ap.add_argument("--max-runs", type=int, default=1)
    ap.add_argument("--blueprint", default="lifter_heavy_v1")
    a = ap.parse_args()
    if a.cmd == "stand":
        stand(a.script, json.loads(a.cases), a.blueprint, a.max_runs)
        return 0
    if a.cmd == "sweep":
        out = sweep(a.script, a.n)
        bad = [o for o in out if not o[1]["ok"]]
        good = sorted(o[1]["touchdown"] for o in out if o[1]["ok"])
        print(f"{len(good)}/{len(out)} landed; touchdown median {good[len(good) // 2]:.2f}, worst {good[-1]:.2f} m/s; dv mean {sum(o[1]['dv'] for o in out) / len(out):.0f}, most {max(o[1]['dv'] for o in out):.0f} m/s; longest {max(o[1]['t'] for o in out):.0f} s")
        for seed, r, c in bad[:8]:
            print(" ", seed, r["why"], f"dv {r['dv']:.0f}, fuel left {r['fuel_left_t']:.2f} t", c)
        return 1 if bad else 0
    step = twin.load_script(a.script)
    if a.cmd == "least":
        for p in map(float, a.payloads.split(",")):
            f = least_fuel(step, p)
            full = least_fuel(step, p, FULL_DRY_T)
            print(f"payload {p:4.0f} t: least fuel {f:6.2f} t ({f / TANK_T:.4f} of the tank), with the full-size {FULL_DRY_T:.1f} t stage {full:6.2f} t", show(fly(step, Case(payload_t=p, fuel_t=f))))
        return 0
    tr = []
    print(show(fly(step, Case(payload_t=a.payload, fuel_t=a.fuel or fuel_for(a.payload, dv=1760.0) * 1.05), tr)))
    if a.trace:
        for i, x in enumerate(tr):
            if x[5] or i > len(tr) - 30:
                print("t %7.1f alt %9.1f vr %8.2f vh %8.2f m %7.2f thr %.2f x%d pitch %7.2f" % x)
    return 0


if __name__ == "__main__":
    sys.exit(main())
