import copy

from tools import world_state as ws

NODE = "malapert_ridge"


def order(tick, actions, answers, state="done"):
    return [f"mine-{NODE}-{tick}-0", tick, state, actions, answers]


def ok(tick, aid=None):
    return dict(ok=True, tick=tick, created_id=aid, summary=f"done {aid} {tick}")


def kit(tick, label, aid):
    return order(tick, [dict(kind="deploy_kit", label=label)], [ok(tick+1, aid)])


def rig(tick, label, aid, bp="mn_miner_s_v3"):
    return order(tick, [dict(kind="build_assembly", node_id=NODE, blueprint_id=bp, label=label, use_local_fabrication=True)], [ok(tick+1, aid)])


def more(tick, aid, units, answer=None):
    return order(tick, [dict(kind="expand_facility", assembly_id=aid, add_units=units, use_local_fabrication=True)], [answer or ok(tick+1, aid)])


def world(**kw):
    """An old mission's factory is a wreck at zero battery; its replacement works and has built machines."""
    return dict(dict(
        now=300, node=NODE, page=None, ledger_tick=298, light=dict(tick=299, flux=.5, change=20),
        observation=dict(tick=300, node=NODE, units=5, wrecks=1, factories=1, factory_battery_kwh=0.0, thermal=[], stock=dict(regolith=0, metals=52.)),
        expeditions=[dict(name="old", rocket="r1", kits=["mn-parts-s-1"], site=NODE, down=100),
                     dict(name="new", rocket="r2", kits=["mn-parts-s-2"], site=NODE, down=200)],
        alarms=[[120, "mn-parts-s-1"]], planner=dict(look=297, order=230, cap_seen=[]),
        orders=[kit(100, "mn-parts-s-1", "a1"), kit(200, "mn-parts-s-2", "a2"), rig(210, "mn-ore-s-1", "a3"), more(230, "a3", 3)]), **kw)


def page(**machines):
    base = dict(node_id=NODE, unit_count=1, health=1., battery_kwh=900., last_power_ratio=1.)
    rows = {"a1": dict(base, label="mn-parts-s-1", health=0., battery_kwh=0.), "a2": dict(base, label="mn-parts-s-2"),
            "a3": dict(base, label="mn-ore-s-1", unit_count=4)}
    for aid, change in machines.items():
        rows[aid] = dict(rows.get(aid, base), **change)
    return dict(tick=300, has_more=False, inventories={NODE: dict(regolith=0, metals=52.)}, assemblies=rows)


def by(s):
    return {a["assembly"]: a for a in s["assets"]}


def codes(s):
    return {i["code"] for i in s["issues"]}


def test_two_missions_at_one_site_keep_their_own_machines():
    for records in (world(), world(page=page())):
        s = ws.build(records)
        old, new = s["missions"]
        assert (old["units"], old["builds"]) == (dict(active=0, wrecked=1, unknown=0), 0)
        assert (new["units"], new["builds"], new["last_build"]) == (dict(active=5, wrecked=0, unknown=0), 4, 231)
        assert s["units"] == dict(active=5, wrecked=1, unknown=0) and not s["issues"]
        a = by(s)
        assert (a["a1"]["state"], a["a1"]["battery_kwh"], a["a1"]["mission"]) == ("wrecked", 0., "old")
        assert a["a2"]["state"] == "active" and a["a2"]["battery_kwh"] != 0


def test_a_missing_battery_stays_unknown():
    assert by(ws.build(world()))["a2"]["battery_kwh"] is None
    s = ws.build(world(page=page(a2=dict(battery_kwh=None, last_power_ratio=None))))
    assert by(s)["a2"]["battery_kwh"] is None and by(s)["a2"]["power_ratio"] is None and by(s)["a2"]["state"] == "active"
    s = ws.build(world(page=page(a2=dict(health=None))))
    assert by(s)["a2"]["state"] == "unknown" and s["units"] == dict(active=4, wrecked=1, unknown=1)


