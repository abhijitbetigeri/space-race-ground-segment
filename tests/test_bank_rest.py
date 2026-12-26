"""One bank is tried on the resting controller, the others follow only after it passed, and all go back if anything is wrong."""
import copy
import json

import pytest

from company import bank_rest as B, mine as P
from company.dispatcher import Result
from company.ledger import Ledger
from company.planners import View
from tools import mine as M

FIRST, SECOND, THIRD = "site:ast_m_0119:0.0:0.0", "site:ast_s_0026:0.0:0.0", "site:ast_s_0034:0.0:0.0"
CFG = {"run": 1, "trial": "ast_m_0119", "then": ["ast_s_0026"]}


class World:
    """Machines that behave as read at tick 158019, and a server that carries an order out on the next tick."""

    def __init__(self, tmp_path, sizes=((FIRST, 234), (SECOND, 98), (THIRD, 300))):
        self.path, self.tick, self.late, self.orders, self.logged = tmp_path / "ledger.db", 158_100, [], {}, []
        self.fault, self.refuse, self.crash, self.contact, self.wait = {}, False, False, True, False
        self.asm = [dict(assembly_id=f"{n[5:15]}-{k}", label=f"mn-bank-f-{j * 1000 + k}", node_id=n, health=0.95 + 1e-6 * k, unit_count=200, battery_kwh=510_000.0, blueprint_id="bp-bank",
                         site_autonomy_program_id="id-mine_bank_v4", site_autonomy_mem={"t": 311.0, "c": 2550.0, "u": 1.0}) for j, (n, size) in enumerate(sizes) for k in range(size)]
        self.stock = {n: {"pgms": 700_000.0, "structural_parts": 15_000.0} for n, _ in sizes}
        self.start()

    def start(self):
        """A new process: nothing is left but the ledger's file."""
        self.ledger = Ledger(self.path)
        self.rest = B.BankRest(self.ledger, self, lambda event, **q: self.logged.append((self.tick, event, q)))

    def room(self, node):
        return 32.0 + sum(24.0 * a["unit_count"] for a in self.asm if a["node_id"] == node)

    def send(self, *, key, planner, actions, reason, tick):
        if self.crash:
            raise KeyboardInterrupt
        assert len(actions) <= 100 and {a["kind"] for a in actions} == {"bind_site_autonomy"}
        if key not in self.orders:
            self.orders[key] = (tick, actions)
            if not self.refuse:
                self.late.append((tick + 1, actions))
        return Result("failed" if self.refuse else "done", [{"ok": not self.refuse, "summary": "no such program" if self.refuse else "bound"}])

    def run(self, ticks, look=3):
        for _ in range(ticks):
            self.tick += 1
            for when, actions in [x for x in self.late if x[0] <= self.tick]:
                self.late.remove((when, actions))
                for a in self.asm:
                    for q in actions:
                        if q["assembly_id"] == a["assembly_id"]:
                            a["site_autonomy_program_id"] = "id-" + q["program_id"]
            for a in self.asm:
                rests = a["site_autonomy_program_id"] == "id-mine_bank_v12"
                a["health"] -= 5.5e-5 * (0.15 if rests else 0.25) + (self.fault.get("wear", 0.0) if rests else 0.0)
                a["battery_kwh"] = max(0.0, a["battery_kwh"] - (self.fault.get("drain", 0.0) if rests else 0.0))
                a["site_autonomy_mem"] = {"t": 311.0 - (self.fault.get("cooler", 16.0) if rests else 0.0), "c": 2550.0, "u": 0.0 if rests else 1.0,
                                          **({"cap": self.room(a["node_id"]) - self.fault.get("room", 0.0)} if rests else {})}
            if self.fault.get("lose"):
                self.stock[FIRST]["pgms"] -= self.fault["lose"]
            if self.tick % look == 0:
                self.look()
        return self

    def look(self):
        snap = {"tick": self.tick, "assemblies": copy.deepcopy(self.asm), "inventories": copy.deepcopy(self.stock), "blueprints": [{"id": "bp-bank", "name": "mn_bank_v3"}],
                "site_autonomy_programs": {f"id-{n}": {"name": n} for n in P.PROGRAMS}, "node_links": {n: {"tier": "high_gain_pass" if self.contact else "none"} for n in self.stock}}
        self.rest.step(View(snap, {}, {}, {}, {"bank_rest": CFG}), self.wait)

    def resting(self, node=None):
        return [a for a in self.asm if a["site_autonomy_program_id"] == "id-mine_bank_v12" and node in (None, a["node_id"])]

    @property
    def state(self):
        return self.ledger.get(B.KEY)


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def test_one_bank_is_tried_beside_a_like_one_and_both_are_read_four_times(world):
    world.run(30)
    st = world.state
    assert [a["assembly_id"] for a in world.resting()] == [st["trial"]] and st["control"] != st["trial"] and st["phase"] == "trial"
    world.run(8)
    rows = world.state["samples"]
    assert [min(B.MARKS + (0,), key=lambda m: abs(m - r["after"])) for r in rows] == [0, 5, 15, 30]
    for r in rows:
        assert {"bank_k", "control_k", "health", "control_health", "charge", "control_charge", "stock_t", "limit_counted"} <= set(r)
    assert rows[-1]["control_k"] - rows[-1]["bank_k"] == 16 and rows[-1]["limit_told"] == rows[-1]["limit_counted"] == world.room(FIRST) and rows[-1]["bad"] == []
    assert 0 < rows[-1]["lost"] < rows[-1]["lost_control"]
    assert [q["step"] for _, e, q in world.logged if e == "bank_rest"][:2] == ["before", "bound"] and any(q["step"] == "passed" for _, _, q in world.logged)
    assert world.ledger.db.execute("SELECT COUNT(*) FROM notes WHERE planner='bank-rest'").fetchone()[0] >= 6


