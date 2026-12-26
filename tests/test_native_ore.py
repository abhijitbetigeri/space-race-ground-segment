"""Drills on native metals and silicon: one trial each, more after a note shows tonnes, and nothing new where the site does not ask for it.
    .venv/bin/python -m pytest tests/test_native_ore.py -q
"""
import json
import sys
import unittest
from functools import lru_cache
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT)]
import lint_vm  # noqa: E402
from tools import native_ore as N  # noqa: E402

P, M = N.P, N.M
S_TYPE = {"regolith": 1.45e6, "rare_earths": 1.18e6, "metals": 1.13e6, "silicon": 1.50e6}
S_GRADE = {"regolith": 1.19, "rare_earths": 0.97, "metals": 0.93, "silicon": 1.23}


def units(srv, *tasks):
    return sum(a.units for a in srv.cx.asms if a.task in tasks)


@lru_cache(None)
def grown(direct=True, scale=1.0, ticks=170, silicon=True):
    drop = () if silicon else ("silicon",)
    return N.run({k: 0.0 if k in drop else v * scale for k, v in S_TYPE.items()}, {k: 0.0 if k in drop else v for k, v in S_GRADE.items()}, ticks=ticks, direct=direct)


class Mute(N.Server):
    """Drills that never say what they dug."""
    def view(self):
        v = super().view()
        for a in v["assemblies"]:
            a["last_output_note"] = "nominal"
        return v


class Trial(unittest.TestCase):
    def test_one_drill_each_until_a_note_shows_tonnes(self):
        with patch.object(N, "Server", Mute):
            _, srv = N.run(S_TYPE, S_GRADE, ticks=170)
        self.assertEqual((units(srv, "metal"), units(srv, "sili")), (1, 1))
        self.assertGreater(units(srv, *P.TASKS), 100)

    def test_more_follow_the_proof_and_the_mine_grows_faster(self):
        (new, srv), (old, _) = grown(), grown(False)
        self.assertGreater(units(srv, "metal"), 5)
        self.assertGreater(units(srv, "sili"), 2)
        self.assertGreater(new[-1][0], 2 * old[-1][0])
        self.assertEqual(srv.over, 0)
        self.assertLess(srv.cx.mass_error(), 1.0)

    def test_the_rare_earth_chain_stays_manned(self):
        _, srv = grown()
        for t in ("rare", "refine", "avionics"):
            self.assertGreater(units(srv, t), 0, t)

    def test_a_body_with_metals_but_no_silicon_still_smelts(self):
        _, srv = grown(silicon=False)
        self.assertGreater(units(srv, "metal"), 0)
        self.assertEqual(units(srv, "sili"), 0)
        self.assertGreater(units(srv, "smelt"), 0)

    def test_the_trial_waits_for_the_whole_chain(self):
        srv = N.Server(M.Site("site", lambda t: 0.7, 257.0, S_GRADE), ships=1, manifest=[{"kits": [N.A.KIT], "cargo": dict(N.CARGO)}])
        mem, where = {}, {"node": "site", "grades": S_GRADE, "dark_ticks": 0, "direct": ["metals", "silicon"]}
        srv.cx.site.ores, srv.cx.site.left = {}, lambda ore: 1.0
        for i in range(90):
            srv.arrive(i)
            before = sum(a.units for a in srv.cx.asms)
            batches, mem = P.plan(where, srv.view(), mem)
            text = json.dumps(batches)
            if "mn-metal" in text or "mn-sili" in text:
                self.assertGreaterEqual(before, P.TRIAL_UNITS)
                self.assertTrue(all(units(srv, t) for t in P.TASKS))
                return
            for acts, _ in batches:
                srv.apply(acts)
            srv.cx.step()
        self.fail("no trial in 90 ticks")


    def test_lost_memory_costs_little(self):
        plan = P.plan
        looks = []

        def forgetful(where, view, mem):
            looks.append(1)
            return plan(where, view, {} if len(looks) % 25 == 0 else mem)
        with patch.object(P, "plan", forgetful):
            out, srv = N.run(S_TYPE, S_GRADE, ticks=170)
        self.assertGreater(out[-1][0], 0.7 * grown()[0][-1][0])
        self.assertLessEqual(srv.duplicates, 2)


    def test_notes_as_the_game_writes_them(self):
        """Read at ast_c_0167, tick 144675."""
        for note, ore, t in (("auger glaze -16%, +3.23t metals", "metals", 3.23), ("+229.39t metals", "metals", 229.39), ("+10t silicon", "silicon", 10.0)):
            m = P.DUG_TEXT.search(note)
            self.assertEqual((m[2], float(m[1])), (ore, t))
        for note in ("+11.31t rare_earths", "auger reverse clean (0.00mm glaze)", "auger glaze -16%, +352.75t rare_earths", "nominal", "metals reserves depleted"):
            self.assertIsNone(P.DUG_TEXT.search(note), note)


