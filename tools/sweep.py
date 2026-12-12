"""Dispersion sweep of a flight script in the local twin.

    python tools/sweep.py [script] [--seeds0 50] [--seeds 20] [--targets 220,400]
                          [--wind-max 25] [--verbose] [--no-robust]

Default: 50 seeds at 0 t payload, 20 each at 5 t and 10 t, for each target
altitude, with live wind shear sampled uniformly in [0, wind-max] per seed
(every 5th seed flies the live_wind == 0 jet-stream branch). Then a set of
robustness cases (mass uncertainty, telem keys missing, engine model variant).
Exit code 0 only if every flight reaches orbit.
"""
import argparse
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import twin  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
AMBIGUOUS_KEYS = ("body_mu_m3_s2", "apoapsis_m", "periapsis_m", "target_orb_vel_ms",
                  "max_accel_ms2", "twr_local", "stopping_dist_m", "gravity_ms2")


def wind_for_seed(seed, wind_max):
    if seed % 5 == 0:
        return 0.0
    return random.Random(1000003 * seed + 17).uniform(0.0, wind_max)


def fly(step_fn, payload, target_km, seed, wind, **kw):
    veh = twin.Vehicle(payload_t=payload)
    for k in ("fairing_mass_t", "bus_mass_t"):
        if k in kw:
            setattr(veh, k, kw.pop(k))
    dry_scale = kw.pop("dry_scale", 1.0)
    cfg = twin.RunCfg(target_alt_m=target_km * 1000.0, seed=seed, live_wind_ms=wind, **kw)
    tw = twin.Twin(veh, twin.Site(), cfg)
    tw.dry_kg = [d * dry_scale for d in tw.dry_kg]
    return tw.fly(step_fn)


