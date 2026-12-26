"""Version 12 of the mine's controller: a bank rests. Readings are from ticks 157389 to 157494, three sites of ours."""
import random
from pathlib import Path

import pytest

from company import mine as P
from tools import lint_vm, mine as M

HERE = Path(__file__).parent.parent / "flight_sw"
SRC = {n: (HERE / f"miner_v{n}.py").read_text() for n in (4, 8, 12)}


def program(version, role, count=None):
    return M.load(SRC[version].replace('return "auto"', f'return "{role}"', 1), f"v{version}[{role}]", count)["step_site"]


def telemetry(rng, sun=True):
    return {"bus_temp_k": rng.uniform(225, 394), "full_duty_draw_kw": 143.5, "battery_kwh": rng.uniform(0, 2550), "battery_cap_kwh": 2550.0, "solar_gen_kw": 300.0 * sun,
            "ticks_to_lighting_change": None, "health": rng.uniform(0.3, 1.0), "storage_cap_t": 62.0, "storage_used_t": rng.uniform(0, 62), "loop_a_kpa": rng.uniform(100, 250),
            "loop_b_kpa": rng.uniform(100, 250), "heat_gen_kw": rng.uniform(0, 90), "heat_reject_kw": rng.uniform(0, 90), "edac_seu_count": rng.choice((0, 3)),
            "solar_dust_coat": rng.choice((0.0, 0.1)), "repair_parts_needed_t": 1.0, "inv_structural_parts": rng.uniform(0, 9), "inv_metals": rng.uniform(0, 20),
            "inv_silicon": rng.uniform(0, 8), "inv_regolith": rng.uniform(0, 20), "sel_latched": rng.random() < 0.05}


def site(kelvin):
    return M.Site("rock", lambda t: (kelvin / 312.3) ** 4, kelvin, {})


def settled(version, kelvin, ticks=80):
    b = {k: P.BLUEPRINTS["mn_bank_v3"]["modules"].count(k) for k in P.BLUEPRINTS["mn_bank_v3"]["modules"]}
    cx = M.Complex(site(kelvin), {}, [(M.Blueprint("bank", **b), "bank", 200)])
    cx.prog["bank"] = program(version, "bank")
    for _ in range(ticks):
        cx.step()
    return cx.asms[0].temp


@pytest.mark.parametrize("kelvin, read", [(313.5, 332.0), (318.0, 335.4)])
def test_the_old_program_heats_its_bank_as_read_and_the_new_one_does_not(kelvin, read):
    assert settled(4, kelvin) == pytest.approx(read, abs=4)
    assert settled(12, kelvin) < kelvin + 2


@pytest.mark.parametrize("kelvin", [349.5, 364.0, 380.0])
def test_on_a_hot_body_a_bank_is_no_warmer_than_the_ground(kelvin):
    assert settled(12, kelvin) < kelvin + 2 < 395


@pytest.mark.parametrize("seed", range(3))
def test_a_bank_never_works_and_keeps_its_reflexes(seed):
    rng, mem, step = random.Random(seed), {}, program(12, "bank")
    for t in range(500):
        x = telemetry(rng, sun=rng.random() < 0.7)
        cmd = step(dict(x), mem)
        assert cmd["duty_cycle"] == 0.0 and cmd["enabled"]
        assert cmd["coolant_loop"] == (3 if x["bus_temp_k"] >= 300 else 0)
        assert (cmd["heater_kw"] > 0) == (x["bus_temp_k"] < 245)
        assert bool(cmd.get("avionics_power_cycle")) == x["sel_latched"]
        if not x["sel_latched"] and x["solar_gen_kw"] > 0:
            assert bool(cmd.get("edac_scrub")) == (x["edac_seu_count"] > 0)
            assert ("repair_kw" in cmd) == (x["health"] < 0.62)


@pytest.mark.parametrize("role", ["ore", "rare", "metal", "sili", "pgm", "thor", "alloy", "smelt", "refine", "parts", "avionics"])
def test_every_other_role_does_what_version_8_does(role):
    rng, a, b = random.Random(role), {}, {}
    old, new = program(8, role), program(12, role)
    for t in range(400):
        x = telemetry(rng)
        assert old(dict(x), a) == new(dict(x), b)
        assert a == b


def test_it_stays_within_the_flight_computer():
    assert lint_vm.lint_source(SRC[12].replace('return "auto"', 'return "bank"', 1), "step_site") == ([], [])
    ops, rng, mem = [0], random.Random(1), {}
    step = program(12, "bank", ops)
    for _ in range(200):
        ops[0] = 0
        step(telemetry(rng), mem)
        assert ops[0] < 2400
