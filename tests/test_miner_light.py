"""The mine's controller in constant light: ast_c_0167 reports no change of light as a small number that never falls."""
import json
import random
from pathlib import Path

import pytest

from tools import twin

HERE = Path(__file__).parent.parent / "flight_sw"
OLD, NEW = (twin.load_script(HERE / f"miner_v{n}.py", "step_site") for n in (3, 4))
SUNNY = {"bus_temp_k": 291.5, "full_duty_draw_kw": 51.5, "battery_kwh": 2550.0, "battery_cap_kwh": 2550.0, "solar_gen_kw": 300.0, "health": 1.0, "storage_cap_t": 62.0,
         "storage_used_t": 42.0, "inv_metals": 31.1, "inv_silicon": 3.3, "inv_structural_parts": 3.0, "inv_avionics": 2.8, "loop_a_kpa": 250.0, "loop_b_kpa": 250.0}


def duties(program, lights, **more):
    mem, out = {}, []
    for change in lights:
        out.append(program(dict(SUNNY, ticks_to_lighting_change=change, **more), mem)["duty_cycle"])
    return out


@pytest.mark.parametrize("still", [0, 0.0, -1, 1, 8, None])
def test_a_mine_in_constant_light_works(still):
    assert max(duties(NEW, [still] * 6)) > 0.5
    if still is not None:
        assert max(duties(OLD, [still] * 40)) == 0.0            # what happened at tick 144166


def test_a_real_dusk_still_rests_the_mine_and_the_dark_always_does():
    assert duties(NEW, range(12, -1, -1))[4:] == [0.0] * 9
    assert max(duties(NEW, [0] * 10, solar_gen_kw=0.0) + duties(NEW, range(28, 0, -1), solar_gen_kw=0.0)) == 0.0


@pytest.mark.parametrize("seed", range(4))
def test_on_the_moon_nothing_changes(seed):
    rng, a, b = random.Random(seed), {}, {}
    for t in range(seed * 13, seed * 13 + 1_500):
        phase = t % 82
        left, sun = (54 - phase, 1.0) if phase < 54 else (82 - phase, 0.0)
        telem = dict(SUNNY, ticks_to_lighting_change=left, solar_gen_kw=300.0 * sun, bus_temp_k=rng.uniform(235, 345), battery_kwh=rng.uniform(0, 2550),
                     health=rng.uniform(0.4, 1.0), inv_metals=rng.uniform(0, 30), inv_silicon=rng.uniform(0, 8), inv_regolith=rng.uniform(0, 20),
                     inv_structural_parts=rng.uniform(0, 20), inv_avionics=rng.uniform(0, 5), sel_latched=rng.random() < 0.02)
        assert OLD(dict(telem), a) == NEW(dict(telem), b), t
        assert {k: x for k, x in b.items() if k != "l"} == a
