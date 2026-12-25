"""Larger assemblies are tried one at a time, only at a mine that has stopped growing."""
import copy
import unittest

from company import mine as M

JOIN = [{"task": "bank", "units": 200}, {"task": "smelt", "units": 200}, {"task": "bank", "units": 500}]


def rows(health=0.99):
    return [{"id": f"{t}{i}", "task": t, "bp": M.blueprint_for(t), "units": 50, "health": health, "a": {"stages_expended": 0}} for t in ("bank", "smelt") for i in range(14)]


def join(live, act):
    out = [x for x in copy.deepcopy(live) if x["id"] not in act["secondary_assembly_ids"]]
    next(x for x in out if x["id"] == act["primary_assembly_id"])["units"] = 50 * (1 + len(act["secondary_assembly_ids"]))
    return out


class Join(unittest.TestCase):
    def test_the_trials_run_in_order_and_once(self):
        live, mem, sizes = rows(), {"spent": True}, []
        for tick in range(100, 200):
            for act in M._merge({"join": JOIN}, live, mem, tick):
                self.assertEqual(act["kind"], "consolidate_assemblies")
                self.assertNotIn(act["primary_assembly_id"], act["secondary_assembly_ids"])
                live = join(live, act)
                sizes.append((tick, 50 * (1 + len(act["secondary_assembly_ids"]))))
        self.assertEqual(sizes, [(100, 200), (112, 200), (124, 500)])
        self.assertEqual(sum(x["units"] for x in live), 28 * 50)

    def test_not_while_the_mine_grows_and_not_unasked(self):
        self.assertEqual(M._merge({"join": JOIN}, rows(), {}, 100), [])
        self.assertEqual(M._merge({}, rows(), {"spent": True}, 100), [])

    def test_a_joined_one_that_wears_or_vanishes_ends_the_trials(self):
        for hurt in ("worn", "gone"):
            live, mem = rows(), {"spent": True}
            act = M._merge({"join": JOIN}, live, mem, 100)[0]
            live = join(live, act)
            if hurt == "gone":
                live = [x for x in live if x["id"] != act["primary_assembly_id"]]
            else:
                next(x for x in live if x["id"] == act["primary_assembly_id"])["health"] = 0.9
            self.assertEqual(M._merge({"join": JOIN}, live, mem, 150), [])

    def test_too_few_of_a_kind(self):
        self.assertEqual(M._merge({"join": [{"task": "bank", "units": 5000}]}, rows(), {"spent": True}, 100), [])


if __name__ == "__main__":
    unittest.main()
