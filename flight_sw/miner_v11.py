def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def step_site(telem, mem):
    # One machine of a mine that is dug out keeps the common store from filling up: a full store stops every factory there.
    # It throws out only what the mine has no more use for. Metals and parts are never touched.
    # Platinum metals go last, only while the store is over the brim, and never below 420,000 t.
    # Bind it to one machine only: two would each throw out the same surplus.
    temp = telem.get("bus_temp_k", 290.0)
    if temp == None or not temp > 0.0:
        temp = 290.0
    cmd = {"enabled": True, "priority": 2, "duty_cycle": 0.0, "heater_kw": 0.0, "cryocooler_kw": 0.0, "coolant_loop": 0}
    if temp >= 300.0:
        cmd["coolant_loop"] = 3
    if temp < 245.0:
        cmd["heater_kw"] = clamp((250.0 - temp) * 0.5, 1.0, 20.0)
    if telem.get("sel_latched", False) == True:
        cmd["avionics_power_cycle"] = True
        return cmd
    if telem.get("edac_seu_count", 0) > 0:
        cmd["edac_scrub"] = True
    cap = telem.get("storage_cap_t", 0.0)
    used = telem.get("storage_used_t", 0.0)
    if cap == None or used == None or not cap > 0.0 or not used >= 0.0:
        return cmd
    mem["cap"] = cap            # shown in the telemetry, for the planner
    mem["used"] = used
    over = used - 0.85 * cap
    if over <= 0.0:
        return cmd
    # A quarter of the surplus a tick: a reading may be a tick old, and this way none of it is thrown out twice.
    over = 0.25 * over + 1.0
    vent = {}
    floor = {"thorium_isotopes": 0.0, "regolith": 0.0, "lox": 0.0, "silicon": 5000.0, "refined_rare": 14000.0, "avionics": 5000.0}
    for c in ["thorium_isotopes", "regolith", "lox", "silicon", "refined_rare", "avionics"]:
        keep = floor[c]
        have = telem.get("inv_" + c, 0.0)
        if have == None or not have > keep or over <= 0.0:
            continue
        t = min(have - keep, over)
        vent[c] = t
        over = over - t
    pgms = telem.get("inv_pgms", 0.0)
    brim = used - 0.985 * cap
    if len(vent) == 0 and used > 0.99 * cap and pgms != None and pgms > 420000.0:
        vent["pgms"] = min(pgms - 420000.0, 0.25 * brim + 1.0)
    if len(vent) > 0:
        cmd["vent"] = vent
    return cmd
