"""Machines without work sleep and bake out their stacks: the program, who has no work, and one machine before the others.

Readings are those of ast_m_0119 at ticks 159,473 to 161,175. That bakeout with purge clears an idle stack is what the server's text says; it has
not been seen, so the trial is tested for both answers.
"""
import copy
import json
import random

import pytest

from company import idle_care as C, mine as P
from company.dispatcher import Result
from company.ledger import Ledger
from company.planners import View
from tools import lint_vm, mine as M
from tests.test_thorium import GRADES, NODE, REAL, SPEC

HERE = P.Path(P.__file__).parent.parent
FAR = "site:ast_m_0155:0.0:0.0"
CFG = {"run": 1, "sites": ["ast_m_0119", "ast_m_0155"], "jobs": ["stack", "drill"], "first": "mn-smelt-s-5"}
IDLE = {"bus_temp_k": 301.0, "battery_kwh": 2550.0, "battery_cap_kwh": 2550.0, "solar_gen_kw": 300.0, "ticks_to_lighting_change": -1.0, "health": 0.8, "storage_cap_t": 1.6e6, "storage_used_t": 1.1e6,
        "loop_a_kpa": 240.0, "loop_b_kpa": 240.0, "full_duty_draw_kw": 190.0, "stack_fouling": 0.0}
CARE = ("bakeout_kw", "purge_valve_open")


def care(count=None):
    return M.load(P.CARE_SRC, "care", count)["step_site"]


def told(mem=None, step=None, **readings):
    mem = {"l": -1.0} if mem is None else mem                # the second tick in constant light: the first cannot tell it from dusk
    return (step or care())(dict(IDLE, **readings), mem)


def bakes(cmd):
    return cmd["bakeout_kw"] > 0 and cmd["purge_valve_open"]


# ------------------------------------------------------------ the program
def test_a_fouled_idle_stack_is_baked_and_purged_with_the_loops_open_and_nothing_else_starts():
    cmd = told(stack_fouling=0.55)
    assert bakes(cmd) and 0 < cmd["bakeout_kw"] <= 50 and cmd["coolant_loop"] == 3
    assert cmd["duty_cycle"] == 0.0 and cmd["drill_rpm"] == 0.0 and not {"recipe", "extract_target", "vent"} & set(cmd)


@pytest.mark.parametrize("why, readings", [("clean", dict(stack_fouling=0.0)), ("nearly clean", dict(stack_fouling=0.04)), ("low battery", dict(stack_fouling=1.1, battery_kwh=1400.0)),
                                           ("no battery reading", dict(stack_fouling=1.1, battery_kwh=None)), ("hot", dict(stack_fouling=1.1, bus_temp_k=331.0)), ("cold", dict(stack_fouling=1.1, bus_temp_k=240.0)),
                                           ("dark", dict(stack_fouling=1.1, solar_gen_kw=0.0)), ("latched", dict(stack_fouling=1.1, sel_latched=True))])
def test_no_bakeout_when(why, readings):
    cmd = told(**readings)
    assert not bakes(cmd) and cmd["bakeout_kw"] == 0.0 and cmd["duty_cycle"] == 0.0


def test_it_stops_before_dusk():
    mem = {}
    seen = [bakes(told(mem, stack_fouling=1.4, ticks_to_lighting_change=float(k))) for k in range(14, 0, -1)]
    assert seen == [True] * 6 + [False] * 8                  # the last 8 ticks of sun fill the battery


def test_it_finishes_what_it_began_and_begins_again_only_on_a_real_deposit():
    mem, step = {"l": -1.0}, care()
    assert [bakes(told(mem, step, stack_fouling=f)) for f in (0.55, 0.3, 0.04, 0.02, 0.005, 0.04, 0.55)] == [True, True, True, True, False, False, True]


def test_more_heat_if_the_first_does_nothing_and_none_if_that_does_nothing_either():
    mem, step = {"l": -1.0}, care()
    kw = [told(mem, step, stack_fouling=0.55)["bakeout_kw"] for _ in range(60)]
    assert kw[:5] == [20.0] * 5 and set(kw[5:30]) == {40.0} and set(kw[30:]) == {0.0}
    assert told(mem, step, stack_fouling=1.1)["bakeout_kw"] == 20.0          # another deposit: it tries again


