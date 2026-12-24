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
    day = tr.transient(4,0,capacity)
    assert day["passed"] and day["min_k"]>=238
    assert day["min_second_cycle_kwh"]>=272
    three = tr.transient(3,0,capacity)                      # stays warm, but short of the reserve
    assert not three["passed"] and three["min_k"]>=238 and 0<three["min_second_cycle_kwh"]<204
    assert tr.transient(4,54,capacity)["freeze_tick"] is not None
    assert not tr.transient(1,0,capacity)["passed"]
    assert not tr.transient(4,0,capacity,max_heater=0)["passed"]
    assert not tr.transient(4,0,capacity,stowed=False)["passed"]


def test_the_dark_site_is_as_cold_as_measured():
    """Unpacked at tick 135837, fourteen ticks before sunrise, the lost factory took its first damage about eight ticks later."""
    book = json.loads((tr.ROOT/"company/evidence.json").read_text())["missions"]["lunar-mine"]
    assert tr.DARK_K==book["surroundings of a machine at night, kelvin"]["seen"]
    heat = (tr.mine.SOAK+tr.mine.SOAK_T*15.7)/15.7          # as fitted to its last readings
    lost = tr.transient(1,68,heat,initial=290.)
    assert 7<=lost["freeze_tick"]<=9 and lost["min_k"]<195
    assert tr.heat_floor(banks=3)==3.7


def test_the_seed_factory_outlasts_the_night():
    row = tr.screen(lambda b: tr.heat_floor(banks=b,**tr.SEED),**tr.SEED)[2]
    assert row["base"]["reserve_pass"] and row["base"]["minimum_kwh"]>900
    assert row["stress"]["first_shortfall"] is None and not row["stress"]["reserve_pass"]


def test_payload_trade():
    baseline, full, silicon, bare = tr.payload_screen()
    assert {r["tankers"] for r in (baseline, full, silicon, bare)}=={4}      # the full load took a fifth while each km/s was charged 1.2 times
    assert full["payload_t"]==baseline["payload_t"]+4
    assert bare["proxy_cost"]<silicon["proxy_cost"]<full["proxy_cost"]
