import json
import sqlite3

import pytest

from tools import recovery_audit as audit


def fixture(path):
    db = sqlite3.connect(path/"frozen.db")
    db.execute("create table orders(tick integer,state text,actions text,receipts text)")
    action = dict(kind="repair_assembly",assembly_id="test")
    failed = dict(ok=False,tick=200001, summary=(
        "off-Earth robotic repair at 'malapert_ridge' requires 15.0 kWh power (have 0.0 kWh battery + 0.0 kWh grid)"))
    success = dict(ok=True,tick=200003,summary="restored test to 25% (+25%, 15 kWh)")
    for tick, state, answers in [(200000,"failed",[failed]),(200001,"done",[]),(200002,"done",[success])]:
        db.execute("insert into orders values (?,?,?,?)",(tick,state,json.dumps([action]),json.dumps(answers)))
    db.commit()
    db.close()
    obs = dict(tick=200004,node="malapert_ridge",factory_battery_kwh=0,packed_kits=0)
    feed = dict(tick=200003,public_utilities=[])
    cat = dict(tick=200003,processes=dict(physics=dict(power_beam_efficiency=.82)),
               modules=[dict(kind="power_beamer",beam_capacity_kw=140.)])
    for name,row in zip(("mission-observation","rfps","catalog"),(obs,feed,cat)):
        (path/(name+".json")).write_text(json.dumps(row))
    return path/"frozen.db"


def test_refresh_handles_new_receipts_without_assuming_zero_health(tmp_path):
    ledger = fixture(tmp_path)
    before = ledger.read_bytes()
    report = audit.review(tmp_path,ledger)
    r = report["receipts"]
    assert ledger.read_bytes()==before
    assert r["order_cutoff"]==200002 and r["last_success_after_failure_tick"]==200003
    assert r["lowest_inferred_percent"]==0 and r["zero_health_eligible"] is None
    assert r["unmatched_batches"]==1 and report["site"]["deficit"]==15
    assert report["beam_scenario"]["source_kwh"]==pytest.approx(15/.82,abs=.0001)
    assert report["decision"]=="hold" and report["approved_usd"]==0


def test_stale_site(tmp_path):
    ledger = fixture(tmp_path)
    (tmp_path/"rfps.json").write_text(json.dumps(dict(tick=200100,public_utilities=[])))
    result = audit.review(tmp_path,ledger)
    assert result["site"] is None and result["beam_scenario"] is None
    assert set(result["stale"])=={"site","catalog","ledger"}


def test_unknown_charge(tmp_path):
    ledger = fixture(tmp_path)
    (tmp_path/"mission-observation.json").write_text(json.dumps(dict(tick=200004,node="malapert_ridge")))
    result = audit.review(tmp_path,ledger)
    assert result["site"]["battery"] is None and result["beam_scenario"] is None


def test_the_sunlight_at_the_site_is_reported(tmp_path):
    ledger = fixture(tmp_path)
    assert audit.review(tmp_path,ledger)["site"]["sunlight"] is None
    cat = json.loads((tmp_path/"catalog.json").read_text())
    (tmp_path/"catalog.json").write_text(json.dumps(dict(cat,nodes=[dict(id=audit.SITE,solar_flux=.97)])))
    assert audit.review(tmp_path,ledger)["site"]["sunlight"]==.97
