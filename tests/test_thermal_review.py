import json
import sqlite3

import pytest

from tools import thermal_review as tr


def test_replay():
    snapshot = json.loads((tr.ROOT/"plan/thermal-results.json").read_text())
    assert tr.report(snapshot["receipts"]) == snapshot
    assert snapshot["receipts"]["zero_health_eligible"] is None


def test_cycles():
    assert tr.cycle(1,0)["minimum_kwh"] == pytest.approx(3.28)
    assert not tr.cycle(1,0)["reserve_pass"]
    assert tr.cycle(3,3,phase=54)["first_shortfall"] == 0
    assert tr.cycle(3,3,sunlight=.75,usable=.8,dark_extra=4)["reserve_pass"]
    assert not tr.cycle(7,20)["reserve_pass"]
    with pytest.raises(ValueError):
        tr.cycle(8,3)


def test_audit(tmp_path):
    file = tmp_path/"orders.db"
    db = sqlite3.connect(file)
    db.execute("create table orders(tick int,actions text,receipts text)")
    action = dict(kind="repair_assembly")
    receipt = dict(ok=True,summary="robotic repair restored xyz to 92% (+25%, 10 kWh)")
    for t, batch in [(1,[action]),(2,[action, action]),(tr.CUTOFF+1,[action])]:
        db.execute("insert into orders values(?,?,?)",(t,json.dumps(batch),json.dumps([receipt])))
    db.commit()
    db.close()
    result = tr.audit(file)
    assert result["parsed_successes"] == 1
    assert result["lowest_inferred_percent"] == 67
    assert result["zero_health_eligible"] is None


@pytest.mark.parametrize("capacity",[.1,.2,.3])
def test_cold_start(capacity):
    day = tr.transient(3,0,capacity)
    assert day["passed"] and day["min_k"]>=238
    assert day["min_second_cycle_kwh"]>=204
    assert tr.transient(3,54,capacity)["freeze_tick"] is not None
    assert not tr.transient(1,0,capacity)["passed"]
    assert not tr.transient(3,0,capacity,max_heater=0)["passed"]


def test_payload_trade():
    baseline, full, silicon, bare = tr.payload_screen()
    assert {r["tankers"] for r in (baseline, full, silicon, bare)}=={4}      # the full load took a fifth while each km/s was charged 1.2 times
    assert full["payload_t"]==baseline["payload_t"]+4
    assert bare["proxy_cost"]<silicon["proxy_cost"]<full["proxy_cost"]
