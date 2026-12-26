"""The program that keeps hydrogen on a long flight far from the Sun, run in a small model of the ship. The model is fitted to the live pair cp-1 and cp-2 and has to
give back what they showed. Every flight is run at its darkest point all the way and with the warm bus of cp-1, which costs more than the cold one it will have."""
import json
from pathlib import Path

import pytest

from company import trials as T
from flight_sw.site_cooler_ship_v1 import step_site as old
from flight_sw.site_cooler_ship_v2 import step_site as new
from tests.test_cold_pair import world as cold, state as _
from tests.test_trials import ALL
from tools import lint_vm

for f in (old, new):
    f.__globals__["clamp"] = lambda x, a, b: max(a, min(b, x))
ROWS = json.loads((Path(__file__).parent / "fixtures/cold-pair-170672.json").read_text())["rows"]
LEAK, NEED, LOX = 0.0203, 5.51, 0.6                          # t per tick from 1 t of hydrogen; kW that stop it, at 340 K; kW for the oxygen beside it
SUN = 0.32 * T.HULL[0]["solar_area_m2"] + 120.0 * len(T.HULL[0]["modules"])     # kW at the Earth, by the server's answer to hydrogen_ship_1290g and the catalogue
FAR = {"ast_c_0801": (3.10, 2164), "ast_m_1013": (3.85, 2546), "ast_c_0863": (2.61, 1644)}      # AU at arrival, ticks on the way


def lose(m, kw, bus=339.0):
    need = NEED * m ** (2 / 3) * ((bus - 20.3) / 320.0) ** 2 + LOX             # Carnot: the leak and the price of each kW of it grow with the warm side
    return max(0.0, m - LEAK * m ** (2 / 3) * (bus - 20.3) / 330.0 * (1.0 - min(1.0, kw / need))) if m > 0.0 else 0.0


@pytest.mark.parametrize("tank,kw,bus", [(1, 2, 3), (5, 6, 7)])
def test_the_model_gives_back_the_live_pair(tank, kw, bus):
    m = ROWS[0][tank]
    for a, b in zip(ROWS, ROWS[1:]):
        for i in range(n := b[0] - a[0]):
            m = lose(m, b[kw] if a is ROWS[0] else a[kw] + (b[kw] - a[kw]) * i / n, a[bus])
        assert m == pytest.approx(b[tank], abs=.05), b[0]
    assert ROWS[-1][0] - ROWS[0][0] >= 97


def fly(step, sun_kw, au, ticks, hits=(), cleans=True, health=(1.0, 1.0), m=5.0):
    """Tonnes of hydrogen at the end. hits: {tick: share of the array a dust hit takes}; 8 kW take the dust off in a tick, less takes off less."""
    mem, batt, dust, low = {}, 60.0, 0.04, 99.0
    for i in range(ticks):
        dust = min(0.85, dust + dict(hits).get(i, 0.0))
        gen = sun_kw / au ** 2 * (1.0 - dust) * (health[0] + (health[1] - health[0]) * i / ticks)
        cmd = step({"fuel_lh2_t": m, "solar_gen_kw": gen, "bus_temp_k": 300.0, "battery_kwh": batt, "base_draw_kw": 4.0, "solar_dust_coat": dust}, mem)
        kw, sweep = cmd["cryocooler_kw"], cmd.get("eds_dust_sweep_kw", 0.0)
        assert kw + sweep <= max(0.0, gen - 4.0) + 0.1 * batt + 1e-6       # never more than the array and the battery give
        batt = max(0.0, min(60.0, batt + 8.64 * (gen - 4.0 - kw - sweep)))
        m, dust = lose(m, kw), max(0.04, dust - 0.05 * sweep) if cleans else dust
        low = min(low, m)
    return low


@pytest.mark.parametrize("body", FAR)
@pytest.mark.parametrize("dust,least", [(0.35, 0.5), (0.70, 0.2)])
def test_the_new_ship_keeps_its_hydrogen_even_if_the_dust_never_comes_off(body, dust, least):
    assert fly(new, SUN, *FAR[body], hits={1: dust}, cleans=False) > least          # 0.03 t are burnt in a landing


@pytest.mark.parametrize("body", FAR)
def test_it_keeps_it_with_an_array_that_falls_to_half_and_a_hit_every_300_ticks(body):
    assert fly(new, SUN, *FAR[body], hits=dict.fromkeys(range(100, 2600, 300), 0.35), health=(1.0, 0.5)) > 0.8


