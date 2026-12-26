from pathlib import Path
"""The company service against a fake world that loses messages and dies at bad moments."""
import json
import pathlib

import pytest

from company import designs as D
from company.dispatcher import Dispatcher
from company.ledger import Ledger
from company.planners import CARRIER, KEEPER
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
    c = Company(world, led, dict(CFG, trial_ticks=10**9, expeditions=[], experiment=None, probe=None, belt_scan=None, belt_scans_also=()) if one_flight else dict(CFG, expeditions=[], experiment=None, probe=None, belt_scan=None, belt_scans_also=()), review_growth=False, log=quiet, dispatcher=Dispatcher(world, led, quiet, sleep=clk.sleep, clock=clk))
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
    assert [p["name"] for p in w.ssw.values()] == [CARRIER, KEEPER]
    assert all(a["site_autonomy_program_id"] in w.ssw for a in w.asm.values() if a["label"].startswith("cs-"))


def test_cargo_follows_what_the_orbit_needs_and_is_bought_again(w, tmp_path):
    c, led = grown(w, tmp_path)
    while not (led.get("flight") and not led.get("flight")["launched"] and any(led.order(f"{led.get('flight')['name']}@{led.get('flight')['approved_tick']}-{step}-0") for step in ("supply", "prepare"))):      # bought in an order of its own, or in the one that builds the rocket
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
    for node in ("leo_return", "leo_freeflyer"):
        w.inv.setdefault(node, {}).update(structural_parts=200.0, avionics=2.0, lox=60.0)
    assert c.growth._supply(c.look()) is None


def test_stations_get_propellant_to_dodge_debris_before_more_parts(w, tmp_path):
    """Seen live: repairs fell from 220 to 12 per 100 ticks while there was propellant in the depot."""
    c, led = grown(w, tmp_path)
    for node in ("leo_return", "leo_freeflyer"):
        w.inv.setdefault(node, {}).update(structural_parts=200.0, avionics=5.0, lox=60.0)
    w.inv["leo_return"].update(lox=0.0)
    n = len(c.look().at("leo_return"))
    plan = c.growth._supply(c.look())
    assert plan["dest"] == "leo_return" and plan["repair_supply"] and plan["cargo"]["lox"] == pytest.approx(250 * 0.0045 * n, abs=0.01)
    assert sum(plan["cargo"].values()) <= 54.5 and "silicon" not in plan["cargo"]
    from company import growth_review
    assert growth_review.allowed(led, plan, 1, None)                        # upkeep, like the parts it replaces
    assert not growth_review.allowed(led, dict(plan, dodge=False), 1, None) and not growth_review.allowed(led, dict(plan, tanker_for="f1"), 1, None)
    w.inv["leo_return"].update(structural_parts=0.04 * n * 150, metals=6.0, silicon=0.0)     # the yard can use silicon for the scrap that piles up
    plan = c.growth._supply(c.look())
    assert plan["cargo"]["silicon"] == pytest.approx(42.0 * 0.3 / 1.4) and plan["cargo"]["lox"] > 0 and growth_review.allowed(led, plan, 1, None)
    w.inv["leo_return"].update(metals=0.0)
    w.inv["leo_return"].update(structural_parts=0.5)                        # nothing left to repair with: parts first
    assert "lox" not in c.growth._supply(c.look())["cargo"]


def test_estimates_follow_the_market():
    ports = {"a": {"propellant_cost_mult": 2.0, "manufacturing_cost_mult": 1.0}}
    try:
        D.live_prices({"a": {"lox": 700.0, "structural_parts": 8000.0}}, ports)
        assert D.LIVE["lox"] == 350.0 and 700 * 1.07 < D.buy_cost("lox", 100, 2.0) / 100 < 700 * 1.25
        assert D.buy_cost("silicon", 1, 1.0) < 2500                         # no quote: the list price stands in
    finally:
        D.LIVE.clear()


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
    assert dv < 4.6 and dv == pytest.approx(astro.transfer(cat, "leo_freeflyer", "llo_depot", tick, tof).dv_total)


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