def test_then_a_hundred_a_look_one_site_after_another_and_a_control_stays_until_the_end(world):
    order, most = [], 0
    for _ in range(140):
        before = len(world.resting())
        world.run(3)
        most = max(most, len(world.resting()) - before)
        for n in (FIRST, SECOND, THIRD):
            if world.resting(n) and n not in order:
                order.append(n)
                done = [m for m in order[:-1]]
                assert all(len(world.resting(m)) == sum(a["node_id"] == m for a in world.asm) for m in done)      # the one before is complete
    assert order == [FIRST, SECOND, THIRD] and most <= 100
    assert len(world.resting()) == len(world.asm) and world.state["phase"] == "roll"
    batches = [len(a) for _, a in world.orders.values()]
    assert batches[:5] == [1, 100, 100, 32, 1] and max(batches) == 100


def test_a_bank_built_later_follows(world):
    world.run(420)
    world.asm.append(dict(world.asm[0], assembly_id="new", label="mn-bank-f-9999", site_autonomy_program_id="id-mine_bank_v4"))
    world.run(12)
    assert world.asm[-1]["site_autonomy_program_id"] == "id-mine_bank_v12"


FAULTS = [("cooler", 7.0, "K cooler"), ("wear", 2e-5, "wears faster"), ("drain", 20_000.0, "battery"), ("room", 4800.0, "store limit"), ("lose", 600.0, "stock")]


@pytest.mark.parametrize("what, size, why", FAULTS)
def test_the_trial_stops_on_each_fault_and_the_old_controller_returns(world, what, size, why):
    world.fault[what] = size
    world.run(70)
    assert world.state["phase"] == "stopped" and why in world.state["why"][0]
    assert world.resting() == [] and max(len(a) for _, a in world.orders.values()) == 1
    n = len(world.orders)
    world.run(60)
    assert len(world.orders) == n


@pytest.mark.parametrize("what, size, why", [f for f in FAULTS if f[0] != "lose"])
def test_a_fault_during_the_rollout_takes_every_bank_back(world, what, size, why):
    world.run(60)
    assert len(world.resting()) > 100
    world.fault[what] = size if what != "wear" else 1e-4
    world.run(90)
    assert world.state["phase"] == "stopped" and why in world.state["why"][0] and world.resting() == []


def test_a_single_odd_reading_does_not_stop_it(world):
    world.run(60)
    world.fault["room"] = 4800.0
    world.run(3)
    world.fault.clear()
    world.run(30)
    assert world.state["phase"] == "roll"


def test_the_swing_of_a_resting_machine_is_evened_out(world):
    """At ast_m_0119 machines at rest read 289 and 302 K in turn, beside banks at 311 K."""
    for k in range(20):
        world.fault["cooler"] = (22.0, 6.0)[k % 2]
        world.run(3)
    assert world.state["phase"] == "roll" and world.state["gaps"][:2] in ([22.0, 6.0], [6.0, 22.0])


