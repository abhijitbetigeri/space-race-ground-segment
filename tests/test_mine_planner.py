"""The service-side mine planner against the simulator. Run:
    .venv/bin/python -m pytest tests/test_mine_planner.py -q
"""
import copy
import json
import random
import sys
import unittest
from unittest.mock import patch
from collections import Counter
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT)]
import lint_vm  # noqa: E402
import mine as M  # noqa: E402
from company import mine as P  # noqa: E402

SHORT = {"extractor": "E", "processor": "P", "fabricator": "F", "solar_array": "S", "radiator": "R", "battery_bank": "B", "cargo_bay": "C"}
BPS = {n: M.rig(n, **{SHORT[k]: c for k, c in Counter(b["modules"]).items()}) for n, b in P.BLUEPRINTS.items()}
GOAL = 200e6
ALONE = [{"kits": [P.FACTORY_KIT], "cargo": {"avionics": 15.8, "silicon": 4.5}}]


def dark(site):
    """Ticks of the longest night."""
    return max((n for t in range(82) for n in [next((k for k in range(83) if site.light(t + k) > 0), 82)]), default=0)


class Server:
    """The part of the game server the planner talks to, on top of the simulator."""

    unit_cap = 10_000
    designs = list(P.BLUEPRINTS)
    calm = {}

    def __init__(self, site, law="sum", ships=6, every=80, scrap=True, manifest=P.SHIPS, **physics):
        self.cx = M.Complex(site, {}, bank=BPS["mn_bank_v3"], law=law, cash=0.0, **physics)
        self.kits, self.refusals, self.asked, self.over = [], [], 0, 0
        self.ships, self.every, self.scrap = [manifest[i] for i in range(ships)], every, scrap
        self.duplicates = self.made = self.hulls = 0

    def arrive(self, i):
        if i % self.every == 0 and i // self.every < len(self.ships):
            s = self.ships[i // self.every]
            self.cx.land([], s["cargo"], False)
            self.hulls += self.scrap
            for k in s["kits"]:
                self.kits.append({"kit_id": f"kit-{i}", "label": k["label"], "blueprint": k["blueprint"]})
            self.unload()

    def unload(self):
        """The service takes a hull apart once its machines are out."""
        if self.hulls and not self.kits:
            self.cx.wrecks, self.cx.landed, self.hulls = self.cx.wrecks + self.hulls, self.cx.tick, 0
            self.cx.scrap()

    def view(self):
        out = []
        for a in self.cx.asms:
            out.append({"assembly_id": a.aid, "label": a.label, "unit_count": a.units, "health": a.health, "battery_kwh": a.batt * a.units,
                        "policy": {"enabled": True}, "blueprint": a.bp.name,
                        "last_output_note": "regolith reserves depleted" if a.task == "ore" and not self.cx.site.f("regolith") else "nominal",
                        "site_autonomy_program_id": "edge-" + a.task + self.calm.get(a.task, "") if a.bound else None, "in_transit": False})
        lit = lambda t: self.cx.site.light(t) > 0
        now = self.cx.tick
        change = next((n for n in range(1, 83) if lit(now + n) != lit(now)), None)
        view = {"light": {"flux": self.cx.site.light(now), "change": change}, "tick": now, "in_contact": True, "inventory": dict(self.cx.inv), "assemblies": out,
                "kits": copy.deepcopy(self.kits), "programs": {n: "edge-" + n.split("_")[1] + n[-4:] * n.endswith("_v14") for n in P.PROGRAMS}, "refusals": self.refusals, "designs": self.designs}
        self.refusals = []
        return json.loads(json.dumps(view))

    def find(self, ref):
        return next(a for a in self.cx.asms if ref in (a.label, a.aid))

    def apply(self, acts):
        for a in acts:
            self.asked += 1
            try:
                self.one(a)
            except (ValueError, StopIteration) as exc:
                self.refusals.append(str(exc))
                self.over += "short of" in str(exc) or "wants" in str(exc)

    def one(self, a):
        k = a["kind"]
        if k == "deploy_kit":
            kit = next(x for x in self.kits if x["kit_id"] == a["kit_id"])
            self.kits.remove(kit)
            self.new(BPS[kit["blueprint"]], a["label"], 1)
            self.unload()
        elif k == "build_assembly":
            assert a["use_local_fabrication"] and a["node_id"] == "site"
            before = len(self.cx.asms)
            self.cx.build(BPS[a["blueprint_id"]], "new", 1)
            assert len(self.cx.asms) == before + 1
            self.cx.asms.pop()
            self.new(BPS[a["blueprint_id"]], a["label"], 1)
        elif k == "expand_facility":
            t = self.find(a["assembly_id"])
            assert a["use_local_fabrication"]
            if t.units + a["add_units"] > self.unit_cap:
                raise ValueError(f"expanding '{t.aid}' from {t.units} -> {t.units + a['add_units']} exceeds max unit_count ({self.unit_cap}) for blueprint")
            others, self.cx.asms = self.cx.asms, [t] + [x for x in self.cx.asms if x is not t]
            self.cx.build(t.bp, t.task, a["add_units"])
            self.cx.asms = others
        elif k == "bind_site_autonomy":
            t = self.find(a["assembly_id"])
            task = a["program_id"].split("_")[1]
            if a["program_id"] != P.program_for(task):
                assert a["program_id"] == P.program_for(task, True)
                self.calm = dict(self.calm, **{task: "_v14"})
                self.cx.prog[task] = M.program(task, ROOT / "flight_sw" / "miner_v14.py")
            assert (task == "vent" or t.task in ("vent", "dump") or P._KIND.get(task) == P._KIND.get(t.task))
            t.task, t.bound = task, True
        elif k == "set_policy":
            self.find(a["assembly_id"])
        elif k == "repair_assembly":
            t = self.find(a["assembly_id"])
            if t.batt * t.units < M.REPAIR_KWH and self.cx.site.light(self.cx.tick) <= 0:
                raise ValueError("off-Earth robotic repair requires 15.0 kWh power")
            self.cx.take("structural_parts", 0.1 * t.bp.bom["structural_parts"] * t.units, "repaired")
            t.health = min(1.0, t.health + 0.25)
        else:
            raise AssertionError(k)

    def new(self, bp, label, units):
        self.duplicates += any(x.label == label for x in self.cx.asms)
        a = M.Assembly(bp, P._role(label)[0], units, batt=0.0, label=label, bound=False)
        self.made += 1
        a.aid = f"asm-{self.made}"
        self.cx.asms.append(a)


def play(site, told=None, ticks=900, goal=GOAL, skip=0.0, lose=0.0, forget=0.0, stale=0.0, cycle=1, seed=1, hook=None, plan_site=None, **kw):
    """Returns (ticks to goal or None, server, memory)."""
    rng, srv, mem, old = random.Random(seed), Server(site, **kw), {}, None
    where = dict({"node": "site", "grades": told or site.grades, "dark_ticks": dark(site)}, **(plan_site or {}))
    for i in range(ticks):
        srv.arrive(i)
        if hook:
            hook(i, srv)
        if i % cycle == 0 and rng.random() >= skip:
            view = srv.view()
            shown = old if old and rng.random() < stale else view
            old = view
            batches, new = P.plan(where, shown, mem)
            assert len(batches) <= 3
            for acts, reason in batches:
                assert acts and len(acts) <= 256 and reason
                if rng.random() >= lose:                    # the batch never arrived, or it did and we never heard
                    srv.apply(acts)
                    if rng.random() < lose:
                        srv.refusals = []
            mem = {} if rng.random() < forget else json.loads(json.dumps(new))
        srv.cx.step()
        if srv.cx.value() >= goal:
            return i + 1, srv, mem
    return None, srv, mem


@lru_cache(None)
def reference(grade="medium", ships=6, model="linear", goal=GOAL, scrap=True, alone=False):
    """The simulator's own planner on the same ships. It knows the true grade law and acts every tick."""
    site = M.make_site("ridge", grade, model)
    lib = M.search(site)[1]
    kit = BPS["mn_factory_s_v3"]
    cargo = [([(kit, "parts", 1)] if s["kits"] else [], s["cargo"]) for s in (ALONE if alone else P.SHIPS[:ships])]
    return M.run(site, lib, cargo, target=goal, cash=0.0, limit=2500, scrap=scrap)[0]


class Growth(unittest.TestCase):
    def test_one_ship_to_the_target(self):
        site = M.make_site("ridge", "medium")
        t, srv, _ = play(site, goal=2e9, ticks=1200)
        ref = reference(goal=2e9)
        self.assertIsNotNone(t)
        self.assertLess(t, 1.15 * ref, (t, ref))
        self.assertEqual(srv.over, 0)
        self.assertLess(srv.cx.mass_error(), 1.0)

    def test_the_banks_survive_the_night(self):
        """The first bank carried no battery: past 20,000 units the whole site froze in one night."""
        self.assertIsNotNone(play(M.make_site("ridge", "medium"), goal=M.TARGET, ticks=1200)[0])

    def test_a_single_ship_can_do_it_alone(self):
        t, srv, _ = play(M.make_site("ridge", "medium"), ships=1, manifest=ALONE)
        self.assertLess(t, 1.15 * reference(alone=True))
        self.assertEqual(srv.over, 0)

    def test_three_ships_without_scrap_still_grow(self):
        """The reference planner dies here, so it is measured against six ships with their hulls."""
        t, srv, _ = play(M.make_site("ridge", "medium"), ships=3, scrap=False)
        self.assertLess(t, 1.2 * play(M.make_site("ridge", "medium"))[0])
        self.assertEqual(srv.over, 0)

    def test_skipped_cycles_lost_batches_and_lost_memory(self):
        ref = reference()
        for seed in range(4):
            t, srv, _ = play(M.make_site("ridge", "medium"), skip=0.3, lose=0.2, forget=0.1, stale=0.2, cycle=3, seed=seed)
            self.assertIsNotNone(t)
            self.assertLess(t, 1.45 * ref, (seed, t, ref))
            # Lost memory plus a stale view hides the last order, so a role may open twice. Both must still work.
            self.assertLessEqual(srv.duplicates, 2)
            self.assertTrue(all(a.bound for a in srv.cx.asms))

    def test_nothing_is_ordered_twice_while_memory_is_kept(self):
        for seed in range(4):
            _, srv, _ = play(M.make_site("ridge", "medium"), skip=0.3, lose=0.2, stale=0.2, cycle=3, seed=seed)
            self.assertEqual(srv.duplicates, 0)

    def test_learns_a_wrong_grade_law(self):
        """Told the grade under the linear law while the ground follows the other one, and the reverse."""
        rich = M.make_site("ridge", "low", "saturating")
        t, _, mem = play(rich, ticks=1500)
        self.assertLess(t, 1.6 * reference("low", model="saturating"), mem["trim"])
        poor = M.make_site("ridge", "medium")
        t, _, mem = play(poor, told={"regolith": 1.0, "rare_earths": 0.2}, ticks=1500)
        self.assertLess(t, 1.6 * reference("medium"), mem["trim"])


class Cap(unittest.TestCase):
    def test_learns_every_law_from_refusals(self):
        """The planner's first guess is one per fabricator; refusals teach it anything smaller or fixed."""
        for law in M.LAWS:
            t, srv, mem = play(M.make_site("ridge", "medium"), law=law, ticks=330, goal=float("inf"))
            refused = [x for x in mem.get("cap_seen", [])]
            if law == "fixed3":
                self.assertTrue(refused)
                self.assertEqual(refused[-1][1], 3)
                self.assertEqual(P.build_cap(srv.cx.fabs() + 50, refused), 3)
            self.assertGreater(sum(a.units for a in srv.cx.asms), 40)

    def test_parses_the_live_refusal(self):
        text = ("local fabricator/shipyard throughput cap at 'leo_freeflyer' insufficient for +4 units (0 used + 4 requested > "
                "3 builds/tick; expand your fabricator/shipyard first!)")
        self.assertEqual(P.learn_cap({"asked_fabs": 2}, [text]), [[2, 3]])
        self.assertEqual(P.build_cap(2, [[2, 3]]), 3)
        self.assertEqual(P.build_cap(9, [[2, 3], [7, 8]]), 10)          # 1 + fabricators
        self.assertEqual(P.build_cap(9, [[5, 3], [7, 3]]), 3)           # a fixed cap
        self.assertEqual(P.build_cap(0, []), 0)

    def test_total_units_asked_never_pass_the_cap(self):
        def units(acts):
            return sum(a.get("add_units", 1) for a in acts if a["kind"] in ("expand_facility", "build_assembly"))
        view = {"light": {"flux": 1.0}, "tick": 10, "inventory": {"structural_parts": 1e5, "avionics": 1e4}, "programs": {}, "assemblies": [
            {"assembly_id": "a", "label": "mn-parts-f-1", "unit_count": 2, "health": 1.0, "battery_kwh": 5100.0, "blueprint": "mn_factory_v3",
             "site_autonomy_program_id": "mine_parts_v4"}]}
        batches, _ = P.plan({"node": "site", "dark_ticks": 28}, view)
        self.assertTrue(0 < sum(units(a) for a, _ in batches) <= 10)


class Robust(unittest.TestCase):
    def setUp(self):
        self.site = M.make_site("ridge", "medium")

    def test_rebuilds_a_destroyed_role(self):
        for role in P.TASKS:
            gone = []

            def strike(i, srv, role=role):
                if i == 230:
                    gone.extend(a for a in srv.cx.asms if a.task == role)
                    srv.cx.asms = [a for a in srv.cx.asms if a.task != role]
            _, srv, _ = play(self.site, hook=strike, ticks=330, goal=float("inf"), ships=3)
            self.assertTrue(gone, role)
            self.assertTrue([a for a in srv.cx.asms if a.task == role], role)

    def test_without_a_fabricator_it_asks_for_one_and_orders_nothing(self):
        view = {"tick": 5, "inventory": {"structural_parts": 500.0, "avionics": 100.0}, "assemblies": [], "kits": []}
        batches, mem = P.plan({"node": "site", "dark_ticks": 28}, view)
        self.assertEqual(batches, [])
        self.assertIn("no fabricator", mem["alarms"][0])

    def test_wrecks_are_not_expanded_and_their_label_is_not_reused(self):
        good = {"assembly_id": "b", "label": "mn-parts-f-1", "unit_count": 1, "health": 1.0, "battery_kwh": 2550.0, "site_autonomy_program_id": "mine_parts_v4"}
        view = {"light": {"flux": 1.0}, "tick": 5, "inventory": {"structural_parts": 60.0, "avionics": 20.0}, "kits": [],
                "assemblies": [dict(good, assembly_id="w", label="mn-ore-f-1", health=0.03), good]}
        acts = [a for b, _ in P.plan({"node": "site", "dark_ticks": 28}, view)[0] for a in b]
        self.assertNotIn("w", [a.get("assembly_id") for a in acts])
        self.assertIn("mn-ore-f-2", [a.get("label") for a in acts])

    def test_out_of_contact_or_just_ordered_means_wait(self):
        srv = Server(self.site)
        srv.arrive(0)
        view = srv.view()
        self.assertEqual(P.plan({"node": "site"}, dict(view, in_contact=False))[0], [])
        batches, mem = P.plan({"node": "site", "dark_ticks": 28}, view)
        self.assertTrue(batches)
        self.assertEqual(P.plan({"node": "site"}, view, mem)[0], [])
        self.assertTrue(P.plan({"node": "site"}, dict(view, tick=view["tick"] + 2), mem)[0])

    def test_plan_is_pure(self):
        srv = Server(self.site)
        srv.arrive(0)
        view, mem, site = srv.view(), {"cap_seen": [[2, 3]], "trim": {"ore": 1.1}}, {"node": "site"}
        before = copy.deepcopy((view, mem, site))
        self.assertEqual(P.plan(site, view, mem), P.plan(site, view, mem))
        self.assertEqual(before, (view, mem, site))

    def test_leaves_other_assemblies_alone(self):
        view = {"tick": 5, "inventory": {}, "kits": [{"kit_id": "k", "label": "cs-9a"}],
                "assemblies": [{"assembly_id": "x", "label": "lift-9", "health": 0.3}]}
        self.assertEqual(P.plan({"node": "site", "dark_ticks": 28}, view)[0], [])


class Data(unittest.TestCase):
    def test_materials_and_modules_match_the_catalog(self):
        for n, b in P.BLUEPRINTS.items():
            self.assertEqual({c: round(x, 4) for c, x in BPS[n].bom.items()}, b["bom"], n)
            self.assertLessEqual(BPS[n].slots, 12)

    def test_programs_lint_and_carry_their_role(self):
        self.assertEqual(len(set(P.PROGRAMS.values())), 19)
        self.assertEqual(sorted(n for n in P.PROGRAMS if "refine" in n), ["mine_refine_v14", "mine_refine_v16", "mine_refine_v4"])      # the last one stops later
        for n, src in P.PROGRAMS.items():
            self.assertEqual(lint_vm.lint_source(src, "step_site"), ([], []))
            if n not in ("mine_vent_v12", "mine_dump_v12"):                         # a program of its own, with one job
                self.assertIn(f'return "{n.split("_")[1]}"', src)

    def test_ships_carry_no_more_than_36_t(self):
        for s in P.SHIPS:
            self.assertLessEqual(sum(s["cargo"].values()) + sum(k["mass_t"] for k in s["kits"]), 36.0 + 1e-9)
        self.assertAlmostEqual(BPS["mn_factory_s_v3"].mass, P.FACTORY_KIT["mass_t"], places=1)

    def test_setup_is_idempotent(self):
        acts = P.setup_actions((), ())
        self.assertEqual(len(acts), len(P.BLUEPRINTS) - len(P.SUN) + 19)      # the sun designs are registered by company/designs.py
        self.assertEqual(P.setup_actions(P.BLUEPRINTS, P.PROGRAMS), [])


FLOWN = [{"kits": [P.FACTORY_KIT], "cargo": {"structural_parts": 3.0, "avionics": 4.5, "silicon": 3.0}}]
SALVAGE = {"metals": 33.4, "structural_parts": 22.2, "avionics": 0.32}                 # measured at tick 135860


def lone(phase, ticks, wait=True):
    """The third ship as flown, landed `phase` ticks after sunrise."""
    site = M.make_site("ridge", {"regolith": 0.87, "rare_earths": 0.23})
    with patch.object(M, "SCRAP", SALVAGE), patch.object(P, "daylight", P.daylight if wait else lambda view, need="unpack": True):
        srv = Server(site, ships=1, manifest=FLOWN)
        srv.cx.tick = srv.cx.landed = phase
        mem = {}
        for i in range(ticks):
            srv.arrive(i)
            batches, mem = P.plan({"node": "site", "grades": site.grades, "dark_ticks": dark(site)}, srv.view(), mem)
            for acts, _ in batches:
                srv.apply(acts)
            srv.cx.step()
    return sum(a.units for a in srv.cx.asms if a.health > 0.05)


def test_unpacking_at_night_loses_the_factory_as_it_did_live():
    assert lone(60, 40, wait=False) == 0


def test_a_landing_at_any_hour_survives_two_nights():
    assert all(lone(phase, 170) > 0 for phase in range(0, 82, 9))


def test_no_machine_freezes_while_the_mine_grows():
    """Building through the night, the same mine lost almost everything after its first thousand machines."""
    assert lone(60, 390) > 400             # 1,655 with a controller that worked until sunset, and froze a real site


def test_nothing_is_unpacked_or_built_without_enough_daylight():
    for flux, change, unpack, build in ((0.0, 14, False, False), (0.4, 9, False, False), (0.4, 10, True, False), (0.4, 18, True, True),
                                        (1.0, None, True, True), (None, None, False, False)):
        view = {"light": {"flux": flux, "change": change}}
        assert (P.daylight(view), P.daylight(view, "build")) == (unpack, build)
    assert not P.daylight({})


def test_no_design_in_use_is_too_weak_for_the_ridge_and_every_first_one_was():
    used = {P.blueprint_for(t, z) for t in P.TASKS + ("bank",) for z in "sf"}
    assert all(P.night_ok(b, 28) for b in used)
    assert not any(P.night_ok(b, 28) for b in P.BLUEPRINTS if b.endswith("_v1"))
    assert not any(P.night_ok(b, None) for b in P.BLUEPRINTS)


def test_the_planner_and_the_simulator_agree_on_power():
    for n, b in P.BLUEPRINTS.items():
        assert b["battery_kwh"] <= BPS[n].batt and b["idle_kwh"] >= BPS[n].base_kw * M.H, n


def test_no_machine_is_added_that_the_charge_of_the_site_could_not_carry_through_the_night():
    unit = lambda kwh, n=10: {"a": {"battery_kwh": kwh}, "bp": "mn_factory_v3", "units": n}
    sun, room = {"flux": 1.0, "change": 30}, P.charge_room
    assert room([unit(25_500.0)], sun, 28, 5) == 5
    assert room([unit(0.0)], {"flux": 0.3, "change": 30}, 28, 5) == 0         # new batteries come empty: the rest before dusk must fill them
    assert room([unit(0.0)], {"flux": 0.1, "change": 30}, 28, 5) == 0
    assert room([unit(25_500.0), unit(None)], sun, 28, 5) == 0  # one battery nobody read
    assert room([unit(25_500.0)], sun, None, 5) == 0 and room([unit(25_500.0)], {}, 28, 5) == 0
    assert room([unit(25_500.0)], sun, 60, 5) == 0              # a night no battery of ours lasts


def test_an_unknown_night_holds_all_building():
    srv = Server(M.make_site("ridge"), ships=1, manifest=FLOWN)
    srv.arrive(0)
    srv.apply(P.plan({"node": "site", "grades": srv.cx.site.grades, "dark_ticks": 28}, srv.view(), {})[0][0][0])
    for _ in range(12):                 # it lands with an empty battery, and nothing is added before the charge is there
        srv.cx.step()
    known, _ = P.plan({"node": "site", "grades": srv.cx.site.grades, "dark_ticks": 28}, srv.view(), {})
    unknown, mem = P.plan({"node": "site", "grades": srv.cx.site.grades}, srv.view(), {})
    built = lambda bs: any(a["kind"] in ("build_assembly", "expand_facility") for acts, _ in bs for a in acts)
    assert built(known) and not built(unknown) and "nothing is built" in mem["alarms"][-1]


if __name__ == "__main__":
    unittest.main()


def test_a_lower_unit_limit_is_learned_from_the_first_refusal():
    """The docs allow 10,000 units, but a live refusal once said 500: the mine must keep growing either way."""
    site = M.make_site("ridge", "high")
    many = {"night_units": 10_000}
    free, srv, mem = play(site, goal=1.5e9, ticks=600, plan_site=many)
    with patch.object(Server, "unit_cap", 500):
        tight, small, learned = play(site, goal=1.5e9, ticks=600, plan_site=many)
    assert mem["unit_cap"] == 10_000 and learned["unit_cap"] == 500
    assert free and tight and 0.98 * free <= tight <= 1.5 * free
    assert max(a.units for a in small.cx.asms) <= 500


STOCK = {"metals": 33.3, "structural_parts": 25.2, "avionics": 4.8, "silicon": 3.0}        # beside the factory lost at the site


def fourth(phase, stock=1.0, hull=1.0, flux=1.0, ticks=250):
    """(units alive, units lost, lowest charge at night) of moon-mine-4 as configured, landed `phase` ticks after sunrise."""
    spec = next(e for e in json.loads((ROOT / "company/config.json").read_text())["expeditions"] if e["name"] == "moon-mine-4")
    site = M.make_site("ridge", {"regolith": 0.87, "rare_earths": 0.23})
    light, whole = site.light, {n: b.batt for n, b in BPS.items()}
    site.light = lambda t: light(t) * flux
    ship = [{"kits": [dict(P.SEED_KIT, blueprint=k, label=spec["labels"][k]) for k in spec["kits"]], "cargo": spec["cargo"]}]
    with patch.object(M, "SCRAP", {c: q * max(hull, 1e-6) for c, q in SALVAGE.items()}):
        srv, mem, low = Server(site, ships=1, manifest=ship), {}, 1.0
        srv.cx.tick = srv.cx.landed = phase
        for c, q in STOCK.items():
            srv.cx.inv[c] = srv.cx.inv.get(c, 0.0) + q * stock
        for i in range(ticks):
            srv.arrive(i)
            batches, mem = P.plan({"node": "site", "grades": site.grades, "dark_ticks": 28}, srv.view(), mem)
            for acts, _ in batches:
                srv.apply(acts)
            srv.cx.step()
            if site.light(srv.cx.tick) <= 0:
                low = min([low] + [a.batt / whole[a.bp.name] for a in srv.cx.asms if a.health > 0.05 and a.bp.name in whole])
    return sum(a.units for a in srv.cx.asms if a.health > 0.05), sum(a.units for a in srv.cx.asms if a.health <= 0.05), low


def test_the_fourth_mission_grows_from_every_landing_it_is_allowed():
    """The controller lands it 5 to 14 ticks after sunrise. Either source of parts may be missing, and the sun a quarter weaker."""
    for phase, stock, hull, flux in [(p, 1.0, 1.0, 1.0) for p in range(5, 15, 3)] + [(5, 0.0, 1.0, 0.75), (14, 0.0, 1.0, 0.75), (14, 1.0, 0.0, 0.75)]:
        alive, lost, low = fourth(phase, stock, hull, flux)
        assert alive > 20 and lost == 0 and low > 0.1, (phase, stock, hull, flux, alive, lost, low)


def dig_out(tonnes, tell=True, ticks=500):
    """Value of a mine whose regolith ends after `tonnes`, while the rare earths last; and its server and memory."""
    site = M.make_site("ridge", {"regolith": 0.87, "rare_earths": 0.23})
    ship = [{"kits": [dict(P.SEED_KIT, label="mn-parts-s-2")], "cargo": {"structural_parts": 3.0, "avionics": 5.0, "silicon": 3.0}}]
    with patch.object(M, "SCRAP", SALVAGE), patch.object(P, "SPENT_TEXT", P.SPENT_TEXT if tell else "never said"):
        srv, mem = Server(site, ships=1, manifest=ship), {}
        yields = site.f
        site.f = lambda ore: 0.0 if ore == "regolith" and srv.cx.led["mined"].get(ore, 0.0) >= tonnes else yields(ore)
        srv.cx.tick = srv.cx.landed = 8
        for c, q in STOCK.items():
            srv.cx.add(c, q, "in")
        for i in range(ticks):
            srv.arrive(i)
            batches, mem = P.plan({"node": "site", "grades": site.grades, "dark_ticks": 28}, srv.view(), mem)
            for acts, _ in batches:
                srv.apply(acts)
            srv.cx.step()
    return srv.cx.value(), srv, mem


def test_when_the_regolith_ends_the_rest_becomes_banks():
    for tonnes, gain in ((2000, 1.1), (5000, 1.1)):
        (told, srv, mem), (untold, _, _) = dig_out(tonnes), dig_out(tonnes, tell=False)
        assert mem["spent"] and told > gain * untold, (tonnes, told, untold)
        assert srv.over == 0 and srv.duplicates == 0 and srv.cx.mass_error() < 1e-3
        assert not any(a.task == "ore" for a in srv.cx.asms) and sum(a.units for a in srv.cx.asms if a.task == "bank") > 10


def rigs(note, **stock):
    line = lambda t: {"assembly_id": t, "label": f"mn-{t}-f-1", "unit_count": 9, "health": 1.0, "battery_kwh": 22950.0, "blueprint": P.blueprint_for(t),
                      "site_autonomy_program_id": P.program_for(t), "last_output_note": note if t == "ore" else "nominal"}
    return {"light": {"flux": 1.0}, "tick": 50, "inventory": stock, "programs": {}, "kits": [], "assemblies": [line(t) for t in P.TASKS]}


def test_idle_drills_go_to_the_rare_earths_and_no_drill_is_added():
    where, gone = {"node": "site", "dark_ticks": 28, "grades": {"regolith": 0.87, "rare_earths": 0.23}}, "Regolith reserves depleted at site"
    orders = lambda view, mem=None: [a for acts, _ in P.plan(where, view, mem)[0] for a in acts]
    bound = lambda acts: {a["assembly_id"]: a["program_id"] for a in acts if a["kind"] == "bind_site_autonomy" and not a["assembly_id"].startswith("mn-")}
    stock = dict(structural_parts=900.0, avionics=90.0)
    assert not bound(orders(rigs("nominal", **stock)))
    assert bound(orders(rigs(gone, **stock))) == {"ore": "mine_rare_v4"}
    built = [a for a in orders(rigs(gone, **stock)) if a["kind"] in ("build_assembly", "expand_facility")]
    assert built and all(a.get("blueprint_id") == "mn_bank_v3" for a in built)
    assert bound(orders(rigs("nominal", **stock), {"spent": True}))          # a drill at other work no longer says it


def test_a_look_opens_as_many_assemblies_as_the_order_limit_allows_and_leaves_places_for_ships():
    view = rigs("nominal", structural_parts=1e5, avionics=2e4)
    for a in view["assemblies"]:
        a.update(unit_count=5000, battery_kwh=5000 * 2550.0)
    where = {"node": "site", "dark_ticks": 28, "switch_units": 1}
    batches, _ = P.plan(where, view)
    acts = [a for b, _ in batches for a in b]
    assert sum(a["kind"] == "build_assembly" for a in acts) == P.MAX_OPEN == 48 and len(acts) <= P.MAX_ACTIONS
    view["assemblies"] += [dict(view["assemblies"][0], assembly_id=f"b{n}", label=f"mn-bank-f-{n}", blueprint="mn_bank_v3", unit_count=50, battery_kwh=127500.0,
                                site_autonomy_program_id="mine_bank_v4") for n in range(P.MAX_SITE - 16)]
    acts = [a for b, _ in P.plan(where, view)[0] for a in b]
    assert sum(a["kind"] == "build_assembly" for a in acts) == 10
    assert {a["blueprint_id"] for a in acts if a["kind"] == "build_assembly"} == {"mn_factory_v3"}       # places run out before the material
