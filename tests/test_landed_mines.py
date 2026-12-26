"""What happens where one of our own hydrogen ships comes down: the kit is unpacked as a mine, the hull is taken apart for it, and the planner of the mines runs it
like those of the methane ships. The simulated mines have to pass rules of tests/test_launch_ready.py; what they are worth is in research/volley."""
import json
import multiprocessing as mp
import os
from concurrent.futures import ProcessPoolExecutor
from types import SimpleNamespace

import pytest

from company import bodies, mine as P, trials as T
from company.mining import MiningPlanner
from tests import landed_mines as M, test_volley as V

Q, BODY = V.Q, "ast_s_0378"
WHERE = f"site:{BODY}:20.0:0.0"
LAST = {"ast_s_0378": 175_943, "ast_s_0255": 176_117, "ast_m_0494": 176_459, "ast_s_0553": 176_658, "ast_s_0058": 176_876, "ast_s_0349": 178_551, "ast_s_0307": 176_624, "ast_v_0362": 176_855, "ast_s_0454": 177_381}      # last landing from inside each window, research/volley/fine4.py
FIRST = {"ast_s_0378": 175_595, "ast_s_0255": 175_883, "ast_m_0494": 176_003, "ast_s_0553": 176_566, "ast_s_0058": 176_535, "ast_s_0349": 178_381, "ast_s_0307": 176_502, "ast_v_0362": 176_720, "ast_s_0454": 177_326}


def landed(**say):
    """A ship as set in the configuration has flown and stands on the ground with its kit and cargo."""
    w = V.world(tick=174_330)
    w.cfg["trials"]["colony"] = json.loads(json.dumps(dict(Q, ships=Q["ships"][:1])))
    V.run(w, 174_400)
    assert V.flown(w) == [("vl-1", BODY)] and V.ships(w)["vl-1"]["phase"] == "fly"
    w.tick, w.say = 175_600, say
    w.pass_ = lambda: None
    w.asm("vl-1").update(in_transit=False, node_id=WHERE)
    w.kits.append({"id": "kit-ck-vl-1", "label": "ck-vl-1", "node_id": WHERE})
    w.inv[WHERE] = dict(Q["cargo"])
    do = w.do

    def more(a):
        if a["kind"] == "deploy_kit":
            assert a["kit_id"] == "kit-ck-vl-1"
            w.kits.remove(w.kit("ck-vl-1"))
            w.assemblies.append({"assembly_id": "id-" + a["label"], "label": a["label"], "node_id": WHERE, "unit_count": 1, "health": 1.0, "blueprint_id": "mn_seed_v3", "battery_kwh": 900.0})
        elif a["kind"] == "scrap_assembly" and a["assembly_id"] == "id-vl-1":
            w.assemblies.remove(w.asm("vl-1"))
            w.inv[WHERE]["structural_parts"] = w.inv[WHERE].get("structural_parts", 0.0) + 31.0
        elif a["kind"] not in ("build_assembly", "expand_facility") or a.get("node_id") != WHERE:
            do(a) if w.asm(a.get("assembly_id") or "") else None
        elif a["kind"] == "build_assembly":
            w.assemblies.append({"assembly_id": "id-" + a["label"], "label": a["label"], "node_id": WHERE, "unit_count": 1, "health": 1.0})
    w.do = more
    return w


def look(w):
    """What the service does at one look: the trial, then the mines."""
    w.t.step(w)
    snap = {"discovered_asteroids": w.discovered, "assemblies": w.assemblies, "inventories": w.inv}
    v = SimpleNamespace(tick=w.tick, cfg=dict(w.cfg, expeditions=[]), nodes=bodies.nodes(snap, w.cfg, {}), intel={}, kits=w.kits, assemblies=w.assemblies, inventories=w.inv, in_contact=w.in_contact, asm=w.asm, stock=w.stock,
                        blueprints={n: {"id": n, "name": n} for n in P.BLUEPRINTS}, site_sw={n: {"id": n} for n in P.PROGRAMS}, kit=w.kit)
    for n in v.nodes:
        v.nodes[n].setdefault("solar_flux", 0.2)
        v.nodes[n]["solar_flux"] = v.nodes[n]["solar_flux"] or 0.2
    m = MiningPlanner(w, SimpleNamespace(send=lambda **k: w.send(**{x: y for x, y in k.items() if x in ("key", "actions")}), clock=lambda: 0.0), lambda *a, **k: None)
    m.setup, m._watch = lambda v: None, lambda *a: None
    m.step(v)
    w.tick += 1


R_ = V.C.R
R_.refusals = getattr(R_, "refusals", lambda self: [])


def test_the_kit_becomes_a_mine_and_the_hull_goes_once_the_mine_stands():
    w = landed()
    w.note = lambda *a: False
    look(w)
    assert w.get("colony_mines")["vl-1"]["site"] == WHERE and w.get("colony_mines")["vl-1"]["body"] == BODY
    look(w)
    assert [a["label"] for a in w.acts("deploy_kit")] == ["mn-parts-s-1201"]
    for _ in range(40):
        look(w)
    assert [a["assembly_id"] for a in w.acts("scrap_assembly")] == ["id-vl-1"] and w.asm("vl-1") is None
    assert V.ships(w)["vl-1"]["phase"] == "done" and V.ships(w)["vl-1"]["verdict"].startswith("passes") and w.get("trial:colony")["phase"] == "done"
    assert {a["label"] for a in w.acts("build_assembly") if a["node_id"] == WHERE} and all(P.LABEL.match(a["label"]) for a in w.acts("build_assembly") if a["node_id"] == WHERE)


