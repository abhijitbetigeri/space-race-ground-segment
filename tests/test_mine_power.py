"""Heat and charge of the surface machines: the stand's readings, the night gate, dusk, sunrise and a new kit on an old site. Run:
    .venv/bin/python -m pytest tests/test_mine_power.py -q
"""
import json
import math
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests"), str(ROOT)]
import mine as M  # noqa: E402
import surface_stand as S  # noqa: E402
from company import mine as P  # noqa: E402
from test_mine_planner import BPS, Server  # noqa: E402

V1, V2, V3 = (ROOT / "flight_sw" / f"miner_v{n}.py" for n in (1, 2, 3))
NEW = [n for n in P.BLUEPRINTS if n.endswith("_v3")]
GRADES = {"regolith": 0.87, "rare_earths": 0.23}
LEFT = {"metals": 33.37, "structural_parts": 25.25, "avionics": 4.82, "silicon": 3.0}       # what lies at the site
TASK = {P.blueprint_for(t, z): t for t in ("rare", "ore", "refine", "smelt", "avionics", "parts", "bank") for z in "sf"}


def ridge(flux=1.0):
    site = M.make_site("ridge", GRADES)
    light = site.light
    site.light = lambda t: flux * light(t)
    return site


# ------------------------------------------------------------------ the model against the stand
def test_the_model_follows_the_stand():
    """Tick, kelvin and kWh as the stand gave them (72 ticks, seed 42), with no program fault."""
    seen = {("sunrise", V1): [(4, 241.2, 847.3), (5, 493.0, 69.1), (6, 258.7, 52.9), (10, 234.4, 0.0)],
            ("sunrise", V2): [(1, 275.3, 825.7), (4, 260.3, 838.1), (5, 268.9, 640.0), (6, 269.7, 257.1), (7, 273.1, 0.0), (13, 215.2, 0.0)],
            ("blind", V2): [(1, 263.4, 850.0), (3, 248.0, 850.0), (12, 240.0, 667.0), (24, 240.6, 397.4), (36, 240.9, 128.2), (48, 191.8, 0.0)]}
    for (probe, path), rows in seen.items():
        out = M.stand(S.source("parts", probe, path))
        for tick, kelvin, kwh in rows:
            assert abs(out[tick]["bus_temp_k"] - kelvin) < 13.0, (probe, path.stem, tick)
            assert abs(out[tick]["battery_kwh"] - kwh) < 32.0, (probe, path.stem, tick)


def test_the_night_ends_when_the_stand_says():
    out = M.stand(S.source("parts", "blind"))
    first = next(r["tick"] for r in out if r["health"] < 1.0)
    assert abs(first - 45) <= 1


def test_a_called_function_cannot_change_what_it_was_given():
    src = "def put(m):\n    m[\"a\"] = 1\n    return 0\n\n\ndef step_site(telem, mem):\n    put(mem)\n    return mem\n"
    assert M.load(src, "x")["step_site"]({}, {}) == {}


# ------------------------------------------------------------------ the night gate
def test_the_night_draw_carries_the_heater_and_the_battery_loss():
    for n, b in P.BLUEPRINTS.items():
        assert b["idle_kwh"] == math.ceil(M.dark_kwh(BPS[n])), n
        assert b["mass_t"] == pytest.approx(BPS[n].mass), n
        assert b["idle_kwh"] > BPS[n].base_kw * M.H / M.ONE_WAY + 15.0, n


def test_only_the_third_set_outlasts_the_night():
    assert {n for n in P.BLUEPRINTS if P.night_ok(n, 28)} == set(NEW)
    assert {P.blueprint_for(t, z) for t in P.TASKS + ("bank",) for z in "sf"} < set(NEW)


def test_the_seed_is_the_lightest_factory_that_passes():
    ok = lambda b: b.batt >= 33 * math.ceil(M.dark_kwh(b))
    passing = [M.rig("x", F=f, S=s, R=1, B=b).mass for f in (1, 2) for s in (1, 2) for b in range(1, 5) if ok(M.rig("x", F=f, S=s, R=1, B=b))]
    assert min(passing) == pytest.approx(P.SEED_KIT["mass_t"])
    assert P.SEED_KIT["mass_t"] < P.FACTORY_KIT["mass_t"] == pytest.approx(BPS["mn_factory_s_v3"].mass)


