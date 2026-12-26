"""One loaded ship tries it first. It flies to the best body that is still whole, asked again at every look up to the order to leave, and the others follow only
if it took its load aboard and did little harm. The parts for it come from the store, and no repair may have them meanwhile."""
import json
from pathlib import Path

import pytest

from company import designs as D, trials as T
from company.mining import MiningPlanner
from tests import test_colony_ships as C
from tests.test_trials import ALL

ON = lambda n: {k: x for k, x in ALL[n].items() if k != "off"}
Q, SITE, SPARE = ON("colony"), ON("launch_site"), ON("spare_parts")
FIX = json.loads((Path(__file__).parent / "fixtures/volley-bodies.json").read_text())        # orbits and ore of tick 173,608
NODE, GROUP = C.NODE, SPARE["groups"]["ast_c_0081"]
FIRST, SECOND = {"to": "ast_s_0255", "window": [174_610, 174_690]}, {"to": "ast_s_0553", "window": [175_110, 175_400]}
END = 175_450


class Mine(C.Mine):
    """The server of test_colony_ships.py, and a store that repairs empty, a mine group that can be taken apart, a pad, a yard and an upload."""
    greedy, stays, payload = True, False, 40.0

    def do(self, a):
        k, inv = a["kind"], self.inv[NODE]
        if k == "register_blueprint":
            self.blueprints[a["name"]] = a
        elif k == "upload_site_autonomy":
            self.site_sw[a["name"]] = {"id": a["name"]}
        elif k == "delete_site_autonomy":
            self.site_sw = {n: p for n, p in self.site_sw.items() if p["id"] != a["program_id"]}
        elif k == "scrap_assembly":
            self.assemblies.remove(self.asm(a["assembly_id"]))
            inv["structural_parts"] += 2_460.0
        elif k == "build_assembly" and a["blueprint_id"] in (T.PAD["name"], D.YARD):
            inv["structural_parts"] -= 8.6 if a["blueprint_id"] == T.PAD["name"] else 11.0
            self.assemblies.append({"assembly_id": "id-" + a["label"], "label": a["label"], "node_id": NODE, "unit_count": 1, "health": 1.0})
        elif k == "launch_transit" and self.stays:
            kits = list(self.kits)
            super().do(a)
            self.kits = kits
        else:
            super().do(a)
        assert inv["structural_parts"] >= 0.0

    def pass_(self):
        for a in self.assemblies:
            a.setdefault("fuel_lh2_t", 0.0)
            a.setdefault("hardware", {})
        names = {s["label"] for s in self.cfg["trials"]["colony"]["ships"]}
        C.NAMES[:] = sorted(set(C.NAMES) | names)
        super().pass_()
        if self.greedy:                                      # the mine planner spends all that is not set aside
            held = T.set_aside(self, self).get(Q["body"], 0.0)
            self.inv[NODE]["structural_parts"] = min(self.inv[NODE]["structural_parts"], max(held, 0.0)) if self.tick >= Q["aside_from"] else self.inv[NODE]["structural_parts"]


