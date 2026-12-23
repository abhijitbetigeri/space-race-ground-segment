"""Run a site program on the autonomy stand and compare it with tools/mine.py. Each completed run costs $750 of game money.

    python tools/surface_stand.py parts --scenario lunar_night            what tools/mine.py expects; free
    python tools/surface_stand.py parts --scenario lunar_night --send     the same, then one paid run
    python tools/surface_stand.py parts --probe night --send              our program with a recorder and forced loads

The stand has one machine of its own: a program, a scenario, a length and a seed are all it takes, so a design is
never tested there, only the laws of heat and charge and the program that lives by them. Runs are appended to
data/autonomy_runs.jsonl. A run is sent once, never again: a case already in the file is refused, and so is the
ninth run of this tool. A request lost on the way is written down as a run, because it may have been billed.
A program that costs more operations a tick than any the stand has run is refused too: the recorder of the older
probes is that heavy with the present program, so they need --program flight_sw/miner_v1.py.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import lint_vm  # noqa: E402
import mine  # noqa: E402

LOG = ROOT / "data" / "autonomy_runs.jsonl"
MAX_RUNS = 10
SCENARIOS = ("lunar_night", "cme_storm", "cryo_boiloff", "silica_glaze", "high_heat", "kessler_debris", "orbital_conjunction")
SENSORS = ("solar_gen_kw", "base_draw_kw", "full_duty_draw_kw", "heat_gen_kw", "heat_reject_kw", "battery_kwh", "bus_temp_k",
           "last_power_ratio", "solar_dust_coat")
FIRST = ("battery_cap_kwh", "storage_cap_t", "recipe_energy_mult", "tick", "ticks_to_lighting_change", "env_temp_k", "ambient_temp_k")
# What a probe changes in the commands of our program, by tick `i` of the run and bus temperature `t`.
PROBES = {
    "sunrise": "",
    "record": "",
    "blind": "",
    # full work for three dark ticks, then hold 228 K for eleven: draw and heat of work, and what a cold battery gives
    "night": """
    if i >= 10 and i < 13:
        cmd["duty_cycle"] = 1.0
    if i >= 14 and i < 25:
        cmd["heater_kw"] = clamp((230.0 - t) * 0.5, 0.0, 20.0)
""",
    # empty most of the battery in the first lit tick, watch it charge, then ask a cold battery for full power
    "charge": """
    if i == 0 or i == 7:
        cmd["duty_cycle"] = 1.0
    if i >= 1 and i < 4:
        cmd["duty_cycle"] = 0.0
    if i >= 4 and i < 8:
        cmd["heater_kw"] = 0.0
""",
    # the whole night at 232 K, loops stowed: is the heat loss the one the insulation law gives?
    "cool": """
    if i < 3:
        cmd["duty_cycle"] = 0.0
    else:
        cmd["coolant_loop"] = 0
        cmd["heater_kw"] = clamp((232.0 - t) * 0.2 + 1.97, 0.0, 20.0)
""",
}


# The probe "sunrise" tells the program at ticks 5 to 7, with the bus cold and the battery nearly full, that the sun is up.
# Nothing else is touched and every command is the program's own. The battery stands in for the array.
SUNRISE = (5, 8)
# The probe "blind" gives it in the lit ticks 1 to 3 no temperature, no charge and no draw; then the night runs its course.
BLIND = {1: '"battery_kwh": telem.get("battery_kwh"), "full_duty_draw_kw": 82.0, "bus_temp_k": None',
         2: '"full_duty_draw_kw": 82.0, "bus_temp_k": telem.get("bus_temp_k")',
         3: '"battery_kwh": telem.get("battery_kwh"), "full_duty_draw_kw": None, "bus_temp_k": telem.get("bus_temp_k")'}
STOCK = ("regolith", "rare_earths", "metals", "silicon", "refined_rare", "structural_parts", "avionics", "thorium_isotopes")


def source(role, probe=None, path=None):
    """The site program of one role; a probe wraps it and keeps what every sensor said in `mem`."""
    src = (path or mine.PROGRAM).read_text().replace('return "auto"', f'return "{role}"', 1)
    if probe is None:
        return src
    names = ", ".join(f'"t{i}"' for i in range(72))
    row = ", ".join(f'round(telem.get("{s}", -1.0), 3)' for s in SENSORS)
    first = ", ".join(f'telem.get("{s}", -1.0)' for s in FIRST)
    seen = "telem"
    record = f"""    if i == 0:
        mem["first"] = [{first}]
    names = [{names}]
    log = mem.get("log", {{}})
    if i < 72:
        log[names[i]] = [{row}]
    mem["log"] = log
