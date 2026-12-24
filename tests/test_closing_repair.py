"""The optional repair round before a scoring date: off by default, once per station, and never into the reserve."""
import json
from types import SimpleNamespace

import pytest

from company.planners import closing_round
from tests.test_company import CFG, grown, run, w  # noqa: F401  (w is the fixture)

ROUND = {"from_tick": 100, "until_tick": 130, "below": .95, "keep_parts_t": 10.}


def view(tick=100, **c):
    return SimpleNamespace(tick=tick, cfg=dict(CFG, closing_repair=dict(ROUND, **c)))


def fleet(*health, label="cs", units=1):
    return [{"label": f"{label}-{i}", "health": h, "unit_count": units} for i, h in enumerate(health)]


def names(got):
    return [a["label"] for a in got]


def test_the_shipped_config_leaves_the_round_off():
    assert not CFG.get("closing_repair")
    assert closing_round(SimpleNamespace(tick=100, cfg=CFG), "leo_return", fleet(.85), 999., 40) == []


@pytest.mark.parametrize("tick,on", [(99, False), (100, True), (129, True), (130, False)])
def test_only_inside_the_window(tick, on):
    assert bool(closing_round(view(tick), "leo_return", fleet(.85), 999., 40)) is on


def test_only_at_the_orbital_hubs():
    assert closing_round(view(), "malapert_ridge", fleet(.85), 999., 40) == []


def test_worst_first_within_the_room_and_nothing_that_is_nearly_new():
    assert names(closing_round(view(), "leo_return", fleet(.9, .82, .96, .95, .86), 999., 2)) == ["cs-1", "cs-4"]
    assert names(closing_round(view(), "leo_return", fleet(.96, .95), 999., 40)) == []
    assert closing_round(view(), "leo_return", fleet(.85), 999., 0) == []


def test_the_reserve_is_never_touched_and_large_assemblies_count_every_unit():
    one = .55*9.9*.15
    assert len(closing_round(view(), "leo_return", fleet(*[.85]*5), 10+2.5*one, 40)) == 2
    assert closing_round(view(), "leo_return", fleet(.85), 10., 40) == []
    bank = fleet(.85, label="sb", units=20)
    assert closing_round(view(), "leo_return", bank, 10+13., 40) == []
    assert len(closing_round(view(), "leo_return", bank, 10+14., 40)) == 1


def closing_orders(led):
    rows = led.db.execute("select actions from orders where planner='maintenance' and reason like '%Closing repair%'").fetchall()
    return [a["assembly_id"] for (acts,) in rows for a in json.loads(acts)]


@pytest.mark.parametrize("on", [False, True])
def test_the_service_repairs_each_worn_station_once(w, tmp_path, on):
    c, led = grown(w, tmp_path)
    w.inv["leo_return"]["structural_parts"] = 500.
    st = [a for a in w.asm.values() if a["label"].startswith("cs-")]
    for a in st:
        a["health"] = .85
    w.advance(8)
    if on:
        c.cfg["closing_repair"] = dict(ROUND, from_tick=0, until_tick=10**9)
    run(c, 6)
    sent = closing_orders(led)
    assert len(sent) == (len(st) if on else 0) and len(set(sent)) == len(sent)
    assert all((a["health"] > .95) is on for a in st)