BELT = {"name": "nea-low", "node": "leo_freeflyer", "label": "sc-belt-1", "sector_band": "nea", "inclination_band": "low", "scans": 2,
        "gap_ticks": 8, "keep_avionics_t": 20.0, "keep_parts_t": 200.0}


def belt(w, tmp_path, stock=(300.0, 45.0), spec=BELT):
    c, led = trade(w, tmp_path, product=None)
    c.growth.best = lambda v: {"wait": "test"}
    c.cfg = dict(c.cfg, belt_scan=spec)
    w.inv["leo_freeflyer"] = {"structural_parts": stock[0], "avionics": stock[1]}
    return c, led


@pytest.mark.parametrize("kind", [None, "lose_receipts", "cut_after_send", "cut_before_send"])
@pytest.mark.parametrize("at", [1, 12])
def test_the_belt_scan_builds_one_scout_from_stock_and_stops_after_its_scans(w, tmp_path, kind, at):
    c, led = belt(w, tmp_path)
    cash = w.cash
    run(c, at)
    if kind:
        setattr(w, kind, 1)
    run(c, 120)
    st, scouts = led.get("belt_scan:nea-low"), [a for a in w.asm.values() if a["label"].startswith("sc-")]
    assert [a["label"] for a in scouts] == ["sc-belt-1"] and scouts[0]["site_autonomy_program_id"] in w.ssw
    assert w.cash == cash and w.inv["leo_freeflyer"]["avionics"] == pytest.approx(45.0 - 1.58)
    assert st["scans"] == 2 and 2 <= len(w.belt_scans) <= 3 and {x[1:] for x in w.belt_scans} == {("nea", "low")}
    assert set(st["found"]) == set(w.asteroids) - {"comet_234"}
    assert all(a["commodity_reserves_t"] == {"regolith": 2.5e6} for a in st["found"].values())
    assert not led.unresolved()


def test_the_scout_leaves_the_repair_stock_alone_and_can_be_switched_off(w, tmp_path):
    c, led = belt(w, tmp_path, stock=(300.0, 21.0))
    run(c, 40)
    assert w._find("sc-belt-1") is None and CFG["belt_scan"] == dict(BELT, inclination_band="any", scans=400)
    c.cfg = dict(c.cfg, belt_scan=None)
    w.inv["leo_freeflyer"]["avionics"] = 45.0
    run(c, 40)
    assert w._find("sc-belt-1") is None


def test_a_second_series_counts_for_itself_and_shares_the_scout(w, tmp_path):
    c, led = belt(w, tmp_path)
    c.cfg = dict(c.cfg, belt_scans_also=[dict(BELT, name="inner-belt", sector_band="inner_belt", inclination_band="any", scans=3)])
    run(c, 200)
    assert led.get("belt_scan:nea-low")["scans"] == 2 and led.get("belt_scan:inner-belt")["scans"] == 3
    assert [x[1:] for x in w.belt_scans].count(("inner_belt", "any")) == 3 and len(w.belt_scans) == 5 and sum(a["label"] == "sc-belt-1" for a in w.asm.values()) == 1
    assert [(x["name"], x["sector_band"], x["inclination_band"], x["scans"]) for x in CFG["belt_scans_also"]] == [("inner-belt-low", "inner_belt", "low", 24),
        ("inner-belt-high", "inner_belt", "high", 3), ("main-belt", "main_belt", "any", 300), ("outer-belt", "outer_belt", "any", 250), ("trojans", "trojans", "any", 3), ("nea-high", "nea", "high", 3),
        ("inner-belt", "inner_belt", "any", 400)]
    assert all(dict(x, name="", sector_band="", inclination_band="", scans=0) == dict(BELT, name="", sector_band="", inclination_band="", scans=0) for x in CFG["belt_scans_also"])


