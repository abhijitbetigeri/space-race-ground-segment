"""The evidence behind a mission: the register, the simulator and the published site data must agree."""
import copy
import json
from pathlib import Path

import pytest

from company import designs as D, evidence, mine as P
from tools import mine as M

LANDER = {"name": "m", "land": True, "evidence": "lunar-mine", "kits": [D.MINE_KIT], "mine": {"dark_ticks": 28}}
NODE = {"id": "malapert_ridge", "solar_flux": 0.4}
RIDGE = M.make_site("ridge")
# What the simulator really uses, read from the simulator.
USED = {
    "battery at unpacking, percent": lambda: unpacked().batt,
    "health lost per frozen tick, permille": lambda: 1000 * M.FREEZE,
    "surroundings of a machine at night, kelvin": lambda: M.DARK_K,
    "share of a clean drill that comes up on average, permille": lambda: 1000 * M.DUG,
    "charge a battery gives back, permille of what went in and out, one way": lambda: int(1000 * M.ONE_WAY),
    "score of a unit built in orbit, permille of list": lambda: 1000 * M.INFRA,
    "score of a factory kit built in orbit, permille of list": lambda: 1000 * M.INFRA,
    "units one fabricator may build per tick in orbit, thousandths": lambda: builds_per_fabricator(),
    "longest night, ticks": lambda: sum(RIDGE.light(t) <= 0 for t in range(RIDGE.cycle)),
    "power for one repair, kWh": lambda: M.REPAIR_KWH,
    "parts from the hull, kg": lambda: 1000 * M.SCRAP["structural_parts"],
    "metals from the hull, kg": lambda: 1000 * M.SCRAP["metals"],
    "departure cost over the planned delta-v, permille": lambda: 1000 * D.DV_FACTOR,
}
BY_SITE = {"regolith grade, permille", "rare earth grade, permille"}          # given per run, not a constant


def unpacked():
    cx = M.Complex(RIDGE, {})
    cx.land([(M.small(RIDGE)["parts"], "parts", 1)], {}, scrap=False)
    return cx.asms[0]


def builds_per_fabricator():
    cx = M.Complex(RIDGE, {}, [(M.small(RIDGE)["parts"], "parts", 1)])
    return 1000 * cx.build_cap() / cx.fabs()


def sound():
    book = copy.deepcopy(evidence.BOOK)
    for f in book["missions"]["lunar-mine"].values():
        if "seen" in f:
            f["model"] = f["seen"]
        else:
            f.update(accepted_by="a person", accepted_for=["m"])
    return book


def test_the_register_states_what_the_simulator_uses():
    facts = evidence.BOOK["missions"]["lunar-mine"]
    measured = {n for n, f in facts.items() if "seen" in f}
    assert measured == set(USED) | BY_SITE
    for name, read in USED.items():
        assert facts[name]["model"] == pytest.approx(read()), name


def test_every_fact_has_a_source_or_says_what_is_open():
    for facts in json.loads(Path(evidence.__file__).with_name("evidence.json").read_text())["missions"].values():
        for name, f in facts.items():
            assert f is None or ("seen" in f and f["source"] and f["cautious"] in ("low", "high")) != ("open" in f), name


def test_the_mission_as_it_stands_is_held_and_says_why():
    ok, why = evidence.ready(LANDER, NODE)
    assert not ok and "rosier" not in why and "score of a unit built on the surface (guessed)" in why


def test_with_everything_measured_or_accepted_it_may_leave():
    assert evidence.ready(LANDER, NODE, sound()) == (True, "")


def test_a_risk_is_accepted_for_the_named_mission_only():
    assert evidence.ready(dict(LANDER, name="moon-mine-4"), NODE) == (True, "")
    for other in ("moon-mine-6", None):
        assert "guessed" in evidence.ready(dict(LANDER, name=other), NODE)[1]
    book = sound()
    book["missions"]["lunar-mine"]["score of a unit built on the surface"].pop("accepted_by")       # a mission named, but by nobody
    assert not evidence.ready(LANDER, NODE, book)[0]


def test_the_third_mission_would_not_have_left():
    """Each error of its simulation holds it alone, with everything else in order."""
    for name, was in (("battery at unpacking, percent", 90), ("health lost per frozen tick, permille", 20), ("surroundings of a machine at night, kelvin", 220),
                      ("departure cost over the planned delta-v, permille", 709)):
        book = sound()
        book["missions"]["lunar-mine"][name]["model"] = was
        assert evidence.ready(LANDER, NODE, book) == (False, f"not ready to leave: {name} (rosier)")
    for kit in ("mn_factory_s_v1", "mn_factory_s_v2"):
        assert "would not outlast" in evidence.ready(dict(LANDER, kits=[kit]), NODE, sound())[1]
    assert "not known" in evidence.ready(dict(LANDER, mine={}), NODE, sound())[1]


def test_a_published_field_nobody_looked_at_holds_the_mission():
    ok, why = evidence.ready(LANDER, dict(NODE, dust_storm_ticks=4), sound())
    assert not ok and "site field dust_storm_ticks (guessed)" in why


def test_no_evidence_is_no_go():
    assert not evidence.ready(dict(LANDER, evidence=None), {}, sound())[0]
    assert evidence.ready({"name": "scout"}, NODE)[0]


def test_a_site_nobody_read_holds():
    for unread in (None, {}):
        ok, why = evidence.ready(LANDER, unread, sound())
        assert not ok and "the landing site (guessed)" in why
