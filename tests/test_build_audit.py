import json
import sqlite3
from tools import build_audit as ba


def make_db(tmp_path, sites, mismatch=False):
    path=tmp_path/"ledger.db"
    db=sqlite3.connect(path)
    db.execute("create table orders(state,actions,receipts,tick)")
    db.execute("create table history(tick primary key,nev)")
    db.executemany("insert into history values(?,?)",[(10,100),(11,170)])
    for site in sites:
        batch=[dict(kind="expand_facility",use_local_fabrication=True,add_units=2)]
        replies=[dict(ok=True,tick=11,summary=f"expanded 'test' (id) at {site} from x1 -> x3 (+2 units, +$100 basis)")]
        db.execute("insert into orders values (?,?,?,?)",("done",json.dumps(batch),
                   json.dumps([] if mismatch else replies),10))
    db.commit()
    db.close()
    return path


def control():
    return dict(site="nea_bennu",tick=11,isolated=True,control_before=100,control_after=110)


def test_isolated(tmp_path):
    path=make_db(tmp_path,["nea_bennu"])
    assert ba.audit(path)["asteroid"]["measured_appraisals"]==0
    data=ba.audit(path,[control()])
    assert data["sites"]["nea_bennu"]["accepted"][0]["measured_net_per_unit"]==30
    assert data["asteroid"]["measured_appraisals"]==1
    assert ba.audit(path,[control(),control()])["asteroid"]["measured_appraisals"]==0


def saved(path, name, rows):
    with sqlite3.connect(path) as db:
        db.execute("create table if not exists kv(k,v)")
        db.execute("insert into kv values(?,?)",(name,json.dumps(rows)))


def reading(tick, infra=0, ship=0, stock=0):
    infra+=20_000_000-6000*tick
    stock+=7_000_000-300*tick
    fleet=2_000_000-30*tick+ship
    return dict(infrastructure_value=infra,inventory_value=stock,physical_off_earth_assets_value=infra+stock+fleet)


def test_own_readings_answer_the_trial(tmp_path):
    path=make_db(tmp_path,["leo_freeflyer"])
    with sqlite3.connect(path) as db:
        db.execute("delete from history")
    assert ba.audit(path)["sites"]["leo_freeflyer"]["accepted"][0]["score"] is None
    saved(path,"experiment:trial",dict(values=[[t,"build" if t<11 else "watch",
          reading(t,infra=88*(t>=11),stock=-19*(t>=11))] for t in range(4,19)]))
    row=ba.audit(path)["sites"]["leo_freeflyer"]["accepted"][0]
    assert row["adjacent_scores"] and row["measured_net_per_unit"] is None
    assert row["score"]==dict(line="infrastructure",per_unit=44,of_list=.88,stock_per_unit=-10,net_per_unit=34)


def test_score_outvotes_visiting_ships(tmp_path):
    seen={t:reading(t,ship=80*(t>20)+290_000*(t in (17,22,23))) for t in range(12,30) if t!=20}
    r=ba.unit_score(seen,20,1,100)
    assert r["line"]=="fleet" and r["of_list"]==.8 and r["net_per_unit"] is None
    ramp={t:reading(t,ship=50_000*t*t) for t in range(12,30)}
    assert ba.unit_score(ramp,20,1,100) is None
    assert ba.unit_score({},20,1,100) is None


def test_concurrent(tmp_path):
    path=make_db(tmp_path,["nea_bennu","belt_ceres","nea_bennu"])
    data=ba.audit(path,[control()])
    assert data["asteroid"]==dict(accepted_receipts=3,peak_units_per_tick=4,
                                 simultaneous_sites=2,measured_appraisals=0)


def test_analogue(tmp_path):
    result=ba.audit(make_db(tmp_path,["leo_freeflyer"]))
    assert result["sites"]["leo_freeflyer"]["peak_units_per_tick"]==2
    assert result["asteroid"]["peak_units_per_tick"] is None


def test_mismatch(tmp_path):
    result=ba.audit(make_db(tmp_path,["nea_bennu"],mismatch=True))
    assert result["unmatched"]==1 and not result["sites"]
