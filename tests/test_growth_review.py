from types import SimpleNamespace
from unittest.mock import Mock

from company.growth_review import allowed, identity
from company.ledger import Ledger
from company.service import Company
from tools.podium_trials import select_trials


def test_review_precedes_qualification_and_commit(tmp_path):
    ledger = Ledger(tmp_path / "orders.db")
    dispatcher = Mock()
    dispatcher.can_commit.return_value = True, ""
    company = Company(Mock(), ledger, {}, dispatcher=dispatcher)
    company.growth.best = lambda v: dict(cost=50, rocket="lift", reason="Tanker", tanker_for="f525")
    company._qualified = Mock()
    company._grow(SimpleNamespace(tick=42, cash=1000))
    company._qualified.assert_not_called()
    dispatcher.send.assert_not_called()
    assert ledger.reserved() == 0
    assert ledger.db.execute("select verdict from notes").fetchone()[0] == "approval_required"


def test_one_use_per_scope_and_expiry(tmp_path):
    path = tmp_path / "orders.db"
    db = Ledger(path)
    plan = dict(ground="cape", cost=40, reason="pad")
    grant = dict(scope=identity(plan), max_usd=40, expires=50)
    for wrong in (None, {}, dict(grant, expires=48), dict(grant, max_usd=39),
                  dict(grant, scope="other"), dict(grant, max_usd=float("inf"))):
        assert not allowed(db, plan, 49, wrong)
    assert not allowed(db, dict(plan, ground="other"), 49, grant)
    assert allowed(db, plan, 49, grant)
    assert not allowed(Ledger(path), plan, 50, grant)


def test_maintenance_exemption(tmp_path):
    db = Ledger(tmp_path / "orders.db")
    plan = dict(repair_supply=True, cargo={"silicon": 4}, reason="repair", cost=20)
    assert allowed(db, plan, 5, None)
    for extra in (dict(tanker_for="x"), dict(kits=["miner"]), dict(cargo={"lox": 54})):
        assert not allowed(db, dict(plan, **extra), 5, None)


def test_manifest_and_setup_slack():
    spec = dict(cargo={"silicon": 3}, kits=["mn_factory_s_v1"])
    table = dict(cargo=spec["cargo"], cases=[dict(ticks=500), dict(ticks=1000)])
    assert select_trials(table, spec, 1199) == [dict(ticks=500)]
    assert not select_trials(table, spec, 699)
    assert not select_trials(table, dict(spec, cargo={}), 2000)


def test_tanker_allowance_includes_prepositioning(tmp_path):
    from company import depot
    from tools.industry_watch import count_tankers
    db = Ledger(tmp_path / "ops.db")
    db.set("stored", {"moon-mine-2": 3, "moon-mine-1": 7})
    mission = dict(name="moon-mine-2", tankers=2)
    expected = depot.sent(db, mission)
    count_tankers(db.db, mission)
    assert mission["ahead"] == 3
    assert mission["tankers"] == expected == 5
