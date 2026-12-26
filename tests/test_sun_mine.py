"""Mines that build the designs for constant sunlight: only where a site asks for it, only while the sun never sets and all six are registered."""
import json
from collections import Counter

import pytest

from company import bodies, designs as D, mine as P
from tests import measured_world as W, test_mine_planner as T
from tests.test_company import make, w  # noqa: F401 (the fixture)
from tools import native_ore as N

CARGO = {"structural_parts": 33.4, "avionics": 4.9, "silicon": 0.8}
GRADES = {"ast_m_0107": {"metals": 2.41, "pgms": 2.57, "rare_earths": 1.98, "regolith": 0.80},
          "ast_m_0065": {"metals": 2.69, "pgms": 2.87, "rare_earths": 2.22, "regolith": 0.90}}
RECORD = {b: json.loads((W.HERE / f"{b.replace('_', '-')}.json").read_text())[b] for b in GRADES}
SITE = {"node": "site", "dark_ticks": 28, "grades": {"regolith": 0.9, "rare_earths": 0.5}, "night_units": 200}
ALL = [*P.BLUEPRINTS]


def look(sun=True, designs=ALL, change=None, flux=1.2, extra=(), **site):
    view = {"tick": 100, "in_contact": True, "inventory": {"structural_parts": 60.0, "avionics": 12.0, "silicon": 3.0}, "kits": [],
            "assemblies": [{"assembly_id": "a", "label": "mn-parts-s-1", "unit_count": 1, "health": 1.0, "battery_kwh": 2550.0, "blueprint": "mn_seed_v3", "site_autonomy_program_id": "mine_parts_v4"}, *extra],
            "programs": {}, "light": {"flux": flux, "change": change}, "designs": designs}
    batches, _ = P.plan(dict(SITE, **({"sun": True} if sun else {}), **site), view, {})
    acts = [a for b, _ in batches for a in b]
    return {a["blueprint_id"] for a in acts if a["kind"] == "build_assembly"}, {a["program_id"] for a in acts if a["kind"] == "bind_site_autonomy"}


def test_a_site_that_does_not_ask_builds_and_binds_what_it_did():
    built, bound = look(sun=False)
    assert built and all(b.endswith("_v3") for b in built) and all(p.endswith("_v4") for p in bound)


def test_a_site_that_asks_builds_the_sun_designs_although_it_was_planned_for_a_night():
    built, _ = look()
    assert built and built <= set(P.SUN)


@pytest.mark.parametrize("name", [*P.SUN, "mn_bank_sun_v1"])
def test_one_design_missing_brings_back_the_usual_ones(name):
    built, _ = look(designs=[n for n in ALL if n != name])
    assert built and all(b.endswith("_v3") for b in built)


def test_no_list_of_designs_is_no_design():
    assert all(b.endswith("_v3") for b in look(designs=None)[0])


def test_an_announced_night_brings_back_the_usual_ones():
    built, _ = look(change=60)
    assert built and all(b.endswith("_v3") for b in built)


def test_its_refineries_run_the_controller_that_keeps_them_cool_with_either_set():
    old = [{"assembly_id": t, "label": f"mn-{t}-s-1", "unit_count": 1, "health": 1.0, "battery_kwh": 2550.0, "blueprint": P.blueprint_for(t, "s"), "site_autonomy_program_id": f"mine_{t}_v4"}
           for t in ("ore", "smelt", "refine")]
    for designs in (ALL, []):
        assert look(designs=designs, extra=old)[1] >= {"mine_smelt_v14", "mine_refine_v14"}
    assert not {p for p in look(sun=False, extra=old)[1] if p.endswith("_v14")}


def test_switched_off_a_sun_refinery_keeps_that_controller_and_only_new_machines_change():
    rig = [{"assembly_id": "s", "label": "mn-smelt-s-1", "unit_count": 1, "health": 1.0, "battery_kwh": 850.0, "blueprint": "mn_refinery_sun_s_v1", "site_autonomy_program_id": "mine_smelt_v14"},
           {"assembly_id": "o", "label": "mn-ore-s-1", "unit_count": 1, "health": 1.0, "battery_kwh": 850.0, "blueprint": "mn_miner_sun_s_v1", "site_autonomy_program_id": "mine_ore_v4"}]
    built, bound = look(sun=False, extra=rig)
    assert "mine_smelt_v4" not in bound and all(b.endswith("_v3") for b in built)
    assert "mine_smelt_v14" in look(sun=False, extra=[dict(rig[0], site_autonomy_program_id="mine_smelt_v4"), rig[1]])[1]


def test_the_planner_counts_on_the_designs_that_were_registered():
    sent = {p["name"]: p["modules"] for p in D.PROTOTYPES if "modules" in p}
    assert {n: Counter(b["modules"]) for n, b in P.SUN.items()} == {n: Counter(sent[n]) for n in P.SUN}
    assert {n: (b["bom"]["structural_parts"], b["bom"]["avionics"], b["price"], b["mass_t"]) for n, b in P.SUN.items()} == {      # as the server lists them, tick 158,062
        "mn_miner_sun_v1": (20.1, 2.41, 211_000, 25.7), "mn_refinery_sun_v1": (19.1, 2.75, 229_000, 25.2), "mn_factory_sun_v1": (20.1, 3.91, 259_000, 26.55),
        "mn_miner_sun_s_v1": (9.6, 1.13, 98_000, 12.85), "mn_refinery_sun_s_v1": (12.0, 1.63, 136_000, 16.1), "mn_factory_sun_s_v1": (12.4, 2.23, 154_000, 16.7)}
    assert not {a.get("name") for a in P.setup_actions((), ())} & set(P.SUN)                    # a refusal would come back at every look


