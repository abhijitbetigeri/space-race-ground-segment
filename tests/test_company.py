"""The company service against a fake world that loses messages and dies at bad moments."""
import json
import pathlib

import pytest

from company import designs as D
from company.dispatcher import Dispatcher
from company.ledger import Ledger
from company.planners import KEEPER
from company.service import Company
from tests.fake_world import FakeWorld

CFG = json.loads((pathlib.Path(__file__).resolve().parent.parent / "company" / "config.json").read_text())


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


def make(world, path, one_flight=False):
    led, clk = Ledger(path), Clock()
    quiet = lambda *a, **k: None
    c = Company(world, led, dict(CFG, trial_ticks=10**9) if one_flight else CFG, log=quiet, dispatcher=Dispatcher(world, led, quiet, sleep=clk.sleep, clock=clk))
    return c, led


def run(c, n):
    for _ in range(n):
        c.cycle()


def labels(w, node="leo_return"):
    return sorted(a["label"] for a in w.asm.values() if a["node_id"] == node)


@pytest.fixture
def w():
    return FakeWorld()


def test_first_flight_is_one_trial_station_and_leaves_no_stage(w, tmp_path):
    c, led = make(w, tmp_path / "l.db")
    run(c, 14)
    assert labels(w) == ["cs-1a"]
    assert w.asm[[k for k, a in w.asm.items() if a["label"] == "cs-1a"][0]]["site_autonomy_program_id"] in w.ssw
    assert w.stands == 1 and led.get("flights_done") == 1
    assert led.reserved() == 0


def test_no_second_unit_before_the_trial_passes_then_heavy_flight_with_a_yard(w, tmp_path):
    c, led = make(w, tmp_path / "l.db")
    run(c, 25)
    assert labels(w) == ["cs-1a"]
    w.advance(45)
    run(c, 20)
    kinds = [D.kind_of(x) for x in labels(w)]
    assert D.YARD in kinds and kinds.count(D.HUB_COMPUTE) >= 3
    assert not any(D.is_rocket(x) for x in labels(w))


def test_never_spends_through_the_cash_floor(w, tmp_path):
    c, led = make(w, tmp_path / "l.db")
    for _ in range(12):
        run(c, 12)
        w.advance(45)
    assert w.min_cash >= 150_000 - 2_000 * w.stands


@pytest.mark.parametrize("fault", ["lose_receipts", "cut_after_send", "cut_before_send"])
@pytest.mark.parametrize("at", range(0, 9))
def test_any_single_lost_message_never_buys_twice(tmp_path, fault, at):
    """Inject one fault before each step of the first flight in turn."""
    w = FakeWorld()
    c, led = make(w, tmp_path / "l.db", True)
    run(c, at)
    setattr(w, fault, 1)
    run(c, 40)
    assert labels(w) == ["cs-1a"], (fault, at, w.log[-6:])
    built = [t for ok, t in w.log if ok and t.startswith("built")]
    assert built == ["built cs-1a"], (fault, at)
    assert 4_000_000 - w.cash < 420_000


@pytest.mark.parametrize("at", range(1, 12))
def test_crash_and_restart_resumes_without_a_duplicate(tmp_path, at):
    w = FakeWorld()
    c, _ = make(w, tmp_path / "l.db", True)
    run(c, at)
    c2, _ = make(w, tmp_path / "l.db", True)          # a new process, same ledger
    run(c2, 30)
    assert labels(w) == ["cs-1a"]
    assert [t for ok, t in w.log if ok and t.startswith("built")] == ["built cs-1a"]


@pytest.mark.parametrize("at", range(2, 10))
def test_crash_that_also_loses_recent_ledger_history(tmp_path, at):
    """The restored backup may be older than the last order; the world decides what is still to do."""
    w = FakeWorld()
    c, led = make(w, tmp_path / "l.db", True)
    run(c, max(1, at - 2))
    led.backup(tmp_path / "old.db")
    run(c, 2)
    c2, _ = make(w, tmp_path / "old.db", True)
    run(c2, 45)
    assert labels(w) == ["cs-1a"], w.log
    assert [t for ok, t in w.log if ok and t.startswith("built")] == ["built cs-1a"]


def test_an_unresolved_purchase_blocks_other_spending(w, tmp_path):
    c, led = make(w, tmp_path / "l.db")
    d = c.d
    w.lose_receipts = 1
    a = [{"kind": "spot_trade", "node_id": "earth_jiuquan", "commodity": "lox", "delta_tonnes": 10}]
    assert d.send(key="a", planner="p", actions=a, reason="r", cost=2000, cash=w.cash, tick=1).state == "unresolved"
    r = d.send(key="b", planner="q", actions=a, reason="r", cost=2000, cash=w.cash, tick=1)
    assert r.state == "refused" and "unresolved" in r.reason