# every zone with a small number of scans, to see the end of each series
ZONES = [dict(x, scans=min(x["scans"], 24 if x["name"] == "inner-belt-low" else 3)) for x in CFG["belt_scans_also"] if x["name"] != "inner-belt"]


def test_the_full_survey_goes_on_beside_the_mines_and_stops_at_its_number(w, tmp_path):
    """The main, outer and inner belt in turn, one scan in 4 ticks, each up to its own number. What was scanned before the number was raised counts."""
    c, led = belt(w, tmp_path, spec=dict(BELT, scans=0))
    full = [dict(x, scans={"main-belt": 12, "outer-belt": 9, "inner-belt": 10}[x["name"]]) for x in CFG["belt_scans_also"] if x["name"] in ("main-belt", "outer-belt", "inner-belt")]
    c.cfg = dict(c.cfg, belt_scans_also=full)
    led.set("belt_scan:main-belt", {"built": True, "scans": 3, "tries": 0, "at": -999, "known": [], "found": {}})
    run(c, 400)
    zones, ticks = [x[1] for x in w.belt_scans], [x[0] for x in w.belt_scans]
    assert min(b - a for a, b in zip(ticks, ticks[1:])) >= 4 and zones.count("outer_belt") == 9 and zones.count("inner_belt") == 10
    assert zones.count("main_belt") == 9 and led.get("belt_scan:main-belt")["scans"] == 12


@pytest.mark.parametrize("busy,gap", [(False, 4), (True, 12)])
def test_all_zones_take_turns_and_never_two_scans_in_one_cycle(w, tmp_path, monkeypatch, busy, gap):
    c, led = belt(w, tmp_path, spec=dict(BELT, scans=400))
    c.cfg = dict(c.cfg, belt_scans_also=ZONES)
    monkeypatch.setattr(c, "_fuelling", lambda v: busy)
    run(c, 300)
    ticks, zones = [x[0] for x in w.belt_scans], [x[1:] for x in w.belt_scans]
    assert min(b - a for a, b in zip(ticks, ticks[1:])) >= gap and len({a["label"] for a in w.asm.values() if a["label"].startswith("sc-")}) == 1
    assert len(set(zones[:7])) == 7                                        # every zone is looked at before any zone is looked at twice
    assert all(zones.count(z) == 3 for z in (("main_belt", "any"), ("outer_belt", "any"), ("trojans", "any"), ("nea", "high"), ("inner_belt", "high")))
    assert zones.count(("nea", "low")) >= 5                                # and the first series goes on


def test_a_zone_that_refuses_is_dropped_and_the_others_go_on(w, tmp_path):
    c, led = belt(w, tmp_path, spec=dict(BELT, scans=6))
    c.cfg = dict(c.cfg, belt_scans_also=ZONES)
    real = w._apply
    w._apply = lambda a: w._r(False, "scan refused") if a["kind"] == "scan_belt_sector" and a["sector_band"] == "trojans" else real(a)
    run(c, 300)
    assert led.get("belt_scan:trojans")["scans"] == 0 and led.get("belt_scan:trojans")["tries"] == 2
    assert led.get("belt_scan:main-belt")["scans"] == 3 and led.get("belt_scan:nea-low")["scans"] == 6 and led.get("belt_scan:inner-belt-low")["scans"] >= 6


def test_while_a_ship_is_fuelled_scans_are_rare_but_go_on(w, tmp_path, monkeypatch):
    c, led = belt(w, tmp_path, spec=dict(BELT, scans=30))
    monkeypatch.setattr(c, "_fuelling", lambda v: True)
    run(c, 200)
    ticks = [x[0] for x in w.belt_scans]
    assert len(ticks) >= 4 and min(b - a for a, b in zip(ticks, ticks[1:])) >= 24


