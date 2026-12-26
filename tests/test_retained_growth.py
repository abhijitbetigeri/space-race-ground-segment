import json
import sqlite3

import pytest

from company import longevity, mine, routes
from tests.test_growth_discovery import BODY, REC, MOD
from company import mine as P
def asm(task, n, health, units=200):
    return {"assembly_id": f"asm-{task}-{n}", "label": f"mn-{task}-f-{n}", "blueprint": P.blueprint_for(task), "unit_count": units, "health": health,
            "battery_kwh": 2550.0 * units, "site_autonomy_program_id": P.program_for(task), "policy": {"enabled": True}, "last_output_note": "nominal"}


SITE = {"node": "site", "grades": {"regolith": 1.19, "rare_earths": 0.97}, "dark_ticks": 28, "switch_units": 200, "night_units": 200, "preserve": {"below": 0.94}}


def look(assemblies, stock, loss=0.5, tick=100, until=5000, site=None):
    view = {"tick": tick, "in_contact": True, "light": {"flux": 1.0, "change": None}, "inventory": dict(stock), "assemblies": assemblies, "kits": [], "programs": {},
            "refusals": [], "loss_ahead": loss, "until": until}
    batches, mem = P.plan(dict(SITE, **(site or {})), view, {})
    acts = [a for b, _ in batches for a in b]
    return [a["assembly_id"] for a in acts if a["kind"] == "repair_assembly"], sum(a.get("add_units", 1) for a in acts if a["kind"] in ("expand_facility", "build_assembly")), mem



from tools import retained_growth as rg


def test_paired_reserve_respects_both_materials():
    rows = [dict(units=10, health=.8, parts=13.3, avionics=1.83),
            dict(units=200, health=.04, parts=13.3, avionics=1.83)]
    amounts = longevity.paired_reserve(rows, .05)
    assert amounts == pytest.approx({"structural_parts": .51*13.3*2.5, "avionics": .41*1.83*2.5})


def test_paired_mode_opt_in_and_reserves_new_banks():
    fleet = [asm("parts", 1, 1), asm("bank", 1, 1, units=10)]
    site = {"preserve": {"paired": True}}
    stock = dict(structural_parts=10000, avionics=200)
    _, built, mem = look(fleet, stock, .25, site=site)
    bank = mine.BLUEPRINTS["mn_bank_v3"]["bom"]
    assert 0 < built < look(fleet, stock, .25)[1]
    for commodity, factor in longevity.REPAIR_INPUTS.items():
        left = stock[commodity]-built*bank[commodity]*(1+factor*.25)
        assert left >= mem["paired_reserve_t"][commodity] - .001
    assert not look(fleet, stock, None, site=site)[1]
    assert not look(fleet, stock, float("nan"), site=site)[1]
    assert not look(fleet, dict(stock, avionics=1), .25, site=site)[1]


def test_paired_mode_honors_rules_and_does_not_charge_repairs_twice(monkeypatch):
    fleet = [asm("parts", 1, 1), asm("bank", 1, .8)]
    site = {"preserve": {"paired": True}}
    decide = mine.bridge.decide_many

    def guard(kind, questions):
        if kind == "reserve":
            return [{"allow": True}, {"allow": False}]
        return decide(kind, questions)

    monkeypatch.setattr(mine.bridge, "decide_many", guard)
    fixed, built, mem = look(fleet, dict(structural_parts=9e3, avionics=1e4), 0, site=site)
    assert fixed == ["asm-bank-1"] and built == 0
    assert mem["paired_reserve_t"] == {"structural_parts": 0, "avionics": 0}


def test_calibrated_material_comparison():
    body = dict(BODY, commodity_reserves_t=dict(metals=442255.62256,
                pgms=1124091.8063, thorium_isotopes=557601.8038, rare_earths=587065.3086))
    out = rg.compare(body, REC, MOD)
    case = out["matched"]["0.25"]
    assert case["delta_full"] == pytest.approx(670684517, abs=3)
    assert case["delta_half"] < 0 and .5 < case["break_even_completion"] < 1
    assert case["no_damage_delta"] < 0
    assert out["extra_25"]["0.25"]["delta_full"] == pytest.approx(1907555230, abs=3)
    capped = rg.compare(body, REC, MOD, 10000)["matched"]["0.25"]
    assert 0 < capped["extracted_t"] <= 10000
    assert capped["full"] < case["full"]


def test_receipt_counts_only_aligned_asteroid_repairs():
    db = sqlite3.connect(":memory:")
    db.execute("create table orders(tick, reason, state, actions, receipts)")
    for site, state, ok in (("ast_m_a", "done", True), ("ast_m_a", "failed", False),
                             ("ast_m_a", "sent", False), ("moon", "done", True)):
        r = dict(ok=ok, tick=100, summary="robotic repair restored asm-1 to 100% (+14%, 5 kWh)"
                 if ok else "requires 50t structural_parts")
        db.execute("insert into orders values(?,?,?,?,?)",
                   (99, "site:"+site+":0:0", state, '[{"kind":"repair_assembly"}]', json.dumps([r])))
    assert rg.audit(db, 100) == dict(restored=1, rejected=1, unknown=0, unmatched_batches=1,
                                    reasons={"structural_parts": 1})


def test_serial_shortlist_does_not_duplicate_reserves_or_overlap():
    def row(name, start, tonnes, ok=True):
        return dict(body=name, prepare=start, lands=start+5, eligible=ok, tonnes=tonnes)
    options = [row("a", 1, 100), row("a", 20, 100), row("b", 6, 80),
               row("b", 10, 70), row("c", 18, 900, False)]
    assert rg.schedule(options) == [options[0], options[3]]
    assert rg.schedule(options, 100) == [options[0]]


def test_launch_reserve_cannot_be_bypassed(monkeypatch):
    monkeypatch.setattr(routes, "table", lambda *a: [(2, 1000, 1000)])
    monkeypatch.setattr(routes, "keeps", lambda *a: False)
    spec = {"from": "leo_freeflyer", "tof_hours": [800,3000,100], "land": True,
            "max_tankers": 6, "cargo": {"avionics": 5}}
    assert rg.flights({}, "ast_m_a", 100, 3000, spec) == []
