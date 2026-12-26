"""Replacing the service: on a word in control.json it finishes its round, saves the ledger, orders nothing for three minutes and then goes on by itself."""
import json
import threading
import time

import pytest

from company import remote, service
from company.ledger import Ledger


class Hub:
    """The dataset, as far as the store uses it."""
    def __init__(self, control=None, fail=False):
        self.control, self.fail, self.saved = control, fail, []

    def list_repo_files(self, *a, **k):
        return ["company.db"] + (["control.json"] if self.control is not None else [])

    def upload_file(self, path_or_fileobj=None, path_in_repo=None, **k):
        if self.fail:
            raise OSError("no storage left")
        self.saved.append(path_in_repo)


@pytest.fixture
def made(tmp_path, monkeypatch):
    def make(control=None, fail=False):
        hub, said = Hub(control, fail), []
        def download(repo, name, **k):
            p = tmp_path / name
            p.write_text(json.dumps(hub.control))
            return str(p)
        monkeypatch.setattr("huggingface_hub.hf_hub_download", download)
        s = remote.Store(None, None, None, lambda ev, **k: said.append((ev, k)))
        s.repo, s.api = "x/y", hub
        return s, hub, said, Ledger(str(tmp_path / "l.db"))
    return make


def read(s):
    """One look at control.json, waited for."""
    s._hold_at = -1e9
    s.hold()
    for _ in range(200):
        if not s._busy.locked():
            return
        time.sleep(0.01)
    raise AssertionError("the look did not end")


def ask(s, led, slept):
    t = [0.0]
    def sleep(x):
        t[0] += x
        slept.append(x)
    return s.handover(led, 162_200, sleep=sleep, clock=lambda: t[0])


def test_a_new_word_saves_and_stands_still_once(made):
    s, hub, said, led = made({"hold": False})
    read(s)
    slept = []
    assert not ask(s, led, slept) and not slept and not hub.saved
    hub.control = {"handover": "a"}
    read(s)
    assert ask(s, led, slept) and hub.saved == ["company.db"] and sum(slept) == remote.HANDOVER_S
    assert [e for e, _ in said] == ["handover_saved", "handover_over"] and said[0][1]["id"] == "a" and said[0][1]["open"] == []
    assert not ask(s, led, slept) and sum(slept) == remote.HANDOVER_S          # the same word counts once
    read(s)
    assert not ask(s, led, slept)
    hub.control = {"handover": "b"}
    read(s)
    assert ask(s, led, slept) and len(hub.saved) == 2


def test_the_successor_does_not_stand_still_for_the_word_that_brought_it(made):
    s, hub, _, led = made({"handover": "a"})
    slept = []
    read(s)
    assert not ask(s, led, slept) and not hub.saved
    hub.control = {"handover": "b"}
    read(s)
    assert ask(s, led, slept)


def test_a_control_file_made_after_the_start_counts(made):
    s, hub, _, led = made(None)
    read(s)
    hub.control = {"handover": "a"}
    read(s)
    assert ask(s, led, [])


def test_a_failed_save_is_no_handover_and_costs_no_time(made):
    s, hub, said, led = made({})
    read(s)
    hub.control, hub.fail = {"handover": "a"}, True
    read(s)
    slept = []
    assert not ask(s, led, slept) and not slept
    assert "handover_failed" in [e for e, _ in said] and "handover_saved" not in [e for e, _ in said]


def test_the_save_waits_for_an_upload_in_progress(made):
    s, hub, _, led = made({})
    s._busy.acquire()
    threading.Timer(0.2, lambda: (hub.saved.append("older"), s._busy.release())).start()
    assert s.save(led, wait=True) and hub.saved == ["older", "company.db"]
    assert not s._busy.locked()


def test_the_loop_asks_before_every_round():
    src = open(service.__file__).read()
    a, b, c = src.index("held = store.hold()"), src.index("if store.handover(ledger, tick):"), src.index("v = company.cycle(hold=held)")
    assert a < b < c and "continue" in src[b:c]
