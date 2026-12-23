from pathlib import Path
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
    c = Company(world, led, dict(CFG, trial_ticks=10**9, expeditions=[], experiment=None, probe=None) if one_flight else dict(CFG, expeditions=[], experiment=None, probe=None), review_growth=False, log=quiet, dispatcher=Dispatcher(world, led, quiet, sleep=clk.sleep, clock=clk))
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
    assert [p["name"] for p in w.ssw.values()] == ['site_carrier_v1', KEEPER]
    assert all(a["site_autonomy_program_id"] in w.ssw for a in w.asm.values() if a["label"].startswith("cs-"))


def test_cargo_follows_what_the_orbit_needs_and_is_bought_again(w, tmp_path):
    c, led = grown(w, tmp_path)
    while not (led.get("flight") and not led.get("flight")["launched"] and led.order(f"{led.get('flight')['name']}@{led.get('flight')['approved_tick']}-supply-0")):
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


def test_the_page_shows_the_company_and_never_a_credential(w, tmp_path):
    from company import board
    from company.service import status
    c, led = grown(w, tmp_path)
    seedfile = tmp_path / "seed.json"
    seedfile.write_text(json.dumps([[5, 1.0, 100.0, 1.0, 1]]))
    board.seed(led, seedfile)
    plain = w.snapshot
    w.snapshot = lambda max_age=0: dict(plain(), name="us", company_id="co-1", team={"di_api_key": "dik_secret"})
    w.leaderboard = lambda: {"leaderboard": [{"rank": 1, "score": {"name": "<b>x", "company_id": "co-2", "net_economic_value": 9.0}},
                                             {"rank": 2, "score": {"name": "us", "company_id": "co-1", "net_economic_value": 5.0}}]}
    v = c.look()
    d = board.build(v, led, w, status(v, led, w.pulses()))
    text = json.dumps(d)
    assert "dik_" not in text and d["rank"] == 2 and d["standings"]["of"] == 2
    assert [r[0] for r in d["history"]][0] == 5 and d["history"][-1][0] == v.tick
    assert sum(len(h["stations"]) for h in d["hubs"]) == len(labels(w)) and d["feed"]
    def down():
        raise ConnectionError
    w.leaderboard = down                        # no standings: the page still builds
    assert board.build(v, led, w, status(v, led, w.pulses()))["rank"] is None


def test_history_is_thinned_but_keeps_the_newest_point():
    from company.board import thin
    rows = [[i] for i in range(5000)]
    assert len(thin(rows)) <= 360 and thin(rows)[-1] == [4999] and thin([]) == []


def test_a_dish_that_does_not_widen_is_not_bought_again(w, tmp_path):
    c, led = grown(w, tmp_path)
    w.inv["leo_return"].update(structural_parts=500.0, avionics=5.0)
    plan = {"ground": "earth_jiuquan", "cost": 250_000.0, "payback": 1, "upgrade_from": 150.0, "reason": "Larger dish"}
    v = c.look(); v.cash = w.cash = 9_000_000
    c.growth.best = lambda v: plan
    c._grow(v)
    assert led.get("dish_tried") == {"earth_jiuquan": 150.0}


def test_a_refused_prototype_never_holds_up_the_company(w, tmp_path):
    real = w._apply
    w._apply = lambda a: w._r(False, "refused") if a.get("name") in [p["name"] for p in D.PROTOTYPES] else real(a)
    c, led = grown(w, tmp_path)
    assert set(led.get("prototypes")) == {p["name"] for p in D.PROTOTYPES} and labels(w)
    assert sum("refused" == t for _, t in w.log) == len(D.PROTOTYPES)


EXPERIMENT = {"name": "local-expand", "node": "leo_freeflyer", "blueprint": D.BANK, "label": "sb-1", "expand": 3, "keep_avionics_t": 20.0}
MEDICINE = {"commodity": "zero_g_biopharma", "node": "leo_freeflyer", "trial_batches": 12, "trial_cap_usd": 5_000_000, "max_wait_ticks": 40}


