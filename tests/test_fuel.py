"""Offline checks for the heavy upper stage and the failed 120990 window."""
import json
import math
from pathlib import Path

import pytest

from company import astro, designs as D, fuel
from tests import test_company as harness
from tests.fake_world import FakeWorld

DV = 4.567397                # low orbit to the Moon in 120 h or slower
EMPTY = dict(lox=0, lh2=0)
STOCK = dict(lox=220, lh2=54)


@pytest.fixture(autouse=True)
def measured_factor(monkeypatch):
    monkeypatch.setattr(D, "DV_FACTOR", 1.01)


def test_failed_window_replay():
    """The 96 h flight planned for tick 120990 never fitted the tank; 120 h does."""
    cat = json.loads((Path(__file__).parent/"fixtures/nodes.json").read_text())
    fast, slow = (astro.transfer(cat, "leo_freeflyer", "llo_depot", 120990, h).dv_total for h in (96, 120))
    assert slow == pytest.approx(DV) and fast == pytest.approx(5.298, abs=1e-3)
    for tick in [120878,120882,120884,120887,120890,120893,120896,120900,120901,120903,120906,120907]:
        ship = dict(lox=36.8, lh2=5.68)
        assert fuel.plan(36, True, fast, 120990-tick, ship, STOCK).state == "infeasible"
        r = fuel.plan(36, True, slow, 120990-tick, ship, STOCK)
        assert r.target["lh2"] > 34.32
        assert r.state == "wait" and not r.load and not r.short


def test_single_top_up_survives_boiloff():
    ship = dict(lox=36.8,lh2=5.68)
    stock = STOCK.copy()
    orders = []
    for wait in range(112, 0, -1):
        r = fuel.plan(36, True, DV, wait, ship, stock)
        assert not r.short
        if r.load:
            orders.append(wait)
            for c,q in r.load.items():
                ship[c] += q
                stock[c] -= q
                assert ship[c] <= fuel.CAP[c]
        for side in (ship, stock):
            side["lh2"] *= math.exp(-D.LH2_BOILOFF)
    assert orders == [16] and r.state == "ready"
    for c, frac in D.HYDROLOX.items():
        assert ship[c] >= r.departure_t * frac


def test_not_enough_tank_is_not_a_tanker_request():
    r = fuel.plan(36,True,5.0,16,EMPTY,EMPTY)
    assert r.departure_t > 240 and r.state == "infeasible" and not r.short


def test_hydrogen_only_and_partial_observations():
    r = fuel.plan(36,True,DV,10,dict(lox=205.68,lh2=10),STOCK)
    assert set(r.load) == {"lh2"} and r.load["lh2"] <= 24.32
    for bad in [None,-1,float("nan"),34.321]:
        with pytest.raises(ValueError):
            fuel.plan(36,True,DV,10,dict(lox=0,lh2=bad),STOCK)


def test_caps_across_payload_window_and_residual_grid():
    for payload in (0,7.65,33.4,36,54.5):
        for dv in (3.5,3.93,4.04,4.2,5.0):
            for wait in range(1,155):
                for have in (EMPTY,dict(lox=205.67,lh2=0),dict(lox=12.0004,lh2=4.0051)):
                    r = fuel.plan(payload,True,dv,wait,have,STOCK)
                    final = {c: have[c]+r.load.get(c,0) for c in have}
                    assert all(q <= fuel.CAP[c] for c,q in final.items())
                    assert sum(final.values()) <= 240
                    if r.state in ("load","ready"):
                        assert final["lh2"]*math.exp(-D.LH2_BOILOFF*wait) >= r.departure_t*.143
                        assert final["lox"] >= r.departure_t*.857


def test_tanker_window_and_rounding():
    assert not fuel.tanker({"lh2":34.319},87)
    assert not fuel.tanker({"lh2":34.319},1)
    assert 34.319 < fuel.tanker({"lh2":34.319},24)["lh2"] < 36
    assert fuel.tanker({"lox":100,"lh2":24},40) == {"lox":54.0}
    assert sum(fuel.tanker({"lox":30.721,"lh2":32.411},22).values()) <= 54.0


def test_mine_departure_with_real_compartment_checks(tmp_path):
    class StrictWorld(FakeWorld):
        def _apply(self, a):
            if a["kind"] == "refuel_assembly":
                ship = self._find(a["assembly_id"])
                if ship["node_id"] == "leo_freeflyer":
                    for c,cap in fuel.CAP.items():
                        assert ship[f"fuel_{c}_t"] + a.get(f"{c}_tonnes",0) <= cap
            return super()._apply(a)

    w = StrictWorld()
    company, ledger = harness.landing(w,tmp_path)
    company.cfg = dict(company.cfg, expeditions=[dict(harness.LANDING,kits=[D.MINE_KIT],
                       mine={"dark_ticks":28}, cargo={"structural_parts":13.2,"avionics":5.1})])
    company.expedition.window = lambda v, origin, dest, first, rank=None: (DV, first+108, 96)
    e = harness.finish(company,ledger)
    assert e["done"] and len(w.departures) == 1 and e["tankers"] <= 6


def test_shared_depot_cannot_fuel_two_ships_with_one_load(tmp_path):
    from types import SimpleNamespace
    from unittest.mock import Mock
    from company.expedition import ExpeditionPlanner
    from company.ledger import Ledger

    ledger = Ledger(tmp_path / "allocation.db")
    ships = {k: dict(node_id="leo_freeflyer", assembly_id=k, fuel_lh2_t=0, fuel_lox_t=0)
             for k in ("first", "second")}
    ledger.set("expeditions", [dict(name=k, rocket=k, label=k, kit="cargo", id=k,
                                   since=1, tries={}, window=[DV, dep, 96],
                                   payload=ExpeditionPlanner._payload(harness.LANDING))
                               for k, dep in [("second", 115), ("first", 112)]])
    cfg = {"expeditions": [dict(harness.LANDING, name=k) for k in ships]}
    v = SimpleNamespace(tick=100, cfg=cfg, asm=ships.get, kit=lambda k: {"node_id":"leo_freeflyer"},
                        stock=lambda node,c: STOCK.get(c, 0.0), in_contact=lambda node: True, at=lambda node, *a: [], site_sw={})
    dispatcher, api = Mock(), Mock()
    api.packets.return_value = []
    dispatcher.send.return_value = SimpleNamespace(state="done", reason="", summaries=lambda: [])
    ExpeditionPlanner(ledger, dispatcher, lambda *a, **kw: None, api, qualify=lambda *a: True).step(v)
    loads = [call.kwargs["actions"][0] for call in dispatcher.send.call_args_list]
    assert loads[0]["assembly_id"] == "first"          # the earlier departure is served first, the other gets what is left
    assert all(sum(a.get(f"{c}_tonnes", 0) for a in loads) <= STOCK[c] for c in STOCK)
    by_name = {e["name"]:e for e in ledger.get("expeditions")}
    assert by_name["second"]["short"]["lox"] > 100


def test_replay_never_counts_missing_depot_fuel():
    from tools.fuel_replay import replay
    r = replay(120878,120990,120,36,EMPTY,EMPTY)
    assert not r["fuel_ready"] and not r["modeled_loads"]
    assert r["transitions"][0]["state"] == "supply"