def test_a_refused_scan_is_tried_twice_and_a_lost_scout_is_not_replaced(w, tmp_path):
    c, led = belt(w, tmp_path, spec=dict(BELT, sector_band="nowhere"))
    real = w._apply
    w._apply = lambda a: w._r(False, "scan refused") if a["kind"] == "scan_belt_sector" else real(a)
    run(c, 90)
    assert sum("scan_belt_sector" in json.dumps(a) for a in w.keys.values()) == 2 and led.get("belt_scan:nea-low")["scans"] == 0
    w.asm = {k: a for k, a in w.asm.items() if a["label"] != "sc-belt-1"}
    run(c, 40)
    assert w._find("sc-belt-1") is None


def test_the_scout_bill_matches_the_catalogue():
    """Tonnes of parts, avionics and mass per module, from the published catalogue."""
    module = {"frame_orbital": (2.5, 0.75, 3.0), "sensor_suite": (0.5, 0.45, 0.8), "solar_array": (0.7, 0.12, 0.85), "battery_bank": (1.4, 0.18, 2.0), "radiator": (0.9, 0.08, 1.0)}
    s = D.STATIONS[D.SCOUT]
    parts, avionics, mass = map(sum, zip(*(module[k] for k in ["frame_orbital"] + s["modules"])))
    assert (parts, avionics, mass) == pytest.approx((s["bom"]["structural_parts"], s["bom"]["avionics"], s["mass"]))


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
LANDING = {"name": "moon-mine-1", "evidence": "test", "kits": [D.YARD], "from": "leo_freeflyer", "dest": "malapert_ridge", "orbit": "llo_depot", "land": True, "body": "moon",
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
    run(c, 4)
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
                                          mine={"grades": {"regolith": 0.9, "rare_earths": 0.02}, "dark_ticks": 28})])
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
    assert ground["avionics"] >= 13.5 - 1e-6 and ground["structural_parts"] >= 22.5 - 1e-6


def test_a_ship_that_never_arrives_is_given_up(w, tmp_path):
    c, led = landing(w, tmp_path)
    led.set("expeditions", [{"id": "f2", "name": "moon-mine-1", "rocket": "asm-gone", "label": "lift-gone", "kits": [], "since": 1, "tries": {}, "sent": w.tick}])
    seen = []
    c.expedition.log = lambda event, **k: seen.append(event)
    run(c, 90)
    assert led.get("expeditions")[0]["lost"] and seen.count("expedition_lost") == 1


# ---- the second attempt: a fresh ship first, then tankers that load at once
SECOND = {"name": "moon-mine-2", "evidence": "test", "kits": [D.MINE_KIT], "labels": {D.MINE_KIT: "mn-parts-s-1"}, "from": "leo_freeflyer", "dest": "malapert_ridge",
          "orbit": "llo_depot", "land": True, "body": "moon", "cargo": {"structural_parts": 3.0, "silicon": 3.0, "avionics": 4.5},
          "keep": {"avionics": 5.0, "silicon": 1.0}, "cap_usd": 4_000_000, "max_tankers": 5, "max_dv_km_s": 4.6,
          "mine": {"grades": {"regolith": 0.87, "rare_earths": 0.23}, "dark_ticks": 28}}


def second(w, tmp_path, monkeypatch, wear=0.0005, dodging=0.43):
    """The live depot: hydrogen vanishes there, tanks leak, and the server refuses a wrong mix. Real orbits, real windows."""
    from types import SimpleNamespace
    from company import depot
    from company.expedition import ExpeditionPlanner
    cat = json.loads((Path(__file__).parent / "fixtures/nodes.json").read_text())
    nodes = {n["id"]: n for n in cat["nodes"]}
    ridge = lambda v: {n: dict(nodes[n], **(v.nodes.get(n) or {})) for n in ("malapert_ridge", "shackleton_rim")}
    real, near = lambda v: SimpleNamespace(nodes=dict(nodes, **ridge(v)), tick=v.tick), depot.window_near
    monkeypatch.setattr(depot, "window_near", lambda v, spec, tofs: near(real(v), spec, tofs))
    c, led = landing(w, tmp_path)
    c.expedition.window = lambda v, *a, **k: ExpeditionPlanner.window(c.expedition, real(v), *a, **k)
    c.cfg = dict(c.cfg, expeditions=[SECOND], abandoned=["moon-mine-1"])
    w.inv["leo_freeflyer"] = {"structural_parts": 100.0, "avionics": 20.0}
    w.strict_mix, w.dodging, w.tank_leak = True, dodging, wear
    return c, led