def test_the_old_ship_and_the_old_program_would_have_lost_it():
    hit = {100: 0.35}
    assert fly(old, 96.0, *FAR["ast_m_1013"], hits=hit) < 0.01
    assert fly(new, 96.0, *FAR["ast_m_1013"], hits=hit) > 0.1 > 0.01 > fly(old, 96.0, *FAR["ast_m_1013"], hits=hit)
    assert fly(old, SUN, *FAR["ast_m_1013"], hits={100: 0.35, 500: 0.35}) < fly(new, SUN, *FAR["ast_m_1013"], hits={100: 0.35, 500: 0.35})


def test_the_program_passes_the_linter_and_never_vents():
    assert lint_vm.lint_vm_source("flight_sw/site_cooler_ship_v2.py", "step_site") == []
    seen = {"fuel_lh2_t": 1.0, "solar_gen_kw": 80.0, "bus_temp_k": 300.0, "base_draw_kw": 4.0, "battery_kwh": 60.0}
    kw = lambda **k: new(dict(seen, **k), {})["cryocooler_kw"]
    assert kw() == 12.0 and kw(fuel_lh2_t=0.0) == 0.0 and kw(solar_gen_kw=9.0) == 5.0 and kw(solar_gen_kw=0.0) == 0.0 and kw(bus_temp_k=350.0) == 0.0 and kw(sel_latched=True) == 0.0
    assert all("vent" not in new(dict(seen, **k), {}) for k in ({}, {"lh2_ullage_kpa": 400.0}, {"lox_ullage_kpa": 400.0}, {"sel_latched": True}))
    assert "eds_dust_sweep_kw" not in new(dict(seen, solar_dust_coat=0.04), {}) and new(dict(seen, solar_dust_coat=0.35, solar_gen_kw=6.0), {})["eds_dust_sweep_kw"] == 8.0
    assert new(seen, {})["edac_scrub"] is False and new(dict(seen, sel_latched=True), {})["avionics_power_cycle"] is True


def test_cleaning_goes_on_while_it_helps_and_stops_soon_where_it_does_not():
    def on(dusts):
        mem = {}
        return [i for i, d in enumerate(dusts) if "eds_dust_sweep_kw" in new({"fuel_lh2_t": 1.0, "solar_gen_kw": 9.0, "battery_kwh": 60.0, "solar_dust_coat": d}, mem)]
    assert on([0.04] * 5 + [0.39 - 0.03 * i for i in range(12)] + [0.04] * 50) == list(range(5, 17))
    stuck = on([0.04] * 5 + [0.39] * 2500)
    assert stuck[:4] == [5, 6, 47, 48] and len(stuck) <= 10             # 2 ticks each, at ever longer intervals
    again = on([0.04] * 5 + [0.39] * 100 + [0.74] * 100)
    assert 105 in again                                      # a new hit is cleaned at once


def hull(**say):
    w = cold(**say)
    w.cfg["trials"] = {"body": "x", "hull": True}
    w.kv.pop("trial:hull", None)
    return w


def test_the_design_and_the_program_go_out_once_and_nothing_else():
    w = hull().run(30)
    assert w.get("trial:hull")["phase"] == "done" and w.get("trial:hull")["program"]
    d = w.acts("design_parametric_vehicle")
    assert [a["name"] for a in d] == [ALL["colony"]["ship"]] and d[0]["modules"] == ["solar_array"] * 3 and d[0]["solar_area_m2"] <= 300.0 and d[0]["radiator_area_m2"] <= 220.0 and not d[0]["vacuum_only"]
    assert [a["name"] for a in w.acts("upload_site_autonomy")] == [T.DEEP_SW] and {a["kind"] for _, acts in w.sent.values() for a in acts} == {"design_parametric_vehicle", "upload_site_autonomy"}
    assert d[0]["stages"] == T.DESIGNS[0]["stages"]


def test_a_full_list_gives_up_an_unused_program_and_never_the_one_of_the_ship_in_flight():
    w = hull(slots=T.SITE_SLOTS)
    w.site_sw = dict(list(w.site_sw.items())[1:], **{T.COLD_SW: {"id": "cool"}})
    w.run(30)
    assert [a["program_id"] for a in w.acts("delete_site_autonomy")] == ["old"] and w.get("trial:hull")["phase"] == "done"
    w = hull(slots=T.SITE_SLOTS, free=False)
    w.site_sw = dict(list(w.site_sw.items())[1:], **{T.COLD_SW: {"id": "cool"}})
    w.run(30)
    assert not w.acts("delete_site_autonomy") and not w.get("trial:hull").get("program")


def test_a_refused_design_ends_in_no_ship_and_no_other_design():
    w = hull(design_parametric_vehicle="failed").run(30)
    assert ALL["colony"]["ship"] not in w.blueprints and not w.acts("build_assembly")
