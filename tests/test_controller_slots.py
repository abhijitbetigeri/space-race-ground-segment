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
        self.assertEqual(M.retire_actions(progs, asm, slots=44), [])
        self.assertEqual(M.retire_actions({n: {"id": n} for n in M.PROGRAMS}, asm, slots=len(M.PROGRAMS)), [])

    def test_what_goes_from_the_live_slots_of_tick_158019(self):
        """All 32 were taken. The seven new controllers push out seven that no machine ran; the old bank controller stays for the way back."""
        used = """mine_alloy_v6 mine_avionics_v2 mine_avionics_v4 mine_bank_v4 mine_metal_v5 mine_ore_v2 mine_ore_v4 mine_parts_v1 mine_parts_v2 mine_parts_v4 mine_pgm_v7
                  mine_rare_v2 mine_rare_v4 mine_refine_v2 mine_refine_v4 mine_sili_v5 mine_smelt_v2 mine_smelt_v4 mine_thor_v8 mine_vent_v10 site_carrier_v3 site_fdir_v4""".split()
        free = "mine_dump_v11 mine_rare_v1 mine_rare_v3 mine_refine_v1 mine_refine_v3 mine_smelt_v1 mine_smelt_v3 mine_vent_v9 site_carrier_v1 site_fdir_v3".split()
        progs, asm = {n: {"id": f"edge-{n}"} for n in used + free}, [{"site_autonomy_program_id": f"edge-{n}"} for n in used]
        self.assertEqual(len(progs), M.SLOTS)
        self.assertEqual([n for n in M.PROGRAMS if n not in progs], ["mine_bank_v12", "mine_vent_v12", "mine_dump_v12", "mine_smelt_v14", "mine_refine_v14", "mine_strip_v15", "mine_refine_v16"])
        gone = [a["program_id"] for a in M.retire_actions(progs, asm)]
        self.assertEqual(gone, ["edge-mine_dump_v11", "edge-mine_rare_v1", "edge-mine_rare_v3", "edge-mine_refine_v1", "edge-mine_refine_v3", "edge-mine_smelt_v1", "edge-mine_smelt_v3"])
        for slots in range(33):                              # however short room is, neither bank controller goes, bound or not
            named = {a["program_id"] for a in M.retire_actions(dict(progs, mine_bank_v12={"id": "edge-new"}), asm[:3] + asm[4:], slots=slots)}
            self.assertFalse(named & {"edge-mine_bank_v4", "edge-new"})


if __name__ == "__main__":
    unittest.main()
