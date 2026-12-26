"""Three ships that stood in orbit on 25 December when the bodies they were bought for had been taken by others or their last flights had passed. Each goes to a body it still reaches,
no two to the same one, with the tanks, the money and the slow rounds of that day. The missions whose bodies they take are not bought."""
import copy

import pytest

from company import evidence, expedition, fuel
from tests import measured_world as M, test_methane as T
from tests.test_company import CFG as LIVE, run
from tests.test_fleet_small import SPECS, World

SHIPS = {"methane-97": (fuel.METHANE_650, 420.5, 9, 7_118_395.0, "ast_m_0069"), "methane-104": (fuel.METHANE_970, 901.0, 17, 13_214_296.0, "ast_s_0054"), "methane-106": (fuel.METHANE_650, 0.0, 0, 813_317.0, "ast_s_0275")}
KEPT, TICK = {"methane-97": "methane-98", "methane-104": "methane-101"}, 175_060
OTHERS = ["methane-98", "methane-99", "methane-100", "methane-101", "methane-107"]


@pytest.mark.parametrize("behind", [0, 20])
def test_each_goes_to_a_body_it_still_reaches(tmp_path, monkeypatch, behind):
    monkeypatch.setattr(M, "MeasuredWorld", World)
    monkeypatch.setattr(T, "SHIP", fuel.METHANE_650)
    specs = [dict(copy.deepcopy(s), dug_ok=False) for n, s in SPECS.items() if n in [*SHIPS, *OTHERS]]          # in the order of the plan, signed and paid for as the plan is
    w, c, led = M.service(tmp_path, TICK - 60, dict(LIVE, expeditions=specs, mandate=None, trials=None))
    for i, ship in enumerate((fuel.METHANE_650, fuel.METHANE_970)):
        w.bps[f"bp-m{i}"] = {"id": f"bp-m{i}", "name": ship.blueprint, "import_cost": 300_000.0}
    w.cash = 150_000_000.0
    grants, c.cfg["approved_missions"] = c.cfg["approved_missions"], {}
    run(c, 25)                                   # its designs and programs are registered; nothing is bought
    c.cfg["approved_missions"], w.tick = grants, TICK
    carrier = next(k for k, x in w.ssw.items() if x["name"] == expedition.CARRIER)
    begun = [{"id": "f-1", "name": "methane-1", "rocket": "gone", "label": "mx-1", "kits": [], "since": 157_867, "tries": {}, "sent": 159_060, "down": 159_859, "done": True}]
    for n, (ship, aboard, tankers, usd, bound) in SHIPS.items():
        k, a = n.split("-")[1], f"asm-{n}"
        w.asm[a] = dict(w._asm(a, f"mx-{k}", "leo_return", ship.blueprint), fuel_lox_t=0.775 * aboard, fuel_lch4_t=0.225 * aboard, flight_programs={"powered_descent": "descent_micro_v3"}, site_autonomy_program_id=carrier)
        w.kits[f"kit-{k}"] = {"kit_id": f"kit-{k}", "label": SPECS[n]["labels"]["mn_seed_v3"], "node_id": "leo_return", "blueprint_id": "mn_seed_v3"}
        begun.append({"id": f"f-{k}", "name": n, "rocket": f"mx-{k}", "label": f"mx-{k}", "kits": [SPECS[n]["labels"]["mn_seed_v3"]], "since": 174_229, "tries": {"price": 1}, "built": 174_243, "bound": bound, "payload": 36.55, "window": None,
                      "tankers": tankers, "from_tanks": n == "methane-97", "quote": {"tick": 174_270, "ve_km_s": 3.86, "text": [], "tank_t": ship.tank}})
    led.set("expeditions", begun)
    led.set("stand_tries", {})
    led.set("targets", dict(KEPT))
    led.set("mission_spend", {n: {"ships": 1, "tankers": s[2], "usd": s[3]} for n, s in SHIPS.items()})
    x = w.asteroids["ast_s_0275"]
    w.asteroids["ast_s_0275"] = dict(x, commodity_reserves_t={k: 0.9 * q for k, q in x["commodity_reserves_t"].items()})          # somebody digs there
    watch = led.get("ore_watch") or {}
    watch["ast_s_0275"] = {"since": 162_265, "ore": dict(x["commodity_reserves_t"]), "dug": 174_751}
    led.set("ore_watch", watch)
    w.pace, step = 3, c.expedition.step

    def late(v):
        w.tick += behind
        step(v)
    monkeypatch.setattr(c.expedition, "step", late)
    while w.tick < 177_300 and len(w.landings) < 3:
        run(c, 5)
    print("WAITING", behind, led.get("targets"), led.get("mission_spend"), [(e["name"], e.get("bound"), e.get("sent")) for e in led.get("expeditions")[1:]])
    print("LAND", [(x["body"], x["sent"], x["down"], x["burns_t"]) for x in w.landings])
    assert {n: SPECS[o]["body"] for n, o in led.get("targets").items()} == {"methane-97": "ast_s_0097", "methane-104": "ast_c_0046", "methane-106": "ast_s_0075"}
    assert sorted(x["body"] for x in w.landings) == ["ast_c_0046", "ast_s_0075", "ast_s_0097"] and all(x["burns_t"] >= 3.5 for x in w.landings)
    assert [e["name"] for e in led.get("expeditions")[1:]] == list(SHIPS)
    for n, u in led.get("mission_spend").items():
        assert u["tankers"] <= grants[n]["tankers"] and u["usd"] <= grants[n]["max_usd"], (n, u)
    assert led.get("mission_spend")["methane-97"]["tankers"] <= 11 and led.get("mission_spend")["methane-104"]["tankers"] == 17