def stow(w, c):
    """The factory kit of the first attempt still waits in orbit, before the next ship is bought."""
    best, c.growth.best = c.growth.best, lambda v: {"wait": "test"}     # a flight is started in the round that approves it: its own kit would be built first
    run(c, 3)
    c.growth.best = best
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
    for _ in range(72):
        run(c, 5)
        e = (led.get("expeditions") or [None])[0]
        off.append((bool(e) and not e.get("sent"), (yard.get("policy") or {}).get("recipe") == "fabricate_parts"))
        if e and e.get("done"):
            break
    assert (True, False) in off and off[-1][1] is True


def docked(w, tmp_path, monkeypatch, ahead=33, **grant):
    """A ship in orbit that needs hydrogen and silicon, with a window `ahead` ticks away."""
    c, led = second(w, tmp_path, monkeypatch)
    c.growth.best = lambda v: {"wait": "test"}
    stow(w, c)
    del c.growth.best
    w.asm["yard"] = dict(w._asm("yard", "yd-9a", "leo_freeflyer", "x"))
    w.asm["ship"] = dict(w._asm("ship", "lift-9", "leo_freeflyer", "x"), fuel_lox_t=164.0, fuel_lh2_t=16.0, health=0.72)
    w.inv["leo_freeflyer"].update(lox=60.0, structural_parts=700.0)
    v = c.look()
    led.set("expeditions", [{"id": "f9", "name": "moon-mine-2", "rocket": "ship", "label": "lift-9", "kits": ["mn-parts-s-1"], "since": v.tick, "tries": {},
                             "window": [3.96, v.tick + ahead, 120], "fuel_tick": v.tick, "reserve": {"lh2": 12.0, "lox": 1.0}, "short": {"lh2": 12.0}}])
    c.cfg = dict(c.cfg, approved_missions={"moon-mine-2": dict({"tankers": 3, "max_usd": 1_800_000, "share_supply": True}, **grant)})
    v = c.look()
    led.set("expeditions", [dict(led.get("expeditions")[0], fuel_tick=v.tick, window=[3.96, v.tick + ahead, 120])])
    vars(c.growth).pop("_supply")               # the real planner, not the stub of the export tests
    return c, led, v


def test_a_ships_last_tonnes_share_a_supply_flight_and_pay_their_part(w, tmp_path, monkeypatch):
    from company import approvals
    c, led, v = docked(w, tmp_path, monkeypatch)
    plan = c.growth._supply(v)
    assert plan["dest"] == "leo_freeflyer" and plan["cargo"]["lh2"] == pytest.approx(12.96) and plan["cargo"]["silicon"] >= 3.0
    part = plan["rider"]["usd"] / plan["cost"]
    assert part == pytest.approx((12.96 + 1.03 + plan["cargo"]["silicon"]) / sum(plan["cargo"].values()), abs=1e-3)
    assert approvals.mission(led, plan, c.cfg) == "moon-mine-2"
    approvals.spend(led, "moon-mine-2", plan)
    assert led.get("mission_spend")["moon-mine-2"] == {"ships": 0, "tankers": 1, "usd": plan["rider"]["usd"]}


def test_a_share_beyond_the_approval_is_never_flown(w, tmp_path, monkeypatch):
    for n, (ahead, grant) in enumerate([(33, {"unbooked_usd": 1_700_000}), (33, {"share_supply": False}), (33, {"tankers": 0}), (80, {}), (10, {})]):
        w2 = FakeWorld()
        c, led, v = docked(w2, tmp_path / str(n), monkeypatch, ahead, **grant)
        assert "rider" not in (c.growth._supply(v) or {}), (ahead, grant)


