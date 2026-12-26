"""The small bodies and two a little larger, ships of 650 t and 970 t from leo_return by one service, several of them fuelled there at the same time. Each has the money for its own tankers only."""
import copy

import pytest

from company import evidence, fuel
from tests import measured_world as M, test_light_92 as L, test_methane as T
from tests.test_company import CFG as LIVE, run

NAMES = [f"methane-{i}" for i in (95, 97, 98, 99, 100, 101, 102, 103, 104, 105, 106, 107)]
SPECS = {x["name"]: x for x in LIVE["expeditions"] if x["name"] in NAMES}
USD = {95: 10.0, 97: 10.0, 98: 8.5, 99: 12.5, 100: 12.0, 101: 18.5, 102: 11.0, 103: 10.0, 104: 18.5, 105: 12.5, 106: 12.5, 107: 9.0}
GRANTS = {n: {"ships": 1, "tankers": s["max_tankers"], "max_usd": int(1e6 * USD[int(n[8:])]), "share_supply": False, "kits": ["mn_seed_v3"]} for n, s in SPECS.items()}


class World(L.World):
    """A yard that knows both ships: each is built, filled and flown as what it is."""
    boms = {"methane_ship_650": L.World.bom, "methane_ship_970": {"structural_parts": 36.9, "avionics": 1.0}}

    def _apply(self, a):
        own = self._own(a.get("assembly_id"))
        name = a.get("blueprint_id") if a["kind"] == "build_assembly" else own and own["blueprint_id"]
        if name in self.boms:
            T.SHIP, self.bom = fuel.SHIPS[name], self.boms[name]
        return super()._apply(a)


@pytest.mark.parametrize("pace", [3])
@pytest.mark.parametrize("group,start", [((95, 97, 104, 101, 98), None), ((99, 100, 102, 103), None), ((98, 105, 106, 107, 99, 100), None), ((97, 104, 101), 174_170)], ids=["early", "late", "side by side", "bought together"])
def test_every_ship_leaves_in_its_window_and_lands(tmp_path, monkeypatch, pace, group, start):
    monkeypatch.setattr(M, "MeasuredWorld", World)
    monkeypatch.setattr(T, "SHIP", fuel.METHANE_650)
    specs = [copy.deepcopy(SPECS[f"methane-{i}"]) for i in group]
    books = copy.deepcopy(evidence.BOOK)
    for s in specs:
        for x in books["missions"][s["evidence"]].values():
            if "open" in x:
                x.update(accepted_by="test", accepted_for=NAMES)
    monkeypatch.setattr(evidence, "BOOK", books)
    first = min(s["not_before_tick"] for s in specs)
    w, c, led = M.service(tmp_path, start or first - 420, dict(LIVE, expeditions=[dict(s, dug_ok=False) for s in specs], approved_missions={s["name"]: GRANTS[s["name"]] for s in specs}, mandate=None, trials=None))
    for i, ship in enumerate((fuel.METHANE_650, fuel.METHANE_970)):
        w.bps[f"bp-m{i}"] = {"id": f"bp-m{i}", "name": ship.blueprint, "import_cost": 300_000.0}
    w.cash = 150_000_000.0
    led.set("expeditions", [{"id": "f-1", "name": "methane-1", "rocket": "gone", "label": "mx-1", "kits": [], "since": 157_867, "tries": {}, "sent": 159_060, "down": 159_859, "done": True}])
    led.set("stand_tries", {})
    w.pace, seen, last = pace, {}, max(s["not_before_tick"] for s in specs) + 1_500
    while w.tick < last and len(w.landings) < len(specs):
        run(c, 5)
        for n, u in (led.get("mission_spend") or {}).items():
            seen.setdefault(n, {"ship": w.tick})["used"] = (u["tankers"], round(u["usd"] / 1e6, 2))
        for e in led.get("expeditions"):
            if e["name"] in seen and e.get("sent"):
                seen[e["name"]]["sent"] = e["sent"]
    for n, y in seen.items():
        print("CAL", n, SPECS[n]["body"], y)
    print("LAND", [(x["body"], x["sent"], x["down"], x["burns_t"]) for x in w.landings])
    assert sorted(x["body"] for x in w.landings) == sorted(s["body"] for s in specs)
    assert all(x["burns_t"] >= 3.5 for x in w.landings) and all(y["used"][0] <= SPECS[n]["max_tankers"] for n, y in seen.items())


@pytest.mark.parametrize("group", [(105, 106), (98, 105, 106)], ids=["two", "three"])
def test_they_leave_with_rounds_as_slow_as_live(tmp_path, monkeypatch, group):
    """On 25 December a round took 20 to 70 ticks while two ships were fuelled, a tanker 103 from its approval to the depot, and a ship had its fuel 240 ticks after it was bought.
    Two ships with 27 tankers, begun 170 ticks before their flights, both missed them."""
    test_every_ship_leaves_in_its_window_and_lands(tmp_path, monkeypatch, 10, group, None)


def test_every_ship_still_to_be_bought_may_only_begin_300_ticks_before_its_last_flight():
    for n in (98, 99, 100, 102, 103, 105, 106, 107):
        s = SPECS[f"methane-{n}"]
        assert s["ahead_ticks"][1] >= 400 and s["not_before_tick"] - s["start_by"] >= 100, n
