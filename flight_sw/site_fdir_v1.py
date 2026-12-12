def step_site(telem, mem):
    cmd = {
        "enabled": True,
        "duty_cycle": 1.0,
        "heater_kw": 0.0,
        "cryocooler_kw": 0.0,
        "coolant_loop": "dual",
        "edac_scrub": telem["edac_seu_count"] > 0,
        "auto_repair": telem["health"] < 0.92 and telem["repair_parts_needed_t"] > 0.0,
    }
    # 1. Clear radiation latch-up before anything else
    if telem["sel_latched"]:
        cmd["avionics_power_cycle"] = True
        cmd["duty_cycle"] = 0.0
        return cmd
    # 2. Dodge debris conjunctions
    if telem["collision_risk_pct"] > 1.2:
        cmd["evade_conjunction"] = True
    # 3. Shed load in flares, incoming CMEs or low battery
    batt = telem["battery_pct"]
    cme_eta = telem["cme_eta_ticks"]
    flare = telem["flare_active"] or (cme_eta >= 0.0 and cme_eta <= 2.0)
    if flare:
        cmd["duty_cycle"] = 0.15
    elif batt < 0.25:
        cmd["duty_cycle"] = 0.10
    elif batt < 0.45 and telem["solar_flux"] < 0.1:
        cmd["duty_cycle"] = 0.35
    # 4. Hold the bus between 245 K and 335 K
    t_bus = telem["bus_temp_k"]
    if t_bus < 248.0:
        cmd["heater_kw"] = clamp((252.0 - t_bus) * 3.5, 5.0, 90.0)
        cmd["coolant_loop"] = "stowed"
    elif t_bus > 332.0:
        cmd["duty_cycle"] = min(cmd["duty_cycle"], 0.45 if t_bus < 360.0 else 0.0)
        cmd["coolant_loop"] = "dual"
    return cmd