def test_a_waiting_ship_gets_what_a_spent_stage_has_left(w, tmp_path, monkeypatch):
    from company import depot
    c, led, v = docked(w, tmp_path, monkeypatch)
    w.asm["spent"] = dict(w._asm("spent", "lift-10", "leo_freeflyer", "x"), fuel_lox_t=8.1, fuel_lh2_t=1.3)
    v = c.look()
    gift = depot.leftover(v, led, "leo_freeflyer", v.asm("lift-10"))
    assert gift["kind"] == "transfer_propellant" and gift["to_assembly_id"] == "ship"
    assert gift["lox_tonnes"] == pytest.approx(8.1 * 0.9, abs=2e-3) and gift["lh2_tonnes"] == pytest.approx(1.3 * 0.9, abs=2e-3)
    assert depot.leftover(v, led, "leo_return", v.asm("lift-10")) == {}


def test_a_ship_that_wore_out_waiting_is_taken_apart(w, tmp_path, monkeypatch):
    c, led, v = docked(w, tmp_path, monkeypatch, ahead=300)
    c.growth.best = lambda v: {"wait": "test"}
    run(c, 6)
    cooler = next(p["id"] for p in c.look().site_sw.values() if p.get("name") == CARRIER)
    assert w.asm["ship"]["site_autonomy_program_id"] == cooler          # the program that keeps its tanks from venting
    w.asm["ship"]["health"] = 0.4
    run(c, 6)
    assert w.asm["ship"]["health"] == pytest.approx(0.65) and led.get("expeditions")[0]["repairs"] == 1
    led.set("expeditions", [dict(led.get("expeditions")[0], repairs=9)])        # no more repairs: then it is a danger to the stations
    w.asm["ship"]["health"] = 0.25
    run(c, 12)
    assert "ship" not in w.asm and led.get("expeditions")[0]["abandoned"] and "kit-left" in w.kits


def test_a_ship_that_waits_too_long_is_given_up(w, tmp_path, monkeypatch):
    c, led, v = docked(w, tmp_path, monkeypatch, ahead=300)
    c.growth.best = lambda v: {"wait": "test"}
    c.cfg = dict(c.cfg, expeditions=[dict(c.cfg["expeditions"][0], give_up_ticks=40)])
    run(c, 6)
    assert "ship" in w.asm
    w.advance(40); run(c, 8)
    assert "ship" not in w.asm and led.get("expeditions")[0]["abandoned"]


def test_a_ship_that_lands_in_the_dark_keeps_its_machines_packed_until_sunrise(w, tmp_path, monkeypatch):
    """Live at 135845: the factory was unpacked 14 ticks before sunrise with an empty battery, and froze."""
    c, led = second(w, tmp_path, monkeypatch)
    stow(w, c)
    ground = lambda: [a for a in w.asm.values() if a["node_id"] == "malapert_ridge"]
    for _ in range(700):
        w.sunrise = 10 ** 9
        run(c, 1)
        if any(k["node_id"] == "malapert_ridge" for k in w.kits.values()):
            break
    w.sunrise = w.tick + 40
    run(c, 35)
    assert any(k["node_id"] == "malapert_ridge" for k in w.kits.values())
    assert not any(str(a["label"]).startswith("mn-") for a in ground()) and any(D.is_rocket(a["label"]) for a in ground())      # the stage waits too
    run(c, 40)
    assert any(str(a["label"]).startswith("mn-") for a in ground()) and not any(D.is_rocket(a["label"]) for a in ground())
    assert led.get("expeditions")[0]["done"]


FOURTH = next(e for e in CFG["expeditions"] if e["name"] == "moon-mine-4")


