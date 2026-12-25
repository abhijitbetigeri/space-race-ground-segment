"""Room for new controllers: only old versions of the mine's own controllers that nothing runs are deleted."""
import unittest

from company import mine as M


def world(extra=(), bound=()):
    names = [f"mine_{t}_v{k}" for k in (1, 2, 3, 4) for t in (*M.TASKS, "bank")] + ["site_carrier_v1", "site_carrier_v3", "site_fdir_v4", "site_fdir_v3", *extra]
    progs = {n: {"id": f"edge-{i}", "name": n} for i, n in enumerate(names)}
    return progs, [{"site_autonomy_program_id": progs[n]["id"]} for n in bound] + [{"site_autonomy_program_id": progs["mine_ore_v4"]["id"]}]


class Slots(unittest.TestCase):
    def test_makes_exactly_enough_room(self):
        progs, asm = world()
        self.assertEqual(len(progs), 32)
        gone = {a["program_id"] for a in M.retire_actions(progs, asm)}
        left = {n for n, p in progs.items() if p["id"] not in gone}
        self.assertEqual(len(left | set(M.PROGRAMS)), M.SLOTS)

    def test_a_controller_in_use_is_kept(self):
        bound = [f"mine_{t}_v{k}" for k in (1, 2) for t in (*M.TASKS, "bank")]
        progs, asm = world(bound=bound)
        gone = {a["program_id"] for a in M.retire_actions(progs, asm)}
        self.assertTrue(gone)
        self.assertFalse(gone & {a["site_autonomy_program_id"] for a in asm})

    def test_only_the_mines_old_versions_go(self):
        progs, asm = world()
        names = {p["id"]: n for n, p in progs.items()}
        for slots in range(0, 33):
            for a in M.retire_actions(progs, asm, slots=slots):
                self.assertRegex(names[a["program_id"]], r"^mine_[a-z]+_v[123]$")

    def test_nothing_goes_when_there_is_room_or_no_list_of_machines(self):
        progs, asm = world()
        self.assertEqual(M.retire_actions(progs, []), [])
        self.assertEqual(M.retire_actions(progs, asm, slots=40), [])
        self.assertEqual(M.retire_actions({n: {"id": n} for n in M.PROGRAMS}, asm, slots=len(M.PROGRAMS)), [])


if __name__ == "__main__":
    unittest.main()
