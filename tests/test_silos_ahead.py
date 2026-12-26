"""Platinum metals count as they lie in the store, so a mine with much of them and few metals saves its last parts for silos.
The case is ast_m_0155 as read at tick 156821: 645 kt of platinum metals, 60 kt of metals.
    .venv/bin/python -m pytest tests/test_silos_ahead.py -q"""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT)]
from company import mine as P  # noqa: E402
from tools import native_ore as N  # noqa: E402

ORE = {"metals": 60000.0, "pgms": 645000.0, "rare_earths": 358000.0, "regolith": 157000.0, "silicon": 0.0}
GRADES = {"metals": 2.33, "pgms": 2.49, "rare_earths": 1.92, "regolith": 0.78, "silicon": 0.0}
CARGO = {"structural_parts": 6.0, "avionics": 4.7, "silicon": 3.3}


def play(ore, rule=True, ticks=400, flux=0.8):
    with mock.patch.object(N, "CARGO", CARGO), mock.patch.object(N.M, "SCRAP", {"metals": 28.3, "structural_parts": 19.0}):
        with mock.patch.object(P, "_silos_ahead", P._silos_ahead if rule else (lambda *a: 0)):
            out, srv = N.run(dict(ore), GRADES, flux, ticks=ticks, units=200, switch=8000, nozzles=True, dark=28, look=3, more={"spare": 0.04})
    cx = srv.cx
    silos = sum(a.units for a in cx.asms if a.bp.name == "mn_silo_v1")
    return 1e6 * round(out[-1][1] / 1e6) + 3360.0 * cx.inv.get("pgms", 0.0), silos, cx


class Ahead(unittest.TestCase):
    def test_all_the_platinum_metals_find_room(self):
        worth, silos, cx = play(ORE)
        old, none, cy = play(ORE, rule=False)
        self.assertEqual(none, 0)
        self.assertGreater(silos, 500)
        self.assertLess(cx.site.left("pgms"), 1000.0)
        self.assertGreater(cy.site.left("pgms"), 200000.0)
        self.assertGreater(worth, 1.3 * old)
        self.assertLess(cx.used(), cx.cap())

    def test_a_mine_with_room_enough_builds_none(self):
        ore = dict(ORE, metals=317000.0, pgms=255000.0, silicon=421000.0)
        a, silos, _ = play(ore, ticks=300)
        b, _, _ = play(ore, rule=False, ticks=300)
        self.assertEqual((silos, a), (0, b))

    def test_when(self):
        live = [{"bp": "mn_factory_v3", "units": 1000, "task": "alloy"}]                    # room for 64 kt
        view = lambda pgms, metals: {"left": {"pgms": pgms, "metals": metals}, "inventory": {}}
        self.assertEqual(P._silos_ahead(view(300000.0, 500000.0), live, {}, False), 0)      # metals enough: machines first
        self.assertGreater(P._silos_ahead(view(300000.0, 5000.0), live, {}, False), 700)
        self.assertGreater(P._silos_ahead(view(300000.0, 500000.0), live, {}, True), 700)   # grown: before any bank
        self.assertEqual(P._silos_ahead(view(50000.0, 0.0), live, {}, True), 0)
        for left in ({}, {"pgms": None}, {"pgms": 0.0}, None):
            self.assertEqual(P._silos_ahead({"left": left, "inventory": {}}, live, {}, True), 0)

    def test_the_service_knows_what_is_left(self):
        self.assertIn('"left": sun.get("ore_left_t")', (ROOT / "company/mining.py").read_text())


if __name__ == "__main__":
    unittest.main()