def test_the_fourth_mission_has_its_approval_and_the_next_one_does_not(w, tmp_path):
    from company import evidence
    assert evidence.ready(FOURTH, {"solar_flux": 0.5}) == (True, "")
    assert CFG["approved_missions"]["moon-mine-4"] == {"ships": 1, "tankers": 5, "max_usd": 4_600_000, "kits": FOURTH["kits"]}
    ok, why = evidence.ready(dict(FOURTH, name="moon-mine-6"), {"solar_flux": 0.5})
    assert not ok and "guessed" in why and "rosier" not in why
    assert "moon-mine-6" not in CFG["approved_missions"]


@pytest.mark.parametrize("first,wear,kind", [(0, 0.0005, None), (27, 0.0005, "lose_receipts"), (55, 0.0022, None), (70, 0.0005, "cut_after_send")])
def test_the_fourth_mission_as_configured_lands_by_day_and_starts_a_mine(w, tmp_path, monkeypatch, first, wear, kind):
    """The mission from config.json with a real day at the site, whatever the hour when it begins, on top of the old wreck."""
    c, led = second(w, tmp_path, monkeypatch, wear)
    w.sunrise = w.tick + first
    c.review_growth = True          # as live: only the named approval lets the ship and its tankers fly
    c.cfg = dict(c.cfg, expeditions=[dict(FOURTH, evidence="test")], abandoned=[])
    w.inv["malapert_ridge"] = {"metals": 33.3, "structural_parts": 25.2, "avionics": 4.8, "silicon": 3.0}
    if kind:
        run(c, 60)
        setattr(w, kind, 2)
    e = None
    for _ in range(12):
        e = (led.get("expeditions") or [None])[0]
        if e and e.get("done"):
            break
        run(c, 60)
    assert e["done"] and not e.get("lost") and len(w.departures) == 1 and e["tankers"] <= 5
    assert led.get("mission_spend")["moon-mine-4"]["ships"] == 1 and led.get("mission_spend")["moon-mine-4"]["usd"] <= 4_600_000
    assert 0 <= (e["down"] - w.sunrise) % 82 <= 14          # daylight, with at least 40 ticks of it ahead
    run(c, 60)
    site = {a["label"] for a in w.asm.values() if a["node_id"] == "malapert_ridge"}
    assert "mn-parts-s-2" in site and {x.split("-")[1] for x in site} >= {"parts", "ore", "smelt"}


FIFTH = next(e for e in CFG["expeditions"] if e["name"] == "moon-mine-5")