@pytest.mark.parametrize("role", ["smelt", "refine", "rare"])
def test_asleep_it_does_what_the_old_program_does_asleep(role):
    """That state is the one whose wear was measured. The leaking loop above all: a bank whose program lacked that reflex wore ever faster."""
    rng, old, a, b, new = random.Random(role), M.load(P.PROGRAMS[f"mine_{role}_v4"], role)["step_site"], {}, {}, care()
    for t in range(600):
        x = dict(IDLE, bus_temp_k=rng.uniform(222, 394), battery_kwh=rng.uniform(0, 2550), solar_gen_kw=rng.choice((0.0, 300.0)), health=rng.uniform(0.3, 1.0), loop_a_kpa=rng.uniform(100, 250),
                 loop_b_kpa=rng.uniform(100, 250), edac_seu_count=rng.choice((0, 3)), solar_dust_coat=rng.choice((0.0, 0.1)), repair_parts_needed_t=1.0, inv_structural_parts=rng.uniform(0, 2),
                 sel_latched=rng.random() < 0.05, orbital_debris_t=1.0, collision_risk_pct=rng.choice((0.0, 2.0)), inv_regolith=0.9e6, inv_rare_earths=0.9e6 * (role == "rare"),
                 inv_metals=0.9e6, inv_silicon=0.9e6, inv_refined_rare=0.9e6)      # so full of everything that the old one rests in daylight too
        was, now = old(dict(x), a), new(dict(x), b)
        assert was["duty_cycle"] == 0.0
        drop = {"recipe", "extract_target", "vent", *CARE, "drill_rpm"}
        assert {k: q for k, q in was.items() if k not in drop} == {k: q for k, q in now.items() if k not in drop}


def test_it_fits_the_flight_computer():
    assert lint_vm.lint_source(P.CARE_SRC, "step_site") == ([], [])
    ops, rng, mem, most = [0], random.Random(1), {}, 0
    step = care(ops)
    for _ in range(500):
        ops[0] = 0
        told(mem, step, stack_fouling=rng.choice((0.0, 0.55, 1.4)), bus_temp_k=rng.uniform(222, 394), solar_dust_coat=0.1, edac_seu_count=2, health=rng.uniform(0.3, 1))
        most = max(most, ops[0])
    assert 0 < most < 1200                                   # half of the 2,400 a tick
    assert len(json.dumps(mem)) < 1000


def test_forty_kilowatts_do_not_overheat_a_machine_at_rest():
    mem, step, temp = {"l": -1.0}, care(), 301.0
    bp = P.BLUEPRINTS["mn_refinery_v3"]
    top = 0.0
    for _ in range(40):
        cmd = told(mem, step, stack_fouling=1.4, bus_temp_k=temp)
        temp = M.soak(temp, 3.5 + cmd["bakeout_kw"], bp["mass_t"], 80.0 * (cmd["coolant_loop"] > 0), 300.0, 300.0)
        top = max(top, temp)
    assert top < C.HOT_K


# ------------------------------------------------------------ who has no work, and who wakes them
NONE_LEFT = {c: 0.0 for c in ("metals", "pgms", "rare_earths", "regolith", "thorium_isotopes")}
GONE = sorted(NONE_LEFT)


def plan(care=True, left=NONE_LEFT, gone=GONE, spent=True, on=None, lent=(), **stock):
    """One look of the real planner at the real mine. `on`: the program every drill and stack runs, or None for its own."""
    w = copy.deepcopy(REAL)
    programs = {n: f"id-{n}" for n in (*P.PROGRAMS, P.CARE)}
    for a in w["assemblies"]:
        role = P._role(a["label"])
        if role:
            late = role[0] in P.DRILLS and "thorium_isotopes" in (SPEC["ast-mine-4"].get("late") or ())
            a["site_autonomy_program_id"] = programs[on if on and role[0] in (*P.DRILLS, "smelt", "refine") else P.program_for("thor" if late else role[0])]
            a["last_output_note"] = "nominal"
    view = dict(tick=161_200, in_contact=True, inventory=dict({"structural_parts": 12.0, "pgms": 1e5}, **stock), assemblies=w["assemblies"], kits=[], refusals=[], programs=programs, light={"flux": 0.69, "change": None},
                taken=[], left=left, **({"care": True} if care else {}))
    site = dict(SPEC["ast-mine-4"], node=NODE, grades=GRADES, dark_ticks=0, lent=list(lent))
    batches, mem = P.plan(site, view, {"gone": list(gone), "spent": spent, "alloy": True, "dug": {"thorium_isotopes": 1.1}})
    acts = [a for b, _ in batches for a in b]
    return {a["assembly_id"]: a["program_id"] for a in acts if a["kind"] == "bind_site_autonomy"}, mem, acts


