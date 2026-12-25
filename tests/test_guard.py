"""Our craft in orbit are shut to foreign probes: one first, then ships, then stations; new ones as they come."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from company.dispatcher import Result  # noqa: E402
from company.guard import Guard  # noqa: E402

SPEC = json.loads((ROOT / "company/config.json").read_text())["guard"]


class World:
    def __init__(self, spec=SPEC, stations=130):
        self.cfg, self.tick, self.kv, self.out, self.answer, self.dark = {"guard": spec} if spec else {}, 1, {}, [], lambda acts: ("done", [True] * len(acts)), set()
        self.nodes = {"leo": {"kind": "orbital"}, "moon_base": {"kind": "surface"}, "site:x": {"kind": "asteroid"}}
        self.assemblies = [{"assembly_id": f"s{i:03}", "node_id": "leo", "site_autonomy_program_id": "p"} for i in range(stations)]
        self.assemblies += [{"assembly_id": "zship", "node_id": "leo"}, {"assembly_id": "mine", "node_id": "moon_base"}, {"assembly_id": "far", "node_id": "site:x"},
                            {"assembly_id": "gone", "node_id": "leo", "in_transit": True}]
        self.g = Guard(self, self, lambda *a, **k: json.dumps(k))

    get = lambda self, k: json.loads(self.kv[k]) if k in self.kv else None
    set = lambda self, k, x: self.kv.__setitem__(k, json.dumps(x))
    in_contact = lambda self, n: n not in self.dark

    def send(self, *, key, actions, **k):
        assert all(a["kind"] == "configure_contact" and a["bus"] == "sealed" for a in actions)
        state, oks = self.answer(actions)
        self.out.append((key, [a["assembly_id"] for a in actions]))
        return Result(state, [{"ok": ok, "summary": "x"} for ok in oks])

    def run(self, n):
        for _ in range(n):
            self.g.step(self)
            self.tick += 1
        return self


def test_one_station_then_the_ship_then_all_and_each_once():
    w = World().run(9)
    assert len(w.out[0][1]) == 1 and w.out[0][1][0].startswith("s") and w.out[1][1][0] == "zship"
    sent = [i for _, ids in w.out for i in ids]
    assert len(sent) == len(set(sent)) == 131 and not {"mine", "far", "gone"} & set(sent) and max(len(ids) for _, ids in w.out) <= SPEC["most"]
    w.assemblies.append({"assembly_id": "new", "node_id": "leo"})
    assert w.run(2).out[-1][1] == ["new"] and len({k for k, _ in w.out}) == len(w.out)


def test_a_first_refusal_stops_it_after_three_tries_and_nothing_else_is_touched():
    w = World()
    w.answer = lambda acts: ("failed", [False] * len(acts))
    assert [len(ids) for _, ids in w.run(9).out] == [1, 1, 1]


def test_one_refused_craft_does_not_hold_up_the_others():
    w = World()
    w.answer = lambda acts: ("failed" if any(a["assembly_id"] == "s005" for a in acts) else "done", [a["assembly_id"] != "s005" for a in acts])
    st = w.run(12).get("guard")
    assert len(st["sealed"]) == 130 and st["failed"] == {"s005": 3}


def test_a_late_answer_goes_out_again_unchanged_even_if_the_fleet_changed():
    w = World()
    w.run(1)
    w.answer = lambda acts: ("unresolved", [])
    w.run(1)
    first = w.out[-1]
    w.assemblies = [a for a in w.assemblies if a["assembly_id"] != "s001"]
    w.answer = lambda acts: ("done", [True] * len(acts))
    assert w.run(1).out[-1] == first


def test_off_without_configuration_and_quiet_without_contact():
    assert not World(None).run(3).out
    w = World()
    w.dark = {"leo"}
    assert not w.run(3).out
