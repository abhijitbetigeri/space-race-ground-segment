def step(telem, mem):
    alt = telem.get("alt_m", 0.0)
    vs = telem.get("v_surface_ms", 0.0)
    v = telem.get("v_air_ms", vs)
    g_load = telem.get("g_load", 0.0)
    m = max(1.0, telem.get("mass_t", 40.0)) * 1000.0
    g = telem.get("local_g_ms2", 9.81)
    n = int(telem.get("engine_count", 1))
    fuel = telem.get("stage_fuel_t", 0.0)
    vr = telem.get("v_radial_ms", 0.0)
    if g < 0.01:
        g = 9.81
    # Broadside all the way for drag. Lift up while the load builds, down if the ship starts to climb out.
    bank = 90.0
    if v > 1500.0:
        if vr > -60.0 and g_load < 6.0 and alt < 110000.0:
            bank = 180.0
        elif g_load > 2.0 or vr < -250.0:
            bank = 0.0
    out = {"aoa_cmd_deg": 30.0, "bank_deg": bank, "throttle": 0.0}
    if alt > 6000.0 or v > 1200.0 or n < 1 or fuel <= 0.0:
        return out
    # Terminal: a braking curve that reaches 1.5 m/s at 6 m and holds it to the ground.
    total = telem.get("max_thrust_kn", 0.0) * 1000.0
    if total <= 0.0:
        return out
    one = total / n
    a_max = total / m - g
    a_ref = clamp(0.62 * a_max, 1.0, 12.0)
    h = max(0.0, alt - 6.0 - 0.5 * max(0.0, 0.0 - vr))
    v_des = 1.5 + sqrt(2.0 * a_ref * h)
    v_now = max(vs, 0.0 - vr)
    # Slow down before the parachutes open near 1.5 km: the opening jolt grows with the square of the speed.
    if alt > 1300.0 and alt < 3200.0 and v_now > 45.0:
        v_des = min(v_des, 45.0 + sqrt(2.0 * 6.0 * max(0.0, alt - 1950.0)))
        h = 100.0
        a_ref = min(a_ref, 6.0)
    elif alt >= 1300.0:
        mem["lit"] = 0
    if not mem.get("lit", 0) and v_now < v_des - 0.6 * (a_ref + g):
        return out
    mem["lit"] = 1
    ff = 0.0
    if h > 0.0:
        ff = a_ref * min(1.3, v_now / max(1.5, v_des))
    want = m * (g + ff + 1.0 * (v_now - v_des))
    if vr > -0.3:
        want = m * g * 0.7
    want = clamp(want, 0.0, total)
    k = 1
    while k < n and want > k * one:
        k += 1
    if want < 0.32 * k * one:
        k = max(1, k - 1)
    if want < 0.2 * one:
        return out
    out["active_engines"] = k
    out["throttle"] = clamp(want / (k * one), 0.32, 1.0)
    return out
