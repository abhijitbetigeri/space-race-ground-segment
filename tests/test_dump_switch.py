"""The switch that lets a mine throw out platinum metals: off by default, read from the operator's file, one mission by name."""
import json
import unittest
from unittest import mock

from company import remote


class Switch(unittest.TestCase):
    def read(self, text, tmp):
        r = remote.Store.__new__(remote.Store)
        r.repo, r.token, r.public, r.log = "x/y", "t", None, lambda *a, **k: None
        r._hold, r._hold_at, r.dump = False, -1e9, []
        r.api = mock.Mock()
        r.api.list_repo_files.return_value = ["control.json"] if text is not None else []
        r._background = lambda what, fn: (fn(), True)[1]
        if text is not None:
            tmp.write_text(text)
        with mock.patch("huggingface_hub.hf_hub_download", return_value=str(tmp)):
            return r.hold(), r.dump

    def test_off_unless_named(self):
        import tempfile
        from pathlib import Path
        tmp = Path(tempfile.mkdtemp()) / "control.json"
        self.assertEqual(self.read(None, tmp), (False, []))
        self.assertEqual(self.read("{}", tmp), (False, []))
        self.assertEqual(self.read(json.dumps({"hold": True}), tmp), (True, []))
        self.assertEqual(self.read(json.dumps({"dump": ["ast-mine-2", 7]}), tmp), (False, ["ast-mine-2"]))

    def test_the_service_hands_it_to_the_mines(self):
        import inspect
        from company import mining, service
        self.assertIn('ledger.set("control:dump", store.dump)', inspect.getsource(service))
        self.assertIn('self.l.get("control:dump")', inspect.getsource(mining))


if __name__ == "__main__":
    unittest.main()