# ------------------------------------------------------------------ dusk
@pytest.mark.parametrize("left", [10, 18])
@pytest.mark.parametrize("flux", [1.0, 0.75])
def test_what_starts_empty_is_charged_at_dusk(left, flux):
    for name in NEW:
        for physics in ({}, {"idle_heat": 0.0}, {"idle_kw": 0.3}):
            for units in (1, P.NIGHT_UNITS):
                cx = M.Complex(ridge(flux), {}, start_tick=54 - left, **physics)
                for c, t in {"regolith": 3.0, "rare_earths": 3.0, "metals": 8.0, "silicon": 5.0, "structural_parts": 5.0, "refined_rare": 1.0}.items():
                    cx.add(c, t, "in")
                a = M.Assembly(BPS[name], TASK.get(name, "parts"), units, batt=0.0, temp=250.0)
                cx.asms.append(a)
                for _ in range(left):
                    cx.step()
                assert a.batt > 0.95 * a.bp.batt, (name, physics, units)
                for _ in range(28):
                    cx.step()
                assert a.health > 0.95 and a.batt > 0.1 * a.bp.batt, (name, physics, units)


def night(units, path=V2):
    """One night of the leakiest design when the heat loss grows with the units and the idle draw is the stand's."""
    cx = M.Complex(ridge(), {}, start_tick=54, path=path, idle_kw=0.3)
    a = M.Assembly(BPS["mn_factory_v3"], "bank", units, batt=2550.0, temp=250.0)
    cx.asms.append(a)
    for _ in range(28):
        cx.step()
    return a.health


def test_the_unit_limit_holds_when_the_loss_grows_with_the_units():
    assert night(P.NIGHT_UNITS) > 0.99 and night(200) < 0.9
    assert night(P.NIGHT_UNITS, V1) < 0.9                        # its heater stops at 20 kW


def test_the_planner_keeps_assemblies_small():
    x = {"assembly_id": "a", "label": "mn-ore-f-1", "unit_count": P.NIGHT_UNITS, "health": 1.0, "battery_kwh": 2550.0 * P.NIGHT_UNITS, "blueprint": "mn_miner_v3", "site_autonomy_program_id": "mine_ore_v3"}
    y = dict(x, assembly_id="b", label="mn-parts-f-1", blueprint="mn_factory_v3", site_autonomy_program_id="mine_parts_v3")
    view = {"light": {"flux": 1.0}, "tick": 5, "kits": [], "inventory": {"structural_parts": 9000.0, "avionics": 2000.0}, "assemblies": [x, y]}
    site = {"node": "site", "dark_ticks": 28, "grades": GRADES}
    kinds = lambda s: [a["kind"] for acts, _ in P.plan(s, view)[0] for a in acts]
    assert "expand_facility" not in kinds(site) and "build_assembly" in kinds(site)
    assert "expand_facility" in kinds(dict(site, night_units=10_000))


# ------------------------------------------------------------------ one charge for the whole site
def site_through_dusk(path, left, batt, days=1, stock=True):
    """The mix of the second site: idle and busy machines on one charge, working at 1.5 times the draw their sensor tells."""
    cx = M.Complex(ridge(), {}, start_tick=54 - left, path=path, pool=True, draw=1.5)
    if stock:
        for c, t in {"regolith": 8.0, "rare_earths": 8.0, "metals": 8.0, "silicon": 4.0, "refined_rare": 2.0, "structural_parts": 5.0}.items():
            cx.add(c, t, "in")
    for name, task, units in (("mn_factory_s_v3", "parts", 1), ("mn_miner_s_v3", "ore", 1), ("mn_refinery_s_v3", "smelt", 1), ("mn_factory_v3", "avionics", 1),
                              ("mn_refinery_v3", "refine", 1), ("mn_miner_v3", "rare", 1), ("mn_refinery_v3", "smelt", 3), ("mn_miner_v3", "ore", 4)):
        cx.asms.append(M.Assembly(BPS[name], task, units, batt=batt, temp=270.0))
    dusk = []
    for i in range(left + 28 + 82 * (days - 1)):
        if cx.site.light(cx.tick) <= 0.0 and cx.site.light(cx.tick - 1) > 0.0:
            dusk.append(cx.stored() / sum(a.bp.batt * a.units for a in cx.asms))
        cx.step()
    return dusk, min(a.health for a in cx.asms), min(a.temp for a in cx.asms)