JOBLESS = sorted(a["assembly_id"] for a in REAL["assemblies"] if P._role(a["label"]) and P._role(a["label"])[0] in (*P.DRILLS, "smelt", "refine") and float(a.get("health") or 1) > 0.05)


def test_a_dug_out_mine_lets_its_drills_and_stacks_sleep():
    acts, mem, _ = plan(on=P.CARE)
    assert mem["no_work"] == JOBLESS and len(JOBLESS) > 5 and not set(acts) & set(JOBLESS)


@pytest.mark.parametrize("why, look", [("ore was found again", dict(left=dict(NONE_LEFT, thorium_isotopes=5000.0))), ("the survey does not know", dict(left={})),
                                       ("one ore is not named", dict(left={c: 0.0 for c in NONE_LEFT if c != "pgms"})), ("the notes still show ore", dict(gone=["metals", "regolith"])),
                                       ("the mine is starting", dict(spent=False, gone=["regolith", "silicon"], left=dict(NONE_LEFT, metals=6e5)))])
def test_a_drill_with_ore_keeps_working_and_a_sleeping_one_wakes(why, look):
    drills = {a["assembly_id"] for a in REAL["assemblies"] if P._role(a["label"]) and P._role(a["label"])[0] in P.DRILLS} & set(JOBLESS)
    acts, mem, _ = plan(on=P.CARE, **look)
    assert not drills & set(mem.get("no_work") or ())
    assert drills <= set(acts) and P.CARE not in acts.values()


def test_a_stack_wakes_when_its_input_is_there_and_the_drills_sleep_on():
    acts, mem, _ = plan(on=P.CARE, rare_earths=400.0)
    stacks = {a["assembly_id"] for a in REAL["assemblies"] if P._role(a["label"]) and P._role(a["label"])[0] in ("smelt", "refine")} & set(JOBLESS)
    assert stacks and set(acts) & set(JOBLESS) == stacks and not stacks & set(mem["no_work"])


def test_the_drill_that_keeps_the_store_from_filling_up_stays_on_its_own_program():
    acts, mem, _ = plan(on=P.CARE, pgms=7e5)
    assert mem["vent"] in JOBLESS and mem["vent"] not in mem["no_work"] and acts[mem["vent"]] == "mine_vent_v12"
    assert set(JOBLESS) - set(mem["no_work"]) == {mem["vent"]}


def test_switched_off_the_planner_is_unchanged_and_gives_everybody_the_own_program_back():
    acts, mem, everything = plan(care=False)
    assert "no_work" not in mem and not set(acts) & set(JOBLESS) and P.CARE not in json.dumps(everything)
    acts, mem, _ = plan(care=False, on=P.CARE)
    assert set(JOBLESS) <= set(acts) and P.CARE not in acts.values() and "no_work" not in mem


STACKS = {a["assembly_id"] for a in REAL["assemblies"] if P._role(a["label"]) and P._role(a["label"])[0] in ("smelt", "refine")} & set(JOBLESS)


def test_metals_in_the_ground_keep_the_drills_awake_but_not_the_stacks():
    """ast_c_0038 and ast_c_0081 at tick 175,441: 187,557 and 165,271 t of metals left, regolith and rare earths gone, four fouled groups of stacks."""
    acts, mem, _ = plan(on=P.CARE, left=dict(NONE_LEFT, metals=165_271.0), gone=["rare_earths", "regolith"])
    assert STACKS and set(mem["no_work"]) == STACKS and not STACKS & set(acts)
    assert set(JOBLESS) - STACKS <= set(acts) and P.CARE not in acts.values()


@pytest.mark.parametrize("left", [dict(NONE_LEFT, rare_earths=400.0), dict(NONE_LEFT, regolith=400.0), {"metals": 0.0, "regolith": 0.0}])
def test_a_stack_stays_awake_while_its_ore_is_in_the_ground_or_unknown(left):
    acts, mem, _ = plan(on=P.CARE, left=left)
    assert not STACKS & set(mem["no_work"]) and STACKS <= set(acts)


