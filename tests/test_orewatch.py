"""No kit and no tanker is bought for a body somebody else has mined or begins to mine; a ship that is ready is held while a better body is in its reach."""
import copy
import json
from pathlib import Path

import pytest

from company import orewatch as O
from tests import measured_world as M
from tests.test_company import CFG as LIVE, run
from tests.test_mission_methane34 import FIRST, FOURTH, THIRD, entry, spent, world

ORE = {"silicon": 1000_000.0, "metals": 750_000.0, "pgms": 610_000.0, "rare_earths": 786_000.0, "regolith": 964_000.0}
LOG = lambda *a, **k: None


class Led(dict):
    def set(self, k, v):
        self[k] = v

    def note(self, tick, planner, verdict, reason):
        self.setdefault("notes", []).append((verdict, reason))


class View:
    def __init__(self, tick, ore, spec=THIRD):
        self.tick, self.cfg = tick, {"expeditions": [spec]}
        self.discovered = {} if ore is None else {spec["dest"]: {"commodity_reserves_t": ore}}


def read(led, tick, ore, log=LOG):
    v = View(tick, ore)
    O.watch(v, led, log)
    return O.why_not(v, led, THIRD)


# tonnes in thousands as read on 24 December
SEEN = {"ast_s_0030": ({"metals": 206.2, "pgms": 168.4, "rare_earths": 216.6, "regolith": 266.8, "silicon": 275.5}, True),
        "ast_s_0040": ({"metals": 719.8, "pgms": 585.8, "rare_earths": 755.4, "regolith": 924.5, "silicon": 959.8}, True),
        "ast_m_0007": ({"metals": 614.7, "pgms": 656.9, "rare_earths": 507.0, "regolith": 205.8, "thorium_isotopes": 261.2}, True),
        "ast_m_0065": ({"metals": 1256.5, "pgms": 1340.9, "rare_earths": 1037.4, "regolith": 420.4, "thorium_isotopes": 532.5}, True),       # the day before the rival came
        "ast_c_0208": ({"metals": 523.8, "pgms": 0.4, "rare_earths": 1352.1, "regolith": 1291.2, "water_ice": 2874.8}, True),
        "ast_s_0092": ({"metals": 341.3, "pgms": 369.6, "rare_earths": 409.2, "regolith": 0.0, "silicon": 637.5}, False),
        "ast_s_0205": ({"metals": 513.9, "pgms": 786.6, "rare_earths": 883.0, "regolith": 280.4, "silicon": 1382.8}, False),
        "ast_m_0181": ({"metals": 442.3, "pgms": 1124.1, "rare_earths": 587.1, "regolith": 0.0, "thorium_isotopes": 557.6}, False)}


@pytest.mark.parametrize("name", SEEN)
def test_the_mix_tells_mined_bodies_from_untouched_ones(name):
    ore, free = SEEN[name]
    percent = O.untouched_percent(name, {c: 1000.0 * q for c, q in ore.items()})
    assert percent >= 98 if free else percent <= 40, percent


def test_a_class_nobody_measured_and_an_empty_body_do_not_pass():
    assert [O.untouched_percent(n, o) for n, o in (("comet_264", ORE), ("ast_x_0001", ORE), ("ast_s_0001", {}), ("ast_s_0001", None), ("ast_s_0001", {"silicon": 0.0}))] == [0] * 5


@pytest.mark.parametrize("ticks,free", [(0, False), (19, False), (20, True), (500, True)])
def test_it_must_have_been_watched_for_twenty_ticks(ticks, free):
    led = Led()
    assert "not been watched" in read(led, 100, ORE)
    assert (read(led, 100 + ticks, ORE) == "") is free


def test_methane_1_would_have_been_held():
    """5 t were gone 60 ticks before it left, and the check of the least ore said yes."""
    led, said = Led(), []
    log = lambda event, **k: said.append((event, k["tonnes"]))
    read(led, 100, ORE)
    assert read(led, 130, ORE) == ""
    assert "somebody digs" in read(led, 131, dict(ORE, metals=ORE["metals"] - 5.0), log)
    assert "somebody digs" in read(led, 132, dict(ORE, metals=ORE["metals"] - 9.0), log) and said == [("ore_loss", 5.0)]      # said once
    assert "somebody digs" in read(led, 1100, dict(ORE, metals=ORE["metals"] - 9.0), log)              # a pause of 960 ticks proves nothing