@pytest.mark.parametrize("first,wear,kind", [(0, 0.0005, None), (27, 0.0022, "lose_receipts"), (55, 0.0005, "cut_after_send")])
def test_the_fifth_mission_starts_a_second_mine_and_leaves_the_first_alone(w, tmp_path, monkeypatch, first, wear, kind):
    """As live: the first mine still runs. Every machine gets its own label, so no order for one site reaches the other."""
    c, led = second(w, tmp_path, monkeypatch, wear)
    w.debris["shackleton_rim"] = 0.0
    w.sunrise = w.tick + first
    c.review_growth = True
    run(c, 3)
    ids = {b["name"]: n for n, b in w.bps.items()}
    first_mine = {"mn-parts-s-2": D.MINE_KIT, "mn-ore-s-1": "mn_miner_s_v3", "mn-smelt-s-1": "mn_refinery_s_v3", "mn-ore-f-1": "mn_miner_v3"}
    for n, (label, bp) in enumerate(first_mine.items()):
        w.asm[f"asm-m{n}"] = dict(w._asm(f"asm-m{n}", label, "malapert_ridge", ids[bp]), site_autonomy_program_id=next(
            i for i, p in w.ssw.items() if p["name"] == {"parts": "mine_parts_v4", "ore": "mine_ore_v4", "smelt": "mine_smelt_v4"}[label.split("-")[1]]))
    before = {a["label"]: a["site_autonomy_program_id"] for a in w.asm.values() if a["node_id"] == "malapert_ridge"}
    led.set("expeditions", [{"id": "f-old", "name": "moon-mine-4", "rocket": "x", "label": "x", "kits": [], "tries": {}, "done": True, "site": "malapert_ridge", "since": 0}])
    c.cfg = dict(c.cfg, expeditions=[dict(FOURTH, evidence="test"), dict(FIFTH, evidence="test")], abandoned=[])
    if kind:
        run(c, 60)
        setattr(w, kind, 2)
    for _ in range(12):
        e = next((e for e in led.get("expeditions") if e["name"] == "moon-mine-5"), None)
        if e and e.get("done"):
            break
        run(c, 60)
    assert e["done"] and not e.get("lost") and len(w.departures) == 1 and w.departures[0][1] == "shackleton_rim" and e["tankers"] <= 5
    assert 0 <= (e["down"] - w.sunrise) % 82 <= 15 and led.get("mission_spend")["moon-mine-5"]["usd"] <= 4_600_000
    for x, q in {"structural_parts": 60.0, "avionics": 10.0}.items():       # this world has no smelting: what the first machines would make
        w.inv["shackleton_rim"][x] = w.inv["shackleton_rim"].get(x, 0.0) + q
    run(c, 90)
    rim = [a for a in w.asm.values() if a["node_id"] == "shackleton_rim"]
    assert "mn-parts-s-901" in {a["label"] for a in rim} and {a["label"].split("-")[1] for a in rim} >= {"parts", "ore", "smelt"}
    assert all(a.get("site_autonomy_program_id") for a in rim)                        # nobody was left without a controller
    mines = [a["label"] for a in w.asm.values() if str(a["label"]).startswith("mn-")]
    assert len(mines) == len(set(mines))
    now = {a["label"]: a["site_autonomy_program_id"] for a in w.asm.values() if a["node_id"] == "malapert_ridge"}
    assert {k: now[k] for k in before} == before


def test_the_fifth_mission_has_its_approval_and_facts_of_its_own():
    from company import evidence
    assert evidence.ready(FIFTH, {"solar_flux": 0.5}) == (True, "") and not evidence.ready(dict(FIFTH, name="moon-mine-6"), {"solar_flux": 0.5})[0]
    assert not evidence.ready(dict(FIFTH, evidence="lunar-mine"), {"solar_flux": 0.5})[0]        # the ore at the other site was accepted for the other mission
    assert CFG["approved_missions"]["moon-mine-5"] == {"ships": 1, "tankers": 5, "max_usd": 4_600_000, "kits": FIFTH["kits"]}


def test_one_seed_factory_is_built_in_orbit_and_the_rate_is_asked_once(w, tmp_path):
    """The trial as configured: one unit from stock with its controller, no second one, then one request too large on purpose."""
    c, led = trade(w, tmp_path, product=None)
    c.growth.best = lambda v: {"wait": "test"}
    c.cfg = dict(c.cfg, experiment=CFG["experiment"], probe=CFG["probe"])
    w.inv["leo_freeflyer"] = {"structural_parts": 1700.0, "avionics": 72.0}
    sent, real = [], c.d.send
    c.d.send = lambda **k: (sent.append((k["key"], k["actions"])), real(**k))[1]
    run(c, 4)
    i, bank = "asm-bank", D.BANK
    w.asm[i] = w._asm(i, "sb-1", "leo_freeflyer", next(n for n, b in w.bps.items() if b["name"] == bank))
    run(c, 90)
    units = [a for a in w.asm.values() if a["label"] == "sd-1"]
    assert len(units) == 1 and units[0].get("unit_count", 1) == 1 and units[0]["site_autonomy_program_id"]
    assert led.get("experiment:seed-in-orbit")["phase"] == "done"
    keys = [k for k, _ in sent if k.startswith(("exp-", "probe-"))]
    assert [k for k in keys if "build" in k] == ["exp-seed-in-orbit-build-0"] and [k for k in keys if k.startswith("probe-")] == ["probe-fabricator-rate-0"] == keys[-1:]
