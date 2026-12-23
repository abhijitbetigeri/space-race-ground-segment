import json
import sqlite3
import pytest
from company.capital import price
from tools import podium, podium_trials


def test_net_hurdle_and_expiry():
    view=dict(us="a",target="b",rows=[
        dict(key="a",rate=100),dict(key="b",name="other",rate=110,gap=1000,closing=-10)])
    case=dict(grade="medium",reserves=500000,cadence=2,ticks=100,delta=dict(bom=2100))
    out=podium.hurdle(view,100,[case])
    assert out["target_rate"]==121 and out["residual"]==2000
    assert out["scenarios"][0]["after"]==-100
    assert podium.hurdle(view,99,[case])["scenarios"][0]["after"] is None
    assert podium.hurdle(view,0,[]) is None


def test_matched_costs():
    with sqlite3.connect(":memory:") as db:
        db.execute("create table commitments(name,spent,state,reason,tick)")
        db.execute("create table orders(commitment,state,actions,receipts,cost)")
        for name,state,text in [("a","closed","built rocket for $1,300"),("b","closed","unpriced"),("c","open","built for $200")]:
            db.execute("insert into commitments values(?,?,?,'Supply flight to leo',30)",(name,1000,state))
            db.execute("insert into orders values(?,'done',?,?,1)",(name,json.dumps([dict(kind="build_assembly")]),
                        json.dumps([dict(ok=True,summary=text)])))
        a=podium.supply_audit(db,32)
        assert a["recorded"]==1300 and a["matched"]==a["excluded"]==1 and a["estimated"]==1000
        assert podium.supply_audit(db,32,2)["matched"]==0


def test_price_and_conservation():
    sector=dict(tick_world_supply=947.5897244739483,demand_capacity=628.3382485580112,base_price_usd=620)
    assert price(sector)==pytest.approx(222.90479130736318)
    assert price(sector,-1000)==620
    assert podium_trials.compare("medium",0,2,60)["sets"]==0
