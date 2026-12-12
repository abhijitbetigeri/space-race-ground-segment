import math

# Ascent v1 for bp_starter_lifter_mk1 (expendable Stage 1, no booster recovery).
# Guidance:
#   Stage 1: altitude pitch programme, limited to a small angle of attack
#            around the air-relative flight path while dynamic pressure is high;
#            throttle bucket near max-Q.
#   Stage 2: closed-loop "climb-rate" law: command a radial acceleration that
#            drives altitude to the aim altitude with zero climb rate, spend the
#            rest of the thrust horizontally; throttle down for the last few
#            m/s and cut off on our own vis-viva apsides.
# Uses only telem keys present in every published key list. mu is derived from
# local_g_ms2 * r^2, apsides from raw r / v_r / v_t.


def step(telem, mem):
    # tuning constants (kept local: the VM grammar does not promise module globals)
    AIM_MIN_M = 185000.0      # aim altitude = clamp(target_alt_m, AIM_MIN, AIM_MAX)
    AIM_MAX_M = 230000.0
    PERI_OK_M = 150000.0      # never cut off below this periapsis
    KICK_ALT_M = 600.0        # start of the pitch programme
    PROG_TOP_M = 62000.0      # programme reaches PROG_END_DEG here
    PROG_END_DEG = 14.0
    PROG_EXP = 0.62
    SEP_FUEL_T = 2.5          # Stage 1 separation threshold (about 1 s of burn)
    FAIRING_ALT_M = 98000.0

    r = telem["r_m"]
    alt = telem["alt_m"]
    rb = telem["body_radius_m"]
    vr = telem["v_radial_ms"]
    vt = telem["v_tangential_ms"]
    mu = telem["local_g_ms2"] * r * r
    q = telem["dyn_pressure_pa"]
    qlim = telem["max_q_limit_pa"]
    mass = telem["mass_t"]
    fmax = telem["max_thrust_kn"]
    stage = int(telem["stage_idx"] + 0.5)
    fuel = telem["stage_fuel_t"]
    n_eng = int(telem["engine_count"] + 0.5)
    tgt = telem.get("target_alt_m", 220000.0)
    if tgt == None:
        tgt = 220000.0
    aim = clamp(tgt, AIM_MIN_M, AIM_MAX_M)

    # --- orbit from raw state (vis-viva) ---
    energy = 0.5 * (vr * vr + vt * vt) - mu / r
    hm = r * vt
    disc = 1.0 + 2.0 * energy * hm * hm / (mu * mu)
    ecc = math.sqrt(disc) if disc > 0.0 else 0.0
    apo = 1.0e12
    peri = -rb
    if energy < -1.0:
        sma = -mu / (2.0 * energy)
        apo = sma * (1.0 + ecc) - rb
        peri = sma * (1.0 - ecc) - rb

    # --- cut-off: orbit is valid and either the periapsis goal is met or we
    #     are already at circular speed for this radius (more burn only
    #     raises the apoapsis) ---
    apo_cap = 4.0 * max(tgt, 145000.0) - 60000.0
    v_circ = math.sqrt(mu / r)
    done = mem.get("done", False)
    if not done and stage >= 1 and ecc < 0.15 and apo < apo_cap:
        if peri >= aim - 22000.0 and peri >= PERI_OK_M:
            done = True
        elif peri >= PERI_OK_M and energy >= -0.5 * mu / r:
            done = True
    if done:
        mem["done"] = True
        return {"throttle": 0.0, "pitch_deg": 0.0, "stage_sep": False, "fairing_jettison": False}

    # --- staging and fairing ---
    stage_sep = False
    if stage == 0 and fuel <= SEP_FUEL_T:
        stage_sep = True
    jettison = False
    if telem["fairing_attached"] and ((alt > FAIRING_ALT_M and q < 1.0) or alt > 112000.0):
        jettison = True

    accel = fmax / mass            # full-throttle thrust acceleration, m/s^2
    throttle = 1.0
    engines = n_eng

    if stage == 0:
        # ---------- Stage 1: pitch programme + angle-of-attack limit ----------
        if alt < KICK_ALT_M:
            pitch = 90.0
        else:
            frac = clamp((alt - KICK_ALT_M) / (PROG_TOP_M - KICK_ALT_M), 0.0, 1.0)
            pitch = 90.0 - (90.0 - PROG_END_DEG) * (frac ** PROG_EXP)
        v_air = telem["v_air_ms"]
        if v_air > 40.0 and q > 3000.0:
            # the structural rule only applies above Q = 5 kPa; stay within
            # ~27% of the Q*sin(aoa) limit, wide at low Q so the programme
            # (not the wind) decides the early turn
            vat2 = v_air * v_air - vr * vr
            vat = math.sqrt(vat2) if vat2 > 0.0 else 0.0
            if telem["v_rel_tangential_ms"] - telem.get("wind_shear_ms", 0.0) < 0.0:
                vat = -vat
            fpa = math.degrees(math.atan2(vr, vat))
            lim = clamp(math.degrees(0.08 * qlim / q), 2.0, 40.0)
            pitch = clamp(pitch, fpa - lim, fpa + lim)
        pitch = clamp(pitch, 0.0, 90.0)
        # max-Q throttle bucket: full below 62% of the limit, floor at 82%
        if q > 0.62 * qlim:
            throttle = clamp(1.0 - 0.68 * (q - 0.62 * qlim) / (0.20 * qlim), 0.32, 1.0)
    else:
        # ---------- Stage 2: closed-loop insertion ----------
        g_eff = mu / (r * r) - vt * vt / r          # gravity minus centrifugal
        vr_des = clamp((aim - alt) / 70.0, -150.0, 1200.0)
        ar_cmd = (vr_des - vr) / 18.0 + g_eff
        dv_left = v_circ - vt
        # terminal throttle-down: finish with roughly 10 m/s^2
        a_want = max(10.0, dv_left / 4.0)
        throttle = clamp(a_want / accel, 0.32, 1.0)
        a_now = accel * throttle
        s = clamp(ar_cmd / a_now, -0.35, 0.80)
        pitch = math.degrees(math.asin(s))
        if q > 2000.0:
            pitch = max(pitch, 10.0)

    # --- axial-load guard (limit is 13 g): keep thrust acceleration <= 5 g ---
    if accel * throttle > 49.0:
        throttle = clamp(49.0 / accel, 0.32, 1.0)

    return {
        "throttle": throttle,
        "pitch_deg": pitch,
        "active_engines": engines,
        "stage_sep": stage_sep,
        "fairing_jettison": jettison,
    }