def test_the_service_tells_the_planner_what_is_registered(w, tmp_path, monkeypatch):
    c, led = make(w, tmp_path / "l.db")
    seen = []
    monkeypatch.setattr(P, "plan", lambda site, view, mem: seen.append(view) or ([], {}))
    c.mining._site(c.look(), {"node": "leo_freeflyer", "dark_ticks": 28})
    assert set(seen[0]["designs"]) == {b["name"] for b in w.snapshot()["blueprints"].values() if b.get("name")}


@pytest.fixture
def grown(monkeypatch):
    """A mine on the true orbit of its body: (machines at the end, hottest machine, wrecks). `fab`: share of the simulated factory output."""
    def go(body, land, ticks, designs=ALL, hull=0.12, fab=1.0, until=10 ** 9):
        load, step, hot = N.M.Blueprint.load, N.M.Complex.step, [0.0]

        def slower(self, recipe, **k):
            kw, heat, n = load(self, recipe, **k)
            return kw, heat, n * (fab if recipe in ("fabricate_parts", "fabricate_avionics", "alloy_niobium_nozzles") else 1.0)

        def watched(self, *a, **k):
            step(self, *a, **k)
            hot[0] = max([hot[0], *(x.temp for x in self.asms if x.health > 0.05)])
        monkeypatch.setattr(N.M.Blueprint, "load", slower)
        monkeypatch.setattr(N.M.Complex, "step", watched)
        monkeypatch.setattr(T.Server, "designs", designs)
        monkeypatch.setattr(N, "CARGO", CARGO)
        monkeypatch.setattr(N.M, "SCRAP", {"metals": 24.4 * 0.6 * hull, "structural_parts": 24.4 * 0.4 * hull + 1e-6})
        cat, seen = {"nodes": [*(n for n in N.M.CAT["nodes"] if n["id"] != body), bodies.node(RECORD[body])]}, {}

        def light(t):
            k = (land + int(t)) // 10
            if k not in seen:
                N.A._FLUX.clear()
                seen[k] = N.A.flux(body, 10 * k, cat)
            return seen[k]
        ores = {o: bodies.node(RECORD[body])["ore_left_t"].get(o, 0.0) for o in N.ORES}
        out, srv = N.run(ores, GRADES[body], ticks=ticks, units=200, switch=8000, nozzles=True, dark=28, look=3, orbit=light,
                         more={"sun": True, "preserve": {"below": 0.94}, "refit": {"groups": {}}, "spare": 0.04}, stop=lambda i, o: o[-1][0] >= until)
        N.A._FLUX.clear()
        return out[-1][0], hot[0], sum(a.units for a in srv.cx.asms if a.health <= 0.05)
    return go


@pytest.mark.parametrize("body,land", [("ast_m_0107", 158_822), ("ast_m_0065", 159_757)])
@pytest.mark.parametrize("hull,fab", [(0.0, 0.5), (0.12, 0.5), (0.25, 0.5), (0.12, 1.0)])
def test_it_grows_a_hundredfold_faster_and_no_machine_overheats(grown, body, land, hull, fab):
    n, hot, wrecks = grown(body, land, 420, hull=hull, fab=fab)
    assert n >= 10_000 and hot < 390.0 and not wrecks, (n, hot, wrecks)


@pytest.mark.parametrize("body,land", [("ast_m_0107", 158_822), ("ast_m_0065", 159_757)])
@pytest.mark.parametrize("hull", [0.0, 0.12, 0.25])
def test_with_a_design_refused_it_still_grows_on_the_usual_ones(grown, body, land, hull):
    n, hot, wrecks = grown(body, land, 520, designs=[d for d in ALL if d != "mn_miner_sun_s_v1"], hull=hull, fab=0.5, until=100)
    assert n >= 100 and hot < 390.0 and not wrecks, (n, hot, wrecks)


def test_only_the_methane_missions_ask_for_it():
    cfg = json.loads((W.HERE.parent.parent / "company" / "config.json").read_text())
    asks = {e["name"]: e["mine"] for e in cfg["expeditions"] if (e.get("mine") or {}).get("sun")}
    assert set(asks) == {"methane-1", "methane-2", "methane-3", "methane-4", "methane-5", "methane-7", "methane-17", "methane-18", "methane-19", "methane-9", "methane-10", "methane-14", "methane-16", "methane-25", "methane-26", "methane-38", "methane-40", "methane-42", "methane-41", "methane-43", "methane-46", "methane-44", "methane-57", "methane-54", "methane-55", "methane-56", "methane-39", "methane-45", "methane-58", "methane-67", "methane-73", "methane-72", "methane-71", "methane-74", "methane-75", "methane-77", "methane-78", "methane-83", "methane-84", "methane-85", "methane-92", "methane-93", "methane-89", "methane-86", "methane-88", "methane-91", "methane-95", "methane-98", "methane-99", "methane-100", "methane-102", "methane-103", "methane-97", "methane-101", "methane-104", "methane-105", "methane-106", "methane-107"} and all(m["dark_ticks"] == 28 for m in asks.values())