def trade(w, tmp_path, product=MEDICINE, **world):
    """A company with a yard at the product's orbit and cash for the trial, stepped until the trial is over."""
    c, led = make(w, tmp_path / "l.db")
    c.cfg = dict(c.cfg, product=product)
    w.earth_sells_ores = True
    for k, x in world.items():
        setattr(w, k, x)
    c.growth._supply = lambda v: None
    run(c, 14)
    w.pads["earth_cape_canaveral"] = {"dish_bandwidth_mbps": 150.0, "operational_tick": 0, "weather": {"clearance": "clear"}}
    w.asm["yard"] = dict(w._asm("yard", "yd-9a", "leo_freeflyer", "x"))
    w.cash = 9_000_000
    c.growth.best = lambda v: c.growth._product_trial(v) or {"wait": "test"}
    return c, led


def test_the_product_trial_makes_returns_and_sells_one_batch(w, tmp_path):
    c, led = trade(w, tmp_path)
    run(c, 80)
    sold = [t for ok, t in w.log if t.startswith("sold")]
    assert len(sold) == 1 and float(sold[0].split()[1]) == pytest.approx(5.4, abs=0.05)
    assert led.get("product")["last_sold"] is True and led.get("homes") == [] and not led.get("flight")
    assert not any(D.is_rocket(a["label"]) for a in w.asm.values())
    assert w.asm["yard"]["policy"]["recipe"] == "fabricate_parts"          # back to repair parts afterwards
    assert sum(t == "ORBIT ACHIEVED" for _, t in w.log[-400:]) >= 1 and led.get("product")["trial"]


def test_a_refused_cargo_is_swapped_and_the_ship_still_flies_home(w, tmp_path):
    c, led = trade(w, tmp_path, earth_sells_ores=False)
    run(c, 10)
    c.cfg = dict(c.cfg, product=CFG["product"])                             # the way home is proved with scrap metal
    w.inv.setdefault("leo_freeflyer", {})["metals"] = 40.0
    run(c, 90)
    assert w.inv["leo_freeflyer"]["structural_parts"] > 49                  # Earth sells no ores: repair parts went up instead
    sold = [t for ok, t in w.log if t.startswith("sold")]
    assert float(sold[0].split()[1]) == pytest.approx(5.0, abs=0.01) and led.get("homes") == [] and not led.get("flight")


def test_the_scrap_trial_carries_parts_up_and_metal_down(w, tmp_path):
    c, led = trade(w, tmp_path, product=CFG["product"], earth_sells_ores=False)
    w.inv.setdefault("leo_freeflyer", {})["metals"] = 40.0
    run(c, 80)
    assert w.inv["leo_freeflyer"]["structural_parts"] > 49 and w.asm["yard"]["policy"]["recipe"] == "fabricate_parts"
    assert led.get("product")["last_sold"] is True and not led.get("flight") and led.get("homes") == []


def test_a_refused_return_time_is_tried_again_with_another(w, tmp_path):
    c, led = trade(w, tmp_path, min_tof=2.0)
    run(c, 80)
    assert [t for ok, t in w.log if t.startswith("sold")] and sum(t == "return refused" for _, t in w.log) == 2


def test_a_landing_that_fails_the_stand_never_flies(w, tmp_path):
    c, led = trade(w, tmp_path)
    c._landing_qualified = c.home.qualify = lambda *a: False
    run(c, 80)
    assert not [t for ok, t in w.log if t == "RETURNING"] and w.inv["leo_freeflyer"]["zero_g_biopharma"] > 5


@pytest.mark.parametrize("kind", ["lose_receipts", "cut_after_send", "cut_before_send"])
@pytest.mark.parametrize("at", range(0, 60, 6))
def test_a_lost_message_during_the_trade_sells_exactly_once(w, tmp_path, kind, at):
    c, led = trade(w, tmp_path)
    run(c, at)
    setattr(w, kind, 1)
    run(c, 120)
    sold = [float(t.split()[1]) for ok, t in w.log if t.startswith("sold")]
    assert sum(sold) == pytest.approx(5.4, abs=0.05) and not led.unresolved()
    assert not any(D.is_rocket(a["label"]) for a in w.asm.values())


# ---------------------------------------------------------------- expeditions
def expedition(w, tmp_path, wait=9):
    c, led = trade(w, tmp_path)
    c.cfg = dict(c.cfg, expeditions=CFG["expeditions"][:1])
    w.debris["llo_depot"] = 0.0
    c.growth.best = lambda v: c.growth._tanker(v) or c.growth._expedition(v) or {"wait": "test"}
    c.expedition.window = lambda v, origin, dest, first, rank=None: (3.95, first + wait, 96)
    c.expedition.sleep = lambda s: w.advance()
    return c, led


