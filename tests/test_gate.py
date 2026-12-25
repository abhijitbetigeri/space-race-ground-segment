"""The deploy gate: tiny trees stand in for a build and the live code."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import gate  # noqa: E402


def tree(where, body, missions=()):
    (where / "tests").mkdir(parents=True)
    (where / "company").mkdir()
    (where / "tests/test_a.py").write_text(body)
    (where / "company/config.json").write_text(json.dumps({"expeditions": list(missions)}))
    (where / "company/queue.json").write_text(json.dumps({"bodies": [{"body": "x", "decide": 100, "last": 300, "departs": 320, "lands": 400}]}))
    return where


class Gate(unittest.TestCase):
    def test_go_only_when_all_pass(self):
        with tempfile.TemporaryDirectory() as t:
            live = tree(Path(t) / "live", "def test_one():\n    assert True\n")
            bad = tree(Path(t) / "bad", "def test_one():\n    assert False\n")
            none = tree(Path(t) / "none", "")
            broken = tree(Path(t) / "broken", "import nowhere_at_all\n")
            self.assertEqual([gate.main([str(b), str(live)]) for b in (live, bad, none, broken)], [0, 1, 1, 1])

    def test_a_mission_needs_repairs_and_time(self):
        with tempfile.TemporaryDirectory() as t:
            m = {"name": "m", "dest": "x", "mine": {}}
            a = tree(Path(t) / "a", "", [m])
            b = tree(Path(t) / "b", "", [dict(m, mine={"preserve": {"below": 0.94}})])
            self.assertEqual([len(gate.missions(a, k)) for k in (200, 230, 330, 400)], [1, 2, 1, 0])
            self.assertEqual([len(gate.missions(b, k)) for k in (200, 230, 330)], [0, 1, 0])


if __name__ == "__main__":
    unittest.main()
