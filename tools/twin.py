"""Local "flight twin" of the Space Race ascent physics (SKILL.md section 4.1).

0.5 s polar RK4 over (r, theta, v_r, v_t, mass). Runs a VM flight script
(`def step(telem, mem):`) as ordinary Python after linting it.

    python tools/twin.py flight_sw/ascent_v1.py [--payload 5] [--target-alt-km 220]
                         [--seed 7] [--wind 12] [--trace out.csv] [--json]

ASSUMPTIONS (spec is silent; check against a real server trace first):
  A1 dry mass per stage = the spec's dry-mass FLOOR formula; it reproduces the
     server snapshot (S1 31.6272 t, S2 9.9887 t, Isp 356.558 / 463.791 s).
  A2 fairing 1.6154 t and frame/bus 4.2124 t (server snapshot: total dry 47.4433 t
     minus stages minus fairing); the bus is ASSUMED to ride with Stage 2 to orbit.
  A3 liftoff mass = sum(stage dry + prop) + fairing + bus + payload.
  A4 a stage that runs dry without `stage_sep` produces zero thrust and stays
     attached (no auto-staging). The script must command stage_sep itself.
  A5 `stage_sep` drops stage dry mass + residual propellant instantly; the
     throttle/pitch in the same command dict apply to the new stage in the
     same 0.5 s step. `stage_sep` on the last stage is ignored.
  A6 thrust, Isp and drag are evaluated inside each RK4 sub-stage (not frozen
     at step start); commands are held constant across the step.
  A7 after fairing jettison the same A_ref and fineness are kept and C_d is
     multiplied by 2.75 (the "16 m^2, f = 2.8" case is read as "blueprint has
     no fairing at all"). Jettison below atm_top latches max_q_limit to 14 kPa.
  A8 g_load = |thrust + drag| / (m * 9.80665).
  A9 RUD checks and the orbit rule are evaluated on the post-step state with
     the command that was just flown. Auto-SECO: 4 consecutive valid steps.
  A10 dispersion seeds use Python's random.Random(seed); they will NOT
     reproduce the server's seed -> (atm, thrust, wind) mapping.
  A11 mu = 3.986004418e14 (MU_EARTH), R = 6,371.0 km, pad at r = R (alt 0),
     elevation only shifts the atmosphere.
"""
import argparse
import json
import math
import random
import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lint_vm  # noqa: E402

G0 = 9.80665
DT = 0.5

PROPELLANTS = {  # base vac Isp (s), tank_mass_frac
    "kerolox": (342.0, 0.042),
    "methalox": (378.0, 0.048),
    "hydrolox": (455.0, 0.075),
}


@dataclass
class Body:
    body_id: str = "earth"
    mu: float = 3.986004418e14
    radius_m: float = 6_371_000.0
    g0: float = 9.80665
    rot_vel_eq_ms: float = 465.1
    temp0_k: float = 288.0
    gamma_r: float = 401.8
    rho0: float = 1.225
    p0: float = 101_325.0
    h_scale_m: float = 8_400.0
    atm_top_m: float = 110_000.0
    k_sg: float = 1.7415e-4
    jet_peak_m: float = 11_500.0
    jet_width_m: float = 4_200.0
    jet_amp_ms: float = 26.0
    parking_alt_m: float = 220_000.0


@dataclass
class Stage:
    name: str
    propellant: str
    prop_t: float
    engines: int
    thrust_vac_kn: float      # per engine
    eps: float
    reusable: bool = False
    dry_t: float = 0.0        # 0 -> dry-mass floor formula

    def isp_vac(self):
        base = PROPELLANTS[self.propellant][0]
        eps_norm = min(1.0, max(0.0, math.log(self.eps / 8.0) / math.log(15.0)))
        return base * (0.91 + 0.13 * eps_norm)

    def dry_mass_t(self):
        if self.dry_t > 0.0:
            return self.dry_t
        tank = PROPELLANTS[self.propellant][1]
        f_total = self.engines * self.thrust_vac_kn
        m_eng = max(f_total / 1150.0, 0.08 * self.engines)
        m_reuse = min(4.5, 0.6 + 0.012 * self.prop_t) if self.reusable else 0.0
        return max(0.6, self.prop_t * tank + m_eng + 0.004 * (self.eps - 8.0) + m_reuse + 0.45)