def world(tick=174_150, parts=186.0, ships=1, targets=(FIRST, SECOND), spare=False, **say):
    q = dict(json.loads(json.dumps(Q)), targets=json.loads(json.dumps(list(targets))), ships=[{"label": f"vl-{i + 1}"} for i in range(ships)])
    w = Mine({"body": "x", "cold_pair": ALL["cold_pair"], "launch_site": dict(SITE), "hull": True, "colony": q, **({"spare_parts": dict(SPARE)} if spare else {})}, say)
    w.tick, w.discovered = tick, json.loads(json.dumps(FIX))
    w.blueprints = {Q["ship"]: {"dry_mass_t": 110.4, "fab_parts_t": 92.97, "fab_avionics_t": 1.71, "power_gen_solar_kw": 456.0, "vacuum_only": False}, Q["kit"]: {}, D.YARD: {}, T.PAD["name"]: {}}
    w.flight_sw, w.site_sw = {T.GENTLE: {}, T.LIFT: {}}, {T.DEEP_SW: {"id": T.DEEP_SW}, "site_fdir_v4": {"id": "k"}}
    w.inv[NODE] = {"structural_parts": parts, "avionics": 13_800.0, "lh2": 0.0, "lox": 0.0}
    w.assemblies = [{"assembly_id": n, "label": n, "node_id": NODE, "unit_count": u, "health": 0.9} for n, u in (("mn-bank-f-27", 4000), ("mn-ore-f-23", 1638), (GROUP, 444), (Q["drill"], 143), (Q["stack"], 583))]
    w.set("trial:cold_pair", {"phase": "done", "verdict": "holds: 8.0 kW keep 1.40 t"})
    w.set("trial:hull", {"phase": "done"})
    w.set("trial:launch_site", {"phase": "start", "at": 171_149, "log": [[171_149, "design", "registered"]], "design": True, "asked": 171_149})       # as it stands in the ledger
    w.set("trial:colony", {"phase": "done", "at": 171_149, "log": [], "ships": {n: {"phase": "done", "log": [], "why": "its window is over"} for n in ("hs-1", "hs-2", "hs-3")}})
    w.t._cold_pair = lambda v, spec, st: st
    return w


run = lambda w, to: w.run(to - w.tick, lambda w: w.pass_())
ships = lambda w: w.get("trial:colony")["ships"]
flown = C.flown
begin = lambda w, b, t=0.6: w.discovered[b].update(remaining_reserves_t=w.discovered[b]["initial_reserves_t"] - t)


def test_what_is_switched_on_is_what_was_approved():
    """One ship first, at most three more, and of the machines only the 444 idle drills, once the first is away."""
    assert not any(ALL[n]["off"] for n in ("colony", "launch_site", "spare_parts"))
    q = ALL["colony"]
    assert [s["label"] for s in q["ships"]] == ["vl-1", "vl-2", "vl-3", "vl-4"] and q["first_alone"] and q["most_damage"] == 0.06 and q["body"] == "ast_c_0081"
    assert ALL["spare_parts"]["groups"] == {"ast_c_0081": "mn-metal-f-14"} and ALL["spare_parts"]["after"] == "vl-1"


def test_switched_off_it_does_nothing():
    w = world(spare=True)
    w.cfg["trials"].update({n: dict(ALL[n], off=True) for n in ("colony", "launch_site", "spare_parts")})
    w.greedy = False
    assert not run(w, 175_700).sent and T.set_aside(w, w) == {} == T.lent(w.cfg, w)


def test_one_ship_leaves_from_the_parts_in_the_store_and_nothing_is_taken_apart():
    w = run(world(spare=True), END)
    assert flown(w) == [("vl-1", "ast_s_0255")] and not w.acts("scrap_assembly") or len(ships(w)) == 1
    s = ships(w)["vl-1"]
    assert FIRST["window"][0] <= s["left"] <= FIRST["window"][1] and s["aboard"] is True and s["phase"] == "fly" and "hs-1" not in ships(w)
    a = w.acts("launch_transit")[0]
    assert a["kits"] == ["kit-ck-vl-1"] and a["cargo"] == Q["cargo"]
    assert {x["label"] for x in w.acts("build_assembly")} == {T.SITE_PAD, T.SITE_YARD, "ck-vl-1", "vl-1"}


@pytest.mark.parametrize("parts,goes", [(147.5, 1), (145.0, 0)])
def test_what_one_ship_takes(parts, goes):
    w = run(world(parts=parts), END)
    assert len(flown(w)) == goes and w.inv[NODE]["structural_parts"] < 70.0


def test_released_so_late_that_the_window_is_just_met():
    assert flown(run(world(tick=174_330), END)) == [("vl-1", "ast_s_0255")]


@pytest.mark.parametrize("when", [174_160, 174_480, 174_600])
def test_a_body_somebody_begins_is_left_and_the_ship_goes_to_the_next_of_the_list(when):
    w = run(world(), when)
    begin(w, "ast_s_0255")
    assert flown(run(w, END)) == [("vl-1", "ast_s_0553")] and ships(w)["vl-1"]["window"] == SECOND["window"]


