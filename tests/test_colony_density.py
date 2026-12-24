"""Size limits of an assembly and the night program, on one assembly at a time. Offline."""
import json

import pytest

from tools import colony_density as cd, lint_vm


def test_the_proposed_program_is_flyable_and_leaves_the_current_one_alone():
    for role in ("ore", "smelt", "bank"):
        src = cd.source("warm").replace('return "auto"', f'return "{role}"', 1)
        assert lint_vm.lint_source(src, "step_site") == ([], [])
        ops = [0]
        step = cd.M.load(src, "t", ops)["step_site"]
        step({"tick": 1, "bus_temp_k": 330., "full_duty_draw_kw": 80., "battery_kwh": 2000., "battery_cap_kwh": 2550., "solar_gen_kw": 200., "health": 1.,
              "ticks_to_lighting_change": 3, "storage_cap_t": 62.}, {})
        assert 0 < ops[0] <= cd.M.MOST_OPS
    assert cd.source() == cd.M.PROGRAM.read_text() and cd.path("current") == cd.M.PROGRAM
    with pytest.raises(ValueError):
        cd.swap("x x", ("x", "y"))


def test_machines_do_work_by_day():
    for task in ("ore", "smelt", "parts"):
        assert cd.night(task, 25, 1.)["made"] > 200


def test_fifty_units_lose_nothing_in_the_worst_case_and_a_hundred_freeze():
    for task in cd.ROLES:
        fifty, hundred = [cd.night(task, u, 0., .75) for u in (50, 100)]
        assert fifty["alive"] and fifty["health"] > .9 and fifty["low_k"] > 218, task
        assert not hundred["alive"], task


def test_the_unknown_heat_of_a_resting_machine_decides_the_size():
    cold, warm = [cd.largest("ore", h) for h in (0., 1.)]
    assert cold < 25 and warm >= 200
    assert cd.largest("ore", 0., leak="shell") > cold                       # and so does the law of the loss
    assert cd.largest("ore", 0., test="alive") >= 50


def test_the_warm_program_widens_the_margin_and_costs_no_output():
    for task in ("ore", "smelt", "parts"):
        old, new = [cd.night(task, 50, 0., .75, program=p) for p in ("current", "warm")]
        assert not old["survives"] and new["passes"] and new["low_k"] > old["low_k"]+10
        old, new = [cd.night(task, 50, .5, program=p) for p in ("current", "warm")]
        assert new["made"] >= .99*old["made"] and new["hot_ticks"] <= old["hot_ticks"]


def test_constant_light_has_no_night_to_fear():
    assert all(cd.night(t, 200, 0., place="kamo")["survives"] for t in cd.ROLES)


def test_the_shell_law_is_the_same_for_one_machine():
    one = [cd.night("ore", 1, .5, leak=k) for k in cd.LEAKS]
    assert one[0]["low_k"] == one[1]["low_k"] and one[0]["charge"] == one[1]["charge"]


def test_every_variant_fits_the_frame():
    for task in ("ore", "smelt", "parts"):
        assert all(bp.slots <= 12 for bp in cd.variants(task).values())


def frame():
    site = dict(units=dict(active=3), attempts=dict(last=10), missions=[], assets=[dict(assembly="a", state="active", blueprint="mn_miner_v3", role="ore")]*3, builds=[])
    return dict(tick=100, end=600, remaining=500, site=site, board=dict(hubs=[dict(stations=[1]*204)]), calibration=dict(credit=dict(value=1., low=.9, high=1.1)))


def test_slots_and_machines_on_record():
    assert cd.slots(frame()) == dict(cap=2048, orbit=204, site=3, free=1841)
    site = dict(assets=[dict(assembly="a", state="active", blueprint="mn_miner_v3", role="ore"), dict(assembly="k", state="active", blueprint=None, role="parts"),
                        dict(assembly="w", state="wrecked", blueprint=None, role="parts")],
                builds=[dict(assembly="a", tick=5, units=1), dict(assembly="a", tick=9, units=4)])
    assert cd.fleet(site, 6) == [("mn_miner_v3", "ore", 1), ("mn_seed_v3", "parts", 1)] and cd.fleet(site, 9)[0][2] == 5


def test_options_never_claim_what_nobody_measured():
    run = lambda listed, lost=0: dict(units=10, lost=lost, assemblies=5, listed=listed, stock_usd=0., start_usd=0., mined=dict(regolith=100.))
    runs = {"50": run(100.), "100": run(130.), "warm": run(99.), "50 cold": run(90.), "100 cold": run(1., 9), "warm cold": run(95.), "50 poor": run(5.), "warm poor": run(5.)}
    found = dict(growth=runs, binding=dict(slots=dict(free=1841), best_case=runs["50"], units_to_fill=92050, reserve_to_fill_t=1, units_now=3), evidence=dict(largest_seen=3),
                 largest={t: {} for t in cd.ROLES}, rank=[], output={})
    dense, warm = cd.study(frame(), found=found)
    assert dense["feasible"] is None and warm["feasible"] is None
    assert dense["delta"] == dict(low=-89, base=0, high=30) and warm["delta"] == dict(low=-1, base=0, high=5)
    assert dense["stresses"]["deposit like Malapert"] == 0 and dense["spend_usd"] == 0
    json.dumps([dense, warm], allow_nan=False)


def test_the_planner_keeps_its_limit():
    assert cd.P.NIGHT_UNITS == 50
    ground, used = cd.mr.Ground(shared_t=2_050.), cd.M.PROGRAM
    a = cd.growth(ground, 60, units=100, program="warm", idle_heat=0.)
    assert cd.P.NIGHT_UNITS == 50 and cd.M.PROGRAM == used and a["units"] > 0
    assert cd.growth(ground, 60) == cd.growth(ground, 60)