def test_a_scout_leaves_on_its_tick_surveys_the_moon_and_keeps_every_cell(w, tmp_path):
    from company.expedition import grid
    c, led = expedition(w, tmp_path)
    run(c, 260)
    e = led.get("expeditions")[0]
    assert e["done"] and len(led.get("geoscan")) == len(grid(25.0)) == e["scans"]
    assert len(w.departures) == 1 and w.departures[0][1:] == ("llo_depot", 96.0)
    assert sum(t == "refueled" for _, t in w.log) <= led.get("flights_done") + 3         # each launch, and as each tanker arrives
    assert led.get("flights_done") <= 5 and led.get("expeditions")[0]["tankers"] <= 3
    assert labels(w, "llo_depot") == ["lift-2", "sc-2a"] and not led.get("flight")          # neither scrapped nor deployed in low orbit
    assert c.expedition.best()["rare_earths"][0][0] == max(x["g"]["rare_earths"] for x in led.get("geoscan").values())


@pytest.mark.parametrize("kind", ["lose_receipts", "cut_after_send", "cut_before_send"])
@pytest.mark.parametrize("at", range(0, 50, 7))
def test_a_lost_message_never_sends_two_scouts(w, tmp_path, kind, at):
    c, led = expedition(w, tmp_path)
    run(c, at)
    setattr(w, kind, 1)
    run(c, 280)
    assert [a["label"] for a in w.asm.values() if a["label"].startswith("sc-")] == ["sc-2a"]
    assert led.get("expeditions")[0]["done"] and not led.unresolved()


def test_the_window_search_finds_the_cheap_departure():
    from company import astro
    from company.expedition import ExpeditionPlanner
    cat = json.loads((pathlib.Path(__file__).parent / "fixtures" / "nodes.json").read_text())
    v = type("V", (), {"nodes": {n["id"]: n for n in cat["nodes"]}})()
    dv, tick, tof = ExpeditionPlanner(None, None, None, None).window(v, "leo_freeflyer", "llo_depot", 119_731)
    assert dv < 4.2 and dv == pytest.approx(astro.transfer(cat, "leo_freeflyer", "llo_depot", tick, tof).dv_total)


@pytest.mark.parametrize("kind", [None, "lose_receipts", "cut_after_send", "cut_before_send"])
def test_the_local_build_experiment_builds_one_expands_once_and_stops(w, tmp_path, kind):
    c, led = trade(w, tmp_path, product=None)
    c.growth.best = lambda v: {"wait": "test"}
    c.cfg = dict(c.cfg, experiment=dict(EXPERIMENT, start="build"))
    w.inv["leo_freeflyer"] = {"structural_parts": 300.0, "avionics": 45.0}
    run(c, 3)
    if kind:
        setattr(w, kind, 1)
    run(c, 90)
    unit = w._find("sb-1")
    assert unit["unit_count"] == 1 + EXPERIMENT["expand"] and led.get("experiment:" + EXPERIMENT["name"])["phase"] == "done"
    assert w.inv["leo_freeflyer"]["avionics"] > 20.0


def test_the_experiment_never_takes_the_repair_avionics(w, tmp_path):
    c, led = trade(w, tmp_path, product=None)
    c.growth.best = lambda v: {"wait": "test"}
    c.cfg = dict(c.cfg, experiment=dict(EXPERIMENT, start="build"))
    w.inv["leo_freeflyer"] = {"structural_parts": 300.0, "avionics": 21.0}
    run(c, 60)
    assert w._find("sb-1") is None and w.inv["leo_freeflyer"]["avionics"] == 21.0


@pytest.mark.parametrize("wait", [9, 60, 150])
def test_boiling_hydrogen_never_starts_a_chain_of_tankers(w, tmp_path, wait):
    """Seen live: fuel kept slipping under a fixed target while the ship waited, and every slip ordered another tanker."""
    c, led = expedition(w, tmp_path, wait)
    for _ in range(12):
        run(c, 100)
        if led.get("expeditions") and led.get("expeditions")[0].get("done"):
            break
    e = led.get("expeditions")[0]
    assert e["done"] and e["tankers"] <= 3 and len(w.departures) == 1


def test_no_more_than_three_tankers_even_if_the_fuel_never_arrives(w, tmp_path):
    c, led = expedition(w, tmp_path)
    whole = w.advance
    def leak(n=1):
        whole(n)
        w.inv.setdefault("leo_freeflyer", {})["lh2"] = 0.0
    w.advance = leak
    run(c, 300)
    assert led.get("expeditions")[0]["tankers"] == 3 and led.get("flights_done") == 5


