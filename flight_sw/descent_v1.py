def fall_time(r, vr, vt, r2, mu):
    # Seconds of free fall until the ship first comes down through radius r2; 1e9 if the orbit stays above it.
    en = 0.5 * (vr * vr + vt * vt) - mu / r
    if en >= 0.0:
        return 1.0e9
    h = r * vt
    a = 0.0 - mu / (2.0 * en)
    e = sqrt(max(1.0e-12, 1.0 + 2.0 * en * h * h / (mu * mu)))
    if a * (1.0 - e) >= r2:
        return 1.0e9
    e1 = acos(clamp((1.0 - r / a) / e, -1.0, 1.0))
    e2 = acos(clamp((1.0 - r2 / a) / e, -1.0, 1.0))
    m1 = e1 - e * sin(e1)
    if vr < 0.0:
        m1 = 6.283185307 - m1
    m2 = 6.283185307 - (e2 - e * sin(e2))
    return max(0.0, m2 - m1) * sqrt(a * a * a / mu)


def burn(out, fr, fh, m, one, n):
    # Point the thrust along (fr up, fh backward), in m/s2, with the fewest engines that can give it.
    want = m * hypot(fr, fh)
    k = 1
    while k < n and want > k * one:
        k += 1
    out["active_engines"] = k
    out["throttle"] = clamp(want / (k * one), 0.32, 1.0)
    out["pitch_deg"] = degrees(atan2(fr, 0.0 - fh))
    return out


def step(telem, mem):
    COAST_S = 1700.0    # fall from the parking orbit; the flight must end within 2,400 s
    A_CAP = 35.0        # m/s2, most acceleration used
    POWER = 0.93        # share of full thrust planned for the braking burn, the rest is reserve
    F_IGN = 0.2         # m/s2 of upward thrust asked for when the braking burn starts
    H1 = 45.0           # the braking burn ends here,
    V1 = 10.0           # sinking this fast
    H2 = 1.5            # the last burn ends here,
    V2 = 0.8            # sinking this fast; then the engines stop and the ship drops
    SLOPE = 27.0        # degrees, steepest ground accepted
    DT = 0.5

    alt = telem.get("alt_m", 0.0)
    rb = telem.get("body_radius_m", 1737400.0)
    r = telem.get("r_m", rb + alt)
    vr = telem.get("v_radial_ms", 0.0)
    vt = telem.get("v_tangential_ms", 0.0)
    vh = telem.get("v_rel_tangential_ms", vt)
    mu = telem.get("body_mu_m3_s2", 4.9048695e12)
    g = mu / (r * r)
    m = max(0.1, telem.get("mass_t", 40.0)) * 1000.0
    n = int(telem.get("engine_count", 1))
    total = telem.get("max_thrust_kn", 0.0) * 1000.0
    ve = telem.get("isp_eff_s", 460.0) * 9.80665
    out = {"throttle": 0.0, "pitch_deg": 90.0}
    # Side-stepping to flatter ground burns fuel, so only on a slope near the 28 degree limit.
    if alt < 800.0 and telem.get("terrain_slope_deg", 0.0) > SLOPE:
        out["divert_cmd_ms"] = 12.0
    if n < 1 or total <= 0.0 or telem.get("stage_fuel_t", 0.0) <= 0.0:
        return out
    one = total / n
    mode = mem.get("mode", 0)

    # 0: find the horizontal speed that brings the ship down in COAST_S, then slow to it.
    if mode == 0:
        if fall_time(r, vr, vt, rb, mu) <= COAST_S:
            mem["mode"] = 2
            return out
        lo = mem.get("lo", 0.5 * vt)
        hi = mem.get("hi", vt)
        for i in range(9):
            mid = 0.5 * (lo + hi)
            if fall_time(r, vr, mid, rb, mu) > COAST_S:
                hi = mid
            else:
                lo = mid
        mem["lo"] = lo
        mem["hi"] = hi
        if hi - lo < 0.05:
            mem["mode"] = 1
            mem["vt"] = lo
        return out
    if mode == 1:
        need = (vt - mem["vt"]) / DT
        if need < 0.32 * one / m:
            mem["mode"] = 2
            return out
        return burn(out, 0.0, min(need, A_CAP, total / m), m, one, n)

    # 2 and 3: coast, then one braking burn that ends at H1 with no horizontal speed.
    if mode == 2 or mode == 3:
        a = min(A_CAP, POWER * total / m)
        v = hypot(vh, vr + V1)
        t = v / a
        if a < A_CAP:
            t = m * ve / (a * m) * (1.0 - exp(0.0 - v / ve))
        k = max(1, ceil(t / DT))
        t = k * DT
        if k < 6:
            a = v / t
        c = vt * vt / r
        dv = 0.0 - V1 - vr + t * (g - c / 3.0)
        dh = H1 - alt - vr * t + t * t * (0.5 * g - 0.25 * c)
        fr = 6.0 * dh / (t * t) - 2.0 * dv / t
        if k < 3:
            fr = dv / t
        if mode == 2:
            if fr < F_IGN and alt > H1:
                return out
            mem["mode"] = 3
        if vh > 1.0:
            top = total / m
            fr = clamp(fr, -0.5 * a, 0.9 * top)
            fh = sqrt(max(0.0, a * a - fr * fr))
            fh = min(max(fh, 0.3 * a), vh / DT)
            return burn(out, fr, fh, m, one, n)
        mem["mode"] = 4

    # 4: straight down. Fall until a firm burn is needed, then arrive at H2 with V2 left.
    low = 0.32 * one / m
    top = 0.95 * total / m - g
    firm = clamp(2.5 * (low - g), 6.0, 0.7 * top)
    down = 0.0 - vr
    if down <= V2:
        return out
    room = alt - H2 - (down + 0.5 * g * DT) * DT
    nxt = down + g * DT
    if room > 0.0 and (nxt * nxt - V2 * V2) / (2.0 * room) < firm:
        return out
    room = max(0.05, alt - H2)
    a = (down * down - V2 * V2) / (2.0 * room)
    a = min(a, (down - V2) / DT, top)
    if a + g < 0.6 * low:
        return out
    fh = clamp(vh / DT, -0.2 * (a + g), 0.2 * (a + g))
    return burn(out, a + g, fh, m, one, n)
