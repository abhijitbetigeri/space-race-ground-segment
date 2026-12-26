def step_site(telem, mem):
    # A machine of a dug out mine that has no work: it sleeps, and cleans a fouled stack. It never drills and never runs a recipe.
    # Asleep it does what miner_v4 does asleep, reflex by reflex: that state wears 0.83e-5 a tick at six sites (ticks 161063 to 161175).
    # What is new: a fouled stack wears 12e-5 to 26e-5 a tick, and the server asks for "bakeout_kw + purge_valve_open=True to desorb".
    # Purge alone (v4) cleared nothing in 1,700 ticks, bakeout alone nothing in 26 on the stand (silica_glaze, 0.35 all the way).
    # One program for drills and stacks: a company has room for 32. company/idle_care.py binds it, company/mine.py wakes the machine.
    x = [
        telem.get("bus_temp_k", -1.0),
        telem.get("battery_kwh", -1.0),
        telem.get("battery_cap_kwh", 1.0),
        telem.get("solar_gen_kw", 0.0),
        telem.get("nuclear_gen_kw", 0.0),
        telem.get("health", 1.0),
        telem.get("loop_a_kpa", 250.0),
        telem.get("loop_b_kpa", 250.0),
        telem.get("edac_seu_count", 0),
        telem.get("orbital_debris_t", 0.0),
        telem.get("collision_risk_pct", 0.0),
        telem.get("solar_dust_coat", 0.0),
        telem.get("stack_fouling", 0.0),
        telem.get("repair_parts_needed_t", 0.0),
        telem.get("inv_structural_parts", 0.0),
    ]
    # Before a night this number falls by one every tick; in constant light it stays as it is, or is missing (see miner_v4).
    left = telem.get("ticks_to_lighting_change", None)
    dusk = left != None and left <= 8.0 and mem.get("l", 99.0) > left
    mem["l"] = 99.0 if left == None else left
    temp = x[0]
    blind = None in x or min(x[0], x[1]) < 0.0 or sum(x) - sum(x) != 0.0
    if temp == None or not temp > 0.0:
        temp = mem.get("t", 290.0)
    gain = mem.get("g", 0.5)
    if temp > 262.0:
        gain = 0.5
    elif temp < 245.0 and mem.get("h", 0.0) > 0.0 and temp < mem.get("t", temp) - 0.5:
        gain = min(2.0 * gain, 16.0)
    cmd = {"enabled": True, "priority": 2, "duty_cycle": 0.0, "heater_kw": 0.0, "cryocooler_kw": 0.0, "coolant_loop": 0,
           "drill_rpm": 0.0, "bakeout_kw": 0.0, "purge_valve_open": False}
    if temp >= 300.0:
        cmd["coolant_loop"] = 3
    if temp < 245.0:
        cmd["heater_kw"] = min(150.0, clamp((250.0 - temp) * gain, 1.0, 40.0 * gain))
    mem["g"] = gain
    mem["h"] = cmd["heater_kw"]
    mem["t"] = temp
    if telem.get("sel_latched", False) == True:
        cmd["avionics_power_cycle"] = True
        blind = True
    if blind:
        return cmd
    batt = x[1]
    bcap = max(x[2], 1.0)
    mem["c"] = bcap             # shown in the telemetry: company/idle_care.py reads the charge with it
    if x[8] > 0 or telem.get("flare_active", False) == True:
        cmd["edac_scrub"] = True
    if x[9] > 0.0 and x[10] > 1.2:
        cmd["evade_conjunction"] = True
    if x[3] + x[4] <= 0.0 or dusk:
        return cmd              # survive the night: no bakeout on the battery
    if x[5] < 0.62:
        cmd["repair_kw"] = 12.0
        cmd["auto_repair"] = x[14] > x[13]
    if x[11] > 0.08:
        cmd["eds_dust_sweep_kw"] = 8.0

    # The stack. Clean below 0.01, dirty above 0.05: in between it finishes what it began.
    foul = x[12]
    on = mem.get("b", False)
    if foul > 0.05 and not on or foul > mem.get("v", 0.0) + 0.1:
        on = True               # a new deposit starts the count again
        mem["v"] = foul
        mem["n"] = 0
    if foul <= 0.01:
        on = False
    mem["b"] = on
    # Heat and charge come first. A machine at rest is at 300 K and full; one that was just told to stop may be at 350 K.
    if on and temp >= 245.0 and temp <= 330.0 and batt >= 0.6 * bcap and bcap > 1.0:
        n = mem.get("n", 0)
        stuck = foul > 0.95 * mem.get("v", foul)
        kw = 20.0
        if n >= 5 and stuck:
            kw = 40.0           # how much heat it takes is not documented
        if n >= 30 and stuck:
            kw = 0.0            # it does not work here: no more heat until a new deposit
        else:
            mem["n"] = n + 1
        if kw > 0.0:
            cmd["bakeout_kw"] = kw
            cmd["purge_valve_open"] = True
            cmd["coolant_loop"] = 3         # never heat with the loops stowed

    # coolant: both loops, unless one is leaking
    if cmd["coolant_loop"] > 0:
        a = x[6]
        b = x[7]
        if a >= 150.0 or b >= 150.0:
            if b < 150.0 or b < 0.8 * a:
                cmd["coolant_loop"] = 1
            elif a < 150.0 or a < 0.8 * b:
                cmd["coolant_loop"] = 2
    return cmd
