import ast
import json
from pathlib import Path

import pytest

from company import fuel
from tools import colony_daughters as cd, colony_frame

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(not (colony_frame.FRAME/"company.db").exists(), reason="needs the local frame")


@pytest.fixture(scope="module")
def frame():
    return colony_frame.load()


@pytest.fixture(scope="module")
def options(frame):
    return {o["id"]: o for o in cd.study(frame)}


@pytest.fixture(scope="module")
def stock(frame):
    return {c: float(t) for c, t in frame["site"]["inventory"].items() if t is not None}


def test_no_silicon_means_no_parts_and_no_avionics(frame, stock):
    rows = {r["recipe"]: r for r in cd.recipes(frame["catalog"], stock)}
    for r in ("fabricate_parts", "fabricate_avionics"):
        assert rows[r]["batches"] == 0 and rows[r]["limiting"] == "silicon" and rows[r]["unreported"] == ["silicon"]
    assert rows["smelt_regolith"]["limiting"] == "regolith" and rows["smelt_regolith"]["unreported"] == []    # a zero is a reading
    assert rows["refine_rare_earths"]["batches"] > 300
    more = {r["recipe"]: r for r in cd.recipes(frame["catalog"], dict(stock, silicon=3.))}
    assert more["fabricate_parts"]["batches"] == 10


def test_one_tonne_of_silicon_gives_parts_until_the_metals_run_out():
    assert cd.unlock(1., 100., 0., False)["parts"] == pytest.approx(1.25/.3)
    short = cd.unlock(100., 14., 0., False)
    assert short["limiting"] == "metals" and short["parts"] == pytest.approx(12.5)
    refined = cd.unlock(100., 14., 160., True)
    assert refined["metals_made"] == pytest.approx(30.) and refined["parts"] > short["parts"]


def test_selling_at_once_is_worth_less_than_the_linear_price(frame):
    cat, k = frame["catalog"], frame["catalog"]["economy"]["market"]["price_elasticity"]
    assert cd.dumped(1e-6, k, .25) == pytest.approx(1e-6)
    assert cd.dumped(300., k, .25) < 300 and cd.dumped(400., k, .25)-cd.dumped(300., k, .25) == pytest.approx(25.)
    assert cd.gained(cat, "refined_rare", 200., 50.) < cd.gained(cat, "refined_rare", 0., 50.) < cd.used(cat, {"refined_rare": 50.})


def test_no_option_takes_more_than_the_site_has_or_touches_the_repair_parts(options, stock):
    for id, o in options.items():
        if o["feasible"] is False:
            continue
        taken = o["consumes"].get(cd.SITE, {})
        assert "structural_parts" not in taken, id
        assert all(t <= stock[c]+1e-6 for c, t in taken.items()), id
    assert stock["avionics"]-options["import-silicon-refine"]["consumes"][cd.SITE]["avionics"] >= cd.REPAIR_AVIONICS*cd.UNITS


def test_every_design_that_is_built_outlasts_the_night(frame, options):
    cat = frame["catalog"]
    assert cd.registered(cat, "mn_bank_v3")["night"] and not cd.registered(cat, "mn_bank_v1")["night"]
    for id in ("import-silicon", "import-silicon-refine"):
        assert options[id]["detail"]["design"]["night"] and options[id]["detail"]["design"]["fits"]
    assert not options["export-rare-fiber"]["detail"]["smallest_driver"]["design"]["night"]
    best = cd.densest(cat, 150., 33., .9)
    assert best["night"] and best["fits"] and best["units"]*best["bom"]["structural_parts"] <= 150


def test_loads_stay_within_the_tank_and_the_launcher(options):
    most = cd.max_payload(4.569, True)
    assert fuel.departure_fuel(most, True, 4.569) <= fuel.TANK+1e-6
    assert options["import-silicon"]["detail"]["payload_t"] <= most
    assert sum(options["import-silicon"]["detail"]["cargo"].values()) == pytest.approx(options["import-silicon"]["detail"]["payload_t"], abs=.02)
    assert cd.arrival(0.) > cd.arrival(54.5) > 0
    left = cd.arrival(20.)
    assert left+fuel.departure_fuel(20.+left, False, cd.LEG_DV) == pytest.approx(fuel.TANK, abs=1e-6)


def test_a_kit_cannot_leave_malapert_and_the_reasons_name_what_is_missing(options):
    o = options["daughter-from-malapert"]
    assert o["feasible"] is False and o["delta"] is None
    assert o["detail"]["missing"] == ["an ascent vehicle", "a lunar ascent program", "liquid hydrogen", "structural parts"]


def test_chains_nobody_has_flown_are_unknown(options):
    for id in ("export-rare-fiber", "export-avionics", "import-silicon-refine", "daughter-from-earth", "daughter-from-orbit"):
        assert options[id]["feasible"] is None, id
    assert options["stock-leave"]["delta"] == dict(low=0, base=0, high=0)


def test_losing_the_ship_loses_all_the_cash_and_poor_hardware_credit_hurts(options):
    for id, o in options.items():
        if not o["spend_usd"]:
            continue
        s = o["stresses"]
        assert {"hardware credit 0.5", "loss of the ship", "no salvage", "reduced sunlight"} <= set(s), id
        assert s["loss of the ship"] <= -o["spend_usd"]+1 and o["delta"]["low"] <= s["loss of the ship"], id
        assert s["hardware credit 0.5"] <= o["delta"]["base"], id


def test_the_ore_decides_the_daughter_and_the_place_of_the_kit_does_not(options):
    earth, orbit = options["daughter-from-earth"], options["daughter-from-orbit"]
    nets = [r["net_usd"] for r in earth["detail"]["by_reserve"].values()]
    assert nets == sorted(nets) and nets[0] < 0
    from tools.colony_frame import load
    left = load()["remaining"]-earth["detail"]["landed_after"]
    assert nets[-1] > 0 or left < 200, "a large deposit pays when there is time to dig it"
    assert abs(orbit["delta"]["base"]-earth["delta"]["base"]) < 200_000 < nets[-2]-nets[0]
    assert earth["spend_usd"]-orbit["spend_usd"] == 126_000
    assert orbit["consumes"] == {"leo_return": {"structural_parts": 11.0, "avionics": 1.69}}


def test_a_frame_without_the_stock_is_refused(frame):
    with pytest.raises(ValueError, match="stock"):
        cd.study(dict(frame, site=dict(frame["site"], inventory=None)))


def test_results_are_plain_json_without_identifiers(options):
    text = json.dumps(list(options.values()), allow_nan=False)
    assert not any(x in text for x in ("asm-", "co-3", "/Users/"))


def test_the_study_cannot_reach_the_dispatcher_or_the_network():
    names = set()
    for n in ast.walk(ast.parse((ROOT/"tools/colony_daughters.py").read_text())):
        if isinstance(n, ast.Import):
            names |= {a.name for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            names |= {n.module}|{f"{n.module}.{a.name}" for a in n.names}
    assert not any(b in n for n in names for b in ("dispatch", "api", "requests", "urllib", "socket", "http", "service"))