"""
    if probe == "blind":
        record = ""
        for tick, row in BLIND.items():
            seen = '{"solar_gen_kw": telem.get("solar_gen_kw", 0.0), "battery_cap_kwh": 850.0, ' + f"{row}}} if i == {tick} else ({seen})"
    if probe == "sunrise":
        read = sorted(set(re.findall(r'telem(?:\.get\(|, )"(\w+[a-z])"', src)) | {"inv_" + c for c in STOCK})
        seen = "{" + ", ".join(f'"{s}": telem.get("{s}", {240.0 if s.startswith("loop_") else 0.0})' for s in read if s not in ("solar_gen_kw", "ticks_to_lighting_change"))
        seen += ', "solar_gen_kw": 120.0, "ticks_to_lighting_change": 40.0}'
        record = ""                 # the trace says enough, and the flight computer counts every name
        seen = f"{seen} if i >= {SUNRISE[0]} and i < {SUNRISE[1]} else telem"
    # a function gets a copy of `mem`, so the program hands its own back
    head, body = src.split("def step_site(", 1)
    return head + "def fly(" + body.replace("return cmd\n", "return [cmd, mem]\n") + f"""

def step_site(telem, mem):
    i = mem.get("i", 0)
    t = telem.get("bus_temp_k", 290.0)
{record}    mem["i"] = i + 1
    seen = {seen}
    out = fly(seen, mem)
    cmd = out[0]
    for k in out[1]:
        mem[k] = out[1][k]
{PROBES[probe].strip(chr(10))}
    return cmd
"""


def past():
    return [json.loads(line) for line in LOG.open()] if LOG.exists() else []


def allowed(runs, key):
    """Why this case may not be sent, or None."""
    mine_ = [r for r in runs if r.get("key")]
    if key in {r["key"] for r in mine_}:
        return "already run"
    return "run limit reached" if len(mine_) >= MAX_RUNS else None


def send(body):
    """One request, never repeated."""
    import httpx
    from ground_segment.client import SpaceRaceClient
    try:
        return SpaceRaceClient()._request("POST", "/v1/company/test-stand/autonomy", retry=False, json=body, timeout=180.0)
    except httpx.TransportError as exc:
        return {"lost": type(exc).__name__}


def compare(trace, model, every=6):
    """Rows of (tick, kelvin seen, kelvin expected, kWh seen, kWh expected) and the largest difference of each."""
    rows = [(t["tick"], t["bus_temp_k"], round(m["bus_temp_k"], 1), t["battery_kwh"], round(m["battery_kwh"], 1))
            for t, m in zip(trace, model)]
    worst = (max(abs(r[1] - r[2]) for r in rows), max(abs(r[3] - r[4]) for r in rows))
    return rows[::every], worst


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("role")
    ap.add_argument("--scenario", choices=SCENARIOS, default="lunar_night")
    ap.add_argument("--ticks", type=int, default=72)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--probe", choices=PROBES)
    ap.add_argument("--program", type=Path, help="site program, if not the one in use")
    ap.add_argument("--send", action="store_true", help="pay for one run")
    a = ap.parse_args(argv)
    src = source(a.role, a.probe, a.program)
    bad = lint_vm.lint_source(src, "step_site")
    if bad != ([], []) or not 1 <= a.ticks <= 72:
        print("not sent:", bad or a.ticks)
        return 2
    body = {"code": src, "scenario": a.scenario, "ticks": a.ticks, "seed": a.seed}
    key = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:16]
    model = mine.stand(src, a.scenario, a.ticks)
    print("expected:", json.dumps(model[-1]) if model else "no model of this scenario")
    if model and max(m["ops"] for m in model) > mine.MOST_OPS:
        print("not sent: %d operations in one tick" % max(m["ops"] for m in model))
        return 2
    if not a.send:
        return 0
    why = allowed(past(), key)
    if why:
        print("not sent:", why)
        return 1
    res = send(body)
    with LOG.open("a") as f:
        f.write(json.dumps({"key": key, "task": a.role, "scenario": a.scenario, "probe": a.probe, "program": (a.program or mine.PROGRAM).stem, "ticks": a.ticks, "seed": a.seed, "result": res}) + "\n")
    print(json.dumps({k: v for k, v in res.items() if not isinstance(v, (list, dict))}))
    if model and res.get("trace"):
        rows, worst = compare(res["trace"], model)
        for r in rows:
            print(*r)
        print("largest difference: %.1f K, %.1f kWh" % worst)
    return 0


if __name__ == "__main__":
    sys.exit(main())