# ---------------------------------------------------------------- landing on the Moon
LANDING = {"name": "moon-mine-1", "kits": [D.YARD], "from": "leo_freeflyer", "dest": "malapert_ridge", "orbit": "llo_depot", "land": True, "body": "moon",
           "cargo": {"structural_parts": 12.0, "avionics": 8.0}, "keep": {"avionics": 5.0}, "cap_usd": 6_000_000, "max_tankers": 6}


def landing(w, tmp_path):
    c, led = expedition(w, tmp_path)
    c.cfg = dict(c.cfg, expeditions=[LANDING])
    w.debris["malapert_ridge"] = 0.0
    w.cash = 40_000_000.0
    w.inv["leo_freeflyer"] = {"structural_parts": 100.0, "avionics": 3.0}
    return c, led


def finish(c, led, rounds=12):
    for _ in range(rounds):
        run(c, 60)
        if led.get("expeditions") and led.get("expeditions")[0].get("done"):
            return led.get("expeditions")[0]
    return led.get("expeditions")[0]


def test_a_rig_is_fuelled_qualified_landed_and_its_stage_recycled(w, tmp_path):
    c, led = landing(w, tmp_path)
    e = finish(c, led)
    assert e["done"] and e["tankers"] <= 6 and len(w.departures) == 1
    assert any(k.startswith("descent@malapert_ridge") for k in led.get("qualified"))
    ground = w.inv["malapert_ridge"]
    assert ground["avionics"] == pytest.approx(8.0) and ground["structural_parts"] >= 12.0
    assert [k["node_id"] for k in w.kits.values()] == ["malapert_ridge"] and not any(D.is_rocket(a["label"]) for a in w.asm.values())


def test_a_rig_never_leaves_without_a_passed_landing_test(w, tmp_path):
    c, led = landing(w, tmp_path)
    c.expedition.qualify = lambda *a: False
    finish(c, led, 5)
    assert not getattr(w, "departures", [])


@pytest.mark.parametrize("kind", ["lose_receipts", "cut_after_send", "cut_before_send"])
@pytest.mark.parametrize("at", range(0, 90, 15))
def test_a_lost_message_never_sends_two_scouts_or_rigs(w, tmp_path, kind, at):
    c, led = landing(w, tmp_path)
    run(c, at)
    setattr(w, kind, 1)
    e = finish(c, led)
    assert e["done"] and len(w.departures) == 1 and len(led.get("expeditions")) == 1
    assert w.inv["malapert_ridge"]["avionics"] == pytest.approx(8.0)


def test_order_names_differ_when_a_flight_number_is_reused_after_a_restore(w, tmp_path):
    """Seen live: a ledger restored from an older copy reused f337's names, and every step waited for receipts long gone."""
    c, led = make(w, tmp_path / "l.db")
    run(c, 5)
    first = {k for k in w.keys if k.startswith("f1@")}
    led.set("flight", None); led.set("next_flight", 1)          # the copy from before the flight was approved
    w.advance(5)
    run(c, 8)
    again = {k for k in w.keys if k.startswith("f1@")} - first
    assert first and again and not first & again


def test_a_probe_asks_each_question_once(w, tmp_path):
    c, led = trade(w, tmp_path, product=None)
    c.growth.best = lambda v: {"wait": "test"}
    c.cfg = dict(c.cfg, probe={"name": "cap", "node": "leo_freeflyer", "min_avionics_t": 20.0, "steps": [{"kind": D.YARD, "units": 1}, {"kind": D.YARD, "units": 500}]})
    w.asm["yard"]["blueprint_id"] = next(i for i, b in w.bps.items() if b["name"] == D.YARD)
    w.inv["leo_freeflyer"] = {"structural_parts": 300.0, "avionics": 45.0}
    run(c, 30)
    assert w.asm["yard"]["unit_count"] == 2                                 # the second question was refused, and that is an answer
    assert len([k for k in w.keys if k.startswith("probe-")]) == 2 and led.get("probe:cap") == 2


def mine_mission(w, tmp_path):
    from company import mine
    c, led = landing(w, tmp_path)
    ship = mine.SHIPS[0]
    c.cfg = dict(c.cfg, expeditions=[dict(LANDING, kits=[D.MINE_KIT], labels={D.MINE_KIT: "mn-parts-s-1"}, cargo=ship["cargo"],
                                          mine={"grades": {"regolith": 0.9, "rare_earths": 0.02}})])
    return c, led