def test_the_hull_waits_while_the_kit_is_packed_and_is_asked_for_a_limited_number_of_times():
    w = landed(deploy_kit="failed", scrap_assembly="failed")
    w.note = lambda *a: False
    for _ in range(85):
        look(w)
    assert not w.acts("scrap_assembly")
    for _ in range(100):
        look(w)
    assert len(w.acts("scrap_assembly")) == T.HULL_TRIES and V.ships(w)["vl-1"]["phase"] == "done"


@pytest.mark.parametrize("how", ["off", "again"])
def test_the_mine_goes_on_when_the_trial_is_switched_off_or_asked_again(how):
    w = landed()
    w.note = lambda *a: False
    look(w)
    w.cfg["trials"]["colony"].update({"off": True} if how == "off" else {"run": 3})
    look(w)
    look(w)
    assert [a["label"] for a in w.acts("deploy_kit")] == ["mn-parts-s-1201"] and w.get(f"mine:{WHERE}:tick") == w.tick - 1       # still looked at


def test_a_ship_that_is_lost_on_its_way_founds_nothing():
    w = landed()
    w.assemblies.remove(w.asm("vl-1"))
    w.kits.clear()
    look(w)
    assert not w.get("colony_mines") and V.ships(w)["vl-1"]["end"] == "lost" and not w.acts("deploy_kit")


def test_settings_are_there_for_every_target_and_scans_go_before_guesses(monkeypatch):
    all_ = {t["to"] for s in Q["ships"] for t in s.get("targets", [])} | {t["to"] for t in Q["targets"]}
    assert all_ == set(Q["mines"]) == set(LAST) and all_ <= bodies.wanted({"trials": {"colony": Q}})
    for b in all_:
        m = M.spec(b)["mine"]
        assert set(m["grades"]) == set(M.BODIES[b]["commodity_reserves_t"]) - {"water_ice", "thorium_isotopes"} and m["preserve"] and m["sun"]
    seen, m = [], MiningPlanner.__new__(MiningPlanner)
    w = V.world()
    w.set("colony_mines", {"vl-1": {"name": "vl-1", "body": BODY, "site": WHERE, "down": 1, "kits": {}}})
    m.l, m.d, m.setup = w, w, lambda v: None
    monkeypatch.setattr(m, "_orders", lambda v, site: seen.append(site["grades"]), raising=False)
    w.nodes, w.intel = {}, {}
    m.step(w)
    w.intel = {BODY: {"revealed_deposits": {"metals": 9.0}}}
    m.step(w)
    assert "grades_guess" in Q["mines"][BODY] and seen == [Q["mines"][BODY]["grades_guess"], {"metals": 9.0}]


def silent(body, ticks):
    from tests import test_launch_ready as L
    L.FACTS["bodies"][body] = {"node": M.BODIES[body]}
    return [t for t in ticks if L.angle(body, t) < L.CONE + 0.3]


def test_radio_reaches_every_mine_in_its_first_200_ticks():
    """ast_m_0443 fell out of the list by this rule: silent from 177,359 to 177,399, just when a ship would land."""
    for b, last in LAST.items():
        assert not silent(b, range(FIRST[b] - 10, last + 200, 5)), b
    assert silent("ast_m_0443", range(177_353, 177_600, 5)) and "ast_m_0443" not in Q["mines"]


# The ship carries 40 t at most, 20 t of them parts. Those alone build two machines and no more (tick 174,710): every mine needs the hull it came in, see _hull_for_mine.
CASES = {**{(b, "no rival"): (b, t, "all", 8, 0.5, True, 1500, 900, True, 0.0) for b, t in LAST.items()},
         **{(b, "begun"): (b, t, "all, rival", 8, 0.5, True, 1500, 900, True, 0.5) for b, t in LAST.items()},
         **{(b, "gap"): (b, t, "all", 8, 0.5, True, 1500, 900, True, 0.0, x[0], x[-1] + 20) for b, t in LAST.items() if (x := silent(b, range(t + 200, t + 1_000, 5)))}}


@pytest.fixture(scope="module")
def runs():
    with ProcessPoolExecutor(max(4, min(16, os.cpu_count() or 4)), mp_context=mp.get_context("spawn"), max_tasks_per_child=1) as ex:
        return dict(zip(CASES, ex.map(M.grow, CASES.values())))


@pytest.mark.parametrize("body", list(LAST))
def test_the_mine_starts_from_its_load_and_its_hull_and_stands_half_the_ore_and_a_rival(runs, body):
    alone, begun = runs[body, "no rival"], runs[body, "begun"]
    print(body, "no rival", alone["n"], round(alone["usd"] / 1e6), "begun", begun["n"], round(begun["usd"] / 1e6))
    assert alone["n"] >= 100 and begun["n"] >= 10
    if (body, "gap") in runs:                                # silent behind the Sun later on: it only loses time
        gap = runs[body, "gap"]
        print(body, "gap", CASES[body, "gap"][-2:], round(gap["usd"] / 1e6))
        assert gap["usd"] >= 0.75 * alone["usd"] and not gap["wrecks"]          # ast_m_0494 keeps 78% with the load of 40 t, all others more than 80%
    for r in (alone, begun):
        assert not r["wrecks"] and 218.0 < r["cold"] and r["hot"] < 385.0
        assert set(r["programs"]) <= set(json.loads((M.ROOT / "tests/fixtures/launch-facts.json").read_text())["programs"])
