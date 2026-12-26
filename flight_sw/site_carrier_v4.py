def step_site(telem, mem):
    # Controller for a fuelled upper stage waiting in orbit: keep the propellant, keep the bus cool.
    cmd = {
        "enabled": True,
        "duty_cycle": 0.0,
        "heater_kw": 0.0,
        "cryocooler_kw": 7.0,
        "edac_scrub": telem.get("edac_seu_count", 0) > 0,
    }
    if telem.get("health", 1.0) < 0.62:     # a debris cloud wears 2% per tick: repair on board, as the station controller does
        cmd["auto_repair"] = True
        cmd["repair_kw"] = 12.0
    if telem.get("sel_latched", False):
        cmd["avionics_power_cycle"] = True
        cmd["cryocooler_kw"] = 0.0
        return cmd
    pa = telem.get("loop_a_kpa", 250.0)
    pb = telem.get("loop_b_kpa", 250.0)
    if pa >= 230.0 and pb >= 230.0:
        cmd["coolant_loop"] = "loop_a"
    elif pb >= pa:
        cmd["coolant_loop"] = "loop_b"
    else:
        cmd["coolant_loop"] = "loop_a"
    if telem.get("collision_risk_pct", 0.0) > 1.2 or telem.get("in_conjunction", False):
        cmd["evade_conjunction"] = True
    # Increase only within measured electrical and thermal headroom.
    temp = telem.get("bus_temp_k", 330.0)
    charge = telem.get("battery_pct", 0.0)
    pressure = max(telem.get("lox_ullage_kpa", 0.0), telem.get("lh2_ullage_kpa", 0.0))
    generation = telem.get("solar_gen_kw", 0.0) + telem.get("nuclear_gen_kw", 0.0)
    spare = generation - telem.get("base_draw_kw", generation)
    previous = telem.get("cryocooler_kw_cmd", 7.0)
    limit = max(7.0, min(110.0, spare * 0.9, (320.0 - temp) * 7.0))
    if temp < 320.0 and charge >= 0.65 and telem.get("last_power_ratio", 0.0) >= 0.99:
        if pressure >= 230.0:
            cmd["cryocooler_kw"] = min(previous + 12.0, limit)
        elif pressure >= 150.0:             # enough: hold it here, the relief valves open at 285 kPa
            cmd["cryocooler_kw"] = min(max(previous, 7.0), limit)
    if temp >= 330.0 or charge < 0.2 or telem.get("last_power_ratio", 1.0) < 0.9:
        cmd["cryocooler_kw"] = 0.0
    return cmd