@pytest.mark.parametrize("stock", (True, False))
@pytest.mark.parametrize("left,batt,days", ((40, 0.0, 1), (18, 0.0, 1), (30, 2550.0, 3)))
def test_a_shared_charge_is_full_at_dusk(left, batt, days, stock):
    dusk, health, _ = site_through_dusk(V3, left, batt, days, stock)
    assert len(dusk) == days and min(dusk) > 0.95 and health > 0.95


def test_the_last_controller_emptied_the_shared_charge():
    full, spent = (min(site_through_dusk(p, 30, 2550.0, 1)[0]) for p in (V3, V2))
    assert spent < 0.8 * full


def test_nobody_works_in_the_low_sun_before_dark():
    step = M.program("ore", V3)
    for left, works in ((9.0, True), (8.0, False), (1.0, False), (None, True)):
        assert (step(dict(GOOD, bus_temp_k=290.0, ticks_to_lighting_change=left), {"u": 1.0})["duty_cycle"] > 0.0) is works, left


def test_a_starved_machine_stops_and_starts_again_with_its_input():
    step, mem = M.program("smelt", V3), {"u": 1.0}
    dry = dict(GOOD, bus_temp_k=290.0, inv_regolith=0.0, inv_metals=0.0, inv_silicon=0.0, ticks_to_lighting_change=30.0)
    duty = [step(dry, mem)["duty_cycle"] for _ in range(20)]
    assert duty[0] > 0.0 and duty[-1] == 0.0
    assert step(dict(dry, inv_regolith=5.0), mem)["duty_cycle"] > 0.0


# ------------------------------------------------------------------ sunrise and blind sensors
def idle_then_work(path):
    """A machine that rests cold with a full store, then gets room again at noon."""
    cx = M.Complex(ridge(), {}, start_tick=20, path=path, idle_kw=0.3)
    a = M.Assembly(BPS["mn_miner_v3"], "ore", 1, temp=250.0)
    cx.asms.append(a)
    cx.add("metals", cx.cap(), "in")
    for _ in range(6):
        cx.step()
    cx.take("metals", cx.cap() * 0.9, "used")
    hot = 0.0
    for _ in range(4):
        cx.step()
        hot = max(hot, a.temp)
    return hot, a.health


def test_work_never_starts_with_the_loops_stowed():
    assert idle_then_work(V1)[0] > 395.0 and idle_then_work(V1)[1] < 0.8
    assert idle_then_work(V2)[0] < 340.0 and idle_then_work(V2)[1] > 0.99


GOOD = {"solar_gen_kw": 240.0, "nuclear_gen_kw": 0.0, "full_duty_draw_kw": 82.0, "battery_kwh": 800.0, "battery_cap_kwh": 850.0, "health": 1.0,
        "storage_cap_t": 62.0, "storage_used_t": 13.0, "loop_a_kpa": 250.0, "loop_b_kpa": 250.0, "heat_gen_kw": 60.0, "heat_reject_kw": 100.0,
        "solar_dust_coat": 0.0, "inv_regolith": 5.0, "inv_metals": 5.0, "inv_silicon": 3.0}


@pytest.mark.parametrize("role", ("ore", "rare", "smelt", "refine", "thorium", "parts", "avionics", "throw", "bank", "auto"))
def test_a_blind_machine_rests_and_sheds_heat(role):
    step = M.program(role)
    assert step(dict(GOOD, bus_temp_k=290.0), {"u": 1.0})["duty_cycle"] > 0.0
    for temp in (240.0, 290.0, 320.0):
        full = dict(GOOD, bus_temp_k=temp)
        for name in full:
            gone = {k: v for k, v in full.items() if k != name}
            for t in (gone, dict(full, **{name: None}), dict(full, **{name: float("nan")})):
                cmd = step(t, {"u": 1.0, "t": temp})
                assert cmd["coolant_loop"] or (cmd["duty_cycle"] == 0.0 and temp < 300.0), (name, temp)
                if name in ("bus_temp_k", "full_duty_draw_kw", "battery_kwh", "solar_gen_kw") or name in t and t[name] is None:
                    assert cmd["duty_cycle"] == 0.0, (name, temp)


def test_work_comes_up_step_by_step():
    mem, step = {}, M.program("parts")
    duty = [step(dict(GOOD, bus_temp_k=290.0), mem)["duty_cycle"] for _ in range(4)]
    assert duty == [0.25, 0.5, 0.75, 1.0]


