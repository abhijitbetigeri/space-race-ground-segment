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
