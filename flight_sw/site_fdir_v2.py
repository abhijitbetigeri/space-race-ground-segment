def step_site(telem, mem):
    health = telem.get("health", 1.0)
    batt = telem.get("battery_pct", 1.0)
    t_bus = telem.get("bus_temp_k", 290.0)
    cmd = {
        "enabled": True,
        "duty_cycle": 1.0,
        "heater_kw": 0.0,
        "cryocooler_kw": 0.0,
        "edac_scrub": telem.get("edac_seu_count", 0) > 0,
        "auto_repair": health < 0.95,
    }
    if health < 0.95:
        cmd["repair_kw"] = 12.0
    # 1. Radiation latch-up: power-cycle first, nothing else matters
    if telem.get("sel_latched", False):
        cmd["avionics_power_cycle"] = True
        cmd["duty_cycle"] = 0.0
        return cmd
    # 2. Coolant: isolate onto the loop that still holds pressure
    pa = telem.get("loop_a_kpa", 250.0)
    pb = telem.get("loop_b_kpa", 250.0)
    if pa >= 230.0 and pb >= 230.0:
        cmd["coolant_loop"] = "loop_a"
    elif pb >= pa:
        cmd["coolant_loop"] = "loop_b"
    else:
        cmd["coolant_loop"] = "loop_a"
    if pa < 60.0 and pb < 60.0:
        cmd["coolant_loop"] = "dual"
    # 3. Debris conjunctions
    if telem.get("collision_risk_pct", 0.0) > 1.2 or telem.get("in_conjunction", False):
        cmd["evade_conjunction"] = True
    # 4. Flares, incoming CMEs, low battery: shed load
    cme_eta = telem.get("cme_eta_ticks", -1.0)
    flare = telem.get("flare_active", False) or (cme_eta >= 0.0 and cme_eta <= 2.0)
    if flare:
        cmd["duty_cycle"] = 0.15
    elif batt < 0.25:
        cmd["duty_cycle"] = 0.10
    elif batt < 0.45 and telem.get("solar_flux", 1.0) < 0.1:
        cmd["duty_cycle"] = 0.35
    # 5. Thermal envelope 245..335 K
    if t_bus < 248.0:
        cmd["heater_kw"] = clamp((252.0 - t_bus) * 3.5, 5.0, 90.0)
        cmd["coolant_loop"] = "stowed"
    elif t_bus > 325.0:
        hot = 0.6 if t_bus < 340.0 else (0.25 if t_bus < 360.0 else 0.0)
        cmd["duty_cycle"] = min(cmd["duty_cycle"], hot)
    # 6. Cryogenic tanks on spent stages: cool, and vent what is left before relief trips
    lox_u = telem.get("lox_ullage_kpa", 0.0)
    lh2_u = telem.get("lh2_ullage_kpa", 0.0)
    ch4_u = telem.get("lch4_ullage_kpa", 0.0)
    ull = max(lox_u, lh2_u, ch4_u)
    if ull > 225.0 and batt > 0.30 and t_bus < 335.0:
        cmd["cryocooler_kw"] = clamp((ull - 220.0) * 1.4, 8.0, 95.0)
    if ull > 265.0:
        vent = {}
        if telem.get("fuel_lox_t", 0.0) > 0.0:
            vent["lox"] = telem.get("fuel_lox_t", 0.0)
        if telem.get("fuel_lh2_t", 0.0) > 0.0:
            vent["lh2"] = telem.get("fuel_lh2_t", 0.0)
        if telem.get("fuel_lch4_t", 0.0) > 0.0:
            vent["lch4"] = telem.get("fuel_lch4_t", 0.0)
        cmd["vent"] = vent
    return cmd
