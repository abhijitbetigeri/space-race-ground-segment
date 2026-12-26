"""Rivals empty the platinum metals of a mine that lives off refining (ast_m_0181, ast_s_0092): bring them in first, then grow on from the store."""
import pytest

from company import mine as P
from tests.test_company import CFG as LIVE
from tools import pgm_trials as T

SHARE = 0.7


@pytest.mark.parametrize("name,empty,rare,least", [("methane-4", 215, 300, 5.0), ("methane-5", 60, 300, 3.0), ("methane-5", 120, 300, 5.0), ("methane-5", 180, 100, 5.0)])
def test_it_grows_on_after_the_ground_is_empty(name, empty, rare, least):
    new, old = T.play(name, empty, rare, SHARE, 500), T.play(name, empty, rare, 0.0, 500)
    print(new, old)
    assert new["total_usd_m"] > least * old["total_usd_m"] and not new["duplicates"]


def test_where_nobody_digs_nothing_changes():
    new, old = T.play("methane-5", 10**6, 0, SHARE, 400), T.play("methane-5", 10**6, 0, 0.0, 400)
    assert {k: v for k, v in new.items() if k != "share"} == {k: v for k, v in old.items() if k != "share"} and new["machines"][-1] > 1000


@pytest.mark.parametrize("look", [2, 8])
def test_slower_looks_do_not_break_it(look):
    new = T.play("methane-5", 120, 300, SHARE, 400, look=look)
    assert new["machines"][-1] > 100 and not new["duplicates"]


def view(pgms_left, tick=100, pgms=1600.0):
    """ast_m_0181 as it stood at tick 159,909, in short."""
    units = {"mn-parts-s-974": 1, "mn-metal-s-5": 3, "mn-refine-s-4": 1, "mn-rare-s-6": 1, "mn-pgm-s-4": 1, "mn-alloy-f-7": 87, "mn-refine-f-30": 73, "mn-rare-f-10": 6, "mn-metal-f-20": 9, "mn-pgm-f-3": 1}
    asms = []
    for label, n in units.items():
        task, size = label.split("-")[1:3]
        asms.append({"assembly_id": label, "label": label, "unit_count": n, "health": 1.0, "blueprint": P.blueprint_for(task, size, True), "battery_kwh": 800.0 * n, "last_output_note": "metals reserves depleted" if task == "metal" else "nominal"})
    return {"tick": tick, "in_contact": True, "assemblies": asms, "kits": [], "programs": {}, "designs": sorted(P.BLUEPRINTS), "light": {"flux": 0.9, "change": None},
            "inventory": {"structural_parts": 617.0, "avionics": 13.6, "metals": 27.0, "pgms": pgms, "rare_earths": 1956.0, "refined_rare": 594.0}, "left": {"pgms": pgms_left, "rare_earths": 355_000.0}}


SITE = dict(next(x for x in LIVE["expeditions"] if x["name"] == "methane-4")["mine"], node="site:ast_m_0181")
MEM = {"alloy": True, "refined": True, "nozzles": True, "gone": ["metals", "regolith", "silicon"]}


def test_the_live_mine_goes_on_from_its_store_when_the_ground_is_empty():
    empty = view(0.0)
    for a in empty["assemblies"]:
        if "-pgm-" in a["label"]:
            a["last_output_note"] = "pgms reserves depleted"
    old = P.plan(dict(SITE, pgm_stock=0), empty, dict(MEM))
    new = P.plan(SITE, empty, dict(MEM))
    assert old[1]["spent"] and not new[1]["spent"] and "refine" in new[0][-1][1]
    empty["inventory"]["pgms"] = P.PGM_LAST - 1
    assert P.plan(SITE, empty, dict(MEM))[1]["spent"]           # nothing left to feed the recipe: the end, as before


def test_idle_metal_drills_bring_in_what_rivals_take():
    mem = dict(MEM, ebb=[[80, 480_000]])
    acts, got = P.plan(SITE, view(280_000.0), mem)
    assert got["hoard"] and "pgm" in acts[-1][1]
    turned = {a["assembly_id"] for a in acts[0][0] if "mine_pgm_v7" in repr(a)}
    assert "mn-metal-f-20" in turned and "mn-rare-f-10" not in turned
    quiet = P.plan(SITE, view(280_000.0), dict(MEM, ebb=[[80, 280_000]]))[1]
    assert not quiet["hoard"]


def test_only_the_missions_that_refine_for_metals_carry_it():
    assert all(("pgm_stock" in m) == ("rare_metals" in m) for m in (x.get("mine") or {} for x in LIVE["expeditions"]))


def test_the_mine_as_it_stalled_live_starts_again():
    """ast_m_0181 at tick 160,040: called spent, its refineries on the program that stops at a tenth of the store, no metals, nothing moving."""
    v = view(0.0, tick=160_100, pgms=1439.0)
    for a in v["assemblies"]:
        if "-pgm-" in a["label"]:
            a["last_output_note"] = "pgms reserves depleted"
        if "-refine-" in a["label"]:
            a["site_autonomy_program_id"] = P.program_for("refine", True)
    v["inventory"].update(metals=0.0, rare_earths=4709.0, refined_rare=2290.0, structural_parts=885.0, avionics=59.7)
    acts, mem = P.plan(SITE, v, dict(MEM, gone=["metals", "pgms", "regolith", "silicon"], spent=True))
    bound = {a["assembly_id"] for a in acts[0][0] if "mine_strip_v15" in repr(a)}
    assert not mem["spent"] and {"mn-refine-s-4", "mn-refine-f-30"} <= bound and "refine" in acts[-1][1]
