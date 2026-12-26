def step_site(telem, mem):
    # Station controller v4 without its self-repair, for machines that make fuel for ships. Reflexes in priority order; every read has a default,
    # so a missing sensor cannot raise and latch the actuators.
    health = telem.get("health", 1.0)
    gen = telem.get("solar_gen_kw", 0.0) + telem.get("nuclear_gen_kw", 0.0)
    full = max(telem.get("full_duty_draw_kw", 1.0), 1.0)
    temp = telem.get("bus_temp_k", 290.0)
    pa = telem.get("loop_a_kpa", 250.0)
    pb = telem.get("loop_b_kpa", 250.0)
    batt = telem.get("battery_kwh", 0.0)
    cap = max(telem.get("battery_cap_kwh", 1.0), 1.0)

    # coolant: leave a loop that is losing pressure
    loop = 3
    if pa < 150.0 or pa < 0.8 * pb:
        loop = 2
    if pb < 150.0 or pb < 0.8 * pa:
        loop = 1
    if pa < 150.0 and pb < 150.0:
        loop = 3

    cmd = {
        "enabled": True,
        "priority": 1,
        "coolant_loop": loop,
        "auto_repair": False,           # the parts in the store are for ships; the mine repairs by order once they have left
        "edac_scrub": telem.get("edac_seu_count", 0) > 0 or telem.get("flare_active", False),
        "evade_conjunction": True,
        "heater_kw": 6.0 if temp < 235.0 else 0.0,
        "cryocooler_kw": 0.0,
    }

    # radiation latch-up: power-cycle first
    if telem.get("sel_latched", False):
        cmd["avionics_power_cycle"] = True
        cmd["duty_cycle"] = 0.0
        return cmd

    # load: never more than the arrays carry, nor more heat than the radiators reject
    duty = clamp(gen * 0.985 / full, 0.0, 1.0)
    if batt > 0.9 * cap and gen > 0.0 and gen < full:
        duty = clamp(duty + 0.02, 0.0, 1.0)
    hgen = telem.get("heat_gen_kw", 0.0)
    hrej = telem.get("heat_reject_kw", 0.0)
    if temp > 305.0 and hgen > 1.0 and hrej > 1.0:
        duty = min(duty, clamp(hrej / hgen, 0.1, 1.0))
    if temp > 324.0:
        duty = duty * clamp(1.0 - (temp - 324.0) / 18.0, 0.0, 1.0)
    cmd["duty_cycle"] = duty

    if telem.get("solar_dust_coat", 0.0) > 0.05:
        cmd["eds_dust_sweep_kw"] = 8.0
    if telem.get("stack_fouling", 0.0) > 0.05:
        cmd["purge_valve_open"] = True
    code = telem.get("anomaly_code", None)
    if code == "gimbal_stiction" or code == "gimbal":
        cmd["gimbal_dither"] = True

    # spent stages: dump leftover cryogens before the relief valves trip
    vent = {}
    if telem.get("lox_ullage_kpa", 0.0) > 240.0 and telem.get("fuel_lox_t", 0.0) > 0.0:
        vent["lox"] = telem.get("fuel_lox_t", 0.0)
    if telem.get("lh2_ullage_kpa", 0.0) > 240.0 and telem.get("fuel_lh2_t", 0.0) > 0.0:
        vent["lh2"] = telem.get("fuel_lh2_t", 0.0)
    if len(vent) > 0:
        cmd["vent"] = vent

    mem["s"] = [round(gen, 1), round(full, 1), round(temp, 1), round(duty, 2), loop,
                telem.get("repair_parts_needed_t", 0.0), round(telem.get("last_power_ratio", 0.0), 2)]
    return cmd
