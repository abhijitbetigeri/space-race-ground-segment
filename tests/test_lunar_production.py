import json
import sqlite3


from tools import lunar_production as lp

CARGO = dict(structural_parts=6.0, silicon=4.0, avionics=5.1)


def test_mass_and_energy_and_sensitivity():
    model=lp.forecast(json.dumps(CARGO))
    assert model["missing"]=={"structural_parts":27.1,"avionics":0}
    assert model["copy"]=={"structural_parts":47.4,"avionics":6.89}
    assert model["cases"][0]["growth"]["units"]==1
    assert model["cases"][0]["delta"]["import"]==0
    for row in model["cases"]:
        for run in (row["base"],row["growth"]):
            assert run["mass_error"]<1e-6 and abs(run["energy_error"])<1e-5
            assert all(t>=0 for t in run["inventory"].values())
            for c,t in model["copy"].items():
                assert run["made"].get(c,0)+1e-6>=t*run["copies"]
        assert row["base"]["copies"]==0
        assert row["delta"]["bom"]==round(row["growth"]["values"]["bom"]-row["base"]["values"]["bom"],2)
    dark=[r for r in model["cases"] if r["phase"]==54]
    assert len(dark)==6 and all(r["growth"]["units"]==1 and not r["growth"]["made"] for r in dark)      # landing at nightfall kills the factory
    medium=next(r for r in model["cases"] if r["grade"]=="medium" and r["salvage"])
    assert medium["growth"]["copies"]>0
    assert medium["growth"]["milestones"]["copy"]>medium["growth"]["milestones"]["avionics"]
    assert medium["delta"]["zero"]<medium["delta"]["bom"]<medium["delta"]["import"]


def test_receipt_matching_and_control():
    site="malapert_ridge"
    mission=dict(site=site,down=9)
    with sqlite3.connect(":memory:") as db:
        db.execute("create table orders(key,tick,actions,receipts,state,planner)")
        def add(i,act,ok=True,state="done"):
            action=dict(act,use_local_fabrication=True)
            receipt=dict(tick=i,ok=ok,created_id="miner1")
            db.execute("insert into orders values(?,?,?,?,?,?)",
                       (f"mine-{site}-{i}-0",i,json.dumps([action]),json.dumps([receipt]),state,"mine"))
        build=dict(kind="build_assembly",blueprint_id=lp.RIGS["ore"],node_id=site)
        add(7,build)
        add(10,dict(build,node_id="leo"))
        add(11,build,False)
        add(12,build)
        add(13,dict(kind="expand_facility",assembly_id="miner1",add_units=2))
        add(14,dict(kind="expand_facility",assembly_id="unrelated",add_units=50))
        add(15,build,state="open")
        mission["builds"]=lp.builds(db,mission)
    assert [e["tick"] for e in mission["builds"]]==[12,13]
    zero=dict(assets=0,inventory=0,sales=0,expenses=0)
    record=dict(start=10,end=15,isolated=True,complete=True,site=site,units_added=3,
                receipts=[e["receipt"] for e in mission["builds"]],before=dict(zero,inventory=100),
                after=dict(zero,assets=200,expenses=10),control_before=zero,control_after=dict(zero,sales=130))
    result=lp.appraisal(record,mission,16)
    assert result["net"]==-40 and result["per_tick"]==-8
    for changes in (dict(receipts=[]),dict(receipts=record["receipts"]*2),dict(units_added=4),
                    dict(site="other"),dict(complete=False),dict(isolated=False),dict(end=18),
                    dict(after=dict(zero,sales=float("nan")))):
        assert lp.appraisal(dict(record,**changes),mission,16)["net"] is None
    assert lp.appraisal(record,{},16)["net"] is None