def test_two_planners_cannot_promise_the_same_money(w, tmp_path):
    c, led = make(w, tmp_path / "l.db")
    assert c.d.can_commit(1_000_000, 800_000)[0]
    led.commit("one", 800_000, "", 1)
    assert not c.d.can_commit(1_000_000, 800_000)[0]
    led.close("one")
    assert c.d.can_commit(1_000_000, 800_000)[0]


def test_the_same_receipts_twice_settle_once(w, tmp_path):
    _, led = make(w, tmp_path / "l.db")
    led.commit("m", 100, "", 1)
    led.open_order("k", "p", "m", "r", 60, [], 0, 1)
    led.settle("k", "done", []); led.settle("k", "done", [])
    assert led.commitment("m")["spent"] == 60


def test_scrap_waits_until_every_kit_is_deployed(w, tmp_path):
    c, led = make(w, tmp_path / "l.db")
    r = c.d.send(key="x", planner="p", actions=[{"kind": "scrap_assembly", "assembly_id": "asm_starter_lifter_1"}], reason="r", tick=1, depends_verified=False)
    assert r.state == "refused" and r.reason == "unverified_dependency"
    assert "asm_starter_lifter_1" in w.asm


def grown(w, tmp_path):
    c, led = make(w, tmp_path / "l.db")
    run(c, 25); w.advance(45); run(c, 20)
    return c, led


def test_worn_stations_are_repaired_and_wrecks_scrapped(w, tmp_path):
    c, led = grown(w, tmp_path)
    st = [a for a in w.asm.values() if a["label"].startswith("cs-")]
    st[0]["health"], st[1]["health"] = 0.72, 0.15
    gone = st[1]["label"]
    w.advance(8); run(c, 3)
    assert st[0]["health"] == pytest.approx(0.97)
    assert gone not in labels(w)


def test_debris_storm_packs_the_fleet_and_clear_skies_bring_it_back(w, tmp_path):
    c, led = grown(w, tmp_path)
    before = labels(w)
    c.growth.best = lambda v: {"wait": "test"}
    w.debris["leo_return"] = 35.0
    w.advance(8); run(c, 4)
    assert labels(w) == [] and len([k for k in w.kits.values() if k["node_id"] == "leo_return"]) == len(before)
    w.advance(40); run(c, 4)
    assert labels(w) == []                      # still dirty: stay packed
    w.debris["leo_return"] = 0.5
    for _ in range(8):
        w.advance(8); run(c, 2)
    assert set(before) <= set(labels(w))


def test_out_of_contact_means_no_orbital_orders(w, tmp_path):
    w.tier = "low_rate_beacon"
    c, led = make(w, tmp_path / "l.db")
    run(c, 20)
    assert labels(w) == ["Starter Lifter Mk-I"]      # arrived, waiting for a pass
    w.tier = "high_gain_pass"
    run(c, 6)
    assert labels(w) == ["cs-1a"]


def test_failed_qualification_grounds_the_rocket(tmp_path):
    w = FakeWorld(); w.stand_outcome = "rud_max_q"
    c, led = make(w, tmp_path / "l.db")
    run(c, 20)
    assert w.stands == 2 and labels(w) == [] and w.cash == 4_000_000 - 4000


def test_bad_weather_holds_on_the_pad(tmp_path):
    w = FakeWorld(weather="scrub")
    c, led = make(w, tmp_path / "l.db")
    run(c, 20)
    assert labels(w) == []
    w.weather = "clear"; run(c, 10)
    assert labels(w) == ["cs-1a"]


def test_moderate_debris_is_worked_through_when_a_yard_is_on_site(w, tmp_path):
    c, led = grown(w, tmp_path)
    before = labels(w)
    w.debris["leo_return"] = 10.0
    w.advance(8); run(c, 4)
    assert set(before) <= set(labels(w))


def test_unknown_health_is_not_zero_health(w, tmp_path):
    """Out of contact the server reports no health. That must never look like a wreck."""
    c, led = grown(w, tmp_path)
    c.growth.best = lambda v: {"wait": "test"}
    run(c, 12)
    before, mark = labels(w), len(w.log)
    for a in w.asm.values():
        a["health"] = None
    w.advance(8); run(c, 6)
    assert set(before) <= set(labels(w))
    assert not any(t.startswith("scrapped") for ok, t in w.log[mark:])


def test_a_dirty_orbit_sends_the_next_flight_to_the_clean_one(w, tmp_path):
    c, led = make(w, tmp_path / "l.db")
    run(c, 14)
    w.pads["earth_cape_canaveral"] = {"dish_bandwidth_mbps": 150.0, "operational_tick": 0, "weather": {"clearance": "clear"}}
    w.debris["leo_return"] = 9.0
    w.advance(45); run(c, 16)
    there = [D.kind_of(x) for x in labels(w, "leo_freeflyer")]
    assert D.YARD in there and D.HUB_COMPUTE in there
    assert labels(w) == ["cs-1a"]


