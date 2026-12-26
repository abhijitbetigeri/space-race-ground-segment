def fire(out, ar, ah, m, one, n):
    # Thrust for one step so that the speed changes by (ar up, ah along the ground), in m/s.
    want = m * hypot(ar, ah) / 0.5
    k = 1
    while k < n and want > k * one:
        k += 1
    out["active_engines"] = k
    out["throttle"] = clamp(want / (k * one), 0.32, 1.0)
    out["pitch_deg"] = degrees(atan2(ar, ah))
    return out


def step(telem, mem):
    # Landing on a body with almost no gravity. The ship floats: it is pushed down, coasts straight at the body, is
    # stopped just above the ground and sinks the rest at a crawl. One engine at its lowest is still a kick of metres per
    # second, so a smaller change is made of two kicks, turned to either side of it.
    COAST_S = 1800.0    # from the parking height to the ground; the flight must end within 2,400 s
    V_LEAST = 4.0       # m/s, slowest push down
    H_END = 45.0        # m, the braking ends about here
    H_ARM = 39.0        # m, the grapple is armed below this; the server asks for it below 40 m
    SHARE = 0.55        # of the allowed touchdown speed that is aimed for
    PUSH = 3.0          # m/s, change of speed asked of one step
    SLOPE = 27.0        # degrees, steepest ground accepted

    alt = telem.get("alt_m", 0.0)
    rb = max(10.0, telem.get("body_radius_m", 300.0))
    r = max(1.0, telem.get("r_m", rb + alt))
    vr = telem.get("v_radial_ms", 0.0)
    vt = telem.get("v_tangential_ms", 0.0)
    vh = telem.get("v_rel_tangential_ms", vt)
    g = telem.get("body_mu_m3_s2", 0.0) / (r * r)
    m = max(0.1, telem.get("mass_t", 60.0)) * 1000.0
    n = int(telem.get("engine_count", 1))
    total = telem.get("max_thrust_kn", 0.0) * 1000.0
    out = {"throttle": 0.0, "pitch_deg": 90.0, "anchor_grapple": alt < H_ARM}
    if alt < 800.0 and telem.get("terrain_slope_deg", 0.0) > SLOPE:
        out["divert_cmd_ms"] = 12.0
    if n < 1 or total <= 0.0 or telem.get("stage_fuel_t", 0.0) <= 0.0:
        return out
    one = total / n
    least = 0.32 * one / m * 0.5        # the smallest kick
    if mem.get("half", False):          # the second kick of a pair
        mem["half"] = False
        return fire(out, mem.get("kr", 0.0), mem.get("kh", 0.0), m, one, n)

    slow = SHARE * telem.get("max_touchdown_speed_ms", 1.2)
    slow = sqrt(max(0.09, slow * slow - 2.0 * g * min(alt, H_END)))     # the fall adds the rest
    size = max(PUSH, 1.1 * least)
    size = min(size, 0.85 * total / m * 0.5)        # a ship of low thrust cannot change its speed as fast: it starts to brake earlier
    wait = mem.get("wait", 0) - 1
    mem["wait"] = wait
    mode = mem.get("mode", 0)           # 0 push down, 1 coast, 2 brake, 3 sink
    if mode == 0 and alt < 200.0:
        mode = 2
    if mode == 1:
        way = 0.5 * (abs(vr) + slow) * 0.5 * (hypot(vr, vh) / size + 2.0)
        if alt + 0.5 * vr <= H_END + way:
            mode = 2
    if mode == 0:
        if mem.get("goal", 0.0) == 0.0:
            mem["goal"] = 0.0 - max(V_LEAST, alt / COAST_S)
        dr = mem["goal"] - vr
        dh = 0.0 - vt
    elif mode == 1:                     # keep it aimed at the body: what is sideways here is a miss of kilometres down there
        dr = 0.0
        dh = 0.0 - vt
        if wait > 0 or vr < 0.0 and r * abs(vt) < 0.3 * rb * abs(vr):
            dh = 0.0
        if vr > 0.5 * mem.get("goal", 0.0 - V_LEAST) and wait <= 0:
            dr = mem.get("goal", 0.0 - V_LEAST) - vr
    else:
        dr = 0.0 - slow - vr
        dh = 0.0 - vh
        if mode == 3 and (wait > 0 or alt < 2.0 or abs(dr) < 0.3 * slow and abs(dh) < 0.3 * slow):
            dr = 0.0
            dh = 0.0
    mem["mode"] = mode
    want = hypot(dr, dh)
    if want < 0.02:
        if mode == 0 or mode == 2:
            mem["mode"] = mode + 1
        return out
    if want < 1.05 * least:             # two kicks of 1.05 x the smallest add up to it
        kick = 1.05 * least
        c = want / (2.0 * kick)
        s = sqrt(1.0 - c * c)
        ur = dr / want
        uh = dh / want
        mem["kr"] = kick * (c * ur + s * uh)
        mem["kh"] = kick * (c * uh - s * ur)
        mem["half"] = True
        if mode == 0 or mode == 2:
            mem["mode"] = mode + 1
        mem["wait"] = 40
        return fire(out, kick * (c * ur - s * uh), kick * (c * uh + s * ur), m, one, n)
    count = max(1, int(want / size))
    if count == 1:
        if mode == 0 or mode == 2:
            mem["mode"] = mode + 1
        mem["wait"] = 40
    return fire(out, dr / count, dh / count, m, one, n)