def test_a_body_somebody_begins_between_the_choice_and_the_order_to_leave():
    w = world()
    while (ships(w)["vl-1"]["phase"] if "vl-1" in ((w.get("trial:colony") or {}).get("ships") or {}) else "") != "launch":
        run(w, w.tick + 1)
    begin(w, "ast_s_0255")
    assert flown(run(w, END)) == [("vl-1", "ast_s_0553")]


def test_half_a_tonne_is_no_beginning_and_with_no_body_left_nothing_is_built():
    w = world()
    begin(w, "ast_s_0255", 0.4)
    assert flown(run(w, END)) == [("vl-1", "ast_s_0255")]
    w = world()
    begin(w, "ast_s_0255"), begin(w, "ast_s_0553")
    run(w, END)
    assert not flown(w) and ships(w)["vl-1"]["phase"] == "done" and not [a for a in w.acts("build_assembly") if a["label"] in ("vl-1", "ck-vl-1")]


def test_a_body_that_holds_more_than_its_initial_reserves_counts_from_what_was_listed():
    b = FIX["ast_s_0298"]
    assert b["remaining_reserves_t"] > b["initial_reserves_t"] + 800
    begun = dict(b, remaining_reserves_t=b["remaining_reserves_t"] - 0.6)
    assert T.whole(b, 0.5, b["remaining_reserves_t"]) and T.whole(begun, 0.5) and not T.whole(begun, 0.5, b["remaining_reserves_t"]) and not T.whole({}, 0.5)
    w = world(targets=(dict(FIRST, to="ast_s_0298", window=[174_310, 174_900], whole_t=b["remaining_reserves_t"]), SECOND))
    run(w, 174_190)
    assert ships(w)["vl-1"]["to"] == "ast_s_0298"
    w.discovered["ast_s_0298"]["remaining_reserves_t"] -= 0.6
    run(w, 174_191)
    assert ships(w)["vl-1"]["to"] == "ast_s_0553"


@pytest.mark.parametrize("start", [174_150, 174_330])
def test_the_ships_as_they_are_set(start):
    w = world(tick=start, spare=True)
    w.cfg["trials"]["colony"] = json.loads(json.dumps(Q))
    run(w, 175_620)
    out = flown(w)
    assert out[0] == ("vl-1", "ast_s_0378") and len(out) == 4 == len({b for _, b in out}) and len(w.acts("scrap_assembly")) == 1 and w.mixed == 0
    for n, b in out:
        t = next(t for t in Q["targets"] if t["to"] == b)
        assert t["window"][0] <= ships(w)[n]["left"] <= t["window"][1] and t["whole_t"] == FIX[b]["remaining_reserves_t"]
    print(start, [(n, b, ships(w)[n]["left"]) for n, b in out])


def test_looks_every_twelve_ticks_are_enough():
    w = world(spare=True)
    w.cfg["trials"]["colony"] = json.loads(json.dumps(Q))
    while w.tick < 175_620:                                  # the real service looks every 11 to 12 ticks
        if w.tick % 12 == 0:
            w.t.step(w)
        w.pass_()
        w.tick += 1
    print([(n, b, ships(w)[n]["left"]) for n, b in flown(w)])
    assert flown(w)[0] == ("vl-1", "ast_s_0378") and len(flown(w)) >= 3


def test_a_body_of_ours_is_no_target():
    w = world()
    w.cfg["expeditions"] = [{"name": "x", "dest": "ast_s_0255"}]
    assert flown(run(w, END)) == [("vl-1", "ast_s_0553")]


def test_an_order_to_leave_without_an_answer_goes_out_again_to_the_same_body():
    w = run(world(), 174_600)
    w.say = {"launch_transit": "unresolved"}
    run(w, 174_640)
    begin(w, "ast_s_0255")                                   # it may have left already
    run(w, 174_660)
    w.say = {}
    assert flown(run(w, END)) == [("vl-1", "ast_s_0255")]