def test_a_machine_a_trial_has_borrowed_is_not_put_to_sleep():
    one = next(a for a in REAL["assemblies"] if a["assembly_id"] in STACKS)
    acts, mem, _ = plan(lent=[one["label"]])
    assert one["assembly_id"] not in mem["no_work"] and one["assembly_id"] not in acts and STACKS - {one["assembly_id"]} <= set(mem["no_work"])


def test_the_switch_is_on_for_the_stacks_of_two_mines_and_the_mine_setup_never_uploads_the_program():
    cfg = json.loads((HERE / "company/config.json").read_text())
    assert cfg["idle_care"] == {"run": 1, "sites": ["ast_c_0038", "ast_c_0081"], "jobs": ["stack"], "first": "mn-smelt-s-11"}
    assert P.CARE not in P.PROGRAMS and not any(a.get("name") == P.CARE for a in P.setup_actions((), ()))


# ------------------------------------------------------------ one first, then the others
class World:
    """Machines as read at tick 161,175, run by the real program, and a server that carries an order out on the next tick."""

    def __init__(self, tmp_path):
        self.path, self.tick, self.late, self.orders, self.logged = tmp_path / "ledger.db", 161_200, [], {}, []
        self.cfg, self.works, self.refuse, self.contact, self.wait, self.wear, self.heat, self.drain, self.crash = {"idle_care": dict(CFG)}, True, False, True, False, 0.0, 0.0, 0.0, False
        self.asm, self.step_of, self.mem = [], care(), {}
        add = lambda node, label, units, health, foul=0.0, rpm=0.0, program=None: self.asm.append(dict(
            assembly_id=f"{node[9:15]}-{label}", label=label, node_id=node, health=health, unit_count=units, battery_kwh=2550.0 * units, site_autonomy_program_id="id-" + (program or P.program_for(P._role(label)[0])),
            site_autonomy_mem={"c": 2550.0}, policy={"duty_cycle": 0.6 if rpm else 0.0}, hardware={"bus_temp_k": 350.0 if rpm else 301.0, "stack_fouling": foul, "drill_rpm": rpm}))
        for k, (units, health, foul) in enumerate([(106, 0.348, 1.4), (200, 0.877, 0.55), (200, 0.541, 1.1), (200, 0.779, 0.55), (200, 0.9, 0.0), (200, 0.9, 0.0)]):
            add(NODE, f"mn-refine-f-{k + 1}", units, health, foul)
        for k in range(3):
            add(NODE, f"mn-parts-f-{k + 1}", 200, 0.95)
            add(NODE, f"mn-metal-f-{k + 1}", 200 if k else 1, 0.7, rpm=30.0, program="mine_thor_v8")
            add(FAR, f"mn-parts-f-{k + 11}", 200, 0.95)
        add(FAR, "mn-smelt-f-19", 200, 0.88, 0.55)
        add(FAR, "mn-ore-f-12", 200, 0.86, rpm=48.0)
        self.names = [*P.PROGRAMS, "mine_smelt_v3", "mine_vent_v9", "mine_vent_v10"] + [f"other_{k}" for k in range(40)]
        self.names = self.names[:P.SLOTS]                    # all places taken, as read
        self.start()

    def start(self):
        self.ledger = Ledger(self.path)
        self.care = C.IdleCare(self.ledger, self, lambda event, **q: self.logged.append((self.tick, event, q)))

    def jobless(self, a):
        return P._role(a["label"])[0] in (*P.DRILLS, "smelt", "refine")

    def send(self, *, key, planner, actions, reason, tick):
        if self.crash:
            raise KeyboardInterrupt
        assert len(actions) <= C.PER_LOOK
        if key not in self.orders:
            self.orders[key] = (tick, actions)
            if not self.refuse:
                self.late.append((tick + 1, actions))
        return Result("failed" if self.refuse else "done", [{"ok": not self.refuse, "summary": "no" if self.refuse else "ok"}])

    def _act(self, q):
        if q["kind"] == "delete_site_autonomy":
            self.names.remove(q["program_id"][3:])
        elif q["kind"] == "upload_site_autonomy":
            assert len(self.names) < P.SLOTS and q["source"] == P.CARE_SRC
            self.names.append(q["name"])
        else:
            a = next(a for a in self.asm if a["assembly_id"] == q["assembly_id"])
            to = q["program_id"].removeprefix("id-")
            assert to in self.names
            a["site_autonomy_program_id"] = "id-" + to

    def run(self, ticks, look=2):
        for _ in range(ticks):
            self.tick += 1
            for when, actions in [x for x in self.late if x[0] <= self.tick]:
                self.late.remove((when, actions))
                for q in actions:
                    self._act(q)
            for a in self.asm:
                h, own = a["hardware"], a["site_autonomy_program_id"] == "id-" + P.CARE
                if own:
                    cmd = self.step_of(dict(IDLE, bus_temp_k=h["bus_temp_k"], health=a["health"], stack_fouling=h["stack_fouling"]), self.mem.setdefault(a["assembly_id"], {"l": -1.0}))
                    h.update(drill_rpm=cmd["drill_rpm"], bus_temp_k=301.0 + self.heat)
                    a["policy"]["duty_cycle"] = cmd["duty_cycle"]
                    if bakes(cmd) and self.works:
                        h["stack_fouling"] = max(0.0, h["stack_fouling"] - 0.1)
                    a["battery_kwh"] *= 1.0 - self.drain
                a["health"] -= 0.83e-5 + 20e-5 * h["stack_fouling"] + (10e-5 if h["drill_rpm"] else 0.0) + (self.wear if own else 0.0)
            if self.tick % look == 0:
                self.look()
        return self

    def look(self):
        for n in (NODE, FAR):
            self.ledger.set(f"mine:{n}:memory", {"no_work": [a["assembly_id"] for a in self.asm if a["node_id"] == n and self.jobless(a)]})
        snap = {"tick": self.tick, "assemblies": copy.deepcopy(self.asm), "site_autonomy_programs": {f"id-{n}": {"name": n} for n in self.names},
                "node_links": {n: {"tier": "high_gain_pass" if self.contact else "none"} for n in (NODE, FAR)}}
        self.care.step(View(snap, {}, {}, {}, self.cfg), self.wait)

    def cared(self):
        return sorted(a["label"] for a in self.asm if a["site_autonomy_program_id"] == "id-" + P.CARE)

    def at(self, label):
        return next(a for a in self.asm if a["label"] == label)

    @property
    def state(self):
        return self.ledger.get(C.KEY)


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def test_switch_off_means_no_order_and_no_note_at_all(world):
    world.cfg = {}
    world.run(200)
    assert world.orders == {} and world.logged == [] and world.state is None


