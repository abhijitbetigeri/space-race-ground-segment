"""Ticks 164,377-164,416 at leo_freeflyer: 103 t of debris, every craft lost 2.15% of its health per tick. The stations were packed, the yard with them, and four fuelled
ships that nothing could mend were wrecks 32 ticks later. sd-1 stood in the same cloud and lived: its controller repairs on board below 62%."""
import pytest

from company import planners as P
from flight_sw.site_carrier_v3 import step_site as old
from flight_sw.site_carrier_v4 import step_site as new
from tests import test_light_67 as L
from tests.test_company import run
from tools import lint_vm

WEAR, NODE = 0.0215, "leo_freeflyer"
SPEC = L.SPECS["methane-67"]


def storm(w, c, ticks, step=1, wear=WEAR):
    """The cloud as measured, `step` ticks between two rounds of the service."""
    w.debris[NODE] = 103.0
    low = 1.0
    for _ in range(ticks // step):
        for _ in range(step):
            w.advance(1)
            for a in w.asm.values():
                if a["node_id"] == NODE and not a["in_transit"]:
                    a["health"] = max(0.01, a["health"] - wear)
        run(c, 1)
        x = next((a for a in w.asm.values() if a["label"] == "mx-67"), None)
        low = min(low, x["health"] if x else 0.0)
    return low


def waiting(tmp_path, monkeypatch):
    a, b = L.WINDOWS["methane-67"][0]
    w, c, led = L.world(tmp_path, monkeypatch, a - 550, SPEC)
    for i in range(6):
        w.asm[f"cs-{i}"] = dict(w._asm(f"cs-{i}", f"cs-9{'abcdef'[i]}", NODE, "x"))
    while not any(x["label"] == "mx-67" and x["fuel_lox_t"] > 100 for x in w.asm.values()):
        run(c, 1)
        assert w.tick < a
    return w, c, led


@pytest.mark.parametrize("step", [1, 5, 10])
def test_a_waiting_ship_lives_through_the_cloud_and_the_stations_are_packed(tmp_path, monkeypatch, step):
    w, c, led = waiting(tmp_path, monkeypatch)
    low = storm(w, c, 150, step)
    names = [a["label"] for a in w.asm.values() if a["node_id"] == NODE and not a["in_transit"]]
    left = bool(L.entry(led, "methane-67").get("sent"))
    print(step, low, names, left)
    assert low > 0.35 and any(a["label"] == "mx-67" for a in w.asm.values()) and ("mx-67" in names or left)          # it may leave through the cloud
    assert not [n for n in names if n.startswith("cs-")] and (left or [n for n in names if n.startswith("yd-")])
    assert not L.entry(led, "methane-67").get("worn")
    w.debris[NODE] = 0.0
    run(c, 60)
    assert [a for a in w.asm.values() if a["label"].startswith("cs-9")]          # they come back


def test_without_a_ship_the_yard_is_packed_like_the_rest(tmp_path, monkeypatch):
    w, c, led = waiting(tmp_path, monkeypatch)
    ship = next(k for k, a in w.asm.items() if a["label"] == "mx-67")
    w.asm[ship]["in_transit"], w.asm[ship]["eta"] = True, 10 ** 9
    assert not c.maint._ship_waits(c.look(), NODE)
    w.asm.pop(ship)
    w.debris[NODE] = 103.0
    w.advance(8); run(c, 8)
    assert not [a for a in w.asm.values() if a["label"].startswith("yd-") and a["node_id"] == NODE]


def test_the_ship_program_repairs_on_board_like_the_one_that_lived_and_is_otherwise_the_old_one():
    assert lint_vm.lint_vm_source("flight_sw/site_carrier_v4.py", "step_site") == []
    from flight_sw.site_fdir_v4 import step_site as station
    for h in (0.0, 0.3, 0.61):
        t = {"health": h, "bus_temp_k": 311, "battery_pct": 0.9, "last_power_ratio": 1.0, "solar_gen_kw": 80, "base_draw_kw": 5, "lox_ullage_kpa": 200.0}
        a, b, s = new(dict(t), {}), old(dict(t), {}), None
        assert a.pop("auto_repair") is True and a.pop("repair_kw") == 12.0 and a == b
    for h in (0.62, 0.8, 1.0):
        for more in ({}, {"sel_latched": True}, {"loop_a_kpa": 90.0}, {"collision_risk_pct": 100.0}, {"lox_ullage_kpa": 290.0, "bus_temp_k": 300.0}):
            t = dict({"health": h}, **more)
            assert new(dict(t), {}) == old(dict(t), {})
    assert new({}, {}) == old({}, {})
    assert new({"health": 0.4, "sel_latched": True}, {})["auto_repair"] is True


class V:
    def __init__(self, names, bound=(), some=True):
        self.site_sw = {n: {"id": f"p-{n}"} for n in names}
        self.assemblies = [{"site_autonomy_program_id": f"p-{n}"} for n in bound] or [{}] * some
        self.blueprints = {n: 1 for n in [*P.D.STATIONS, P.D.HEAVY]}
        self.flight_sw = {P.ASCENT: 1, P.REENTRY: 1, P.DESCENT: 1, P.MICRO: 1, P.GENTLE: 1}
        self.cfg, self.nodes = {"expeditions": []}, {}


LIVE = [f"mine_{i}" for i in range(28)] + ["site_carrier_v1", "site_carrier_v3", "site_fdir_v3", "site_fdir_v4"]          # all 32 slots, tick 164,540


def test_the_new_program_gets_a_slot_from_an_old_one_nobody_runs():
    acts = P.setup_batch(V(LIVE))
    assert [a["kind"] for a in acts] == ["delete_site_autonomy", "upload_site_autonomy"]
    assert acts[0]["program_id"] == "p-site_carrier_v1" and acts[1]["name"] == "site_carrier_v4"
    assert P.setup_batch(V(LIVE, bound=["site_carrier_v1"]))[0]["program_id"] == "p-site_fdir_v3"
    assert [a["kind"] for a in P.setup_batch(V(LIVE, bound=["site_carrier_v1", "site_fdir_v3"]))] == ["upload_site_autonomy"]
    assert [a["kind"] for a in P.setup_batch(V(LIVE[1:]))] == ["upload_site_autonomy"]
    assert [a["kind"] for a in P.setup_batch(V(LIVE, some=False))] == ["upload_site_autonomy"]
    assert P.setup_batch(V([*LIVE[1:], "site_carrier_v4"])) == []