class RunsOut(unittest.TestCase):
    def test_every_ore_is_used_and_machines_stay(self):
        out, srv = grown(scale=0.01, ticks=300)
        left = {o: srv.cx.site.left(o) / (S_TYPE[o] * 0.01) for o in ("regolith", "metals")}
        self.assertLess(max(left.values()), 0.02, left)
        self.assertGreaterEqual(out[-1][0], max(n for n, *_ in out))
        self.assertGreater(out[-1][1], 1.5 * grown(False, 0.01, 300)[0][-1][1])
        self.assertEqual(srv.over, 0)

    def test_where_drills_go(self):
        both = ("metals", "silicon")
        self.assertEqual(P._next_job("ore", {"regolith"}, both), "metal")
        self.assertEqual(P._next_job("metal", {"metals"}, ("silicon",)), "ore")
        self.assertEqual(P._next_job("ore", {"regolith"}, ()), "rare")
        self.assertEqual(P._next_job("rare", set(), both), "rare")
        self.assertEqual(P._next_job("smelt", {"regolith"}, both), "smelt")

    def test_without_metals_the_platinum_metals_come_before_silicon(self):
        """ast_s_0034, tick 156471: the metals ran out, 2,600 drills went on to silicon and 486,544 t of platinum metals lay untouched."""
        gone, native = {"regolith", "metals"}, ("silicon", "pgms")
        self.assertEqual([P._next_job(t, gone, native) for t in ("ore", "metal", "sili", "pgm", "rare")], ["pgm"] * 4 + ["rare"])
        self.assertEqual(P._next_job("metal", gone, ("silicon",)), "sili")                          # no platinum metals: as before
        self.assertEqual(P._next_job("sili", {"regolith"}, ("metals", "silicon", "pgms")), "sili")   # metals left: silicon is needed for parts
        self.assertEqual(P._next_job("metal", gone | {"pgms"}, ("silicon",)), "sili")


class Unchanged(unittest.TestCase):
    """The Moon: neither a site without `direct` nor one whose survey names no such ore may see a new order."""
    def test_same_orders_where_the_ore_is_not_published(self):
        grades = {"regolith": 0.83, "rare_earths": 0.16}
        srv = N.Server(M.Site("site", lambda t: 1.0, 250.0, grades), ships=1, manifest=[{"kits": [N.A.KIT], "cargo": dict(N.CARGO)}])
        srv.cx.site.ores, srv.cx.site.left = {}, lambda ore: 1.0
        a, b, n = {}, {}, 0
        for i in range(170):
            srv.arrive(i)
            v = srv.view()
            x, a = P.plan({"node": "site", "grades": grades, "dark_ticks": 0}, v, a)
            y, b = P.plan({"node": "site", "grades": grades, "dark_ticks": 0, "direct": ["metals", "silicon"]}, v, b)
            self.assertEqual(x, y)
            n += len(x)
            for acts, _ in x:
                srv.apply(acts)
            srv.cx.step()
        self.assertGreater(n, 30)

    def test_no_direct_means_none_of_the_new_jobs(self):
        self.assertEqual(units(grown(False)[1], "metal", "sili"), 0)


class Controller(unittest.TestCase):
    def test_v5_adds_two_roles_and_leaves_the_others(self):
        for t in P.TASKS + ("bank",):
            self.assertEqual(P.program_for(t), f"mine_{t}_v4")
        for t in ("metal", "sili"):
            self.assertIn(f'return "{t}"', P.PROGRAMS[f"mine_{t}_v5"])

    def test_v5_passes_the_lint_of_the_flight_computer(self):
        for t in ("metal", "sili"):
            self.assertEqual(lint_vm.lint_source(P.PROGRAMS[f"mine_{t}_v5"], "step_site"), ([], []))


if __name__ == "__main__":
    unittest.main()