@dataclass
class Vehicle:
    stages: list = field(default_factory=lambda: [
        Stage("Booster-S1", "methalox", 410.0, 9, 890.0, 16.0, True),
        Stage("Upper-S2", "hydrolox", 110.0, 2, 580.0, 78.0, False),
    ])
    fairing_d_m: float = 4.8
    fairing_l_m: float = 12.5
    fairing_mass_t: float = 1.6154  # server snapshot (blueprint fairing mass)
    bus_mass_t: float = 4.2124      # server snapshot: total dry 47.4433 - stages - fairing; ASSUMED to ride with Stage 2
    max_q_pa: float = 54_000.0
    payload_t: float = 0.0


@dataclass
class Site:
    site_id: str = "earth_malindi"
    lat_deg: float = -2.996
    elevation_m: float = 8.0
    azimuth_deg: float = 90.0
    min_az_deg: float = 35.0
    max_az_deg: float = 145.0


@dataclass
class RunCfg:
    target_alt_m: float = 220_000.0     # ASSUMED: server supplies telem["target_alt_m"]
    seed: object = None                 # None -> nominal
    live_wind_ms: float = 0.0
    atm_disp: object = None             # explicit overrides (else from seed)
    thrust_disp: object = None
    wind_disp: object = None
    fuel_fraction: float = 1.0
    t_max_s: float = 1500.0
    omit_telem: tuple = ()              # keys to drop from telem (robustness tests)
    thrust_frozen_at_step_start: bool = False   # flip A6
    count_lines: bool = False
    auto_seco: bool = True              # False -> older doc: success only on script SECO


def clamp(x, lo, hi):
    return lo if x < lo else (hi if x > hi else x)


def dispersions(cfg):
    atm, thr, wind = 1.0, 1.0, 0.0
    if cfg.seed is not None:
        rng = random.Random(cfg.seed)
        atm = rng.uniform(0.985, 1.015)
        thr = rng.uniform(0.990, 1.010)
        wind = rng.uniform(-1.0, 1.0)
    if cfg.atm_disp is not None:
        atm = cfg.atm_disp
    if cfg.thrust_disp is not None:
        thr = cfg.thrust_disp
    if cfg.wind_disp is not None:
        wind = cfg.wind_disp
    return atm, thr, wind


def apsides(body, r, vr, vt):
    """Return (apo_alt, peri_alt, ecc, energy). apo = inf when unbound."""
    e_sp = 0.5 * (vr * vr + vt * vt) - body.mu / r
    h = r * vt
    ecc = math.sqrt(max(0.0, 1.0 + 2.0 * e_sp * h * h / (body.mu * body.mu)))
    if e_sp < 0.0:
        a = -body.mu / (2.0 * e_sp)
        return (a * (1.0 + ecc) - body.radius_m, a * (1.0 - ecc) - body.radius_m, ecc, e_sp)
    return (float("inf"), h * h / (body.mu * (1.0 + ecc)) - body.radius_m, ecc, e_sp)


