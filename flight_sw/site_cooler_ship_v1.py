def step_site(telem, mem):
    # For a ship that stands or flies with hydrogen aboard: run the cooler, and nothing else. It never vents, because "vent" empties the store
    # of the site before the ship's own tanks. The cooler gets what the array gives beyond the ship's own draw, at most 8 kW: with 12 m2 of
    # radiator a ship rejects about 15 kW, it makes 4 kW itself and each kW of cooler adds 1.15 kW.
    lh2 = telem.get("fuel_lh2_t", 0.0)
    gen = telem.get("solar_gen_kw", 0.0)
    temp = telem.get("bus_temp_k", 330.0)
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
    kw = clamp(gen - telem.get("base_draw_kw", 4.0) - cmd["heater_kw"], 0.0, 8.0)
    if temp > 335.0:
        kw = kw * clamp(1.0 - (temp - 335.0) / 15.0, 0.0, 1.0)
    if lh2 > 0.0:
        cmd["cryocooler_kw"] = kw
    if telem.get("solar_dust_coat", 0.0) > 0.05 and gen > 20.0:
        cmd["eds_dust_sweep_kw"] = 4.0
    mem["s"] = [round(lh2, 5), round(telem.get("lh2_ullage_kpa", 0.0), 1), round(gen, 1), round(temp, 1), round(cmd["cryocooler_kw"], 2)]
    return cmd