def test_slow_digging_adds_up_and_a_growing_ore_hides_nothing():
    led = Led()
    why = [read(led, 100 + i, dict(ORE, pgms=ORE["pgms"] - 0.1 * i)) for i in range(60)]
    assert why[59] and "somebody digs" in why[59]
    led = Led()
    read(led, 100, ORE)
    assert "somebody digs" in read(led, 130, dict(ORE, metals=ORE["metals"] + 900.0, pgms=ORE["pgms"] - 2.0))
    led = Led()
    read(led, 100, ORE)
    assert read(led, 130, dict(ORE, metals=ORE["metals"] + 50.0)) == "" and read(led, 131, ORE)         # what came to light and is dug again counts


def test_a_body_that_is_not_in_this_reading_is_unknown():
    led = Led()
    assert "not read" in read(led, 100, None)
    read(led, 110, ORE)
    assert "not read" in read(led, 140, None) and read(led, 141, ORE) == "" and "somebody digs" in read(led, 142, {})


def test_nothing_is_written_while_nothing_changes():
    led, writes = Led(), []
    led.set = lambda k, v: (writes.append(k), Led.__setitem__(led, k, v))
    for t in range(100, 160):
        read(led, t, ORE)
    assert writes == ["ore_watch"]


def test_the_operator_may_take_it_knowingly_and_the_moon_is_not_asked():
    assert O.why_not(View(1, None), Led(), dict(THIRD, dug_ok=True)) == ""
    for spec in ({"name": "a", "dest": "malapert_ridge", "land": True}, {"name": "b", "dest": "llo_depot"}):
        assert O.why_not(View(1, ORE, spec), Led(), spec) == ""


def strict(tmp_path, monkeypatch, start, spec, *others):
    w, c, led = world(tmp_path, monkeypatch, start, spec, *others, flown=[FIRST])
    c.cfg = dict(c.cfg, expeditions=[{k: x for k, x in s.items() if k != "dug_ok"} for s in c.cfg["expeditions"]])
    return w, c, led


def dig(w, body, t):
    rock = w.asteroids[body]
    w.asteroids[body] = dict(rock, commodity_reserves_t=dict(rock["commodity_reserves_t"], metals=rock["commodity_reserves_t"]["metals"] - t))


def test_an_untouched_body_is_bought_and_a_mined_one_is_not(tmp_path, monkeypatch):
    w, c, led = strict(tmp_path, monkeypatch, 158_800, THIRD)
    run(c, 60)
    assert spent(led, "methane-3")["ships"] == 1
    w, c, led = strict(tmp_path / "b", monkeypatch, 158_800, FOURTH)
    run(c, 60)
    assert not led.get("mission_spend") and "mined before" in O.why_not(c.look(), led, {k: x for k, x in FOURTH.items() if k != "dug_ok"})


def test_digging_that_begins_after_the_purchase_stops_the_tankers(tmp_path, monkeypatch):
    w, c, led = strict(tmp_path, monkeypatch, 158_800, THIRD)
    while spent(led, "methane-3")["tankers"] < 2:
        run(c, 1)
        assert w.tick < 159_050
    before = spent(led, "methane-3")["tankers"]
    dig(w, THIRD["dest"], 5.0)
    run(c, 60)
    assert spent(led, "methane-3")["tankers"] <= before + 1 and not entry(led, "methane-3").get("sent")


@pytest.mark.parametrize("instead", ["", "ast_m_0007"])
def test_a_ship_that_is_ready_waits_only_for_a_better_body(tmp_path, monkeypatch, instead):
    w, c, led = strict(tmp_path, monkeypatch, 158_760, THIRD)
    said, real = [], c.expedition.log
    monkeypatch.setattr(c.expedition, "log", lambda event, **k: (said.append((event, k)), real(event, **k)))
    monkeypatch.setattr(c.expedition, "_elsewhere", lambda *a: instead)
    while w.tick < 159_300 and entry(led, "methane-3").get("fuel_state") != "ready":
        run(c, 1)
    assert not entry(led, "methane-3").get("sent")
    dig(w, THIRD["dest"], 5.0)
    while w.tick < 159_300 and not entry(led, "methane-3").get("sent"):
        run(c, 1)
    events = [event for event, _ in said]
    assert bool(entry(led, "methane-3").get("sent")) is (not instead)
    assert ("ore_hold" in events, "ore_alarm" in events) == (bool(instead), not instead) and events.count("ore_hold") <= 3