class Twin:
    def __init__(self, vehicle=None, site=None, cfg=None, body=None):
        self.veh = vehicle or Vehicle()
        self.site = site or Site()
        self.cfg = cfg or RunCfg()
        self.body = body or Body()
        b, s, v = self.body, self.site, self.veh
        self.atm_disp, self.thrust_disp, self.wind_disp = dispersions(self.cfg)
        self.v_rot = b.rot_vel_eq_ms * math.cos(math.radians(s.lat_deg)) * math.sin(math.radians(s.azimuth_deg))
        self.elev = max(0.0, s.elevation_m)
        self.a_ref = math.pi * (max(1.0, v.fairing_d_m) / 2.0) ** 2
        fin = clamp(v.fairing_l_m / v.fairing_d_m, 1.5, 12.0)
        self.cd_base = clamp(0.34 / math.sqrt(fin), 0.14, 0.34)
        # mutable flight state
        self.stage_idx = 0
        self.prop_kg = [st.prop_t * 1000.0 * self.cfg.fuel_fraction for st in v.stages]
        self.dry_kg = [st.dry_mass_t() * 1000.0 for st in v.stages]
        self.fairing_attached = True
        self.q_limit = v.max_q_pa
        self.r = b.radius_m
        self.th = 0.0
        self.vr = 0.0
        self.vt = self.v_rot
        self.t = 0.0

    # ---------------- environment ----------------
    def atmosphere(self, alt_m):
        """(rho, p_amb, a_sound) at altitude above the pad surface."""
        b = self.body
        h = max(0.0, alt_m) + self.elev
        temp = max(190.0, b.temp0_k - 0.0055 * min(h, 12_000.0))
        a_snd = max(180.0, math.sqrt(b.gamma_r * temp))
        if h >= b.atm_top_m:
            return (0.0, 0.0, a_snd)
        h_eff = (1.04 if h < 12_000.0 else 0.90) * b.h_scale_m
        tau = clamp((b.atm_top_m - h) / 6000.0, 0.0, 1.0)
        dec = math.exp(-h / h_eff) * tau * self.atm_disp
        return (b.rho0 * dec, b.p0 * dec, a_snd)

    def wind(self, alt_m):
        b = self.body
        h = max(0.0, alt_m) + self.elev
        z = (h - b.jet_peak_m) / b.jet_width_m
        g = math.exp(-0.5 * z * z)
        live = self.cfg.live_wind_ms
        if live != 0.0:
            sign = -1.0 if self.wind_disp < -0.15 else 1.0
            fade = clamp((b.atm_top_m - h) / 35_000.0, 0.0, 1.0)
            return sign * live * (0.32 + 0.68 * g) * fade * (1.0 + 0.10 * self.wind_disp)
        return self.wind_disp * b.jet_amp_ms * g

    def cd(self, mach):
        c = self.cd_base + 0.28 * math.exp(-((mach - 1.05) / 0.32) ** 2)
        if mach > 1.25:
            c += 0.13 / math.sqrt(max(0.3, mach * mach - 0.85))
        return c * (1.0 if self.fairing_attached else 2.75)

    def air(self, r, vr, vt):
        """Air-relative quantities: dict(rho, p, a, w, vat, vair, q, mach)."""
        alt = r - self.body.radius_m
        rho, p, a_snd = self.atmosphere(alt)
        w = self.wind(alt) if rho > 0.0 else 0.0
        vat = vt - self.v_rot * (r / self.body.radius_m) - w
        vair = math.hypot(vr, vat)
        return {"rho": rho, "p": p, "a": a_snd, "w": w, "vat": vat, "vair": vair,
                "q": 0.5 * rho * vair * vair, "mach": vair / a_snd}

    def engine(self, p_amb):
        """(F_max_N all engines, Isp_eff_s) of the active stage at ambient pressure."""
        st = self.veh.stages[self.stage_idx]
        loss = clamp((p_amb / 101_325.0) * (0.045 + 0.0072 * st.eps), 0.0, 0.72)
        eta = max(0.20, 1.0 - loss)
        return (st.engines * st.thrust_vac_kn * 1000.0 * eta * self.thrust_disp, st.isp_vac() * eta)

    def mass_base_kg(self):
        """Everything except the active stage's propellant."""
        m = (self.veh.bus_mass_t + self.veh.payload_t) * 1000.0
        if self.fairing_attached:
            m += self.veh.fairing_mass_t * 1000.0
        for i in range(self.stage_idx, len(self.veh.stages)):
            m += self.dry_kg[i]
            if i > self.stage_idx:
                m += self.prop_kg[i]
        return m

    def mass_kg(self):
        return self.mass_base_kg() + self.prop_kg[self.stage_idx]

    # ---------------- dynamics ----------------
    def _deriv(self, r, vr, vt, m, ctl, m_base, frozen):
        b = self.body
        ar_ = self.air(r, vr, vt)
        drag = ar_["q"] * self.cd(ar_["mach"]) * self.a_ref
        if ar_["vair"] > 1e-9:
            d_r = -drag * vr / ar_["vair"]
            d_t = -drag * ar_["vat"] / ar_["vair"]
        else:
            d_r = d_t = 0.0
        thrust = mdot = 0.0
        if ctl["throttle"] > 0.0 and m - m_base > 0.0:
            f_max, isp = frozen if frozen else self.engine(ar_["p"])
            thrust = f_max * clamp(ctl["throttle"], 0.32, 1.0) * ctl["engines_frac"]
            mdot = thrust / (isp * G0)
        f_r = thrust * math.sin(ctl["pitch_rad"])
        f_t = thrust * math.cos(ctl["pitch_rad"])
        a_r = (f_r + d_r) / m - b.mu / (r * r) + vt * vt / r
        a_t = (f_t + d_t) / m - vr * vt / r
        g_load = math.hypot(f_r + d_r, f_t + d_t) / (m * G0)
        return (vr, vt / r - self.v_rot / b.radius_m, a_r, a_t, -mdot, g_load, thrust)

    def _rk4(self, ctl):
        r, th, vr, vt = self.r, self.th, self.vr, self.vt
        m_base = self.mass_base_kg()
        m = m_base + self.prop_kg[self.stage_idx]
        frozen = None
        if self.cfg.thrust_frozen_at_step_start:
            frozen = self.engine(self.air(r, vr, vt)["p"])
        k1 = self._deriv(r, vr, vt, m, ctl, m_base, frozen)
        h = 0.5 * DT
        k2 = self._deriv(r + h * k1[0], vr + h * k1[2], vt + h * k1[3], m + h * k1[4], ctl, m_base, frozen)
        k3 = self._deriv(r + h * k2[0], vr + h * k2[2], vt + h * k2[3], m + h * k2[4], ctl, m_base, frozen)
        k4 = self._deriv(r + DT * k3[0], vr + DT * k3[2], vt + DT * k3[3], m + DT * k3[4], ctl, m_base, frozen)

        def comb(i):
            return (DT / 6.0) * (k1[i] + 2.0 * k2[i] + 2.0 * k3[i] + k4[i])

        self.r = r + comb(0)
        self.th = th + comb(1)
        self.vr = vr + comb(2)
        self.vt = vt + comb(3)
        self.prop_kg[self.stage_idx] = max(0.0, m + comb(4) - m_base)
        if self.r < self.body.radius_m and self.t < 5.0:   # sitting on the pad
            self.r = self.body.radius_m
            self.vr = max(0.0, self.vr)
        self.t += DT
        return (max(k1[5], k4[5]), k1[6])   # (g_load over the step, thrust at step start)

    # ---------------- telemetry ----------------
    def telem(self, last):
        b = self.body
        st = self.veh.stages[self.stage_idx]
        r, vr, vt = self.r, self.vr, self.vt
        alt = r - b.radius_m
        a = self.air(r, vr, vt)
        f_max, isp = self.engine(a["p"])
        m = self.mass_kg()
        apo, peri, ecc, _ = apsides(b, r, vr, vt)
        v_rel_t = vt - self.v_rot * (r / b.radius_m)
        fpa = math.atan2(vr, a["vat"]) if a["vair"] > 15.0 else math.pi / 2.0
        aoa = min(math.pi, abs(last["pitch_rad"] - fpa)) if a["vair"] > 40.0 else 0.0
        heat = b.k_sg * math.sqrt(a["rho"] / 1.5) * a["vair"] ** 3
        tgt = self.cfg.target_alt_m
        accel = f_max / m
        g_loc = b.mu / (r * r)
        spd = math.hypot(vr, vt)
        t = {
            "phase": "ascent", "body_id": b.body_id, "t": self.t,
            "alt_m": alt, "r_m": r, "body_radius_m": b.radius_m, "body_mu_m3_s2": b.mu,
            "body_g_ms2": b.g0, "gravity_ms2": b.g0, "local_g_ms2": g_loc,
            "rot_vel_ms": self.v_rot, "escape_vel_ms": math.sqrt(2.0 * b.mu / b.radius_m),
            "target_alt_m": tgt, "target_orb_vel_ms": math.sqrt(b.mu / (b.radius_m + tgt)),
            "downrange_m": self.th * b.radius_m, "pad_error_m": abs(self.th * b.radius_m),
            "v_radial_ms": vr, "v_tangential_ms": vt, "v_rel_tangential_ms": v_rel_t,
            "v_surface_ms": math.hypot(vr, v_rel_t), "v_air_ms": a["vair"],
            "wind_shear_ms": a["w"], "orbital_speed_ms": spd, "speed_ms": spd,
            "apoapsis_m": apo if apo != float("inf") else 1e12, "periapsis_m": peri,
            "mach": a["mach"], "dyn_pressure_pa": a["q"], "max_q_limit_pa": self.q_limit,
            "aoa_deg": math.degrees(aoa), "atm_pressure_pa": a["p"],
            "heat_flux_wm2": 0.0 if self.fairing_attached else heat,
            "convective_heat_wm2": 0.0 if self.fairing_attached else heat,
            "radiative_heat_wm2": 0.0, "ablator_remaining_t": 0.0,
            "g_load": last["g_load"], "mass_t": m / 1000.0,
            "stage_idx": float(self.stage_idx), "stage_fuel_t": self.prop_kg[self.stage_idx] / 1000.0,
            "engine_count": float(st.engines),
            "single_engine_thrust_kn": f_max / st.engines / 1000.0,
            "min_throttle": 0.32, "max_thrust_kn": f_max / 1000.0, "isp_eff_s": isp,
            "nozzle_eps": st.eps, "max_accel_ms2": accel, "twr_local": accel / g_loc,
            "stopping_dist_m": 0.0, "fairing_attached": self.fairing_attached,
            "max_touchdown_speed_ms": 7.5, "chutes_deployed": False, "chute_max_mass_t": 14.0,
            "mars_retro_required": False, "terrain_slope_deg": 0.0, "boulder_hazard": 0.0,
        }
        for k in self.cfg.omit_telem:
            t.pop(k, None)
        return t

    # ---------------- main loop ----------------
    def fly(self, step_fn, keep_trace=False):
        b, cfg = self.body, self.cfg
        mem = {}
        trace = []
        last = {"pitch_rad": math.pi / 2.0, "g_load": 0.0}
        peak_q = peak_g = peak_qa = 0.0
        peak_q_t = 0.0
        settled = 0
        max_lines = 0
        tgt_alt = max(cfg.target_alt_m, b.atm_top_m + (35_000.0 if b.atm_top_m > 0 else 15_000.0))
        min_peri = b.atm_top_m + 35_000.0
        outcome, reason = "timeout", "t_max reached without a valid orbit"
        events = []

        while self.t < cfg.t_max_s:
            tel = self.telem(last)
            try:
                if cfg.count_lines:
                    n = [0]

                    def tracer(frame, event, arg, n=n):
                        if event == "line":
                            n[0] += 1
                        return tracer
                    sys.settrace(tracer)
                    try:
                        cmd = step_fn(tel, mem)
                    finally:
                        sys.settrace(None)
                    max_lines = max(max_lines, n[0])
                else:
                    cmd = step_fn(tel, mem)
            except Exception as exc:  # the VM would raise a runtime VmError
                outcome, reason = "script_error", "%s: %s" % (type(exc).__name__, exc)
                break
            if not isinstance(cmd, dict):
                outcome, reason = "script_error", "step() did not return a dict"
                break
            st = self.veh.stages[self.stage_idx]
            thr = float(cmd.get("throttle", 0.0) or 0.0)
            pitch = cmd.get("pitch_deg", 90.0)
            pitch = 90.0 if pitch is None else float(pitch)
            if math.isnan(thr) or math.isnan(pitch):
                outcome, reason = "script_error", "NaN command"
                break
            pitch = clamp(pitch, -90.0, 90.0)
            thr = 0.0 if thr <= 0.0 else clamp(thr, 0.32, 1.0)

            if cmd.get("stage_sep") and self.stage_idx < len(self.veh.stages) - 1:
                events.append((self.t, "stage_sep", self.prop_kg[self.stage_idx] / 1000.0))
                self.stage_idx += 1
                st = self.veh.stages[self.stage_idx]
            if cmd.get("fairing_jettison") and self.fairing_attached:
                self.fairing_attached = False
                in_atm = (max(0.0, self.r - b.radius_m) + self.elev) < b.atm_top_m
                if in_atm:
                    self.q_limit = min(self.q_limit, 14_000.0)
                events.append((self.t, "fairing_jettison", self.r - b.radius_m))
            n_eng = cmd.get("active_engines", st.engines)
            n_eng = int(clamp(int(n_eng if n_eng is not None else st.engines), 1, st.engines))
            ctl = {"throttle": thr, "pitch_rad": math.radians(pitch), "engines_frac": n_eng / st.engines}

            g_load, thrust0 = self._rk4(ctl)
            last = {"pitch_rad": ctl["pitch_rad"], "g_load": g_load}

            a = self.air(self.r, self.vr, self.vt)
            fpa = math.atan2(self.vr, a["vat"]) if a["vair"] > 15.0 else math.pi / 2.0
            aoa = min(math.pi, abs(ctl["pitch_rad"] - fpa)) if a["vair"] > 40.0 else 0.0
            q = a["q"]
            heat = 0.0 if self.fairing_attached else b.k_sg * math.sqrt(a["rho"] / 1.5) * a["vair"] ** 3
            apo, peri, ecc, e_sp = apsides(b, self.r, self.vr, self.vt)
            alt = self.r - b.radius_m
            if q > peak_q:
                peak_q, peak_q_t = q, self.t
            peak_g = max(peak_g, g_load)
            if q > 5000.0:
                peak_qa = max(peak_qa, q * math.sin(aoa))
            if keep_trace:
                trace.append({
                    "t": self.t, "alt_m": alt, "r_m": self.r, "downrange_m": self.th * b.radius_m,
                    "v_radial_ms": self.vr, "v_tangential_ms": self.vt, "v_air_ms": a["vair"],
                    "mass_t": self.mass_kg() / 1000.0, "stage_idx": self.stage_idx,
                    "stage_fuel_t": self.prop_kg[self.stage_idx] / 1000.0,
                    "throttle": thr, "pitch_deg": pitch, "active_engines": n_eng,
                    "thrust_kn": thrust0 / 1000.0, "dyn_pressure_pa": q, "mach": a["mach"],
                    "aoa_deg": math.degrees(aoa), "g_load": g_load, "wind_ms": a["w"],
                    "apoapsis_m": apo if apo != float("inf") else 1e12, "periapsis_m": peri,
                    "ecc": ecc, "fairing_attached": self.fairing_attached, "heat_flux_wm2": heat,
                })

            if q > self.q_limit:
                outcome, reason = "rud_max_q", "Q %.0f Pa > limit %.0f Pa" % (q, self.q_limit)
                break
            if q > 5000.0 and q * math.sin(aoa) > 0.30 * self.q_limit:
                outcome, reason = "rud_aero_aoa", "Q*sin(aoa) %.0f > %.0f (aoa %.1f deg)" % (
                    q * math.sin(aoa), 0.30 * self.q_limit, math.degrees(aoa))
                break
            if g_load > 13.0:
                outcome, reason = "rud_g_load", "axial load %.2f g > 13 g" % g_load
                break
            if heat > 280_000.0:
                outcome, reason = "rud_heat", "unfaired heat flux %.0f W/m^2 > 280 kW/m^2" % heat
                break
            if alt < -1.0 and self.t > 5.0:
                outcome, reason = "crash", "ground impact"
                break

            valid = e_sp < 0.0 and peri >= min_peri and ecc < 0.22 and apo < 4.0 * tgt_alt
            if valid:
                if thr < 0.01:
                    outcome, reason = "success", "script SECO"
                    break
                settled += 1
                if cfg.auto_seco and settled >= 4:
                    outcome, reason = "success", "auto-SECO (4 settled steps while thrusting)"
                    break
            else:
                settled = 0

        apo, peri, ecc, _ = apsides(b, self.r, self.vr, self.vt)
        res = {
            "outcome": outcome, "ok": outcome == "success", "reason": reason, "t_s": self.t,
            "apoapsis_km": apo / 1000.0, "periapsis_km": peri / 1000.0, "ecc": ecc,
            "alt_km": (self.r - b.radius_m) / 1000.0, "v_radial_ms": self.vr, "v_tangential_ms": self.vt,
            "peak_q_pa": peak_q, "peak_q_t_s": peak_q_t, "peak_q_sin_aoa_pa": peak_qa, "peak_g": peak_g,
            "prop_left_t": [p / 1000.0 for p in self.prop_kg],
            "stage_idx": self.stage_idx, "fairing_attached": self.fairing_attached,
            "events": events, "liftoff_mass_t": None, "max_lines_per_step": max_lines,
            "dispersions": {"atm": self.atm_disp, "thrust": self.thrust_disp, "wind": self.wind_disp,
                            "live_wind_ms": cfg.live_wind_ms, "seed": cfg.seed},
            "failure_reason": None if outcome == "success" else reason,
            "failure_t_s": None if outcome == "success" else self.t,
        }
        if keep_trace:
            res["trace"] = trace
        return res


