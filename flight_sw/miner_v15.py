def role():
    # What this assembly is mainly for. Change the string before upload:
    # ore, rare, metal, sili, pgm, thor, alloy, smelt, refine, strip, thorium, parts, avionics, throw, bank, auto
    return "auto"


def pick_ore(want, reg, rare):
    # Own ore first; help with the other one when ours is plentiful and it is short.
    if want == "rare":
        if rare > 0.20 and reg < 0.10:
            return "regolith"
        return "rare_earths"
    if want == "ore":
        if reg > 0.20 and rare < 0.02:
            return "rare_earths"
        return "regolith"
    if rare < 0.04 and rare < 0.4 * reg:
        return "rare_earths"
    return "regolith"


def can_run(name, s):
    # True when the inputs are there and the output is still wanted.
    if name == "smelt_regolith":
        return s["reg"] > 0.0005 and (s["met"] < 0.15 or s["sil"] < 0.08)
    if name == "refine_rare_earths":
        return s["rare"] > 0.0002 and s["rr"] < 0.10
    if name == "enrich_thorium_fuel":
        return s["rare"] > 0.0002 and s["reg"] > 0.0002 and s["th"] < 0.10
    if name == "alloy_niobium_nozzles":
        return s["met"] > 0.0002 and s["rr"] > 0.00005 and s["pgm"] > 0.00005 and s["par"] < 0.30
    if name == "fabricate_parts":
        return s["met"] > 0.0002 and s["sil"] > 0.00005 and s["par"] < 0.30
    if name == "fabricate_avionics":
        return s["rr"] > 0.00005 and s["sil"] > 0.0001 and s["met"] > 0.00005 and s["avi"] < 0.15
    return False


def wanted(name, s):
    # True when the output is short, whatever the inputs.
    if name == "smelt_regolith":
        return s["met"] < 0.15 or s["sil"] < 0.08
    if name == "refine_rare_earths":
        return s["rr"] < 0.10
    if name == "enrich_thorium_fuel":
        return s["th"] < 0.10
    if name == "fabricate_parts" or name == "alloy_niobium_nozzles":
        return s["par"] < 0.30
    return s["avi"] < 0.15


def recipe_order(want, s):
    # Recipes this assembly may run, best first. An expansion takes about 6.5 t of parts per tonne of avionics.
    if want == "smelt":
        return ["smelt_regolith", "refine_rare_earths"]
    if want == "refine":
        return ["refine_rare_earths", "smelt_regolith"]
    if want == "strip":
        return ["refine_rare_earths"]
    if want == "thorium":
        return ["enrich_thorium_fuel", "refine_rare_earths", "smelt_regolith"]
    if want == "alloy":
        return ["alloy_niobium_nozzles", "fabricate_parts", "fabricate_avionics"]
    if want == "parts":
        if s["par"] > 0.15 and s["par"] > 25.0 * s["avi"] and s["rr"] > 0.002:
            return ["fabricate_avionics", "fabricate_parts"]
        return ["fabricate_parts", "fabricate_avionics"]
    if want == "avionics":
        if s["avi"] > 0.02 and s["par"] < 2.0 * s["avi"]:
            return ["fabricate_parts", "fabricate_avionics"]
        return ["fabricate_avionics", "fabricate_parts"]
    if s["met"] < 0.02 or s["sil"] < 0.01:
        return ["smelt_regolith", "fabricate_parts", "refine_rare_earths", "fabricate_avionics"]
    if s["avi"] < 0.15 * s["par"]:
        return ["fabricate_avionics", "refine_rare_earths", "fabricate_parts", "smelt_regolith"]
    return ["fabricate_parts", "smelt_regolith", "refine_rare_earths", "fabricate_avionics"]


def pick_recipe(order, s, now, held, dry):
    # A change restarts the warm-up (five ticks to full rate), so changes must be rare:
    # a second-choice recipe keeps the machine for ten ticks, and the first choice may wait six ticks for its inputs.
    first = order[0]
    if held != None and held != first and held in order and now < 10 and can_run(held, s):
        return held
    if can_run(first, s) or (dry < 6 and wanted(first, s)):
        return first
    for r in order:
        if can_run(r, s):
            return r
    return first