def test_only_an_untouched_body_in_reach_counts_as_better(tmp_path, monkeypatch):
    """The ship of methane-3 with full tanks, and the mission to ast_m_0181 beside it: mined before, so it is no reason to wait. Unmined it is."""
    w, c, led = strict(tmp_path, monkeypatch, 159_060, THIRD, FOURTH)
    c.cfg = dict(c.cfg, expeditions=[s for s in c.cfg["expeditions"]])
    led.set("expeditions", [dict(FIRST, name="methane-3", sent=None)])
    full, third = {"lox": 288.0, "lch4": 81.0}, c.cfg["expeditions"][0]
    ask = lambda tanks: c.expedition._elsewhere(c.look(), third, "leo_freeflyer", c.expedition._payload(third), tanks)
    assert ask(full) == ""
    fresh = {c_: 557_600.0 * q for c_, q in O.MIX["M"].items()}
    w.asteroids[FOURTH["dest"]] = dict(w.asteroids[FOURTH["dest"]], commodity_reserves_t=fresh)
    led.set("ore_watch", {FOURTH["dest"]: {"since": w.tick - 100, "ore": fresh}})
    assert ask(full) == FOURTH["dest"] and ask({"lox": 150.0, "lch4": 42.0}) == ""


@pytest.mark.parametrize("name,ore", [("ast_v_0342", (1_772_832, 1_278_972, 1_912_126, 1_988_105, 2_481_965)), ("ast_v_0407", (2_034_366, 1_464_743, 2_180_840, 2_262_215, 2_831_837))])
def test_an_untouched_body_of_class_v_is_known_as_one(name, ore):
    """Without a mix for its class such a body counted as mined before, and its ship got no fuel."""
    there = dict(zip(("metals", "pgms", "rare_earths", "regolith", "silicon"), map(float, ore)))
    assert O.untouched_percent(name, there) >= O.MIX_PERCENT
    assert O.untouched_percent(name, dict(there, pgms=0.9 * there["pgms"])) < O.MIX_PERCENT


def test_every_class_of_body_a_mission_flies_to_has_a_mix():
    from tests.test_company import CFG
    assert {O.kind(s.get("body") or s["dest"]) for s in CFG["expeditions"] if str(s.get("body") or s["dest"]).startswith("ast_")} <= set(O.MIX) == {"S", "M", "C", "V"}


WAS = {"metals": 523802.41935483867, "pgms": 446.6, "rare_earths": 1352141.1290322582, "regolith": 1291233.870967742, "water_ice": 2874822.580645161}
NOW = {"metals": 523771.3135852368, "pgms": 446.6, "rare_earths": 1352029.52234493, "regolith": 1290507.307588773, "water_ice": 2874822.580645161}          # tick 168,870


@pytest.mark.parametrize("more,known,free", [(0.0, 870.0, True), (0.0, None, False), (0.0, "870", False), (0.0, float("nan"), False), (0.0, float("inf"), False), (0.0, -1.0, False), (0.0, 800.0, False), (2.0, 870.0, False), (5000.0, 870.0, False)])
def test_an_old_loss_that_is_known_does_not_hold_the_mission_and_a_new_one_does(more, known, free):
    spec = dict(next(x for x in LIVE["expeditions"] if x["name"] == "methane-78"), known_loss_t=known)
    led = Led(ore_watch={"ast_c_0208": {"since": 159_479, "ore": WAS, "dug": 161_072}})
    v = View(169_800, dict(NOW, regolith=NOW["regolith"] - more), spec)
    O.watch(v, led, LOG)
    why = O.why_not(v, led, spec)
    assert (why == "") if free else "somebody digs at ast_c_0208" in why


def test_only_this_mission_names_a_known_loss():
    assert {x["name"]: x["known_loss_t"] for x in LIVE["expeditions"] if "known_loss_t" in x} == {"methane-78": 870.0} and not [x["name"] for x in LIVE["expeditions"] if x.get("dug_ok") and x["name"] == "methane-78"]


def test_methane_78_stays_in_orbit_since_a_rival_digs_at_its_body():
    """Seen at tick 169,923: 108 t gone by 170,008 and rising, 1,000 ticks before it would land. Its clearance is withdrawn, so depot.before drops
    every window; the ship and its fuel wait for another body."""
    from company import depot
    live = json.loads((Path(__file__).resolve().parents[1] / "company/config.json").read_text())
    specs = {x["name"]: x for x in live["expeditions"]}
    led = {"expeditions": [{"name": "ast-mine-3", "lost": True}, {"name": "methane-78"}]}
    assert depot.before(led, specs["methane-78"], "land") and specs["methane-78"]["name"] not in live.get("abandoned", [])
    assert all(not depot.before(led, s, "land") for n, s in specs.items() if s.get("beside") and "ast-mine-3" in (s["beside"].get("cleared") or ()))