def test_replaying_the_same_input_counts_nothing_twice():
    records = world()
    before = copy.deepcopy(records)
    assert ws.build(records) == ws.build(records) and records == before
    twice = ws.build(world(orders=records["orders"]*2))
    again = ws.build(records)
    assert twice == again and again["attempts"]["built"] == 4


def test_shared_stock_is_counted_once():
    s = ws.build(world())
    assert s["inventory"] == dict(metals=52., regolith=0) and s["inventory_scope"] == "site"
    assert all("inventory" not in m and "stock" not in m for m in s["missions"])


def test_standing_at_the_site_names_no_owner():
    # Both factories work, so either mission could have built the drill.
    s = ws.build(world(alarms=[], observation=None))
    a = by(s)["a3"]
    assert a["mission"] is None and a["attribution"] == "ambiguous fabricator" and s["unattributed"]["unknown"] == 4
    assert all(m["builds"] == 0 for m in s["missions"]) and "unattributed" in codes(s)
    # A machine nobody has a receipt for, and a kit label two missions share.
    assert by(ws.build(world(page=page(x9=dict(label="mn-ore-f-7")))))["x9"]["attribution"] == "no receipt"
    both = world()
    both["expeditions"][0]["kits"] = ["mn-parts-s-2"]
    assert by(ws.build(both))["a2"]["mission"] is None


def test_the_wreck_date_decides_who_built():
    late = ws.build(world(alarms=[[215, "mn-parts-s-1"]]))
    assert by(late)["a3"]["mission"] is None


def test_gaps_are_named():
    assert "page incomplete" in codes(ws.build(world(page=dict(page(), has_more=True))))
    s = ws.build(world(now=400))
    assert {"site stale", "ledger stale", "light stale"} <= codes(s) and s["tick"] == 300
    s = ws.build(world(observation=None))
    assert {"site missing", "no contact"} <= codes(s) and not s["complete"] and s["units"]["active"] is None
    odd = world()
    odd["observation"]["units"] = 6
    s = ws.build(odd)
    assert "units differ" in codes(s) and {a["state"] for a in s["assets"]} == {"unknown"} and s["units"]["active"] == 6
    assert "units differ" in codes(ws.build(world(page=page(a3=dict(unit_count=2)))))


def test_refusals_and_open_orders_are_not_builds():
    no = dict(ok=False, tick=241, reason="throughput cap")
    s = ws.build(world(orders=world()["orders"]+[more(240, "a3", 2, no), order(250, [dict(kind="expand_facility", assembly_id="a3", add_units=1,
                                                                                      use_local_fabrication=True)], None, "sent")]))
    assert (s["attempts"]["asked"], s["attempts"]["built"], s["attempts"]["refused"], s["attempts"]["unresolved"]) == (7, 4, 2, 1)
    assert s["refusals"][0]["reason"] == "throughput cap" and len(s["builds"]) == 2


def test_only_like_intervals_are_compared():
    old, new = world(now=280), world()
    old["observation"] = dict(old["observation"], tick=280, units=5, stock=dict(regolith=10., metals=52.))
    a, b = ws.build(old), ws.build(new)
    change, why = ws.interval(a, b)
    assert why is None and change["ticks"] == 20 and change["stock_t_per_tick"] == dict(metals=0., regolith=-.5) and change["built"] == 0
    assert ws.interval(b, b)[0] is None and ws.interval(b, a)[0] is None
    assert ws.interval(a, ws.build(world(page=page())))[1] == "different level of detail"
    assert ws.interval(dict(a, tick=100), b)[1] == "200 ticks apart"
    gone = copy.deepcopy(b)
    gone["inventory"]["metals"] = None
    assert "metals" not in ws.interval(a, gone)[0]["stock_t_per_tick"]


def test_the_version_follows_the_facts_and_not_the_clock():
    a = ws.build(world())
    assert ws.build(world(now=310, light=dict(tick=309, flux=.1, change=10)))["input"] == a["input"]
    richer = world()
    richer["observation"] = dict(richer["observation"], stock=dict(regolith=40., metals=52.))
    assert ws.build(richer)["input"] != a["input"]