# ---------------- script loading ----------------
def _restricted_import(name, *args, **kwargs):
    if name != "math":
        raise ImportError("only 'import math' is permitted in the flight VM")
    return math


def load_script(path, entry="step", strict=False):
    """Lint then compile a VM script. Raises ValueError if lint fails."""
    src = Path(path).read_text()
    errs, warns = lint_vm.lint_source(src, entry)
    if errs or (strict and warns):
        raise ValueError("refusing to fly %s: lint failed:\n  %s" % (path, "\n  ".join(errs + (warns if strict else []))))
    env = {
        "abs": abs, "min": min, "max": max, "sum": sum, "len": len, "int": int, "float": float,
        "bool": bool, "round": round, "range": range, "pow": pow, "clamp": clamp,
        "True": True, "False": False, "None": None, "__import__": _restricted_import,
    }
    for name in lint_vm.MATH_FUNCS:
        env[name] = getattr(math, name)
    ns = {"__builtins__": env}
    exec(compile(src, str(path), "exec"), ns)
    return ns[entry]


def run_flight(script_path, vehicle=None, site=None, cfg=None, keep_trace=False):
    step_fn = load_script(script_path)
    tw = Twin(vehicle, site, cfg)
    m0 = tw.mass_kg() / 1000.0
    res = tw.fly(step_fn, keep_trace=keep_trace)
    res["liftoff_mass_t"] = m0
    res["dry_t"] = [d / 1000.0 for d in tw.dry_kg]
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description="Fly one ascent in the local twin")
    ap.add_argument("script")
    ap.add_argument("--payload", type=float, default=0.0, help="payload mass, t")
    ap.add_argument("--target-alt-km", type=float, default=220.0)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--wind", type=float, default=0.0, help="live wind shear, m/s")
    ap.add_argument("--fairing-mass", type=float, default=1.6154)
    ap.add_argument("--bus-mass", type=float, default=4.2124)
    ap.add_argument("--azimuth", type=float, default=90.0)
    ap.add_argument("--trace", default=None, help="write the per-step trace to this CSV")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--count-lines", action="store_true", help="report max source lines executed per step")
    a = ap.parse_args(argv)

    veh = Vehicle(payload_t=a.payload, fairing_mass_t=a.fairing_mass, bus_mass_t=a.bus_mass)
    site = Site(azimuth_deg=a.azimuth)
    cfg = RunCfg(target_alt_m=a.target_alt_km * 1000.0, seed=a.seed, live_wind_ms=a.wind,
                 count_lines=a.count_lines)
    try:
        res = run_flight(a.script, veh, site, cfg, keep_trace=bool(a.trace))
    except ValueError as exc:
        print(exc)
        return 2
    trace = res.pop("trace", None)
    if a.trace and trace:
        cols = list(trace[0].keys())
        with open(a.trace, "w") as fh:
            fh.write(",".join(cols) + "\n")
            for row in trace:
                fh.write(",".join(str(row[c]) for c in cols) + "\n")
    if a.json:
        print(json.dumps(res, indent=1))
    else:
        print("outcome      : %s (%s) at t=%.1f s" % (res["outcome"], res["reason"], res["t_s"]))
        print("orbit        : apo %.1f km, peri %.1f km, e %.4f" % (res["apoapsis_km"], res["periapsis_km"], res["ecc"]))
        print("peak Q       : %.0f Pa at t=%.1f s (limit %.0f); peak Q*sin(aoa) %.0f Pa (limit %.0f)" % (
            res["peak_q_pa"], res["peak_q_t_s"], veh.max_q_pa, res["peak_q_sin_aoa_pa"], 0.30 * veh.max_q_pa))
        print("peak g       : %.2f" % res["peak_g"])
        print("prop left    : S1 %.2f t, S2 %.2f t" % (res["prop_left_t"][0], res["prop_left_t"][1]))
        print("masses       : liftoff %.2f t, dry S1 %.3f t, dry S2 %.3f t" % (
            res["liftoff_mass_t"], res["dry_t"][0], res["dry_t"][1]))
        print("events       : %s" % ", ".join("%s@%.1fs" % (e[1], e[0]) for e in res["events"]))
        if a.count_lines:
            print("max lines/step: %d" % res["max_lines_per_step"])
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
