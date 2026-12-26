"""Thorium is dug only for the store: by drills with nothing else left, one of them first, and only where the site asks for it.
The mine is ast_m_0119 as it stood at tick 155,728, with every other ore gone.
    .venv/bin/python -m pytest tests/test_thorium.py -q
"""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT)]
import lint_vm  # noqa: E402
from company import bodies, mine as M  # noqa: E402

REAL = json.loads((ROOT / "tests/fixtures/ast-m-0119-dug-out.json").read_text())
CFG = json.loads((ROOT / "company/config.json").read_text())
SPEC = {e["name"]: e["mine"] for e in CFG["expeditions"] if e.get("mine")}
NODE = "site:ast_m_0119:0.0:0.0"
GRADES = bodies.grades(REAL["intel"], NODE)
GONE = ["metals", "pgms", "rare_earths", "regolith"]


def look(memory, world=REAL, late=True, **notes):
    """One look at the mine. notes: {label with _ for -: what that machine says}. Returns the orders and the memory."""
    w = copy.deepcopy(world)
    for a in w["assemblies"]:
        a["last_output_note"] = notes.get(a["label"].replace("-", "_"), a["last_output_note"])
    site = dict(SPEC["ast-mine-4"], node=NODE, grades=GRADES, dark_ticks=0)
    if not late:
        site.pop("late")
    view = dict(tick=w["tick"], in_contact=True, inventory=w["inventory"], assemblies=w["assemblies"], kits=[], refusals=[],
                programs=dict(w["programs"], mine_thor_v8="edge-thor"), light={"flux": 0.69, "change": None}, taken=[])
    batches, mem = M.plan(site, view, memory)
    return [a for acts, _ in batches for a in acts], mem


def bound(acts):
    return {a["assembly_id"] for a in acts if a["kind"] == "bind_site_autonomy" and a["program_id"] == "mine_thor_v8"}


def is_drill(a):
    return M._role(a["label"])[0] in M.DRILLS


DRILLS = [a for a in REAL["assemblies"] if is_drill(a)]
PROVED = {"gone": GONE, "alloy": True, "spent": True, "dug": {"thorium_isotopes": 1.1}}


class Plan(unittest.TestCase):
    def test_one_drill_of_one_unit_goes_first(self):
        acts, mem = look({"gone": GONE, "alloy": True})
        ids = bound(acts)
        self.assertEqual(len(ids), 1)
        a = next(a for a in DRILLS if (a["assembly_id"] or a["id"]) in ids)
        self.assertEqual(a["unit_count"], 1)
        self.assertIn({"kind": "set_policy", "assembly_id": next(iter(ids)), "enabled": True, "duty_cycle": 1.0, "extract_target": "thorium_isotopes"}, acts)
        self.assertNotIn("thorium_isotopes", mem["dug"])

    def test_the_same_drill_is_not_asked_twice_and_no_other_joins_it(self):
        ids = bound(look({"gone": GONE, "alloy": True})[0])
        w = copy.deepcopy(REAL)
        for a in w["assemblies"]:
            if (a["assembly_id"] or a["id"]) in ids:
                a["site_autonomy_program_id"], a["last_output_note"] = "edge-thor", "nominal"
        self.assertEqual(bound(look({"gone": GONE, "alloy": True}, w)[0]), set())

    def test_the_rest_follow_a_note_that_shows_tonnes(self):
        first = next(a["label"] for a in DRILLS if (a["assembly_id"] or a["id"]) in bound(look({"gone": GONE, "alloy": True})[0]))
        acts, mem = look({"gone": GONE, "alloy": True}, **{first.replace("-", "_"): "+1.31t thorium_isotopes"})
        self.assertEqual(mem["dug"]["thorium_isotopes"], 1.31)
        self.assertEqual(bound(acts), {a["assembly_id"] or a["id"] for a in DRILLS} - {mem["vent"]})       # one of them keeps the store from filling up

    def test_nothing_but_drills_is_touched(self):
        named = {a.get("assembly_id") for a in look(PROVED)[0]}
        self.assertFalse(named & {a["assembly_id"] or a["id"] for a in REAL["assemblies"] if not is_drill(a)})

    def test_without_the_entry_nothing_changes(self):
        self.assertEqual(bound(look(PROVED, late=False)[0]), set())
        self.assertEqual([n for n, m in SPEC.items() if m.get("late")], ["ast-mine-4"])

    def test_a_drill_with_ore_left_stays_on_it(self):
        w = copy.deepcopy(REAL)
        for a in w["assemblies"]:
            if M._role(a["label"])[0] == "pgm":
                a["last_output_note"] = "+9.1t pgms"
        acts, _ = look({"gone": ["metals", "rare_earths", "regolith"], "alloy": True, "dug": {"thorium_isotopes": 1.0}}, w)
        self.assertEqual(bound(acts), set())

    def test_the_service_reads_a_grade_when_only_thorium_is_left(self):
        self.assertEqual(GRADES["thorium_isotopes"], 0.89)
        self.assertGreater(GRADES["metals"], 0.0)       # without it the mine would not look at native ores at all


class Controller(unittest.TestCase):
    def test_lint_and_slots(self):
        self.assertEqual(lint_vm.lint_source(M.PROGRAMS["mine_thor_v8"], "step_site"), ([], []))
        self.assertIn("extract_target", M._POLICY["thor"])
        progs = {n: {"id": i} for n, i in REAL["programs"].items()}
        asm = [{"site_autonomy_program_id": a["site_autonomy_program_id"]} for a in REAL["assemblies"]]
        gone = {a["program_id"] for a in M.retire_actions(progs, asm)}
        self.assertEqual(len(gone), len(progs) + sum(n not in progs for n in M.PROGRAMS) - M.SLOTS)
        self.assertFalse(gone & {a["site_autonomy_program_id"] for a in asm})

    def step(self, program, **telem):
        space = {}
        exec(compile("clamp = lambda x, a, b: max(a, min(b, x))\n" + M.PROGRAMS[program], program, "exec"), space)
        t = dict(bus_temp_k=300.0, full_duty_draw_kw=60.0, battery_kwh=850.0, battery_cap_kwh=850.0, solar_gen_kw=200.0, ticks_to_lighting_change=None,
                 health=0.95, storage_cap_t=1.3e6, storage_used_t=8.0e5, inv_pgms=7.1e5, inv_thorium_isotopes=0.0)
        return space["step_site"](dict(t, **telem), {"u": 1.0})

    def test_it_digs_thorium_until_the_store_is_full(self):
        cmd = self.step("mine_thor_v8")
        self.assertEqual(cmd["extract_target"], "thorium_isotopes")
        self.assertGreater(cmd["duty_cycle"], 0.5)
        self.assertEqual(self.step("mine_thor_v8", storage_used_t=1.25e6)["duty_cycle"], 0.0)

    def test_it_rests_when_hot_or_dark(self):
        self.assertEqual(self.step("mine_thor_v8", bus_temp_k=370.0)["duty_cycle"], 0.0)
        self.assertEqual(self.step("mine_thor_v8", solar_gen_kw=0.0)["duty_cycle"], 0.0)

    def test_the_platinum_controller_is_as_it_was(self):
        self.assertEqual(self.step("mine_pgm_v7")["extract_target"], "pgms")


if __name__ == "__main__":
    unittest.main()
