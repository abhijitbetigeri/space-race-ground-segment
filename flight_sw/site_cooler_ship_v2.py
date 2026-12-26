def step_site(telem, mem):
    # For a ship that carries hydrogen far from the Sun: run the cooler and keep the array clean. site_cooler_ship_v1 cleaned only above 20 kW, which
    # no ship makes beyond 2 AU, and one dust hit takes 35% of the array. It never vents, because "vent" empties the store of the site first.
    lh2 = telem.get("fuel_lh2_t", 0.0)
    gen = telem.get("solar_gen_kw", 0.0)
    temp = telem.get("bus_temp_k", 330.0)
    batt = telem.get("battery_kwh", 0.0)
    dust = telem.get("solar_dust_coat", 0.0)
    cmd = {"enabled": True, "duty_cycle": 0.0, "heater_kw": 0.0, "cryocooler_kw": 0.0, "evade_conjunction": True}
    if temp < 235.0:
        cmd["heater_kw"] = 3.0
    if telem.get("sel_latched", False):
        cmd["avionics_power_cycle"] = True
        return cmd
    cmd["edac_scrub"] = telem.get("edac_seu_count", 0) > 0 or telem.get("flare_active", False)
    pa = telem.get("loop_a_kpa", 250.0)
    pb = telem.get("loop_b_kpa", 250.0)
    cmd["coolant_loop"] = "loop_b"
    if pa >= 230.0 or pa >= pb:
        cmd["coolant_loop"] = "loop_a"
    free = gen - telem.get("base_draw_kw", 4.0) - cmd["heater_kw"]
    # 8 kW of cleaning, as on the arrays of the mines, at once after a hit and as long as the dust goes down. Hydrogen that is lost never comes back, so
    # where cleaning does not help it stops after two ticks and is tried again after 40, 160, 640 ticks and so on.
    last = mem.get("d", 0.0)
    wait = mem.get("w", 0) - 1
    gap = mem.get("g", 40)
    idle = mem.get("i", 0)
    if dust > last + 0.05:
        wait = 0
        gap = 40
        idle = 0
    sweep = 0.0
    spare = clamp(free + 0.1 * batt, 0.0, 1000.0)
    if dust > 0.05 and wait <= 0:
        idle = idle + 1
        if dust < last - 0.002:
            idle = 0
        if idle > 2:
            wait = gap
            gap = gap * 4
            idle = 0
        else:
            sweep = min(8.0, spare)
    if dust <= 0.05:
        gap = 40
        idle = 0
    mem["d"] = dust
    mem["w"] = max(wait, 0)
    mem["g"] = gap
    mem["i"] = idle
    kw = clamp(free, 0.0, 12.0)
    if sweep > 0.0:
        cmd["eds_dust_sweep_kw"] = sweep
        cmd["gimbal_dither"] = True
        kw = clamp(spare - sweep, 0.0, 12.0)
    if temp > 335.0:
        kw = kw * clamp(1.0 - (temp - 335.0) / 15.0, 0.0, 1.0)
    if lh2 > 0.0:
        cmd["cryocooler_kw"] = kw
    mem["s"] = [round(lh2, 5), round(telem.get("lh2_ullage_kpa", 0.0), 1), round(gen, 1), round(temp, 1), round(cmd["cryocooler_kw"], 2), round(dust, 2), round(sweep, 1)]
    return cmd
