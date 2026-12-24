"""Synthetic sites only: no recorded asset, mission or company appears here."""
import copy
import json
import socket

import pytest

from company import mine
from tools import production_diagnosis as pd, world_state as ws

NODE = "ridge"
RICH = dict(regolith=40., rare_earths=30., metals=60., silicon=20., refined_rare=9., structural_parts=90., avionics=20.)
CAP = "local fabricator/shipyard throughput cap at 'ridge' insufficient for +4 units (0 used + 4 requested > 3 builds/tick; expand first!)"
FLEET = dict(parts=1, ore=2, smelt=1)


def asset(task, units=1, **kw):
    return dict(dict(label=f"mn-{task}-s-1", blueprint=mine.blueprint_for(task, "s"), unit_count=units, health=1., battery_kwh=900.,
                     last_power_ratio=1., last_output_note="nominal", policy=dict(enabled=True), node_id=NODE), **kw)


def orders(until=90, refused=None):
    """The kit and the machines built from it, long ago; perhaps one refused request."""
    acts = [dict(kind="deploy_kit", kit_id="k", label="mn-parts-s-1")]
    done = [dict(ok=True, created_id="m-parts", summary="deployed", tick=11)]
    rows = [[f"mine-{NODE}-10-0", 10, "done", acts, done]]
    for n, (task, units) in enumerate((t, u) for t, u in FLEET.items() if t != "parts"):
        a = [dict(kind="build_assembly", blueprint_id=mine.blueprint_for(task, "s"), node_id=NODE, use_local_fabrication=True, label=f"mn-{task}-s-1")]
        r = [dict(ok=True, created_id=f"m-{task}", summary=f"built {task}", tick=21+n)]
        if units > 1:
            a.append(dict(kind="expand_facility", assembly_id=f"m-{task}", add_units=units-1, use_local_fabrication=True))
            r.append(dict(ok=True, created_id=f"m-{task}", summary=f"grew {task}", tick=21+n))
        rows.append([f"mine-{NODE}-{20+n}-0", 20+n, "done", a, r])
    if refused:
        tick, text = refused
        rows.append([f"mine-{NODE}-{tick}-0", tick, "failed", [dict(kind="expand_facility", assembly_id="m-ore", add_units=4, use_local_fabrication=True)],
                     [dict(ok=False, tick=tick, reason=text)]])
    return rows


def site(tick, stock=None, flux=.9, change=40, machines=None, look=None, refused=None, page=True, extra=None, cap_seen=(), **records):
    """One snapshot, with machine-level detail or with site totals only."""
    machines = machines or {}
    stock = RICH if stock is None else stock
    rec = dict(now=tick, node=NODE, ledger_tick=tick, light=dict(tick=tick, flux=flux, change=change), alarms=[],
               expeditions=[dict(name="mission-a", rocket="r-a", kits=["mn-parts-s-1"], site=NODE, down=9)],
               orders=orders(refused=refused), planner=dict(look=tick if look is None else look, order=22, cap_seen=list(cap_seen)))
    if page:
        fleet = {f"m-{t}": asset(t, u, **machines.get(t, {})) for t, u in FLEET.items()}
        rec["page"] = dict(tick=tick, assemblies=dict(fleet, **(extra or {})), inventories={NODE: stock}, has_more=False)
    else:
        rec["observation"] = dict(node=NODE, tick=tick, units=4, wrecks=0, stock=stock, thermal=[])
    return ws.build(dict(rec, **records))


def verdict(*snaps):
    d = pd.diagnose(list(snaps))
    json.dumps(d, allow_nan=False)
    assert d["next_measurement"] and d["input"] == snaps[-1]["input"]
    if d["constraint"] == "unknown":
        assert d["contradicting"] or "No observation" in d["supporting"][0]
    if d["status"] == "likely" and d["constraint"] not in ("none", "materials"):
        assert d["alternatives"], d
    return d