def rest(temp, gain):
    # Commands for a machine that does not work: loops open when it is hot, stowed when it is not, and heat below 245 K.
    # Open loops cost a machine at rest 65 K in one dark tick.
    cmd = {"enabled": True, "priority": 2, "duty_cycle": 0.0, "heater_kw": 0.0, "cryocooler_kw": 0.0, "coolant_loop": 0}
    if temp >= 300.0:
        cmd["coolant_loop"] = 3
    if temp < 245.0:
        cmd["heater_kw"] = min(150.0, clamp((250.0 - temp) * gain, 1.0, 40.0 * gain))
    return cmd


def step_site(telem, mem):
    # Controller for a self-expanding surface mine. Reflexes first, production last.
    # A missing sensor has a default; one that is not a number, or no reading of heat, draw or charge, puts the machine to rest.
    # The computer allows 2,400 operations a tick and leaves everything at full power when they run out: keep this short.
    want = role()
    x = [
        telem.get("bus_temp_k", -1.0),
        telem.get("full_duty_draw_kw", -1.0),
        telem.get("battery_kwh", -1.0),
        telem.get("battery_cap_kwh", 1.0),
        telem.get("solar_gen_kw", 0.0),
        telem.get("nuclear_gen_kw", 0.0),
        telem.get("ticks_to_lighting_change", 14.0),
        telem.get("health", 1.0),
        telem.get("storage_cap_t", 1.0),
        telem.get("storage_used_t", 0.0),
        telem.get("loop_a_kpa", 250.0),
        telem.get("loop_b_kpa", 250.0),
        telem.get("heat_gen_kw", 0.0),
        telem.get("heat_reject_kw", 0.0),
        telem.get("edac_seu_count", 0),
        telem.get("orbital_debris_t", 0.0),
        telem.get("collision_risk_pct", 0.0),
        telem.get("auger_glaze_mm", 0.0),
        telem.get("solar_dust_coat", 0.0),
        telem.get("stack_fouling", 0.0),
        telem.get("repair_parts_needed_t", 0.0),
        telem.get("inv_lox", 0.0),
    ]
    i = [
        telem.get("inv_regolith", 0.0),
        telem.get("inv_rare_earths", 0.0),
        telem.get("inv_metals", 0.0),
        telem.get("inv_silicon", 0.0),
        telem.get("inv_refined_rare", 0.0),
        telem.get("inv_structural_parts", 0.0),
        telem.get("inv_avionics", 0.0),
        telem.get("inv_thorium_isotopes", 0.0),
        telem.get("inv_pgms", 0.0),
    ]
    left = x[6]
    # Before a night this number falls by one every tick. An asteroid in constant light shows a small one that never falls,
    # and a mine that took it for dusk slept in full sun (ast_c_0167, tick 144166). In the dark nobody works anyway.
    dusk = left != None and left <= 8.0
    if dusk and mem.get("l", 99.0) <= left:
        dusk = False
        left = None
    mem["l"] = 99.0 if x[6] == None else x[6]
    if left == None:             # a site in constant light has no change to tell
        left = 14.0
        x[6] = left
    temp = x[0]
    blind = None in x or None in i or min(x[0], x[1], x[2]) < 0.0 or sum(x) - sum(x) != 0.0
    if temp == None or not temp > 0.0:
        temp = mem.get("t", 290.0)
    # The heater gain doubles while the bus keeps falling: how the heat loss grows with the units is not known.
    # What a called function writes into `mem` is lost: write it here only.
    gain = mem.get("g", 0.5)
    if temp > 262.0:
        gain = 0.5
    elif temp < 245.0 and mem.get("h", 0.0) > 0.0 and temp < mem.get("t", temp) - 0.5:
        gain = min(2.0 * gain, 16.0)
    cmd = rest(temp, gain)
    mem["g"] = gain
    mem["h"] = cmd["heater_kw"]
    mem["t"] = temp
    if telem.get("sel_latched", False) == True:
        cmd["avionics_power_cycle"] = True
        blind = True
    if blind:
        mem["u"] = 0.0
        return cmd
    full = max(x[1], 1.0)
    batt = x[2]
    bcap = max(x[3], 1.0)
    gen = x[4] + x[5]
    health = x[7]
    cap = max(x[8], 1.0)
    pct = batt / bcap
    mem["c"] = bcap             # shown in the telemetry: is the capacity told per unit or for the assembly?
    mem["f"] = full

    if x[14] > 0 or telem.get("flare_active", False) == True:
        cmd["edac_scrub"] = True
    if x[15] > 0.0 and x[16] > 1.2:
        cmd["evade_conjunction"] = True
    # Machines at a site share their charge, one battery after another, so a full battery here says nothing about the site.
    # The low sun of the last 8 ticks fills every battery when nobody works, and does not when they do (Malapert, tick 140820).
    if gen <= 0.0 or dusk:      # survive, do not work
        mem["n"] = 99           # free to change at dawn: the warm-up is lost anyway
        mem["d"] = 0
        mem["u"] = 0.0
        return cmd
    if health < 0.62:           # onboard repair burns avionics; routine wear is repaired by order, from parts alone
        cmd["repair_kw"] = 12.0
        cmd["auto_repair"] = i[5] > x[20]

    # power: the battery comes first, so that it is full when the rest before dark begins; work gets what is left of the sun.
    duty = clamp((gen * 0.96 - cmd["heater_kw"] - max(bcap - batt, 0.0) / (8.0 * max(left - 8.0, 1.0))) / full, 0.0, 1.0)
    if pct < 0.25 and bcap > 1.0:       # one without a battery works from the sun alone
        duty = 0.0              # an empty battery means an empty site: the last machine in line gets no heat while others work
    elif pct < 0.5:
        duty = duty * 0.9
    if pct > 0.95 and left > 2.0:
        duty = clamp(duty + 0.03, 0.0, 1.0)

    # heat: never make more than the radiators reject once the bus is warm
    if temp > 332.0 and x[12] > 1.0 and x[13] > 1.0:
        duty = min(duty, clamp(x[13] / x[12], 0.1, 1.0))
    if temp > 338.0:
        duty = duty * clamp(1.0 - (temp - 338.0) / 25.0, 0.0, 1.0)

    # ore
    reg = i[0] / cap
    rare = i[1] / cap
    if want in ["metal", "sili", "pgm", "thor"]:        # native ores need no smelter
        # platinum metals count in the company's value as they lie in the store, so they are dug until it is full
        k = {"metal": [2, "metals", 0.15], "sili": [3, "silicon", 0.15], "pgm": [8, "pgms", 0.90], "thor": [7, "thorium_isotopes", 0.90]}[want]
        cmd["extract_target"] = k[1]
        if i[k[0]] > k[2] * cap or x[9] > 0.92 * cap:
            duty = 0.0
    if want in ["ore", "rare", "auto"]:
        ore = pick_ore(want, reg, rare)
        cmd["extract_target"] = ore
        stock = i[0] if ore == "regolith" else i[1]
        if want != "auto" and (stock > 0.25 * cap or x[9] > 0.92 * cap):
            duty = 0.0

    # recipe
    if want not in ["ore", "rare", "metal", "sili", "pgm", "thor", "throw", "bank"]:
        s = {
            "reg": reg,
            "rare": rare,
            "met": i[2] / cap,
            "sil": i[3] / cap,
            "rr": i[4] / cap,
            "par": i[5] / cap,
            "avi": i[6] / cap,
            "th": i[7] / cap,
            "pgm": i[8] / cap,
        }
        held = mem.get("r", None)
        now = mem.get("n", 0)
        order = recipe_order(want, s)
        # "strip" refines for the 0.3 t of metals in every batch, where no other metal is left: the refined rare earths are in the way
        if want == "strip":
            if s["rr"] > 0.06:
                cmd["vent"] = {"refined_rare": i[4] - 0.05 * cap}
            s["rr"] = 0.0 if s["met"] < 0.15 else 1.0
        dry = mem.get("d", 0) + 1
        if can_run(order[0], s):
            dry = 0
        mem["d"] = dry
        rec = pick_recipe(order, s, now, held, dry)
        # One that made nothing kept its full duty, and the first tonne of another recipe took it from 339 to 395 K in one tick
        # (simulated, ast_m_0107): it comes up from a quarter again.
        if dry > 0 or rec != held:
            mem["u"] = 0.0
        if rec == held:
            mem["n"] = now + 1
        else:
            mem["r"] = rec
            mem["n"] = 0
        if rec != None:
            cmd["recipe"] = rec
            if dry > 12 and not can_run(rec, s):
                duty = 0.0      # nothing to work on: a starved machine draws as much as a busy one
            if want != "auto" and not wanted(rec, s):
                duty = 0.0      # the store is full of it: save the wear
            if rec == "fabricate_parts" and s["met"] < 0.01 and s["par"] > 25.0 * s["avi"] and s["rr"] > 0.0005:
                duty = 0.0      # parts to spare and no avionics: leave the last metal to the avionics line

    # electrolysis oxygen is slag here; so is any metal or silicon that crowds the store
    if want == "smelt" or want == "auto":
        vent = {}
        if s["met"] > 0.20:
            vent["metals"] = i[2] - 0.18 * cap
        if s["sil"] > 0.12:
            vent["silicon"] = i[3] - 0.10 * cap
        if x[21] > 0.0:
            vent["lox"] = x[21]
        if len(vent) > 0:
            cmd["vent"] = vent

    # drill, stack and dust care when there is power to spare
    if x[17] > 0.8 and pct > 0.3:
        cmd["bakeout_kw"] = 20.0
        cmd["drill_rpm"] = -40.0
    if x[18] > 0.08:
        cmd["eds_dust_sweep_kw"] = 8.0
    if x[19] > 0.05:
        cmd["purge_valve_open"] = True

    # Work comes up by a quarter a tick, and never with the loops stowed: that took a machine to 493 K in one tick.
    duty = min(duty, mem.get("u", 0.0) + 0.25)
    # The limit above only looks at a bus over 332 K. From 330 K full duty led to 395 K one tick later (simulated, three radiators),
    # so each machine also finds its own ceiling: down by a tenth when hot, up by half a hundredth after a tick at the ceiling that left room.
    top = mem.get("x", 0.6)
    # One that gets half the ore it could use stays cool at any duty, and says nothing about the ceiling: a smelter learned 1.0 that way
    # and was at 393 K when ore came. So the heat it makes per duty is compared with the most it ever made on this recipe.
    work = x[12] / (full * max(mem.get("u", 0.0), 0.05))
    best = mem.get("k", 0.0)
    if mem.get("n", 0) == 0:
        best = 0.0
    if mem.get("u", 0.0) > 0.2:
        best = max(best, work)
    mem["k"] = best
    if temp > 358.0:
        top = max(0.2, min(top, mem.get("u", 0.0)) * 0.9)
    elif temp < 350.0 and mem.get("u", 0.0) > top - 0.02 and work >= 0.9 * best:
        top = min(1.0, top + 0.005)
    mem["x"] = top
    duty = min(duty, top)
    if duty < 0.05:
        duty = 0.0
    mem["u"] = duty
    cmd["duty_cycle"] = duty
    # coolant: both loops, unless one is leaking
    if duty > 0.0 or temp >= 300.0:
        a = x[10]
        b = x[11]
        cmd["coolant_loop"] = 3
        if a >= 150.0 or b >= 150.0:
            if b < 150.0 or b < 0.8 * a:
                cmd["coolant_loop"] = 1
            elif a < 150.0 or a < 0.8 * b:
                cmd["coolant_loop"] = 2
    return cmd