def test_nothing_is_uploaded_while_no_stack_is_fouled(world):
    for a in world.asm:
        a["hardware"]["stack_fouling"] = 0.0
    world.cfg["idle_care"]["jobs"] = ["stack"]
    assert world.run(60).orders == {} and P.CARE not in world.names


def test_one_old_version_makes_room_and_one_machine_goes_first(world):
    world.run(12)
    acts = [a for _, x in world.orders.values() for a in x]
    assert [a["kind"] for a in acts] == ["delete_site_autonomy", "upload_site_autonomy", "bind_site_autonomy"]
    assert acts[0]["program_id"] == "id-mine_smelt_v3" and len(world.names) == P.SLOTS
    assert world.cared() == ["mn-refine-f-1"]                # mn-smelt-s-5 is clean by now: the fouled one worth least


def test_the_named_machine_is_taken_when_it_is_fouled(world):
    world.cfg["idle_care"]["first"] = "mn-refine-f-3"
    assert world.run(12).cared() == ["mn-refine-f-3"]


def test_no_place_without_a_program_that_nothing_runs(world):
    world.names = [n if n not in ("mine_smelt_v3", "mine_vent_v9", "mine_vent_v10") else f"x_{n}" for n in world.names]
    world.run(60)
    assert world.orders == {} and world.state["phase"] == "stopped" and "no place" in world.state["why"][0]


def test_the_others_follow_only_after_it_passed_and_the_drills_after_the_stacks(world):
    seen, steps = [], []
    for _ in range(320):
        world.run(1)
        if world.cared() != (steps[-1] if steps else []):
            steps.append(world.cared())
        seen += [q["job"] for t, e, q in world.logged if q["step"] == "passed" and q["job"] not in seen]
        if len(world.cared()) > 1:
            assert "stack" in seen
        if any(world.at(l)["label"].split("-")[1] in ("metal", "ore") for l in world.cared()) and "drill" not in seen:
            assert sum(l.split("-")[1] in ("metal", "ore") for l in world.cared()) == 1
    assert seen == ["stack", "drill"] and world.state["phase"] == "trial" and len(steps[0]) == 1
    fouled = {"mn-refine-f-1", "mn-refine-f-2", "mn-refine-f-3", "mn-refine-f-4", "mn-smelt-f-19"}
    assert set(world.cared()) == fouled | {"mn-metal-f-1", "mn-metal-f-2", "mn-metal-f-3", "mn-ore-f-12"}       # clean sleepers and factories stay as they are
    assert all(not C._sick(a, j) for a in world.asm for j in C.JOBS)


