from company import mine as m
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





def test_receipt_margin_expires_and_does_not_order_scrap():
    refusal = "off-Earth robotic repair at 'site:ast_s_0026:0.0:0.0' requires 254.92t structural_parts (have 151.92t)"
    assert m.refit_margin([refusal], 119, 100) == 103
    assert m.refit_margin([refusal], 120, 100) == 0
    assert m.refit_margin(["power"], 101, 100) == 0
    site = dict(node="site", dark_ticks=28, refit={"groups": {}})
    view = dict(tick=110, inventory={"structural_parts": 360, "avionics": 200},
                assemblies=[asm("bank", 1, .74)], refusals=[refusal], light={"flux":1.1})
    batches, mem = m.plan(site, view, {"spent":True, "sent_tick":100})
    assert not batches and mem["refit_margin_t"] == 103
    batches, mem = m.plan(site, dict(view,tick=120), mem)
    assert [a["kind"] for b,_ in batches for a in b] == ["repair_assembly"]


def test_ordinary_repair_cannot_consume_more_parts_than_reserved():
    fleet = [asm("bank", 1, .7)]
    site = {"preserve":None}
    assert not look(fleet, dict(structural_parts=300, avionics=100), site=site)[0]
    assert look(fleet, dict(structural_parts=340, avionics=100), site=site)[0]


def test_reserve_does_not_charge_same_repair_twice():
    fleet = [asm("parts", 1, 1), asm("bank", 1, .8)]
    ids, built, mem = look(fleet, dict(structural_parts=300, avionics=100), loss=0)
    assert ids == ["asm-bank-1"] and built > 0 and mem["reserve_t"] == 0


def test_no_debit_for_orders_over_limit():
    rows = [dict(id=i, bp="mn_bank_v3", units=1, health=.7, a={"health":.7}) for i in range(41)]
    stock = dict(structural_parts=1000, avionics=1000)
    assert len(m._repairs(rows, stock)) == 40
    assert abs(stock["structural_parts"] - (1000 - 40*.51*.25*13.3)) < 1e-8


def test_switch_rejects_more_yield_with_lower_total_value():
    from tools.yield_trials import select
    ref = dict(body="mine", wear=1, switch=300, end_usd=200, gross_per_t=10)
    early = dict(ref, switch=150, gross_per_t=11, end_usd=199)
    assert select([ref,early])["switch"] == 300
    assert select([ref,dict(early,end_usd=201)])["switch"] == 150


def test_progress_separates_estimated_hardware_from_score():
    import sqlite3
    from tools.nev_progress import progress
    db = sqlite3.connect(":memory:")
    db.executescript("""
    CREATE TABLE decisions(tick,checked);
    INSERT INTO decisions VALUES(100,0),(125,125);
    CREATE TABLE standings(tick,scores);
    INSERT INTO standings VALUES(200,'{"us":{"rank":5,"nev":100,"belt":6}}'),
                                (100,'{"us":{"rank":5,"nev":120,"belt":6}}');
    CREATE TABLE kv(k,v);
    INSERT INTO kv VALUES('mine:site:ast_s_1:report','{"tick":200,"value_usd":80,"parts_t":3,"parts_needed_t":6,"covered":0.5,"loss_ahead":0.1}'),
                         ('mine:site:ast_s_1:track','[[100,100]]');
    """)
    report = progress(db, db, "us")
    assert report["nev_delta"] == -20 and report["mined_t"] == 0
    assert report["seconds_per_tick"] == 5
    assert report["sites"][0]["estimated_hardware_delta"] == -8
    db.close()
