"""The free export questions: each put once, one at a time, nothing at a crowded or foreign place, and a restart changes none of it."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from company import export as X  # noqa: E402
from company.dispatcher import Dispatcher  # noqa: E402
from company.ledger import Ledger  # noqa: E402
from company.trials import LABEL  # noqa: E402

FULL = json.loads((ROOT / "company/config.json").read_text())["export"]
SPEC = {k: x for k, x in FULL.items() if k != "quote"}
SITE = "site:ast_m_0119:0.0:0.0"
REFUSAL = "no direct ballistic mass-driver corridor from 'site:ast_m_0119:0.0:0.0' (ast_m_0119) to '{}'"


class World:
    """The real ledger and dispatcher before a server that answers a batch once. `say(action)` gives (ok, summary), or None for a lost receipt."""

    def __init__(self, path, spec=SPEC, say=lambda a: (True, "fine")):
        self.path, self.say, self.cfg, self.tick = path, say, {"export": spec}, 100
        self.ran, self.receipts, self.logged = {}, [], []
        self.assemblies = [{"assembly_id": "asm-1", "label": LABEL, "node_id": SITE, "battery_kwh": 2020.0}]
        self.inv = {SITE: {"pgms": 700000.0}}
        self.nodes = {p: {"id": p, "collision_risk_pct": 0.5} for p in X.PLACES}
        self.blueprints, self.contact, self.flight_sw = {}, True, {X.REENTRY: {}}
        self.start()

    def start(self):
        self.ledger = Ledger(self.path)
        log = lambda event, **k: self.logged.append((event, k))
        clock = iter(range(10 ** 9))
        self.d = Dispatcher(self, self.ledger, log, wait_s=2.0, sleep=lambda s: None, clock=lambda: next(clock))
        self.export = X.Export(self.ledger, self.d, log)

    # the server
    def latest_seq(self):
        return len(self.receipts)

    def receipts_after(self, mark):
        return self.receipts[max(mark, 0):]

    class Rejected(RuntimeError):
        pass

    def submit(self, actions, key):
        if key in self.ran:
            return {"deduplicated": True}
        self.ran[key] = actions
        for a in actions:
            r = self.say(a)
            if r is not None:
                self.receipts.append({"ok": r[0], "summary": r[1], "tick": self.tick})
        return {"queued": len(actions)}

    # the view
    def asm(self, label):
        return next((a for a in self.assemblies if a["label"] == label), None)

    def stock(self, node, com):
        return self.inv.get(node, {}).get(com, 0.0)

    def in_contact(self, node):
        return self.contact

    def run(self, ticks, each=lambda: None):
        for _ in range(ticks):
            each()
            self.d.reconcile(self.tick, 20)
            self.export.step(self)
            self.tick += 1
        return self

    def acts(self, kind):
        return [a for acts in self.ran.values() for a in acts if a["kind"] == kind]

    def answers(self):
        return self.ledger.get("export")["answers"]


@pytest.fixture
def world(tmp_path):
    return lambda **k: World(tmp_path / "ledger.db", **k)


def test_off_without_a_setting(world):
    w = world(spec=None).run(50)
    assert not w.ran and w.ledger.get("export") is None


def test_every_question_once_one_order_at_a_time_and_across_restarts(world):
    w = world()
    for _ in range(40):
        before = len(w.ran)
        w.run(1)
        assert len(w.ran) - before <= 1
        w.start()
    shots = w.acts("fire_mass_driver")
    assert [a["destination_node"] for a in shots] == SPEC["shots"] and all(a["cargo"] == {"pgms": 0.01} for a in shots)
    assert [a["name"] for a in w.acts("design_parametric_vehicle")] == [d["name"] for d in X.DESIGNS] and len(X.DESIGNS) == 4
    assert all(len(acts) == 1 for acts in w.ran.values()) and len(w.ran) == len(SPEC["shots"]) + 4
    assert not w.ledger.reserved()


def test_a_refusal_is_an_answer_and_is_logged_in_full(world):
    w = world(say=lambda a: (False, REFUSAL.format(a["destination_node"])) if a["kind"] == "fire_mass_driver" else (True, "dry=42.5t")).run(30)
    assert len(w.acts("fire_mass_driver")) == len(SPEC["shots"])
    said = [k for e, k in w.logged if e == "export" and k["question"] == "shot:eml4_shipyard"]
    assert [(k["state"], k["answer"]) for k in said] == [("failed", [REFUSAL.format("eml4_shipyard")])]
    assert w.ledger.get("export")["flying"] == {}


def test_a_lost_receipt_never_leads_to_a_second_shot(world):
    w = world(say=lambda a: None if a.get("destination_node") == SPEC["shots"][0] else (True, "fine"))
    w.run(1)
    assert len(w.ran) == 1 and "shot:" + SPEC["shots"][0] not in w.answers()
    w.assemblies[0]["battery_kwh"] = 0.0                    # the shot itself may have emptied it: the open question is still settled first
    w.run(3)
    w.assemblies[0]["battery_kwh"] = 2020.0
    w.start()
    w.run(60)
    assert [a["destination_node"] for a in w.acts("fire_mass_driver")] == SPEC["shots"]


def test_no_shot_at_a_crowded_an_unread_or_an_unlisted_place(world):
    w = world(spec=dict(SPEC, shots=["leo_return", "earth_cape_canaveral", "site:ast_s_0034:0.0:0.0", "eml4_shipyard", "eml2_halo", "llo_depot"], designs=False))
    w.nodes["eml4_shipyard"]["collision_risk_pct"], w.nodes["eml2_halo"]["collision_risk_pct"] = 3.1, None
    w.run(20)
    assert [a["destination_node"] for a in w.acts("fire_mass_driver")] == ["llo_depot"]
    assert {k for k, x in w.answers().items() if x["state"] == "skipped"} == {f"shot:{p}" for p in ("leo_return", "earth_cape_canaveral", "site:ast_s_0034:0.0:0.0", "eml4_shipyard", "eml2_halo")}
    assert not {"leo_return", "leo_freeflyer", "leo_equatorial", "sso_polar"} & set(X.PLACES)


@pytest.mark.parametrize("spoil", [lambda w: w.assemblies.clear(), lambda w: w.assemblies[0].update(battery_kwh=599.0), lambda w: w.assemblies[0].update(node_id="site:ast_s_0034:0.0:0.0"),
                                   lambda w: w.inv.clear(), lambda w: setattr(w, "contact", False)])
def test_without_a_ready_driver_nothing_is_fired_and_the_designs_still_get_asked(world, spoil):
    w = world()
    spoil(w)
    w.run(X.WAIT_TICKS)
    assert not w.ran
    w.run((X.WAIT_TICKS + 1) * len(SPEC["shots"]))
    assert not w.acts("fire_mass_driver") and len(w.acts("design_parametric_vehicle")) == 4


def test_an_arrival_is_reported_once(world):
    w = world(spec=dict(SPEC, shots=["eml4_shipyard"], designs=False)).run(300)
    w.inv["eml4_shipyard"] = {"pgms": 0.01}
    w.run(60)
    seen = [k for e, k in w.logged if e == "export" and k["question"] == "arrival:eml4_shipyard"]
    assert len(seen) == 1 and seen[0]["state"] == "done"


def test_a_pod_that_never_comes_is_reported_overdue(world):
    w = world(spec=dict(SPEC, shots=["eml4_shipyard"], designs=False)).run(X.WATCH_TICKS + 50)
    assert [k["state"] for e, k in w.logged if e == "export" and k["question"].startswith("arrival")] == ["overdue"]


def test_ten_kilograms_fit_the_charge_asked_for():
    assert 0.5 * 10 * 16000 ** 2 / 3.6e6 / 0.62 < X.KWH and X.SHOT == {"pgms": 0.01}


def test_the_service_asks_them():
    text = (ROOT / "company/service.py").read_text()
    assert "self.export = Export(ledger, self.d, log)" in text and "self.export.step(v)" in text
    assert set(SPEC["shots"]) <= set(X.PLACES) and SPEC["body"] == "ast_m_0119"


# ------------------------------------------------------------------ the ship with dry tanks
QUOTE = {k: x for k, x in FULL.items() if k == "body" or k == "quote"}
DRY = {k: 0.0 for k in X.TANKS}


def yard(w, builds=lambda name: True, tanks=DRY):
    """A server that registers, and builds what `builds` allows; flights are refused for want of fuel."""
    def say(a):
        if a["kind"] == "design_parametric_vehicle":
            w.blueprints[a["name"]] = {}
        if a["kind"] == "build_assembly":
            if not builds(a["blueprint_id"]):
                return False, "requires an orbital shipyard"
            w.assemblies.append(dict({"assembly_id": "asm-9", "label": a["label"], "node_id": a["node_id"]}, **tanks))
        if a["kind"] == "launch_transit":
            return False, "insufficient propellant: need 12.0t"
        return True, "fine"
    w.say = say
    w.inv[SITE].update(structural_parts=17779.0, avionics=27104.0)
    w.blueprints[X.BIG] = {}
    return w


def test_the_ship_comes_last_and_is_asked_once_per_place(world):
    w = yard(world(spec=FULL))
    w.blueprints.clear()
    for _ in range(60):
        w.run(1)
        w.start()
    kinds = [acts[0]["kind"] for acts in w.ran.values()]
    assert kinds == ["fire_mass_driver"] * 7 + ["design_parametric_vehicle"] * 4 + ["build_assembly", "bind_flight_software"] + ["launch_transit"] * 2
    assert [a["destination_node"] for a in w.acts("launch_transit")] == FULL["quote"]["to"] and all(a["cargo"] == {"pgms": 1.0} for a in w.acts("launch_transit"))
    assert w.answers()["quote:leo_return"]["text"] == ["insufficient propellant: need 12.0t"]
    assert not {"refuel_assembly", "transfer_propellant", "spot_trade", "buy_depot_fuel"} & set(kinds) and not w.ledger.reserved()


def test_the_small_ship_only_when_the_big_one_is_refused(world):
    w = yard(world(spec=QUOTE), builds=lambda name: name != X.BIG).run(40)
    assert [a["blueprint_id"] for a in w.acts("build_assembly")] == [X.BIG, X.SMALL["name"]] and len(w.acts("launch_transit")) == 2
    assert X.SMALL["cargo_capacity_t"] <= 80.0             # above that the server allows a vacuum shipyard only


def test_no_flight_when_nothing_could_be_built(world):
    w = yard(world(spec=QUOTE), builds=lambda name: False).run(400)
    assert len(w.acts("build_assembly")) == 2 and not w.acts("launch_transit") and not w.acts("bind_flight_software")


@pytest.mark.parametrize("tanks", [dict(DRY, fuel_lox_t=0.01), dict(DRY, fuel_rp1_t=None), {}])
def test_a_ship_whose_tanks_are_not_surely_dry_gets_no_order(world, tanks):
    w = yard(world(spec=QUOTE), tanks=tanks).run(400)
    assert not w.acts("launch_transit") and {w.answers()[f"quote:{p}"]["state"] for p in QUOTE["quote"]["to"]} == {"skipped"}


def test_parts_the_mine_keeps_are_not_used(world):
    w = yard(world(spec=QUOTE))
    w.inv[SITE]["structural_parts"] = 2299.0
    w.run(400)
    assert not w.acts("build_assembly")


def test_a_lost_build_receipt_never_builds_twice(world):
    w = yard(world(spec=QUOTE))
    real = w.say
    w.say = lambda a: None if real(a) and a["kind"] == "build_assembly" else real(a)
    w.run(400)
    assert len([a for a in w.assemblies if a["label"] == X.SHIP]) <= 1