def test_with_stacks_only_one_small_machine_goes_first_and_no_drill_ever_follows(world):
    world.cfg["idle_care"].update(jobs=["stack"], first="mn-smelt-s-11")
    world.asm.append(dict(copy.deepcopy(world.at("mn-smelt-f-19")), label="mn-smelt-s-11", assembly_id="small", unit_count=1, battery_kwh=2550.0))
    assert world.run(12).cared() == ["mn-smelt-s-11"]
    world.run(300)
    assert world.state["passed"] == ["stack"] and world.state["phase"] == "trial"
    assert set(world.cared()) == {"mn-smelt-s-11", "mn-refine-f-1", "mn-refine-f-2", "mn-refine-f-3", "mn-refine-f-4", "mn-smelt-f-19"}


def test_a_first_machine_that_does_not_get_cleaner_goes_back_and_nothing_follows(world):
    world.works = False
    before = {a["assembly_id"]: a["site_autonomy_program_id"] for a in world.asm}
    world.run(150)
    assert world.state["phase"] == "stopped" and "did not fall" in world.state["why"][0]
    assert {a["assembly_id"]: a["site_autonomy_program_id"] for a in world.asm} == before
    binds = [a for _, x in world.orders.values() for a in x if a["kind"] == "bind_site_autonomy"]
    assert len(binds) == 2 and len({a["assembly_id"] for a in binds}) == 1
    n = len(world.orders)
    world.run(100)
    assert len(world.orders) == n
    world.cfg["idle_care"]["run"], world.works = 2, True
    assert world.run(12).cared() == ["mn-refine-f-1"]


@pytest.mark.parametrize("fault, size, why", [("wear", 2e-5, "times as fast"), ("heat", 60.0, "hotter"), ("drain", 0.1, "battery")])
def test_a_first_machine_that_is_harmed_goes_back(world, fault, size, why):
    setattr(world, fault, size)
    world.run(150)
    assert world.state["phase"] == "stopped" and why in world.state["why"][0] and world.cared() == []


@pytest.mark.parametrize("fault, size, why", [("wear", 2e-5, "wear faster"), ("heat", 60.0, "hotter"), ("drain", 0.1, "battery")])
def test_harm_after_the_trial_takes_every_machine_back(world, fault, size, why):
    while len(world.cared()) < 5:
        world.run(2)
    setattr(world, fault, size)
    world.run(120)
    assert world.state["phase"] == "stopped" and why in world.state["why"][0] and world.cared() == []


def test_a_repair_is_not_taken_for_a_cleaning(world):
    """All nine stacks that were seen to get clean had been repaired."""
    world.works = False
    world.run(10)
    first = world.cared()[0]
    world.at(first).update(health=0.999)
    world.at(first)["hardware"]["stack_fouling"] = 0.0
    world.run(8)
    assert any(q["step"] == "again" and "repaired" in q["why"] for _, _, q in world.logged) and world.state["passed"] == [] and first not in world.cared()


def test_nothing_new_is_bound_while_a_ship_is_fuelled_or_the_site_is_out_of_contact(world):
    world.wait = True
    assert world.run(40).orders == {}
    world.wait, world.contact = False, False
    world.run(40)
    assert not [a for _, x in world.orders.values() for a in x if a["kind"] == "bind_site_autonomy"]


def test_a_refused_program_is_tried_three_times_and_then_left(world):
    world.refuse = True
    world.run(100)
    assert len(world.orders) == C.TRIES and world.state["phase"] == "stopped"


def test_after_a_crash_the_same_order_goes_out_once(world):
    world.run(3)                                             # the program is there, the first machine is due
    world.crash = True
    with pytest.raises(KeyboardInterrupt):
        world.run(10)
    world.crash = False
    world.start()
    world.run(12)
    binds = [a for _, x in world.orders.values() for a in x if a["kind"] == "bind_site_autonomy"]
    assert len(binds) == 1 and len(world.cared()) == 1
