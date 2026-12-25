"""Platinum metals and the alloy_niobium_nozzles recipe: off unless the site asks, tried with one drill and one factory, then scaled.
    .venv/bin/python -m pytest tests/test_nozzles.py -q
"""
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
M_TYPE = {"regolith": 2.6e5, "rare_earths": 6.46e5, "metals": 7.84e5, "silicon": 0.0, "pgms": 8.36e5}
M_GRADE = {"regolith": 0.70, "rare_earths": 1.74, "metals": 2.11, "silicon": 0.0, "pgms": 2.25}


def units(srv, *tasks):
    return sum(a.units for a in srv.cx.asms if a.task in tasks)


@lru_cache(None)
def grown(nozzles=True, scale=1.0, ticks=180):
    return N.run({k: v * scale for k, v in M_TYPE.items()}, M_GRADE, ticks=ticks, nozzles=nozzles)


class Refused(N.Server):
    """The recipe does not run here: the factory reports nothing of it and its output is lost."""
    def view(self):
        v = super().view()
        for a in v["assemblies"]:
            if "alloy" in a["last_output_note"]:
                a["last_output_note"] = "nominal"
        return v


class Nozzles(unittest.TestCase):
    def test_grows_far_beyond_the_silicon_limit(self):
        (new, srv), (old, _) = grown(), grown(False)
        self.assertGreater(new[-1][0], 3 * old[-1][0])
        self.assertGreater(units(srv, "alloy"), units(srv, "parts"))
        self.assertEqual(srv.over, 0)
        self.assertLess(srv.cx.mass_error(), 1.0)

    def test_one_drill_and_one_factory_until_the_recipe_is_seen(self):
        with patch.object(N, "Server", Refused):
            out, srv = N.run(M_TYPE, M_GRADE, ticks=180, nozzles=True)
        self.assertEqual((units(srv, "pgm"), units(srv, "alloy")), (1, 1))
        self.assertGreater(out[-1][0], 0.7 * grown(False)[0][-1][0])       # a failed trial costs little

    def test_not_asked_means_no_new_job(self):
        self.assertEqual(units(grown(False)[1], "pgm", "alloy"), 0)

    def test_the_end_of_the_ores(self):
        out, srv = grown(True, 0.01, 330)
        best = max(v for _, v, _ in out)
        self.assertGreater(out[-1][1], 0.99 * best)
        self.assertGreater(best, 2 * max(v for _, v, _ in grown(False, 0.01, 330)[0]))
        self.assertEqual(srv.over, 0)

    def test_balance_of_the_recipe(self):
        w = P._work(1.25, 0.18, ("metals", "pgms"), 1.0)
        self.assertAlmostEqual(w["alloy"], 1.0)
        self.assertAlmostEqual(w["parts"], 0.0)
        self.assertAlmostEqual(w["avionics"], 0.0)
        self.assertAlmostEqual(w["pgm"], 0.15)
        self.assertAlmostEqual(w["metal"] + 0.3 * w["refine"], 1.2)
        self.assertAlmostEqual(w["smelt"], 0.0)

    def test_programs_pass_the_lint(self):
        for t in ("pgm", "alloy"):
            self.assertEqual(lint_vm.lint_source(P.PROGRAMS[P.program_for(t)], "step_site"), ([], []))


class SunBank(unittest.TestCase):
    def test_worth_more_and_only_where_asked(self):
        ores = {k: v * 0.01 for k, v in M_TYPE.items()}
        old = N.run(ores, M_GRADE, ticks=300, switch=300, nozzles=True)
        new = N.run(ores, M_GRADE, ticks=300, switch=300, nozzles=True, bank="mn_bank_sun_v1")
        kinds = lambda srv: {a.bp.name for a in srv.cx.asms if a.task == "bank"}
        self.assertEqual((kinds(old[1]), kinds(new[1])), ({"mn_bank_v3"}, {"mn_bank_sun_v1"}))
        self.assertGreater(new[0][-1][1], 1.02 * old[0][-1][1])
        self.assertGreater(min(a.health for a in new[1].cx.asms), 0.7)

    def test_a_site_planned_with_nights_keeps_the_usual_bank_and_goes_on_building(self):
        self.assertEqual(P.bank_for({"bank": "mn_bank_sun_v1", "dark_ticks": 0}), "mn_bank_sun_v1")
        for site in ({"bank": "mn_bank_sun_v1", "dark_ticks": 28}, {"bank": "mn_bank_sun_v1"}, {"bank": "no_such_design", "dark_ticks": 0}, {"dark_ticks": 0}):
            self.assertEqual(P.bank_for(site), "mn_bank_v3")
        ores = {k: v * 0.01 for k, v in M_TYPE.items()}
        plain = N.run(ores, M_GRADE, ticks=200, switch=300, nozzles=True, dark=28)[0]
        asked = N.run(ores, M_GRADE, ticks=200, switch=300, nozzles=True, dark=28, bank="mn_bank_sun_v1")[0]
        self.assertEqual(plain, asked)
        self.assertGreater(asked[-1][0], 300)


class Hold(unittest.TestCase):
    """A body that comes close to the Sun wears its machines on every pass: the mine stays small until the last one."""
    def test_never_more_than_asked_before_the_tick_and_free_after_it(self):
        out, srv = N.run(M_TYPE, M_GRADE, ticks=260, nozzles=True, more={"hold": {"units": 60, "until": 200}})
        self.assertLessEqual(max(n for n, *_ in out[:200]), 60)
        self.assertGreater(out[199][0], 55)
        self.assertGreater(out[-1][0], 200)
        self.assertEqual(srv.over, 0)

    def test_without_it_nothing_changes(self):
        self.assertEqual(N.run(M_TYPE, M_GRADE, ticks=150, nozzles=True)[0], N.run(M_TYPE, M_GRADE, ticks=150, nozzles=True, more={"hold": {"units": 5, "until": 0}})[0])

    def test_a_held_mine_still_repairs(self):
        view = {"light": {"flux": 1.0}, "tick": 10, "inventory": {"structural_parts": 1e4, "avionics": 1e3}, "programs": {}, "assemblies": [
            {"assembly_id": "a", "label": "mn-parts-f-1", "unit_count": 2, "health": 0.7, "battery_kwh": 5100.0, "blueprint": "mn_factory_v3", "site_autonomy_program_id": "mine_parts_v4"}]}
        text = str(P.plan({"node": "site", "dark_ticks": 28, "hold": {"units": 2, "until": 99}}, view)[0])
        self.assertIn("repair_assembly", text)
        self.assertNotIn("add_units", text)


if __name__ == "__main__":
    unittest.main()
