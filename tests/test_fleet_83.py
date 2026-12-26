"""methane-83 to -85: three ships from two orbits, bought and flown by one service, from the tick it may first see them."""
import copy

import pytest

from company import evidence, fuel
from tests import measured_world as M, test_light_83 as L, test_methane as T
from tests.test_company import CFG as LIVE, run

NAMES = [f"methane-{i}" for i in range(83, 86)]
SPECS = {x["name"]: x for x in LIVE["expeditions"] if x["name"] in NAMES}
GRANTS = {n: {"ships": 1, "tankers": s["max_tankers"], "max_usd": 12_000_000 if n == "methane-84" else 12_500_000, "share_supply": False, "kits": ["mn_seed_v3"]} for n, s in SPECS.items()}


@pytest.mark.parametrize("pace", [1, 3])
def test_all_three_leave_in_their_windows(tmp_path, monkeypatch, pace):
    monkeypatch.setattr(M, "MeasuredWorld", L.World)
    monkeypatch.setattr(T, "SHIP", fuel.METHANE_650)
    books = copy.deepcopy(evidence.BOOK)
    for s in SPECS.values():
        for x in books["missions"][s["evidence"]].values():
            if "open" in x:
                x.update(accepted_by="test", accepted_for=NAMES)
    monkeypatch.setattr(evidence, "BOOK", books)
    w, c, led = M.service(tmp_path, 172_570, dict(LIVE, expeditions=[copy.deepcopy(s) for s in SPECS.values()], approved_missions=GRANTS, mandate=None, trials=None))
    w.bps["bp-m"] = {"id": "bp-m", "name": fuel.METHANE_650.blueprint, "import_cost": 300_000.0}
    led.set("expeditions", [{"id": "f-1", "name": "methane-1", "rocket": "gone", "label": "mx-1", "kits": [], "since": 157_867, "tries": {}, "sent": 159_060, "down": 159_859, "done": True}])
    led.set("stand_tries", {})
    w.pace, seen = pace, {}
    while w.tick < 174_400 and len(w.landings) < 3:
        run(c, 5)
        for n, u in (led.get("mission_spend") or {}).items():
            x = seen.setdefault(n, {"ship": w.tick})
            if u["tankers"]:
                x.setdefault("fuel", w.tick)
            x["used"] = (u["tankers"], round(u["usd"] / 1e6, 2))
        for e in led.get("expeditions"):
            if e["name"] in seen and e.get("sent"):
                seen[e["name"]]["sent"] = e["sent"]
    for n, x in seen.items():
        print("CAL", pace, n, SPECS[n]["body"], SPECS[n]["from"], x)
    print("LAND", pace, [(x["body"], x["sent"], x["down"], x["burns_t"]) for x in w.landings])
    assert sorted(x["body"] for x in w.landings) == sorted(s["body"] for s in SPECS.values())
    assert all(x["burns_t"] >= 3.5 for x in w.landings) and all(x["used"][0] <= SPECS[n]["max_tankers"] for n, x in seen.items())
