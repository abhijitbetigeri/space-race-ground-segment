from company import approvals
from company.ledger import Ledger

CFG = {"approved_missions": {"m": {"tankers": 3, "max_usd": 1_800_000}}}


def book(tmp_path):
    led = Ledger(tmp_path / "a.db")
    led.set("expeditions", [{"id": "f1", "name": "m"}, {"id": "f2", "name": "other"}])
    return led


def tanker(to="f1", cost=590_000.0, **more):
    return dict(tanker_for=to, cost=cost, kits=[], cargo={"lox": 40.0, "lh2": 10.0}, **more)


def test_three_tankers_and_no_more(tmp_path):
    led = book(tmp_path)
    for _ in range(3):
        assert approvals.mission(led, tanker(), CFG) == "m"
        approvals.spend(led, "m", tanker())
    assert approvals.mission(led, tanker(), CFG) is None


def test_the_amount_counts_too(tmp_path):
    led = book(tmp_path)
    for _ in range(2):
        approvals.spend(led, "m", tanker(cost=650_000.0))
    assert approvals.mission(led, tanker(cost=650_000.0), CFG) is None


def test_nothing_else_is_covered(tmp_path):
    led = book(tmp_path)
    assert approvals.mission(led, tanker("f2"), CFG) is None and approvals.mission(led, tanker(), {}) is None
    assert approvals.mission(led, dict(tanker(), kits=["x"]), CFG) is None
    assert approvals.mission(led, {"cost": 1.0, "kits": ["x"], "cargo": {}}, CFG) is None


def test_a_ship_may_carry_the_machines_named_in_its_grant_and_no_others(tmp_path):
    led, grant = book(tmp_path), {"ships": 1, "tankers": 5, "max_usd": 1_500_000, "kits": ["seed"]}
    cfg, ship = {"approved_missions": {"m": grant}}, {"expedition": "m", "cost": 700_000.0, "kits": ["seed"], "cargo": {}}
    assert approvals.mission(led, ship, cfg) == approvals.mission(led, dict(ship, kits=[{"bp": "seed"}]), cfg) == "m"
    for other in (["seed", "seed"], ["seed", "x"], ["x"]):
        assert approvals.mission(led, dict(ship, kits=other), cfg) is None
    assert approvals.mission(led, dict(tanker(), kits=["seed"]), cfg) is None           # only the ship carries it
    assert approvals.mission(led, dict(ship, cost=1_600_000.0), cfg) is None
    approvals.spend(led, "m", ship)
    assert approvals.mission(led, ship, cfg) is None


def test_one_ship_shares_the_amount_with_its_tankers(tmp_path):
    led, cfg = book(tmp_path), {"approved_missions": {"m": {"ships": 1, "tankers": 5, "max_usd": 1_500_000}}}
    ship = {"expedition": "m", "cost": 700_000.0, "kits": [], "cargo": {}}
    assert approvals.mission(led, ship, CFG) is None                                    # a grant for tankers is none for a ship
    assert approvals.mission(led, dict(ship, expedition="x"), cfg) is None and approvals.mission(led, dict(ship, kits=["k"]), cfg) is None
    assert approvals.mission(led, ship, cfg) == "m"
    approvals.spend(led, "m", ship)
    assert approvals.mission(led, ship, cfg) is None                                    # never a second ship
    assert approvals.mission(led, tanker(), cfg) == "m"
    approvals.spend(led, "m", tanker())
    assert approvals.mission(led, tanker(), cfg) is None                                # the amount is used up