def test_what_cannot_be_read_does_not_pass():
    good = {"beside": True, "charge": 1.0, "charge_before": 1.0, "limit_told": 5000.0, "limit_counted": 5000.0, "stock_t": 9.0, "stock_before": 9.0, "stock_may_fall": 0.01,
            "lost": 1e-4, "lost_control": 2e-4, "cooler_k": 12.0}
    assert B.judge(good, 30) == []
    for k, x in (("charge", None), ("limit_told", None), ("cooler_k", None), ("lost_control", 0.0)):
        assert len(B.judge(dict(good, **{k: x}), 30)) == 1


def test_a_refused_order_ends_it(world):
    world.refuse = True
    world.run(60)
    assert world.state["phase"] == "stopped" and "did not bind" in world.state["why"][0] and world.resting() == []


def test_a_refusal_in_the_rollout_takes_back_what_was_bound(world):
    world.run(39)
    world.refuse = True
    world.run(15)
    world.refuse = False
    world.run(40)
    assert world.state["phase"] == "stopped" and world.resting() == []


def test_a_new_process_at_every_look_changes_nothing(tmp_path):
    for d in ("a", "b"):
        (tmp_path / d).mkdir()
    a, b = World(tmp_path / "a"), World(tmp_path / "b")
    for _ in range(130):
        a.run(3)
        b.start()
        b.run(3)
    assert a.state == b.state and a.orders == b.orders and len(a.resting()) == len(a.asm)


def test_a_new_process_in_the_middle_of_taking_it_back_goes_on(world):
    world.run(60)
    world.fault["room"] = 4800.0
    while world.state["phase"] != "undo":
        world.run(1)
    for _ in range(20):
        world.start()
        world.run(3)
    assert world.state["phase"] == "stopped" and world.resting() == []


def test_a_crash_between_ledger_and_server_sends_the_same_order_once(world):
    world.crash = True
    with pytest.raises(KeyboardInterrupt):
        world.run(3)
    key, ids = world.state["pending"]["key"], world.state["pending"]["ids"]
    world.crash = False
    world.start()
    world.tick += 50                                         # it was away for a while
    world.run(6)
    assert list(world.orders) == [key] and [a["assembly_id"] for a in world.resting()] == ids


def test_late_looks_still_give_the_reading(world):
    world.run(6)
    world.tick += 100
    world.run(6)
    assert world.state["phase"] == "roll" and world.state["samples"][-1]["after"] > 90


def test_without_contact_nothing_is_ordered(world):
    world.contact = False
    world.run(30)
    assert not world.orders


def test_it_waits_while_a_ship_is_fuelled_but_still_takes_banks_back(world):
    world.wait = True
    world.run(12)
    assert not world.orders
    world.wait = False
    world.run(45)
    world.wait = True
    world.run(6)
    n = len(world.resting())
    world.run(30)
    assert 100 < n == len(world.resting()) < len(world.asm)
    world.fault["room"] = 4800.0
    world.run(40)
    assert world.state["phase"] == "stopped" and world.resting() == []


def test_a_scrapped_control_gives_another_pair_and_never_more_than_one_at_rest(world):
    world.run(12)
    first = world.state["control"]
    world.asm = [a for a in world.asm if a["assembly_id"] != first]
    for _ in range(20):
        world.run(1)
        assert len(world.resting()) <= 1
    assert world.state["control"] != first and world.state["phase"] == "trial"
    world.run(60)
    assert world.state["phase"] == "roll"


def test_a_repair_of_either_is_not_read_as_wear(world):
    world.run(12)
    for who in ("trial", "control"):
        next(a for a in world.asm if a["assembly_id"] == world.state[who])["health"] += 0.04
        world.run(3)
    world.run(30)
    assert world.state["phase"] == "roll" and world.state["samples"][-1]["lost"] < world.state["samples"][-1]["lost_control"]


def test_off_without_configuration_and_a_higher_run_starts_again(world, monkeypatch):
    world.fault["cooler"] = 1.0
    world.run(70)
    world.fault.clear()
    monkeypatch.setitem(CFG, "run", 2)
    world.run(12)
    assert world.state["run"] == 2 and len(world.resting()) == 1
    snap = View({"tick": 5}, {}, {}, {}, {})
    world.rest.step(snap)


# ------------------------------------------------------------ what it means for the site
def bank_site():
    b = {k: P.BLUEPRINTS["mn_bank_v3"]["modules"].count(k) for k in P.BLUEPRINTS["mn_bank_v3"]["modules"]}
    return M.Blueprint("bank", **b)


def program(name):
    return M.load(P.PROGRAMS[name], name)["step_site"]