def test_a_wreck_without_charge_is_not_a_power_failure():
    dead = dict(old=asset("parts", label="mn-parts-s-9", health=.01, battery_kwh=0., last_power_ratio=0.,
                          active_fault=dict(anomaly_code="thermal_bus", since_tick=3, sensors=dict(bus_temp_k=201))))
    d = verdict(site(100, extra=dead), site(125, extra=dead))
    assert d["constraint"] not in ("power", "thermal") and "is a wreck" in " ".join(d["supporting"])
    weak = dict(ore=dict(last_power_ratio=.2, battery_kwh=0.))
    d = verdict(site(100, machines=weak, extra=dead), site(125, machines=weak, extra=dead))
    assert (d["constraint"], d["status"], d["affected"]) == ("power", "confirmed", ["mn-ore-s-1"])


def test_a_night_is_not_an_outage():
    weak = dict(ore=dict(last_power_ratio=.1, battery_kwh=20.))
    assert verdict(site(100), site(125, flux=0., change=20, machines=weak))["constraint"] not in ("power", "unknown")
    assert verdict(site(125, flux=0., change=20, machines=weak))["constraint"] == "none"
    assert verdict(site(125, flux=None, change=None, machines=weak))["constraint"] == "unknown"          # nobody read the light
    once = verdict(site(100), site(125, machines=weak))
    lasting = verdict(site(100, machines=weak), site(125, machines=weak))
    assert (once["constraint"], once["status"]) == ("power", "likely") and lasting["status"] == "confirmed"


def test_low_power_with_a_full_battery_by_day_is_a_contradiction():
    d = verdict(site(125, machines=dict(ore=dict(last_power_ratio=.1, battery_kwh=2*2550.))))
    assert d["constraint"] == "unknown" and "full battery" in d["contradicting"][-1]


def test_overheated_machines():
    hot = dict(smelt=dict(active_fault=dict(anomaly_code="thermal_bus", since_tick=99, sensors=dict(bus_temp_k=380))))
    d = verdict(site(100, machines=hot), site(125, machines=hot))
    assert (d["constraint"], d["status"], d["affected"]) == ("thermal", "confirmed", ["mn-smelt-s-1"])


SPENT = dict(RICH, regolith=0., silicon=0., structural_parts=8., metals=52.)


def test_an_empty_store_is_not_a_missing_reading():
    dry = verdict(site(100, SPENT, page=False), site(125, SPENT, page=False))
    assert (dry["constraint"], dry["status"]) == ("extraction", "likely")
    assert "last_output_note" in dry["next_measurement"] and "ore" in dry["next_measurement"] and dry["rate"] == 0
    for blind in (dict(SPENT, structural_parts=None), {k: v for k, v in SPENT.items() if k != "structural_parts"}):
        d = verdict(site(100, blind, page=False), site(125, blind, page=False))
        assert d["constraint"] == "unknown" and "missing telemetry" in " ".join(d["contradicting"])
    no_ore = dict(SPENT, regolith=None)
    d = verdict(site(100, no_ore, page=False), site(125, no_ore, page=False))
    assert d["constraint"] == "materials" and d["status"] == "likely" and "regolith is not reported" in " ".join(d["contradicting"])


def test_only_the_drills_can_confirm_why_no_ore_arrives():
    def run(**note):
        m = dict(ore=note)
        return verdict(site(100, SPENT, machines=m), site(125, SPENT, machines=m))
    d = run(last_output_note="deposit exhausted")
    assert (d["constraint"], d["status"], d["affected"]) == ("extraction", "confirmed", ["mn-ore-s-1"])
    d = run(policy=dict(enabled=False))
    assert (d["constraint"], d["status"]) == ("planner_inactive", "confirmed")
    d = run()                                                                      # nominal, powered, lit, and nothing comes
    assert d["constraint"] == "unknown" and "no ore arrives" in d["contradicting"][-1]
    assert run(last_power_ratio=.1, battery_kwh=0.)["constraint"] == "power"


def test_ore_used_as_fast_as_it_is_dug_is_not_a_spent_deposit():
    more = dict(SPENT, structural_parts=12.)
    d = verdict(site(100, SPENT, page=False), site(125, more, page=False))
    assert d["constraint"] == "materials" and "still arrives" in " ".join(d["contradicting"])
    assert verdict(site(125, SPENT, page=False))["constraint"] == "materials"      # one reading of zero settles nothing
    dark = [site(t, SPENT, page=False, flux=0., change=60) for t in (100, 125)]
    d = verdict(*dark)
    assert d["constraint"] == "materials" and "in the dark only" in " ".join(d["contradicting"])