def test_slow_uploads_never_stall_the_loop(tmp_path):
    import threading, time as t
    from company.remote import Store
    gate, calls = threading.Event(), []

    class Hub:
        def upload_file(self, **k):
            calls.append(k["path_in_repo"])
            gate.wait(5)

        def list_repo_files(self, *a, **k):
            return []
    s = Store(None, None, "pub", lambda *a, **k: None)
    s.api, s.repo = Hub(), "ops"
    t0 = t.monotonic()
    assert s.save(Ledger(tmp_path / "x.db")) is True
    assert s.save(Ledger(tmp_path / "x.db")) is False       # busy: the caller keeps its mark and tries again
    s.publish({"tick": 1})
    assert s.hold() is False
    assert t.monotonic() - t0 < 1.0
    gate.set()


def test_a_flight_record_from_an_older_version_still_resumes(w, tmp_path):
    c, led = make(w, tmp_path / "l.db", True)
    run(c, 3)
    f = led.get("flight")
    assert f and f.pop("port")
    led.set("flight", f)
    run(c, 14)
    assert labels(w) == ["cs-1a"]


def test_a_flight_on_the_pad_without_a_valid_qualification_gets_one(w, tmp_path):
    c, led = make(w, tmp_path / "l.db", True)
    run(c, 4)
    assert led.get("flight") and w.stands == 1
    led.set("qualified", {"some old name": {}})
    led.set("stand_tries", {})
    run(c, 14)
    assert w.stands == 2 and labels(w) == ["cs-1a"]


def test_new_controller_is_uploaded_even_after_an_earlier_setup(w, tmp_path):
    c, led = make(w, tmp_path / "l.db", True)
    run(c, 14)
    w.ssw.clear()                       # as after a new controller version: the current one is not on the server
    for a in w.asm.values():
        a["site_autonomy_program_id"] = "edge-old"
    w.advance(8); run(c, 4); w.advance(8); run(c, 3)
    assert [p["name"] for p in w.ssw.values()] == [KEEPER]
    assert all(a["site_autonomy_program_id"] in w.ssw for a in w.asm.values() if a["label"].startswith("cs-"))


def test_cargo_follows_what_the_orbit_needs_and_is_bought_again(w, tmp_path):
    c, led = grown(w, tmp_path)
    while not (led.get("flight") and not led.get("flight")["launched"] and led.order(led.get("flight")["name"] + "-supply-0")):
        w.weather = "scrub"
        for pad in w.pads.values():
            pad["weather"]["clearance"] = "scrub"
        w.advance(20); w.cash += 500_000; c.cycle()
        assert w.tick < 3000
    f = led.get("flight")
    w.inv.setdefault(f["dest"], {})["avionics"] = 0.0
    f["cargo"] = {}
    led.set("flight", f)
    w.inv[f["port"]]["avionics"] = 0.0
    run(c, 8)
    assert led.get("flight")["cargo"].get("avionics", 0) > 1.0
    assert w.inv[f["port"]]["avionics"] >= led.get("flight")["cargo"]["avionics"] - 0.01


def test_a_supply_flight_goes_up_before_parts_run_out(w, tmp_path):
    c, led = grown(w, tmp_path)
    for _ in range(12):                      # let whatever is in progress finish
        if not led.get("flight"):
            break
        run(c, 4)
    node = "leo_return"
    w.inv[node].update(structural_parts=5.0, metals=90.0, silicon=0.0, avionics=2.0)
    w.cash = 3_000_000
    before = labels(w)
    run(c, 1)
    f = led.get("flight")
    assert f and f["kits"] == [] and f["cargo"]["silicon"] > 20 and sum(f["cargo"].values()) <= 54.5
    name = f["name"]
    for _ in range(14):
        run(c, 1)
        if (led.get("flight") or {}).get("name") != name:
            break
    assert (led.get("flight") or {}).get("name") != name       # finished, not stuck
    assert w.inv[node]["silicon"] > 20 and w.inv[node]["structural_parts"] > 25
    assert set(before) <= set(labels(w)) and not any(D.is_rocket(x) for x in labels(w))


def test_no_supply_flight_while_stock_is_healthy(w, tmp_path):
    c, led = grown(w, tmp_path)
    w.inv["leo_return"].update(structural_parts=200.0, avionics=2.0)
    assert c.growth._supply(c.look()) is None


def test_one_worn_station_does_not_close_a_proven_hub(w, tmp_path):
    c, led = grown(w, tmp_path)
    w.inv["leo_return"].update(structural_parts=200.0, avionics=0.0)
    w.cash = 5_000_000
    st = [a for a in w.asm.values() if a["label"].startswith("cs-")]
    st[0]["health"] = 0.36
    assert "leo_return: trial" not in str(c.growth.best(c.look()).get("wait"))
    for a in st:                                    # the whole hub failing still closes it
        a["health"] = 0.36
    plan = c.growth.best(c.look())
    assert plan["kits"] == [] and plan["cargo"]["avionics"] > 2     # rescue cargo, no new stations
