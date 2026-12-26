def step_site(telem, mem):
    # Only for the qualification stand, scenario cryo_boiloff: does the cooler stop the loss from the tanks? The run is its own control:
    # 24 ticks without the cooler, 24 with it, and without it again to the end. The trace of the stand has no tonnes, so they go into mem,
    # which the stand returns. No chained comparison: v1 had one and the cooler ran all the time.
    n = mem.get("n", 0)
    mem["n"] = n + 1
    row = [telem.get("fuel_lh2_t", -1.0), telem.get("lh2_ullage_kpa", -1.0), telem.get("solar_flux", -1.0), telem.get("solar_gen_kw", -1.0), telem.get("cryocooler_kw_cmd", -1.0)]
    if n == 0:
        mem["t0"] = row
    if n == 24:
        mem["t24"] = row
    if n == 48:
        mem["t48"] = row
    if n == 71:
        mem["t71"] = row
    cmd = {"enabled": True, "duty_cycle": 0.0, "heater_kw": 0.0, "cryocooler_kw": 0.0}
    if telem.get("sel_latched", False):
        cmd["avionics_power_cycle"] = True
        return cmd
    pa = telem.get("loop_a_kpa", 250.0)
    pb = telem.get("loop_b_kpa", 250.0)
    cmd["coolant_loop"] = "loop_b"
    if pa >= 230.0 or pa >= pb:
        cmd["coolant_loop"] = "loop_a"
    if n >= 24 and n < 48 and telem.get("bus_temp_k", 330.0) < 340.0:
        cmd["cryocooler_kw"] = 30.0
    return cmd