def summarize(label, results, verbose=False):
    ok = [r for r in results if r["ok"]]
    line = "%-34s %3d/%-3d" % (label, len(ok), len(results))
    if ok:
        peri = [r["periapsis_km"] for r in ok]
        apo = [r["apoapsis_km"] for r in ok]
        s2 = [r["prop_left_t"][1] for r in ok]
        line += "  peri %6.1f/%6.1f  apo %6.1f/%6.1f/%6.1f  eccMax %.4f  Qmax %5.0f  QaMax %5.0f  gMax %4.2f  S2left %5.1f/%5.1f" % (
            min(peri), statistics.median(peri), min(apo), statistics.median(apo), max(apo),
            max(r["ecc"] for r in ok),
            max(r["peak_q_pa"] for r in results), max(r["peak_q_sin_aoa_pa"] for r in results),
            max(r["peak_g"] for r in results), min(s2), statistics.median(s2))
        line += "  autoSECO %d" % sum(1 for r in ok if r["reason"].startswith("auto"))
    print(line)
    for r in results:
        if not r["ok"] or verbose:
            d = r["dispersions"]
            print("    %s seed=%s wind=%.1f atm=%.4f thr=%.4f wdisp=%+.2f -> %s t=%.1f apo=%.1f peri=%.1f Q=%.0f g=%.2f S2=%.1f %s" % (
                "FAIL" if not r["ok"] else "ok  ", d["seed"], d["live_wind_ms"], d["atm"], d["thrust"], d["wind"],
                r["outcome"], r["t_s"], r["apoapsis_km"], r["periapsis_km"], r["peak_q_pa"], r["peak_g"],
                r["prop_left_t"][1], "" if r["ok"] else "[" + str(r["reason"]) + "]"))
    return len(ok), len(results)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("script", nargs="?", default=str(ROOT / "flight_sw" / "ascent_v1.py"))
    ap.add_argument("--seeds0", type=int, default=50, help="seeds at 0 t payload")
    ap.add_argument("--seeds", type=int, default=20, help="seeds at 5 t and 10 t payload")
    ap.add_argument("--targets", default="220,400", help="target_alt_m values to try, km")
    ap.add_argument("--wind-max", type=float, default=25.0)
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--no-robust", action="store_true")
    a = ap.parse_args(argv)

    try:
        step_fn = twin.load_script(a.script)
    except ValueError as exc:
        print(exc)
        return 2
    targets = [float(x) for x in a.targets.split(",")]
    tot_ok = tot_n = 0
    print("columns: pass/total | periapsis min/median km | apoapsis min/median/max km | max ecc | worst peak Q Pa |")
    print("         worst Q*sin(aoa) Pa (limit 16200) | worst peak g | Stage-2 propellant left min/median t |")
    print("         autoSECO = flights the twin ended by the 4-settled-steps rule before the script's own cut-off")
    print("== dispersion sweep (seeded atm/thrust/wind, live wind 0..%.0f m/s) ==" % a.wind_max)
    for tgt in targets:
        for payload, n in ((0.0, a.seeds0), (5.0, a.seeds), (10.0, a.seeds)):
            res = [fly(step_fn, payload, tgt, s, wind_for_seed(s, a.wind_max)) for s in range(1, n + 1)]
            k, m = summarize("payload %4.1f t target %3.0f km" % (payload, tgt), res, a.verbose)
            tot_ok += k
            tot_n += m

    if not a.no_robust:
        print("== robustness (10 seeds each, target %.0f km) ==" % targets[0])
        tgt = targets[0]
        cases = [
            ("nominal unseeded, no wind", 0.0, dict(), [None]),
            ("nominal unseeded, wind 6.82", 0.0, dict(), ["w6.82"]),
            ("payload 13.5 t (cargo cap)", 13.5, dict(), None),
            ("bus 1.5 t, fairing 1.0 t", 0.0, dict(bus_mass_t=1.5, fairing_mass_t=1.0), None),
            ("bus 8 t, fairing 3 t, 10 t pl", 10.0, dict(bus_mass_t=8.0, fairing_mass_t=3.0), None),
            ("stage dry masses +15%, 10 t pl", 10.0, dict(dry_scale=1.15), None),
            ("stage dry masses -15%", 0.0, dict(dry_scale=0.85), None),
            ("thrust -3% (thrust_disp 0.97)", 10.0, dict(thrust_disp=0.97), None),
            ("thrust +3% (thrust_disp 1.03)", 0.0, dict(thrust_disp=1.03), None),
            ("atm +5% dense, wind 30", 0.0, dict(atm_disp=1.05), ["w30"]),
            ("wind 30 m/s headwind (disp -1)", 0.0, dict(wind_disp=-1.0), ["w30"]),
            ("wind 41 m/s (1.65x override)", 5.0, dict(), ["w41"]),
            ("ambiguous telem keys removed", 5.0, dict(omit_telem=AMBIGUOUS_KEYS), None),
            ("engine frozen at step start", 5.0, dict(thrust_frozen_at_step_start=True), None),
            ("no server auto-SECO (old doc)", 5.0, dict(auto_seco=False), None),
            ("no auto-SECO, 0 t, bus 1.5 t", 0.0, dict(auto_seco=False, bus_mass_t=1.5), None),
            ("target_alt 150 km", 5.0, dict(), ["t150"]),
            ("target_alt 600 km", 5.0, dict(), ["t600"]),
        ]
        for label, payload, kw, special in cases:
            res = []
            seeds = range(1, 11)
            t_use = tgt
            wind_fix = None
            if special == [None]:
                seeds = [None]
            elif special:
                tag = special[0]
                if tag.startswith("w"):
                    wind_fix = float(tag[1:])
                    if label.startswith("nominal"):
                        seeds = [None]
                elif tag.startswith("t"):
                    t_use = float(tag[1:])
            for s in seeds:
                w = wind_fix if wind_fix is not None else (0.0 if s is None else wind_for_seed(s, a.wind_max))
                res.append(fly(step_fn, payload, t_use, s, w, **dict(kw)))
            k, m = summarize(label, res, a.verbose)
            tot_ok += k
            tot_n += m

    print("TOTAL: %d/%d flights reached orbit" % (tot_ok, tot_n))
    return 0 if tot_ok == tot_n else 1


if __name__ == "__main__":
    sys.exit(main())
