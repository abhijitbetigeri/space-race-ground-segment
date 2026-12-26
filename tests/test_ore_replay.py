"""Methane-7 lands where rivals may have been first: its planner changes the production route at the site, and only when it has to.
    .venv/bin/python -m pytest tests/test_ore_replay.py -q"""
import pytest

from company import mine as P
from tests.test_company import CFG as LIVE
from tools import ore_replay as R

SPEC = next(m for m in LIVE["expeditions"] if m["name"] == "methane-7")
OFF = {"nozzle_start": None, "rare_metals": 0, "pgm_stock": 0}
LAND = 160_810


def pair(loss, at, deadline=LAND + 300):
    return [R.play("methane-7", LAND, loss, at, "live", deadline, 1.0, extra) for extra in (None, OFF)]


def same(a, b):
    return all(a[k] == b[k] for k in ("machines", "total_usd_m", "pgms_t", "refused", "wrecks"))


def test_with_all_ores_nothing_changes():
    on, off = pair("intact", 10**9)
    assert same(on, off) and on["machines"][0] > 1000


def test_without_metals_and_platinum_metals_nothing_changes():
    on, off = pair("metals_pgms", 0)
    assert same(on, off) and on["machines"][1] > 1000


def test_without_metals_and_regolith_it_grows_on():
    on, off = pair("metals_regolith", 0)
    assert off["machines"][1] < 10 and on["machines"][1] > 1000
    assert on["short"] == 0 and on["mass_error"] == 0 and on["refused"] == 0 and on["wrecks"] == 0


def test_with_every_ore_gone_it_stops_and_loses_nothing_much():
    on, off = pair("everything", 0)
    assert abs(on["total_usd_m"][1] - off["total_usd_m"][1]) < 0.5 and on["short"] == 0


VIEW = {"tick": LAND + 1, "in_contact": True, "assemblies": [], "inventory": {}, "kits": [{"kit_id": "k", "label": "mn-parts-s-977"}], "light": {"flux": 0.9, "change": None}}


@pytest.mark.parametrize("left,bare", [({"metals": 0.0, "regolith": 0.0, "pgms": 9.0}, True), ({"metals": 0.0, "pgms": 9.0}, False), ({}, False), (None, False),
                                       ({"metals": 1.0, "regolith": 0.0}, False), ({"metals": 0.0, "regolith": 5.0}, False)])
def test_the_survey_must_name_both_ores_as_gone(left, bare):
    site = dict(SPEC["mine"], node="x")
    mem = P.plan(site, dict(VIEW, left=left), {})[1]
    assert bool(mem.get("refined")) is bare and ({"metals", "regolith"} <= set(mem["gone"])) is bare


def test_the_choice_is_made_once():
    site = dict(SPEC["mine"], node="x")
    mem = P.plan(site, dict(VIEW, left={"metals": 0.0, "regolith": 0.0}), {"refined": False})[1]
    assert mem["refined"] is False and not mem["alloy"]


BEFORE = dict(OFF, silos_from=0)


def test_without_platinum_metals_it_does_not_turn_to_the_recipe_that_needs_them():
    site, left = dict(SPEC["mine"], node="x"), {"metals": 0.0, "regolith": 0.0, "pgms": 0.0}
    assert P.plan(site, dict(VIEW, left=left), {})[1]["refined"] is False
    assert P.plan(site, dict(VIEW, left=left, inventory={"pgms": 50.0}), {})[1]["refined"] is True
    assert P.plan(site, dict(VIEW, left=dict(left, pgms=9.0)), {"gone": ["rare_earths"]})[1]["refined"] is False


@pytest.mark.parametrize("name", ["methane-14", "methane-18"])
def test_a_queued_ship_carries_on_without_metals_and_is_unchanged_with_them(name):
    for loss, at in (("metals", 0), ("intact", 10**9), ("metals_pgms", 0)):
        on, off = [R.play(name, 162_650, loss, at, "live", 162_650 + 300, 1.0, extra) for extra in (None, BEFORE)]
        assert on["short"] == 0 and on["wrecks"] == 0 and on["refused"] == 0
        assert (off["machines"][1] < 10 and on["machines"][1] > 1000) if loss == "metals" else same(on, off)