@pytest.mark.parametrize("kind", [None, "lose_receipts", "cut_after_send", "cut_before_send"])
def test_the_first_ship_becomes_a_working_mine(w, tmp_path, kind):
    c, led = mine_mission(w, tmp_path)
    run(c, 60)
    if kind:
        setattr(w, kind, 2)
    e = finish(c, led)
    run(c, 60)
    site = {a["label"]: a for a in w.asm.values() if a["node_id"] == "malapert_ridge"}
    assert e["done"] and {l.split("-")[1] for l in site} >= {"parts", "ore", "smelt"} and len(site) == len([a for a in w.asm.values() if a["node_id"] == "malapert_ridge"])
    assert all(a["site_autonomy_program_id"] in w.ssw for a in site.values())
    assert min(w.inv["malapert_ridge"].values()) > -1e-6


def test_a_flight_marked_launched_by_mistake_is_launched_after_all(w, tmp_path):
    """Seen live: a stranger's repair receipt was taken for the launch, and everything waited behind a rocket on the pad."""
    c, led = make(w, tmp_path / "l.db")
    while not (led.get("flight") and any(a.get("fuel_lox_t", 0) > 100 for a in w.asm.values())):
        c.cycle()
    led.set("flight", dict(led.get("flight"), launched=True))
    run(c, 25)
    assert led.get("flights_done") == 1 and labels(w) == ["cs-1a"]


def test_repair_reports_never_answer_another_order():
    from company.dispatcher import ours
    got = [{"summary": "robotic repair restored asm-1 to 87%"}, {"summary": "ORBIT ACHIEVED"}]
    assert [r["summary"] for r in ours(got, [{"kind": "launch_transit"}])] == ["ORBIT ACHIEVED"]
    assert len(ours(got, [{"kind": "repair_assembly"}])) == 2


def test_a_measured_probe_reads_the_score_on_both_sides(w, tmp_path):
    c, led = make(w, tmp_path / "l.db")
    run(c, 60)
    seen = []
    c.probe.log = lambda event, **k: seen.append((event, k))
    w.asm["yd"] = dict(w._asm("yd", "yd-1a", "leo_freeflyer", next(i for i, b in w.bps.items() if b["name"] == D.YARD)), unit_count=1)
    w.inv.setdefault("leo_freeflyer", {}).update(structural_parts=500.0, avionics=100.0)
    c.cfg = dict(c.cfg, probe={"name": "score", "node": "leo_freeflyer", "min_avionics_t": 20.0, "steps": [{"kind": D.YARD, "units": 1, "measure": True}]})
    run(c, 60)
    scores = [k for e, k in seen if e == "probe_score"]
    assert len(scores) == 1 and led.get("probe:score") == 1 and len([k for k in w.keys if k.startswith("probe-score")]) == 1
    assert scores[0]["before"][-1][0] < scores[0]["after"][0][0]


def test_a_mine_uses_the_nearest_survey_cell():
    from company.mining import surveyed
    ridge = {"body_id": "moon", "orbital_elements": {"lat_deg": -86.0, "lon_deg": 2.9}}
    cells = {"moon:-80.0:0.0": {"g": {"rare_earths": 0.03}}, "moon:-75.0:90.0": {"g": {"rare_earths": 0.5}}, "mars:-86.0:3.0": {"g": {"rare_earths": 0.9}}}
    assert surveyed(cells, ridge) == {"rare_earths": 0.03} and surveyed({"moon:0.0:0.0": {"g": {"rare_earths": 0.1}}}, ridge) is None


def test_a_second_ship_brings_only_cargo(w, tmp_path):
    """Later ships carry parts and electronics for a mine that already stands: no kit on board."""
    from company import mine
    c, led = landing(w, tmp_path)
    c.cfg = dict(c.cfg, expeditions=[dict(LANDING, name="moon-mine-2", kits=[], cargo=mine.SHIPS[1]["cargo"])])
    e = finish(c, led)
    ground = w.inv["malapert_ridge"]
    assert e["done"] and len(w.departures) == 1 and w.departures[0][1] == "malapert_ridge"
    assert ground["avionics"] >= 18.0 - 1e-6 and ground["structural_parts"] >= 18.0 - 1e-6