def test_a_resting_bank_keeps_its_room_for_the_site():
    """The simulator's store and the planner's count do not ask what a bank does, and the bank itself tells the site's limit back."""
    site = M.Site("rock", lambda t: 1.0, 313.5, {})
    caps = {}
    for name in (B.OLD, B.NEW):
        cx = M.Complex(site, {}, [(bank_site(), "bank", 200)], cargo={"metals": 4000.0})
        cx.prog["bank"] = program(name)
        for _ in range(40):
            cx.step()
        caps[name] = (cx.cap(), round(cx.inv["metals"], 6))
        if name == B.NEW:
            assert cx.asms[0].mem["cap"] == caps[name][0]
    assert caps[B.OLD] == caps[B.NEW] == (pytest.approx(P.BLUEPRINTS["mn_bank_v3"]["store"] * 200 + 32), 4000.0)


def test_the_live_site_counts_the_store_of_resting_machines():
    """ast_s_0034 at tick 158019: its valve told a limit of 857,118 t. Machines at rest hold 335,078 t of that, so rest takes no room away."""
    rest = {"mn_seed_v3": 1, "mn_miner_s_v3": 1, "mn_factory_s_v3": 1, "mn_refinery_s_v3": 1, "mn_factory_v3": 4114, "mn_refinery_v3": 1326}
    work = {"mn_miner_s_v3": 1, "mn_miner_v3": 3300, "mn_bank_v3": 12948}
    room = [sum(P.BLUEPRINTS[b]["store"] * n for b, n in g.items()) for g in (rest, work)]
    assert room[0] == 335_078.0 and 32.0 + sum(room) == 857_118.0


def test_a_worn_resting_bank_repairs_itself_as_the_old_one_does_and_the_planner_still_orders_repairs():
    x = {"bus_temp_k": 300.0, "full_duty_draw_kw": 3.5, "battery_kwh": 2550.0, "battery_cap_kwh": 2550.0, "solar_gen_kw": 300.0, "ticks_to_lighting_change": None, "health": 0.55,
         "storage_cap_t": 4832.0, "storage_used_t": 100.0, "inv_structural_parts": 50.0, "repair_parts_needed_t": 1.0}
    old, new = program(B.OLD)(dict(x), {}), program(B.NEW)(dict(x), {})
    assert old["repair_kw"] == new["repair_kw"] == 12.0 and old["auto_repair"] is new["auto_repair"] is True and new["duty_cycle"] == 0.0
    acts = {}
    for name in (B.OLD, B.NEW):
        machines = [{"assembly_id": "b", "label": "mn-bank-f-1", "unit_count": 9, "health": 0.7, "battery_kwh": 22950.0, "blueprint": "mn_bank_v3", "site_autonomy_program_id": name}]
        view = {"light": {"flux": 1.0}, "tick": 50, "inventory": {"structural_parts": 500.0, "avionics": 50.0}, "programs": {}, "kits": [], "assemblies": machines}
        acts[name] = [a for b, _ in P.plan({"node": "site", "dark_ticks": 28, "grades": {"regolith": 0.9, "rare_earths": 0.2}}, view)[0] for a in b]
    assert acts[B.OLD] == acts[B.NEW] and {"kind": "repair_assembly", "assembly_id": "b"} in acts[B.NEW]


def test_the_planner_leaves_a_bank_on_either_controller_alone_and_gives_a_stray_one_the_old():
    line = lambda n, p: {"assembly_id": n, "label": f"mn-bank-f-{n}", "unit_count": 9, "health": 1.0, "battery_kwh": 22950.0, "blueprint": "mn_bank_v3", "site_autonomy_program_id": p}
    view = {"light": {"flux": 1.0}, "tick": 50, "inventory": {}, "programs": {n: f"id-{n}" for n in P.PROGRAMS}, "kits": [],
            "assemblies": [line(1, "id-mine_bank_v4"), line(2, "id-mine_bank_v12"), line(3, None)]}
    acts = [a for b, _ in P.plan({"node": "site", "dark_ticks": 28, "grades": {"regolith": 0.9, "rare_earths": 0.2}}, view)[0] for a in b]
    assert [(a["assembly_id"], a["program_id"]) for a in acts if a["kind"] == "bind_site_autonomy"] == [(3, "mine_bank_v4")]


def test_the_live_configuration_asks_for_it():
    cfg = json.load(open(P.Path(P.__file__).parent / "config.json"))
    assert cfg["bank_rest"] == CFG
