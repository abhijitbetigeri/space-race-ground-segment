def fire(out, ar, ah, m, one, n):
    # Thrust for one step so that the speed changes by (ar up, ah along the ground), in m/s. An ascent may not thrust backwards.
    ah = max(0.0, ah)
    want = m * hypot(ar, ah) / 0.5
    k = 1
    while k < n and want > k * one:
        k += 1
    out["active_engines"] = k
    out["throttle"] = clamp(want / (k * one), 0.32, 1.0)
    out["pitch_deg"] = clamp(degrees(atan2(ar, ah)), -90.0, 90.0)
    return out


def step(telem, mem):
    # Take-off from a body with almost no gravity: straight up, coast, stop at the height of the orbit and take up its speed there, a few
    # centimetres per second. The orbit counts from 5 km up with an eccentricity below 0.22, and only with the engine off.
    LEAST_ALT = 12000.0     # m, height of the orbit; the server asks for 5 km at least and 60 km at most
    RISE_S = 400.0          # s, the coast is about this long
    KEEP = 0.85             # share of the thrust the braking point is reckoned with

    alt = telem.get("alt_m", 0.0)
    rb = max(10.0, telem.get("body_radius_m", 300.0))
    r = max(1.0, telem.get("r_m", rb + alt))
    vr = telem.get("v_radial_ms", 0.0)
    vt = telem.get("v_tangential_ms", 0.0)
    mu = telem.get("body_mu_m3_s2", 0.0)
    if mu <= 0.0:
        mu = telem.get("local_g_ms2", 0.0) * r * r
    m = max(0.1, telem.get("mass_t", 60.0)) * 1000.0
    n = int(telem.get("engine_count", 1))
    total = telem.get("max_thrust_kn", 0.0) * 1000.0
    out = {"throttle": 0.0, "pitch_deg": 90.0}
    if n < 1 or total <= 0.0 or mu <= 0.0 or telem.get("stage_fuel_t", 0.0) <= 0.0:
        return out
    one = total / n
    least = 0.32 * one / m * 0.5
    if mem.get("half", False):              # the second kick of a pair
        mem["half"] = False
        return fire(out, mem.get("kr", 0.0), mem.get("kh", 0.0), m, one, n)

    aim = max(LEAST_ALT, 0.8 * telem.get("target_alt_m", 15000.0))
    rise = clamp(aim / RISE_S, 10.0, 60.0)
    circ = sqrt(mu / r)

    # in an orbit with room to spare: engine off for good
    e2 = 1.0 + 2.0 * (0.5 * (vr * vr + vt * vt) - mu / r) * (r * vt) * (r * vt) / (mu * mu)
    ecc = sqrt(max(0.0, e2))
    a = 1.0 / max(0.000000001, 2.0 / r - (vr * vr + vt * vt) / mu)
    if alt > 0.7 * aim and ecc < 0.16 and a * (1.0 - ecc) - rb > 0.55 * aim:
        return out

    mode = mem.get("mode", 0)               # 0 rise, 1 coast, 2 stop and take up the speed of the orbit
    if mode < 2 and vr > 0.0 and alt + vr + vr * vr / (2.0 * KEEP * total / m) >= aim:
        mode = 2
    if mode == 0 and vr >= rise - least:
        mode = 1
    mem["mode"] = mode
    if mode == 0:
        return fire(out, rise - vr, 0.0, m, one, n)
    if mode == 1:
        if vr < 0.5 * rise:
            mem["mode"] = 0
        return out
    dr = 0.0 - vr
    if alt < 0.75 * aim:                    # stopped too low: slowly on
        dr = max(1.0, aim / 2000.0) - vr
    dh = max(0.0, circ - vt)
    want = hypot(dr, dh)
    if want < 0.03 * circ:
        return out
    if want < 1.05 * least:                 # two kicks of 1.05 x the smallest, turned to either side, add up to it
        kick = 1.05 * least
        c = want / (2.0 * kick)
        s = sqrt(max(0.0, 1.0 - c * c))
        ur = dr / want
        uh = dh / want
        h1 = c * uh - s * ur
        h2 = c * uh + s * ur
        if h1 >= 0.0 and h2 >= 0.0:
            mem["kr"] = kick * (c * ur + s * uh)
            mem["kh"] = kick * h1
            mem["half"] = True
            return fire(out, kick * (c * ur - s * uh), kick * h2, m, one, n)
    return fire(out, dr, dh, m, one, n)
