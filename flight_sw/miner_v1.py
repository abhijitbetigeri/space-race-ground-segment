def role():
    # What this assembly is mainly for. Change the string before upload:
    # ore, rare, smelt, refine, thorium, parts, avionics, throw, bank, auto
    return "auto"


def frac(telem, name, cap):
    # Node stock of one commodity as a share of node storage.
    return telem.get("inv_" + name, 0.0) / cap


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
    if name == "fabricate_parts":
        return s["par"] < 0.30
    return s["avi"] < 0.15


def recipe_order(want, s):
    # Recipes this assembly may run, best first. An expansion takes about 6.5 t of parts per tonne of avionics.
    if want == "smelt":
        return ["smelt_regolith", "refine_rare_earths"]
    if want == "refine":
        return ["refine_rare_earths", "smelt_regolith"]
    if want == "thorium":
        return ["enrich_thorium_fuel", "refine_rare_earths", "smelt_regolith"]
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


def step_site(telem, mem):
    # Controller for a self-expanding surface mine. Reflexes first, production last.
    # Every read has a default: a missing sensor must not raise and latch the actuators.
    want = role()
    health = telem.get("health", 1.0)
    temp = telem.get("bus_temp_k", 290.0)
    gen = telem.get("solar_gen_kw", 0.0) + telem.get("nuclear_gen_kw", 0.0)
    full = max(telem.get("full_duty_draw_kw", 1.0), 1.0)
    base = telem.get("base_draw_kw", 0.0)
    batt = telem.get("battery_kwh", 0.0)
    bcap = max(telem.get("battery_cap_kwh", 1.0), 1.0)
    cap = max(telem.get("storage_cap_t", 1.0), 1.0)
    pa = telem.get("loop_a_kpa", 250.0)
    pb = telem.get("loop_b_kpa", 250.0)
    pct = batt / bcap

    # coolant: both loops, unless one is leaking
    loop = 3
    if pa < 150.0 or pa < 0.8 * pb:
        loop = 2
    if pb < 150.0 or pb < 0.8 * pa:
        loop = 1
    if pa < 150.0 and pb < 150.0:
        loop = 3

    cmd = {
        "enabled": True,
        "priority": 2,
        "heater_kw": 0.0,
        "cryocooler_kw": 0.0,
        "edac_scrub": telem.get("edac_seu_count", 0) > 0 or telem.get("flare_active", False),
        "auto_repair": health < 0.62 and telem.get("inv_structural_parts", 0.0) > telem.get("repair_parts_needed_t", 0.0),
    }
    if health < 0.62:           # onboard repair burns avionics; routine wear is repaired by order, from parts alone
        cmd["repair_kw"] = 12.0
    if telem.get("collision_risk_pct", 0.0) > 1.2 and telem.get("orbital_debris_t", 0.0) > 0.0:
        cmd["evade_conjunction"] = True

    # stay between 245 K and 335 K; stowed loops keep the heat in through the night
    if temp < 262.0:
        loop = 0
        if temp < 245.0:
            cmd["heater_kw"] = clamp((250.0 - temp) * 0.5, 1.0, 20.0)
    cmd["coolant_loop"] = loop

    if telem.get("sel_latched", False):
        cmd["avionics_power_cycle"] = True
        cmd["duty_cycle"] = 0.0
        return cmd

    # power: run on what is generated. The battery is kept for the night, except for a small top-up when it is full.
    draw = max(full - base, 1.0)
    duty = clamp((gen * 0.99 - base) / draw, 0.0, 1.0)
    if gen > 0.0 and pct < 0.5:
        duty = duty * 0.9
    if gen > 0.0 and pct > 0.95:
        duty = clamp(duty + 0.03, 0.0, 1.0)

    # heat: never make more than the radiators reject once the bus is warm
    hgen = telem.get("heat_gen_kw", 0.0)
    hrej = telem.get("heat_reject_kw", 0.0)
    if temp > 332.0 and hgen > 1.0 and hrej > 1.0:
        duty = min(duty, clamp(hrej / hgen, 0.1, 1.0))
    if temp > 338.0:
        duty = duty * clamp(1.0 - (temp - 338.0) / 25.0, 0.0, 1.0)

    s = {
        "reg": frac(telem, "regolith", cap),
        "rare": frac(telem, "rare_earths", cap),
        "met": frac(telem, "metals", cap),
        "sil": frac(telem, "silicon", cap),
        "rr": frac(telem, "refined_rare", cap),
        "par": frac(telem, "structural_parts", cap),
        "avi": frac(telem, "avionics", cap),
        "th": frac(telem, "thorium_isotopes", cap),
    }
    used = telem.get("storage_used_t", 0.0) / cap

    # ore
    if want == "ore" or want == "rare" or want == "auto":
        ore = pick_ore(want, s["reg"], s["rare"])
        cmd["extract_target"] = ore
        stock = s["reg"] if ore == "regolith" else s["rare"]
        if want != "auto" and (stock > 0.25 or used > 0.92):
            duty = 0.0

    # recipe
    if want != "ore" and want != "rare" and want != "throw" and want != "bank":
        held = mem.get("r", None)
        now = mem.get("n", 0)
        order = recipe_order(want, s)
        dry = mem.get("d", 0) + 1
        if can_run(order[0], s):
            dry = 0
        mem["d"] = dry
        rec = pick_recipe(order, s, now, held, dry)
        if rec == held:
            mem["n"] = now + 1
        else:
            mem["r"] = rec
            mem["n"] = 0
        if rec != None:
            cmd["recipe"] = rec
            if want != "auto" and not wanted(rec, s):
                duty = 0.0      # the store is full of it: save the wear
            if rec == "fabricate_parts" and s["met"] < 0.01 and s["par"] > 25.0 * s["avi"] and s["rr"] > 0.0005:
                duty = 0.0      # parts to spare and no avionics: leave the last metal to the avionics line

    # electrolysis oxygen is slag here; so is any metal or silicon that crowds the store
    vent = {}
    if s["met"] > 0.20:
        vent["metals"] = (s["met"] - 0.18) * cap
    if s["sil"] > 0.12:
        vent["silicon"] = (s["sil"] - 0.10) * cap
    if telem.get("inv_lox", 0.0) > 0.0 and want == "smelt":
        vent["lox"] = telem.get("inv_lox", 0.0)
    if len(vent) > 0 and (want == "smelt" or want == "auto"):
        cmd["vent"] = vent
    if want == "auto" and telem.get("inv_lox", 0.0) > 0.0:
        vent["lox"] = telem.get("inv_lox", 0.0)
        cmd["vent"] = vent

    # drill, stack and dust care when there is power to spare
    if telem.get("auger_glaze_mm", 0.0) > 0.8 and pct > 0.3:
        cmd["bakeout_kw"] = 20.0
        cmd["drill_rpm"] = -40.0
    if telem.get("solar_dust_coat", 0.0) > 0.08 and gen > 0.0:
        cmd["eds_dust_sweep_kw"] = 8.0
    if telem.get("stack_fouling", 0.0) > 0.05:
        cmd["purge_valve_open"] = True

    if gen <= 0.0 and telem.get("nuclear_gen_kw", 0.0) <= 0.0:
        duty = 0.0              # night on batteries: survive, do not work
        mem["n"] = 99           # free to change at dawn: the warm-up is lost anyway
        mem["d"] = 0
    cmd["duty_cycle"] = duty
    return cmd
