"""Machines at the company's other sites do not change what a new mine builds once it has its factories."""
import unittest

from company import mine as P
from tests.test_refit import GRADES, asm

STOCK = {"structural_parts": 4000.0, "avionics": 600.0}


def built(taken=0, own=0):
    """What a mine past its switch point adds, with `taken` labels in use elsewhere and `own` small banks of its own."""
    live = [{"a": x, "id": x["assembly_id"], "task": t, "bp": x["blueprint"], "units": x["unit_count"], "health": 1.0}
            for t, n, u in (("parts", 5, 200), ("ore", 2, 200), ("bank", own, 1)) for x in (asm(t, i, 1.0, u) for i in range(n))]
    names = {x["a"]["label"] for x in live} | {f"station-{i}" for i in range(taken)}
    acts, why = P._grow({"node": "site", "grades": GRADES, "dark_ticks": 28, "switch_units": 1000}, live, dict(STOCK), names, 500, {t: 1.0 for t in P.TASKS})
    return why


class Labels(unittest.TestCase):
    def test_banks_whatever_the_other_sites_hold(self):
        self.assertIn("bank", built())
        self.assertEqual(built(), built(taken=1000))

    def test_factories_when_the_site_itself_has_many_labels(self):
        self.assertNotIn("bank", built(own=P.MAX_SITE // 2 + 1))

    def test_the_company_wide_limit_still_holds(self):
        opened = lambda taken: [a for a in P._grow({"node": "site", "grades": GRADES, "dark_ticks": 28, "switch_units": 0}, [], dict(STOCK), {f"s-{i}" for i in range(taken)}, 500, {t: 1.0 for t in P.TASKS})[0]]
        self.assertTrue(opened(0))
        self.assertFalse(opened(P.MAX_SITE))


if __name__ == "__main__":
    unittest.main()
