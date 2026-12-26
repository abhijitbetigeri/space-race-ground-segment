"""A site where no machine can repair is asked once per hundred ticks, not on every look; what else its planner orders still goes out."""
from types import SimpleNamespace

from company import mining
from company.dispatcher import Result

NO = "off-Earth repair at 'x' requires co-located robotic capability (Fabricator, ShipyardCore, or FrameMobile rover)"
FIX, GROW = ([{"kind": "repair_assembly", "assembly_id": "a"}], "Repair"), ([{"kind": "build_assembly"}], "Grow")


def sent(monkeypatch, answer, batches, ticks):
    kv, out = {}, []
    ledger = SimpleNamespace(get=lambda k, d=None: kv.get(k, d), set=kv.__setitem__, note=lambda *a: False)
    send = lambda **k: out.append((k["tick"], k["actions"][0]["kind"])) or Result("done", [{"ok": k["actions"][0]["kind"] != "repair_assembly" or not answer, "summary": answer}])  # noqa: E731
    monkeypatch.setattr(mining.mine, "plan", lambda *a: (batches, {}))
    monkeypatch.setattr(mining.mine, "rows_of", lambda view: [])
    monkeypatch.setattr(mining, "loss_ahead", lambda *a: 0.0)
    monkeypatch.setattr(mining.longevity, "epoch_end", lambda t: 171_360)
    m = object.__new__(mining.MiningPlanner)
    m.l, m.d, m.name, m.log = ledger, SimpleNamespace(send=send), "mine", lambda *a, **k: None
    for t in ticks:
        v = SimpleNamespace(tick=t, blueprints={}, assemblies=[], kits=[], nodes={}, site_sw={}, cfg={}, in_contact=lambda n: True, inventories={}, macro={})
        m._site(v, {"node": "x"})
    return out


def test_a_refused_repair_rests_for_a_hundred_ticks_and_nothing_else_does(monkeypatch):
    out = sent(monkeypatch, NO, [FIX, GROW], range(0, 201, 5))
    assert [t for t, k in out if k == "repair_assembly"] == [0, 100, 200] and len([1 for _, k in out if k == "build_assembly"]) == 41


def test_another_refusal_or_none_changes_nothing(monkeypatch):
    for answer in ("", "not enough structural parts"):
        assert len(sent(monkeypatch, answer, [FIX], range(0, 101, 5))) == 21