def test_a_ship_that_never_arrives_is_given_up(w, tmp_path):
    c, led = landing(w, tmp_path)
    led.set("expeditions", [{"id": "f2", "name": "moon-mine-1", "rocket": "asm-gone", "label": "lift-gone", "kits": [], "since": 1, "tries": {}, "sent": w.tick}])
    seen = []
    c.expedition.log = lambda event, **k: seen.append(event)
    run(c, 90)
    assert led.get("expeditions")[0]["lost"] and seen.count("expedition_lost") == 1


# ---- the second attempt: a fresh ship first, then tankers that load at once
SECOND = {"name": "moon-mine-2", "kits": [D.MINE_KIT], "labels": {D.MINE_KIT: "mn-parts-s-1"}, "from": "leo_freeflyer", "dest": "malapert_ridge",
          "orbit": "llo_depot", "land": True, "body": "moon", "cargo": {"structural_parts": 3.0, "silicon": 3.0, "avionics": 4.5},
          "keep": {"avionics": 5.0, "silicon": 1.0}, "cap_usd": 4_000_000, "max_tankers": 5, "max_dv_km_s": 4.1,
          "mine": {"grades": {"regolith": 0.87, "rare_earths": 0.23}}}


def second(w, tmp_path, monkeypatch, wear=0.0005, dodging=0.43):
    """The live depot: hydrogen vanishes there, tanks leak, and the server refuses a wrong mix. Real orbits, real windows."""
    from types import SimpleNamespace
    from company import depot
    from company.expedition import ExpeditionPlanner
    cat = json.loads((Path(__file__).parent / "fixtures/nodes.json").read_text())
    nodes = {n["id"]: n for n in cat["nodes"]}
    real, near = lambda v: SimpleNamespace(nodes=nodes, tick=v.tick), depot.window_near
    monkeypatch.setattr(depot, "window_near", lambda v, spec, tofs: near(real(v), spec, tofs))
    c, led = landing(w, tmp_path)
    c.expedition.window = lambda v, *a, **k: ExpeditionPlanner.window(c.expedition, real(v), *a, **k)
    c.cfg = dict(c.cfg, expeditions=[SECOND], abandoned=["moon-mine-1"])
    w.inv["leo_freeflyer"] = {"structural_parts": 100.0, "avionics": 20.0}
    w.strict_mix, w.dodging, w.tank_leak = True, dodging, wear
    return c, led


def stow(w, c):
    """The factory kit of the first attempt still waits in orbit."""
    run(c, 3)
    bp = next(i for i, b in w.bps.items() if b["name"] == D.MINE_KIT)
    w.kits["kit-left"] = {"kit_id": "kit-left", "label": "mn-parts-s-1", "node_id": "leo_freeflyer", "blueprint_id": bp}


@pytest.mark.parametrize("wear,dodging,flown", [(0.0005, 0.43, 2), (0.0022, 0.43, 2), (0.0005, 0.9, 2), (0.0005, 0.43, 0)])
def test_a_fresh_ship_is_filled_by_a_chain_of_tankers_and_leaves(w, tmp_path, monkeypatch, wear, dodging, flown):
    """Live at 125356: two tankers of oxygen had gone ahead, 67 t of it was left and 0.43 t went every tick."""
    c, led = second(w, tmp_path, monkeypatch, wear, dodging)
    if flown:
        stow(w, c)
        led.set("stored", {"moon-mine-2": flown})
        w.inv["leo_freeflyer"]["lox"] = 60.0
    for _ in range(12):
        e = (led.get("expeditions") or [None])[0]
        if e and e.get("done"):
            break
        run(c, 60)
    assert e["done"] and not e.get("lost") and len(w.departures) == 1
    assert e.get("tankers", 0) + flown <= 5 and e["sent"] - e["since"] <= 200
    assert w.inv["malapert_ridge"].get("structural_parts", 0) > 0


def test_the_yard_rests_while_a_ship_waits_for_silicon(w, tmp_path, monkeypatch):
    c, led = second(w, tmp_path, monkeypatch)
    stow(w, c)
    w.asm["yard"] = dict(w._asm("yard", "yd-9a", "leo_freeflyer", "x"))
    yard, off = w.asm["yard"], []
    for _ in range(12):
        run(c, 30)
        e = (led.get("expeditions") or [None])[0]
        off.append((bool(e) and not e.get("sent"), (yard.get("policy") or {}).get("enabled", True)))
        if e and e.get("done"):
            break
    assert (True, False) in off and off[-1][1] is True
