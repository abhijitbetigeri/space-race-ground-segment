"""Four ships from two orbits, bought and flown by one service: two of 650 t and two of 970 t."""
import copy

import pytest

from company import evidence, fuel
from tests import measured_world as M, test_light_92 as L, test_methane as T
from tests.test_company import CFG as LIVE, run

NAMES = [f"methane-{i}" for i in (88, 91, 86, 89)]
SPECS = {x["name"]: x for x in LIVE["expeditions"] if x["name"] in NAMES}
GRANTS = {n: {"ships": 1, "tankers": s["max_tankers"], "max_usd": 9_000_000 if n == "methane-91" else 20_000_000 if s["ship"].endswith("970") else 12_500_000, "share_supply": False, "kits": ["mn_seed_v3"]} for n, s in SPECS.items()}


class Mixed(L.World):
    """The test world knows one kind of ship at a time; here each order and flight is judged by the ship it is for."""
    kinds = {fuel.METHANE_650.blueprint: (fuel.METHANE_650, {"structural_parts": 25.7, "avionics": 0.7}), fuel.METHANE_970.blueprint: (fuel.METHANE_970, {"structural_parts": 36.9, "avionics": 1.0})}

    def _for(self, name):
        if name in self.kinds:
            T.SHIP, self.bom = self.kinds[name]
            self.of = getattr(self, "of", {})
        return name in self.kinds

    def _apply(self, a):
        if a["kind"] == "build_assembly" and self._for(a["blueprint_id"]):
            self.of[a["label"]] = a["blueprint_id"]
        r = self._own(a.get("assembly_id"))
        if r:
            self._for(self.of.get(r["label"]))
        return super()._apply(a)

    def _solar(self, r, a):
        self._for(getattr(self, "of", {}).get(r["label"]))
        return super()._solar(r, a)


@pytest.mark.parametrize("pace", [1, 3])
def test_all_four_leave_in_their_windows(tmp_path, monkeypatch, pace):
    monkeypatch.setattr(M, "MeasuredWorld", Mixed)
    monkeypatch.setattr(T, "SHIP", fuel.METHANE_650)
    books = copy.deepcopy(evidence.BOOK)
    for s in SPECS.values():
        for x in books["missions"][s["evidence"]].values():
            if "open" in x:
                x.update(accepted_by="test", accepted_for=NAMES)
    monkeypatch.setattr(evidence, "BOOK", books)
    w, c, led = M.service(tmp_path, 173_780, dict(LIVE, expeditions=[copy.deepcopy(s) for s in SPECS.values()], approved_missions=GRANTS, mandate=None, trials=None))
    for i, name in enumerate(Mixed.kinds):
        w.bps[f"bp-m{i}"] = {"id": f"bp-m{i}", "name": name, "import_cost": 300_000.0}
    led.set("expeditions", [{"id": "f-1", "name": "methane-1", "rocket": "gone", "label": "mx-1", "kits": [], "since": 157_867, "tries": {}, "sent": 159_060, "down": 159_859, "done": True}])
    led.set("stand_tries", {})
    w.pace, seen = pace, {}
    while w.tick < 175_800 and len(w.landings) < 4:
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
