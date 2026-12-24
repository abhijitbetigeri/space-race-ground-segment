"""The whole analysis on a sanitized site, with every way out of the machine closed."""
import ast
import json
from pathlib import Path
import socket
import subprocess

import pytest

from company.ledger import Ledger
from tests.test_world_state import NODE, world
from tools import architecture, architecture_view as view, industry_watch as watch, mine_calibration, replication_policy as rp

ROOT = Path(__file__).resolve().parents[1]
PARTS = ("world_state", "production_diagnosis", "mine_replay", "mine_calibration", "replication_policy", "architecture", "architecture_view")
CALIBRATION = dict(input="x", verdict="exploratory", split={}, errors={}, baseline_errors={}, unresolved=["reserve"], assumed={}, measured={},
                   ground=dict(phase=7, ore_yield=2., regolith_t=2100., rare_t=None, shared_t=None, cargo=dict(structural_parts=3., avionics=7., silicon=3.)),
                   credit=dict(value=.99, low=.89, high=1.09, isolated=False))


@pytest.fixture
def sealed(monkeypatch):
    """Any connection, any foreign program and any order fails the test."""
    from company import api, dispatcher
    from rules import bridge
    bridge.limits()                                                     # builds the engine if this checkout has none yet
    def no(*a, **k):
        pytest.fail("the analysis tried to leave the machine")
    monkeypatch.setattr(socket.socket, "connect", no)
    monkeypatch.setattr(socket, "create_connection", no)
    monkeypatch.setattr(socket, "getaddrinfo", no)
    real = subprocess.Popen
    engine = str(ROOT/"rules/build/rules_cli")                          # the proved rules are a local program; it is the only one allowed
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, *a, **k: real(cmd, *a, **k) if cmd[0] == engine else no())
    monkeypatch.setattr(dispatcher.Dispatcher, "send", no)
    for name, item in vars(api).items():
        if isinstance(item, type) and item.__module__ == api.__name__ and not issubclass(item, BaseException):
            monkeypatch.setattr(item, "__init__", no)


@pytest.fixture
def site(tmp_path):
    w = world()
    led = Ledger(tmp_path/"company.db")
    led.db.execute("create table history(tick integer primary key)")
    led.db.execute("insert into history values(298)")
    for key, tick, state, actions, answers in w["orders"]:
        led.open_order(key, "mine", None, "r", 0, actions, 0, tick)
        led.update_order(key, state, answers)
    led.set("expeditions", w["expeditions"])
    led.set(f"mine:{NODE}:tick", 297)
    led.note(120, "mine", "alarm", f"{NODE}: mn-parts-s-1 is a wreck")
    led.db.commit()
    led.db.execute("pragma wal_checkpoint(truncate)")
    led.db.close()
    for name, x in {"mission-observation.json": w["observation"], "ranks.json": dict(epoch_start_tick=0, epoch_length_ticks=500, tick=300),
                    "catalog.json": dict(tick=299, nodes=[dict(id=NODE, solar_flux=.5, ticks_to_lighting_change=20)])}.items():
        (tmp_path/name).write_text(json.dumps(x))
    return tmp_path


def test_from_records_to_a_decision_and_the_page(site, sealed, monkeypatch):
    monkeypatch.setattr(mine_calibration, "capture", lambda *a: {})
    monkeypatch.setattr(mine_calibration, "calibrate", lambda run: CALIBRATION)
    before = {p: p.read_bytes() for p in (ROOT/"company/config.json", site/"company.db")}
    first = architecture.report(site, site/"company.db", workers=1)
    assert first["decision"] in ("hold", "measure") and first["approved_usd"] == 0 and first["settings_changed"] is False
    assert (first["baseline"], first["remaining"]) == (20_000, 200)
    assert {r["difference"] for r in first["rows"] if r["policy"] == 20_000} == {0.}
    json.dumps(first, allow_nan=False)
    (site/view.FILE).write_text(json.dumps(first))
    state = dict(research={})
    watch.architecture(site, state, site/"company.db")
    shown = state["research"]["architecture"]
    assert shown["stale"] == [] and shown["decision"] == first["decision"] and [m["units"]["active"] for m in shown["missions"]] == [0, 5]
    monkeypatch.setattr(rp, "execute", lambda job: pytest.fail("the trials were cached"))
    again = architecture.report(site, site/"company.db", workers=1)
    assert again["rows"] == first["rows"] and again["input"] == first["input"]
    assert all(p.read_bytes() == raw for p, raw in before.items())                    # neither the settings nor the ledger was touched


@pytest.mark.parametrize("name", PARTS)
def test_no_part_knows_the_order_path_or_the_network(name):
    tree = ast.parse((ROOT/f"tools/{name}.py").read_text())
    found = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    found |= {f"{n.module}.{a.name}" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
    banned = ("company.api", "company.dispatcher", "company.service", "company.remote", "ground_segment", "socket", "subprocess", "urllib", "http", "requests")
    assert not [m for m in found if m.startswith(banned)]


def test_a_broken_ledger_leaves_monitoring_alone(site):
    (site/"company.db").write_bytes(b"not a database")
    state = dict(research={"ice": 1})
    watch.architecture(site, state, site/"company.db")
    assert state["research"]["ice"] == 1 and "architecture_error" in state["research"]
