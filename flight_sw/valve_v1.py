def role():
    # vent: never platinum metals. dump: those too, once nothing else is left to throw out. Change the string before upload.
    return "auto"


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def step_site(telem, mem):
    # One machine of a mine that is dug out keeps the common store from filling up: a full store stops every factory there.
    # First goes what is above its floor. Over the brim, what no factory there can use goes below the floors, the cheapest first.
    # Structural parts are never touched.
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
    metals = telem.get("inv_metals", None)
    refined = telem.get("inv_refined_rare", None)
    silicon = telem.get("inv_silicon", 0.0)
    raw = telem.get("inv_rare_earths", 0.0)
    pgms = telem.get("inv_pgms", 0.0)
    if len(vent) == 0 and used > 0.99 * cap and metals != None and refined != None and silicon != None and raw != None and pgms != None and pgms >= 0.125 * metals:
        # Only where nozzles are made: without platinum metals the factories live on that silicon.
        # A batch of nozzles takes 1.2 t of metals and 0.2 t of refined rare earths; 1.6 t of raw ones give 0.48 t.
        over = 0.25 * (used - 0.985 * cap) + 1.0
        lots = [["silicon", silicon], ["refined_rare", refined - metals / 6.0], ["metals", metals - 6.0 * (refined + 0.3 * raw)]]
        for x in lots:
            t = min(x[1], over)
            if t > 0.5:
                vent[x[0]] = t
                over = over - t
        if len(vent) == 0 and role() == "dump" and pgms > 420000.0:
            vent["pgms"] = min(pgms - 420000.0, over)
    if len(vent) > 0:
        cmd["vent"] = vent
    return cmd
