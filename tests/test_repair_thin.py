"""A mine without avionics mends its banks with parts alone, as ast_s_0234, ast_s_0169 and ast_s_0030 have to since tick 165,800."""
import copy

import pytest

from company import longevity, mine as P
from tests.test_company import CFG
from tests.test_refit import asm
from tests.test_store import Mine

SITES = {x["name"]: x["mine"] for x in CFG["expeditions"] if (x.get("mine") or {}).get("refit") == {"groups": {}} and x["mine"].get("preserve")}
GONE = ["metals", "pgms", "rare_earths", "regolith", "silicon"]


def mine(health, others=0.90, avionics=0.7, parts=18_867.0):
    m = Mine(stock={"structural_parts": parts, "avionics": avionics, "silicon": 4694.0, "metals": 0.0, "pgms": 126.0, "refined_rare": 0.0})
    m.site = dict(copy.deepcopy(next(iter(SITES.values()))), node="site:x:0.0:0.0")
    m.asm = {a["assembly_id"]: a for a in [asm("bank", i, health) for i in range(3)] + [asm(t, 1, others, 50) for t in ("metal", "alloy", "avionics", "parts")]}
    for a in m.asm.values():
        a["site_autonomy_program_id"] = P.program_for({"parts": "alloy", "ore": "rare"}.get(P._role(a["label"])[0], P._role(a["label"])[0]))
    m.mem = {"gone": GONE, "spent": True, "alloy": True, "unit_cap": 10_000, "cap_seen": [], "alarms": [], "dug": {}}
    return m


def look(m, tick=166_300):
    view = {"tick": tick, "in_contact": True, "light": {"flux": 0.79, "change": None}, "inventory": dict(m.stock), "assemblies": copy.deepcopy(list(m.asm.values())), "kits": [], "programs": {}, "refusals": [],
            "until": longevity.CAMPAIGN_END, "loss_ahead": 0.1, "left": {}}
    batches, mem = P.plan(m.site, view, m.mem)
    return {a["assembly_id"] for b, _ in batches for a in b if a["kind"] == "repair_assembly"}, mem


def test_there_are_such_mines():
    assert len(SITES) > 5


@pytest.mark.parametrize("health", [0.67, 0.80, 0.891, 0.939])
def test_banks_are_mended_without_avionics_and_then_all_else(health):
    m = mine(health)
    ids, m.mem = look(m)
    assert {i for i in ids if "bank" in i} == {i for i in m.asm if "bank" in i}
    for i in ids:
        m.asm[i]["health"] = 1.0
    ids, _ = look(m, 166_312)
    assert {i for i in m.asm if m.asm[i]["health"] < 0.94} <= ids


def test_below_two_thirds_a_repair_still_waits_for_avionics():
    assert not {i for i in look(mine(0.60))[0] if "bank" in i}
    assert {i for i in look(mine(0.60, avionics=5000.0))[0] if "bank" in i}


def test_it_spends_no_more_parts_than_there_are():
    m = mine(0.80, parts=900.0)
    ids = {i for i in look(m)[0] if "bank" in i}
    bom = P.BLUEPRINTS[m.asm[next(iter(m.asm))]["blueprint"]]["bom"]["structural_parts"]
    assert sum(0.51 * bom * 0.2 * m.asm[i]["unit_count"] for i in ids) <= 900.0
