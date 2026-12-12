def step_site(telem, mem):
    # Controller for a fuelled upper stage waiting in orbit: keep the propellant, keep the bus cool.
    cmd = {
        "enabled": True,
        "duty_cycle": 0.0,
        "heater_kw": 0.0,
        "cryocooler_kw": 7.0,
        "edac_scrub": telem.get("edac_seu_count", 0) > 0,
    }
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
    if telem.get("bus_temp_k", 290.0) > 330.0 or telem.get("battery_pct", 1.0) < 0.2:
        cmd["cryocooler_kw"] = 0.0
    return cmd