def test_a_short_intermediate_with_its_feed_in_stock():
    thin = dict(RICH, structural_parts=3.)
    d = verdict(site(100, thin), site(125, thin))
    assert (d["constraint"], d["status"]) == ("materials", "confirmed") and "structural_parts" in " ".join(d["supporting"])
    assert "avionics" in " ".join(verdict(site(125, dict(RICH, avionics=.5)))["supporting"])


def test_a_refused_request_is_a_cap_and_no_request_is_not():
    d = verdict(site(100, refused=(110, CAP)), site(125, refused=(110, CAP)))
    assert (d["constraint"], d["status"]) == ("build_capacity", "confirmed") and "3 builds a tick" in " ".join(d["supporting"])
    assert verdict(site(100), site(125))["constraint"] == "planner_inactive"
    d = verdict(site(100), site(125, cap_seen=[[2, 3]]))                           # an old memory, nothing refused now
    assert d["constraint"] == "planner_inactive" and "build_capacity" in d["alternatives"]
    d = verdict(site(100), site(125, look=60))
    assert (d["constraint"], d["status"]) == ("planner_inactive", "confirmed")


def test_no_fabricator():
    gone = dict(parts=dict(health=.02))
    d = verdict(site(125, machines=gone, alarms=[[90, "mn-parts-s-1"]]))
    assert (d["constraint"], d["status"]) == ("build_capacity", "confirmed")


def test_conflicting_records_give_no_answer():
    thin = dict(RICH, structural_parts=3.)
    d = verdict(site(100, refused=(110, CAP)), site(125, thin, refused=(110, CAP)))
    assert d["constraint"] == "unknown" and "build_capacity" in d["alternatives"] and "materials" in d["alternatives"]
    more = site(125, machines=dict(ore=dict(unit_count=5)))
    d = verdict(site(100), more)
    assert d["constraint"] == "unknown" and "on record" in d["contradicting"][0]


def test_flat_stock_alone_names_no_cause():
    quiet = dict(look=None, order=None, cap_seen=[])
    d = verdict(site(100, page=False, planner=quiet), site(125, page=False, planner=quiet))
    assert d["constraint"] == "unknown" and {"planner_inactive", "balanced production"} <= set(d["alternatives"])


def test_unusable_observations():
    s = site(125)
    assert verdict(ws.build(dict(now=125, node=NODE)))["constraint"] == "unknown"
    page = dict(tick=125, assemblies={}, inventories={NODE: RICH}, has_more=True)
    assert "incomplete" in verdict(site(125, extra=None, page=False, observation=None) | dict(complete=False, tick=125))["contradicting"][0]
    assert verdict(ws.build(dict(now=125, node=NODE, page=page)))["constraint"] == "unknown"
    assert "ticks old" in verdict(site(125, now=200))["contradicting"][0]
    assert verdict(site(100), dict(s, node="other"))["constraint"] == "unknown"
    assert "ticks apart" in " ".join(verdict(site(20), site(125))["supporting"])


def test_pure_and_offline(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("network")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    snaps = [site(100, SPENT, page=False), site(125, SPENT, page=False)]
    before = copy.deepcopy(snaps)
    assert pd.diagnose(snaps) == pd.diagnose(snaps) and snaps == before


def test_earlier_points_come_from_the_last_interval(tmp_path):
    rec = dict(now=125, node=NODE, ledger_tick=125, alarms=[], expeditions=[], planner=dict(look=125, order=22), orders=orders(),
               light=dict(tick=125, flux=.9, change=40), page=None,
               observation=dict(node=NODE, tick=125, units=4, wrecks=0, stock=dict(metals=10.), interval=dict(ticks=25, unit_change=1, net_stock_t_per_tick=dict(metals=.2))))
    old, = pd.series(tmp_path, rec)
    assert (old["tick"], old["units"]["active"], old["inventory"]) == (100, 3, dict(metals=5.))


if __name__ == "__main__":
    pytest.main([__file__, "-q"])


def test_the_wording_of_a_spent_deposit():
    for note, spent in (("deposit: 0.0 t remaining", True), ("0 t left", True), ("10.0 t remaining", False), ("0.05 t remaining", False), ("nominal", False)):
        assert bool(pd.SPENT.search(note)) is spent, note