def test_the_heater_grows_when_the_bus_keeps_falling():
    mem, step = {}, M.program("bank")
    heat = [step(dict(GOOD, solar_gen_kw=0.0, bus_temp_k=t), mem)["heater_kw"] for t in (240.0, 235.0, 230.0)]
    assert heat[1] >= 2.0 * heat[0] and heat[2] >= 2.0 * heat[1]


# ------------------------------------------------------------------ a new kit where the first one died
def land(kit, usable, flux=1.0, phase=5, ticks=170):
    srv = Server(ridge(flux), ships=1, manifest=[{"kits": [kit], "cargo": {}}], scrap=False)
    srv.cx.tick = srv.cx.landed = phase
    for c, t in LEFT.items():
        srv.cx.add(c, t * usable, "in")
    wreck = M.Assembly(BPS["mn_factory_s_v1"], "parts", 1, batt=0.0, temp=195.0, health=0.0, label="mn-parts-s-1")
    wreck.aid = "asm-wreck"
    srv.cx.asms.append(wreck)
    mem, sent = {}, []
    for i in range(ticks):
        srv.arrive(i)
        batches, mem = P.plan({"node": "site", "grades": GRADES, "dark_ticks": 28}, srv.view(), mem)
        for acts, _ in batches:
            sent += acts
            srv.apply(acts)
        srv.cx.step()
    return [a for a in srv.cx.asms if a is not wreck], sent


@pytest.mark.parametrize("flux", [1.0, 0.75])
def test_an_empty_seed_starts_the_mine_from_the_stock_on_site(flux):
    live, sent = land(P.SEED_KIT, 1.0, flux)
    assert {a.task for a in live} == set(P.TASKS) and min(a.health for a in live) > 0.9
    assert next(a for a in sent if a["kind"] == "deploy_kit")["label"] == "mn-parts-s-2"
    assert not any("asm-wreck" in str(a) or a.get("assembly_id") == "mn-parts-s-1" for a in sent)


def test_without_usable_stock_the_seed_only_survives():
    for usable in (0.0, 0.5):
        live, _ = land(P.SEED_KIT, usable)
        assert len(live) < 3 and min(a.health for a in live) > 0.9


def test_a_wreck_is_no_factory():
    wreck = {"assembly_id": "w", "label": "mn-parts-s-1", "unit_count": 1, "health": 0.0, "blueprint": "mn_factory_s_v1"}
    view = {"light": {"flux": 1.0}, "tick": 5, "kits": [], "inventory": dict(LEFT), "assemblies": [wreck]}
    batches, mem = P.plan({"node": "site", "dark_ticks": 28, "grades": GRADES}, view)
    assert batches == [] and any("no fabricator" in a for a in mem["alarms"])


# ------------------------------------------------------------------ the tool that pays for runs
@pytest.fixture
def log(tmp_path):
    with patch.object(S, "LOG", tmp_path / "runs.jsonl"):
        yield S.LOG


def test_a_case_is_paid_for_once_and_never_past_the_limit(log):
    with patch.object(S, "send", return_value={"ok": True, "trace": []}) as send:
        assert S.main(["parts"]) == 0 and not send.called
        assert S.main(["parts", "--send"]) == 0 and S.main(["parts", "--send"]) == 1
        assert [S.main(["parts", "--seed", str(n), "--send"]) for n in range(S.MAX_RUNS)] == [0] * (S.MAX_RUNS - 1) + [1]
        assert send.call_count == S.MAX_RUNS == len(S.past())


def test_a_lost_request_counts_and_is_not_repeated(log):
    import httpx
    with patch("ground_segment.client.SpaceRaceClient") as client:
        client.return_value._request.side_effect = httpx.ReadTimeout("late")
        assert S.main(["parts", "--send"]) == 0 and S.main(["parts", "--send"]) == 1
        assert client.return_value._request.call_count == 1
        assert client.return_value._request.call_args.kwargs["retry"] is False
    assert json.loads(log.read_text())["result"] == {"lost": "ReadTimeout"}


def test_a_program_too_long_for_the_computer_is_not_sent(log):
    with patch.object(S, "send") as send, patch.object(M, "MOST_OPS", 100):
        assert S.main(["parts", "--send"]) == 2 and not send.called