def test_the_second_ship_is_built_from_the_scrapped_group_only_after_the_first_did_well():
    w = world(ships=2, spare=True)
    while not (ships(w).get("vl-1") or {}).get("aboard") if w.get("trial:colony").get("run") == 2 else True:
        assert not w.acts("scrap_assembly") and not [a for a in w.acts("build_assembly") if "vl-2" in a["label"]]
        run(w, w.tick + 1)
    run(w, END)
    assert flown(w) == [("vl-1", "ast_s_0255"), ("vl-2", "ast_s_0553")] and [a["assembly_id"] for a in w.acts("scrap_assembly")] == [GROUP]


@pytest.mark.parametrize("how", ["harm", "kit", "payload", "refused", "lost"])
def test_no_second_ship_after_a_first_that_went_wrong(how):
    w = world(ships=2, spare=True, **({"launch_transit": "failed"} if how == "refused" else {}))
    if how == "harm":
        w.harm = 0.07
    if how == "kit":
        w.stays = True
    if how == "lost":
        do = w.do
        def crash(a):
            do(a)
            if a["kind"] == "launch_transit":
                w.assemblies.remove(w.asm(a["assembly_id"]))
        w.do = crash
    if how == "payload":
        send = w.send
        def said(*, key, actions, **k):
            r = send(key=key, actions=actions, **k)
            if actions[0]["kind"] == "launch_transit":
                r.summaries = lambda: ["Lambert departure (dv 9500 m/s, payload 0.0t, ETA T176525)"]
            return r
        w.send = said
    run(w, END)
    assert {n for n, _ in flown(w)} == {"vl-1"} and not w.acts("scrap_assembly") and ships(w)["vl-2"]["phase"] == "done"
    assert not [a for a in w.acts("build_assembly") if "vl-2" in a["label"]] and T.set_aside(w, w) == {}
    if how != "refused":
        assert w.get("trial:colony")["hold"] and T.lent(w.cfg, w) == {}


def test_parts_are_held_until_the_ship_has_them_and_then_free():
    w, seen = world(parts=400.0), {}
    while w.tick < 174_720:
        seen.setdefault((ships(w).get("vl-1") or {}).get("phase", "none") if w.get("trial:colony").get("run") == 2 else "none", T.set_aside(w, w).get(Q["body"], 0.0))
        run(w, w.tick + 1)
    one = 92.97 + 11.0 + Q["cargo"]["structural_parts"]
    assert seen["none"] == pytest.approx(one + 19.6 + 6.0, abs=.2) and seen["queue"] == pytest.approx(Q["cargo"]["structural_parts"] + 3.0, abs=.2) and seen["dust"] == 0.0
    assert T.set_aside(w, w) == {}


def test_the_mine_keeps_what_is_set_aside_and_an_own_setting_that_is_higher(monkeypatch):
    w, seen = world(), []
    w.nodes, w.intel = {}, {}
    w.set("expeditions", [{"name": "m", "site": NODE}, {"name": "n", "site": "site:ast_c_00812:0:0"}])
    m = MiningPlanner.__new__(MiningPlanner)
    m.l, m.d, m.setup = w, w, lambda v: None
    monkeypatch.setattr(m, "_orders", lambda v, site: seen.append((site["node"], site.get("keep"))), raising=False)
    for keep in (None, {"structural_parts": 500.0, "avionics": 5.0}):
        w.cfg["expeditions"] = [{"name": n, "mine": dict({"grades": {"metals": .1}}, **({"keep": keep} if keep else {}))} for n in ("m", "n")]
        m.step(w)
    held = T.set_aside(w, w)[Q["body"]]
    assert held > 140 and seen == [(NODE, {"structural_parts": held}), ("site:ast_c_00812:0:0", None), (NODE, {"structural_parts": 500.0, "avionics": 5.0}), ("site:ast_c_00812:0:0", {"structural_parts": 500.0, "avionics": 5.0})]


