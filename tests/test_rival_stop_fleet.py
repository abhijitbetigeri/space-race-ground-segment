"""A rival has begun at one body of the fleet before its ship is bought: that mission buys nothing, and the next ship of the same orbit is bought and leaves."""
import copy

from company import evidence, fuel
from tests import measured_world as M, test_methane as T
from tests.test_company import CFG as LIVE, run
from tests import test_light_92, test_light_95
from tests.test_light_92 import World

NAMES = ["methane-92", "methane-95"]


def test_a_started_body_buys_nothing_and_does_not_hold_up_the_others(tmp_path, monkeypatch):
    monkeypatch.setattr(M, "MeasuredWorld", World)
    monkeypatch.setattr(T, "SHIP", fuel.METHANE_650)
    specs = [dict(copy.deepcopy(s), dug_ok=False) for s in LIVE["expeditions"] if s["name"] in NAMES]      # the watch is on, as live
    assert {s["name"] for s in specs} == set(NAMES) and all(s["from"] == "leo_return" for s in specs)
    books = copy.deepcopy(evidence.BOOK)                       # as signed: the test is of the watch, not of the operator's list
    for s in specs:
        for y in books["missions"][s["evidence"]].values():
            if "open" in y:
                y.update(accepted_by="test", accepted_for=NAMES)
    monkeypatch.setattr(evidence, "BOOK", books)
    grants = {"methane-92": test_light_92.GRANT, "methane-95": test_light_95.GRANT}
    w, c, led = M.service(tmp_path, 173_100, dict(LIVE, expeditions=specs, approved_missions=grants, mandate=None, trials=None))
    w.bps["bp-m"] = {"id": "bp-m", "name": fuel.METHANE_650.blueprint, "import_cost": 300_000.0}
    led.set("expeditions", [{"id": "f-1", "name": "methane-1", "rocket": "gone", "label": "mx-1", "kits": [], "since": 157_867, "tries": {}, "sent": 159_060, "down": 159_859, "done": True}])
    led.set("stand_tries", {})
    x = w.asteroids["ast_s_0139"]
    w.asteroids["ast_s_0139"] = dict(x, commodity_reserves_t={k: 0.997 * q for k, q in x["commodity_reserves_t"].items()})
    w.pace, first = 3, {}
    while w.tick < 176_100 and not all((e.get("sent") for e in led.get("expeditions") if e["name"] in NAMES[1:])) or len(led.get("expeditions")) < 2:
        run(c, 5)
        for n in led.get("mission_spend") or {}:
            first.setdefault(n, w.tick)
        assert w.tick < 176_100
    sent = {e["name"]: e.get("sent") for e in led.get("expeditions")}
    print("STOP", first, sent, led.get("mission_spend"), sorted(w.kits))
    assert "methane-92" not in sent and "methane-92" not in first and all(sent[n] for n in NAMES[1:])
    assert not [k for k in w.kits.values() if "1092" in str(k)] and not [a for a in w.asm.values() if "mx-92" in str(a)]
