"""The stations at a depot burn stored methane first, whoever brought it. On 25 December methane-78 had missed its flight and never got a ship; what its nine
tankers brought was burnt within a few hundred ticks. Its claim stayed. 2,500 ticks later each load of methane-84 was shared with it: the ship got a fifth
to a half of what lay there, 40 t of methane burnt while it waited, 143 t of oxygen were left over, and all 13 tankers were used."""
import pytest

from company import depot
from company.ledger import Ledger
from tests import test_light_93 as L
from tests.test_company import CFG as LIVE, run
from tests.test_fuel_owner import NODE, view
from tests.test_start_node import OPEN

LOAD = {"lch4": 12.366, "lox": 41.633}
OLD = {"id": "f1465", "name": "methane-78", "rocket": "mx-78", "label": "mx-78", "kits": [], "since": 169818, "tries": {}, "storing": NODE, "payload": 36.55, "window": None,
       "reserve": {"lox": 305.645, "lch4": 89.322}, "fuel_state": "missed", "tankers": 9}
STALE = [{"flight": f"f{1466 + i}", "node": NODE, "tick": t, "for": "f1465", "cargo": q} for i, (t, q) in enumerate(
    [(169839, LOAD), (169839, LOAD), (169860, LOAD), (169860, LOAD), (169878, LOAD), (169878, LOAD), (169891, LOAD), (169891, {"lox": 54.0}), (169903, {"lch4": 7.982, "lox": 46.017})])]


def row(tick, who, **cargo):
    return {"flight": "f", "node": NODE, "tick": tick, "for": who, "cargo": cargo}


@pytest.fixture
def led(tmp_path):
    led = Ledger(tmp_path / "l.db")
    led.set("expeditions", [OLD, {"id": "x", "name": "m", "rocket": "r", "label": "r", "window": None, "tankers": 2}])
    return led


def look(tick, lch4=0.0, lox=0.0, aboard=(0.0, 0.0), n=100):
    """100 stations burn 0.45 t a tick."""
    v, there = view(tick, n=n, ships=[{"label": "r", "node_id": NODE, "fuel_lox_t": aboard[1], "fuel_lch4_t": aboard[0]}]), {"lch4": lch4, "lox": lox}
    v.cfg["expeditions"], v.stock = [{"name": "m", "max_tankers": 13}], lambda node, c: there.get(c, 0.0)
    return v


def test_a_claim_ends_with_the_fuel_and_a_new_ship_gets_all_its_tankers_brought(led):
    led.set("fuel_in", STALE + [row(172826, "x", **LOAD), row(172826, "x", **LOAD)])
    v = look(172826, 24.732, 83.266)
    assert not any(q > 0.001 for q in depot.claims(v, led, NODE)["f1465"].values())
    own, free = depot.for_ship(v, led, {"max_tankers": 13}, {"id": "x", "name": "m", "tankers": 6}, NODE)
    assert own["lch4"] == pytest.approx(24.732) and own["lox"] == pytest.approx(83.266) and free["lch4"] == pytest.approx(0.0)


def test_a_ship_that_is_built_later_keeps_what_is_not_burnt(led):
    led.set("fuel_in", STALE)
    young, later = depot.claims(look(169903), led, NODE)["f1465"], depot.claims(look(170003), led, NODE)["f1465"]
    assert young["lox"] == pytest.approx(391.448, abs=0.01) and young["lch4"] == pytest.approx(94.544 - 0.45 * 64, abs=0.01)
    assert later["lch4"] == pytest.approx(young["lch4"] - 45.0) and later["lox"] == pytest.approx(young["lox"])
    end = depot.claims(look(170103), led, NODE)["f1465"]                         # no methane left: now the oxygen goes
    assert end["lch4"] == 0.0 and end["lox"] == pytest.approx(young["lox"] - (90.0 - young["lch4"]), abs=0.01)


def test_the_stations_own_oxygen_lies_untouched_while_there_is_methane(led):
    led.set("fuel_in", [row(1000, None, lox=54.3), row(1000, "x", **LOAD)])
    assert depot.claims(look(1020), led, NODE)[None]["lox"] == pytest.approx(54.3)
    assert depot.claims(look(1020), led, NODE)["x"]["lch4"] == pytest.approx(LOAD["lch4"] - 9.0)
    late = depot.claims(look(1100), led, NODE)
    assert late[None]["lox"] == pytest.approx(54.3 - (45.0 - LOAD["lch4"]), abs=0.002) and late["x"]["lox"] == LOAD["lox"]       # their own oxygen before a ship's


def test_two_ships_lose_in_proportion_and_what_is_aboard_does_not_burn(led):
    led.set("expeditions", [dict(OLD, id="y"), led.get("expeditions")[1]])
    led.set("fuel_in", [row(1000, "x", lch4=30.0), row(1000, "y", lch4=10.0)])
    got = depot.claims(look(1020), led, NODE)
    assert got["x"]["lch4"] == pytest.approx(30.0 - 6.75) and got["y"]["lch4"] == pytest.approx(10.0 - 2.25)
    got = depot.claims(look(1020, aboard=(30.0, 0.0)), led, NODE)
    assert got["x"]["lch4"] == 0.0 and got["y"]["lch4"] == pytest.approx(1.0)
    led.set("fuel_in", [row(1000, "x", lch4=30.0), row(1018, "x", lch4=30.0)])
    assert depot.claims(look(1020, aboard=(30.0, 0.0)), led, NODE)["x"]["lch4"] == pytest.approx(29.1)                             # the first load is the one aboard


@pytest.mark.parametrize("ahead,pace", [(300, 1), (300, 3)])
def test_the_next_ship_is_full_although_an_old_claim_is_on_record(tmp_path, monkeypatch, ahead, pace):
    """The service as it runs: methane-93 from leo_freeflyer, with the ledger as methane-78 left it."""
    spec = L.SPECS["methane-93"]
    w, c, led = L.world(tmp_path, monkeypatch, 173_930 - ahead, spec)
    led.set("expeditions", led.get("expeditions") + [dict(OLD)])
    led.set("fuel_in", list(STALE))
    w.pace, kept = pace, 0.0
    while w.tick < 175_200 and not w.landings:
        run(c, 1)
        if L.entry(led, "methane-93").get("fuel_state") == "ready":
            kept = max(kept, w.inv[NODE].get("lch4", 0.0))
    used = L.spent(led, "methane-93")
    print("USED", ahead, pace, used, w.landings, "methane left beside the full ship", round(kept, 1))
    assert [x["body"] for x in w.landings] == ["ast_s_0024"] and w.landings[0]["burns_t"] >= 4.5
    assert used["tankers"] <= 12 and used["usd"] <= 12_500_000                   # two of its fourteen stay unused


def test_only_stored_methane_among_many_stations_is_refused(led):
    first = {"ship": "methane_ship_650", "depot_first": True}
    assert "would burn 45 t" in depot.wastes(look(1000), first, NODE) and depot.wastes(look(1000, n=9), first, NODE) == ""
    assert depot.wastes(look(1000), {"ship": "methane_ship_650"}, NODE) == ""                       # its ship stands there and takes each load at once
    assert not [x["name"] for x in LIVE["expeditions"] if x.get("depot_first") and x["name"] in OPEN]            # none of the ships still to come