def test_the_fuel_machines_never_repair_themselves_and_stay_lent_until_the_ships_are_gone():
    assert "health < 0.62" in (T.ROOT / "flight_sw/site_fdir_v4.py").read_text() and "health < 0.62" not in T.FUEL_SRC and '"auto_repair": False' in T.FUEL_SRC and "repair_kw" not in T.FUEL_SRC
    w = world()
    bound = lambda: {w.asm(x).get("site_autonomy_program_id") for x in (Q["drill"], Q["stack"])}
    while bound() != {T.FUEL_SW}:
        run(w, w.tick + 1)
    while not ships(w)["vl-1"].get("left"):
        assert T.lent(w.cfg, w) == {Q["body"]: [Q["drill"], Q["stack"]]} and bound() == {T.FUEL_SW}
        run(w, w.tick + 1)
    run(w, w.tick + 8)
    assert ships(w)["vl-1"]["phase"] == "fly" and T.lent(w.cfg, w) == {}          # back to the mine while the ship is still on its way


def test_the_fuel_program_keeps_the_controls_of_the_one_it_comes_from():
    env = {"clamp": lambda x, a, b: max(a, min(b, x))}
    a, b = dict(env), dict(env)
    exec((T.ROOT / "flight_sw/site_fdir_v4.py").read_text(), a), exec(T.FUEL_SRC, b)
    for h in (1.0, 0.5):
        t = {"health": h, "solar_gen_kw": 500.0, "full_duty_draw_kw": 900.0, "bus_temp_k": 310.0, "heat_gen_kw": 40.0, "heat_reject_kw": 30.0, "stack_fouling": 0.1, "repair_parts_needed_t": 1400.0}
        x, y = a["step_site"](t, {}), b["step_site"](t, {})
        assert y["auto_repair"] is False and {k: v for k, v in x.items() if k not in ("auto_repair", "repair_kw")} == {k: v for k, v in y.items() if k != "auto_repair"}


def test_with_all_program_places_taken_an_old_one_of_the_mine_makes_room():
    w = world()
    w.site_sw.update({f"p{i}": {"id": f"p{i}"} for i in range(T.SITE_SLOTS - 3)}, mine_vent_v9={"id": "edge-9"})
    assert len(w.site_sw) == T.SITE_SLOTS and flown(run(w, END)) == [("vl-1", "ast_s_0255")]
    assert [a["program_id"] for a in w.acts("delete_site_autonomy")] == ["edge-9"]


def test_a_refused_program_builds_nothing():
    w = run(world(upload_site_autonomy="failed"), END)
    assert not w.acts("build_assembly") and w.get("trial:launch_site")["why"].startswith("no program")


def test_with_parts_for_all_the_others_still_wait_for_the_first():
    w = world(ships=2, parts=1_000.0, targets=(FIRST, dict(SECOND, window=[174_620, 175_400])))
    w.greedy = False
    while not (w.get("trial:colony").get("run") == 2 and ships(w)["vl-1"].get("aboard")):
        assert not [a for a in w.acts("build_assembly") if "vl-2" in a["label"]]
        run(w, w.tick + 1)
    assert [n for n, _ in flown(run(w, END))] == ["vl-1", "vl-2"]


def test_when_rivals_took_three_bodies_one_ship_goes_to_each_that_is_left():
    """As it stood at tick 174,570: s_0378 and m_0494 dug at. s_0553 lost as well: three bodies for four ships, and the fourth stays."""
    w = world(tick=174_500, spare=True)
    w.cfg["trials"]["colony"] = json.loads(json.dumps(Q))
    for b in ("ast_s_0378", "ast_m_0494", "ast_s_0307", "ast_v_0362", "ast_s_0454"):
        begin(w, b)
    run(w, 174_600)
    begin(w, "ast_s_0553")
    run(w, 177_200)
    assert flown(w)[0] == ("vl-1", "ast_s_0255") and [b for _, b in flown(w)] == ["ast_s_0255", "ast_s_0058", "ast_s_0349"] and len(w.acts("scrap_assembly")) == 1
    assert all(ships(w)[n]["aboard"] for n, _ in flown(w)) and {x["phase"] for n, x in ships(w).items() if n not in dict(flown(w))} == {"done"} and not w.get("trial:colony").get("hold")
