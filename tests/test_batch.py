"""How many copies to build now, against counting them one by one. Run:
    .venv/bin/python -m pytest tests/test_batch.py -q
"""
import json
import math
import random
from pathlib import Path

import pytest

from company import batch as B
from company import mine as P
from tools import industry

ROOT = Path(__file__).resolve().parent.parent
BOM = {"structural_parts": 17.8, "avionics": 2.4}


def cases(n=3000, seed=7):
    rng = random.Random(seed)
    for _ in range(n):
        bom = {c: rng.choice((0.1, 0.7, 2.0, round(rng.uniform(0.05, 20.0), 2))) for c in rng.sample(["structural_parts", "avionics", "refined_rare"], rng.randint(1, 3))}
        copies = rng.randint(0, 40)
        stock = {c: rng.choice((q * copies, q * copies + rng.uniform(0.0, 3.0) * q, rng.uniform(0.0, 40.0) * q)) for c, q in bom.items()}
        keep = {c: rng.choice((0.0, rng.uniform(0.0, 5.0) * q)) for c, q in bom.items()}
        yield stock, bom, rng.randint(0, 50), rng.randint(0, 50), keep


def test_it_is_the_largest_number_that_fits():
    for stock, bom, limit, room, keep in cases():
        fits = [n for n in range(1, 60) if n <= limit and n <= room and all(n * q + keep[c] <= stock[c] for c, q in bom.items())]
        assert B.now(stock, bom, limit, room, keep) == max(fits, default=0)


def test_neither_the_store_nor_the_reserve_is_ever_overdrawn():
    for stock, bom, limit, room, keep in cases(seed=11):
        n = B.now(stock, bom, limit, room, keep)
        assert 0 <= n <= min(limit, room)
        assert not n or all(stock[c] - n * q >= keep[c] - 1e-9 for c, q in bom.items())


def test_ten_tenths_are_not_stretched_to_one_more():
    """0.1 * 3 is a hair over 0.3: the stock decides, not the rounding."""
    assert B.now({"avionics": 0.3}, {"avionics": 0.1}, 10, 10) == 2
    assert B.now({"avionics": 0.4}, {"avionics": 0.1}, 10, 10) == 4


@pytest.mark.parametrize("stock", [{}, {"structural_parts": 500.0}, {"structural_parts": 500.0, "avionics": None},
                                   {"structural_parts": 500.0, "avionics": math.nan}, {"structural_parts": math.inf, "avionics": 9.0},
                                   {"structural_parts": 500.0, "avionics": -3.0}])
def test_a_missing_or_broken_reading_builds_nothing(stock):
    assert B.now(stock, BOM, 10, 10) == 0


@pytest.mark.parametrize("limit, room, bom", [(None, 9, BOM), (9, None, BOM), (-2, 9, BOM), (math.inf, 9, BOM), (9, 9, {}), (9, 9, {"avionics": math.nan})])
def test_an_unknown_limit_or_bill_builds_nothing(limit, room, bom):
    assert B.now({"structural_parts": 900.0, "avionics": 90.0}, bom, limit, room) == 0


def test_the_ground_is_counted_as_one_by_one():
    rng = random.Random(3)
    seen = set()
    for _ in range(600):
        stock = {c: rng.choice((0.0, rng.uniform(0.0, 60.0))) for c in ("structural_parts", "avionics", "metals", "silicon", "refined_rare", "regolith", "rare_earths")}
        ore = {"regolith": rng.uniform(0.0, 1500.0), "rare_earths": rng.uniform(0.0, 120.0)}
        keep = {"structural_parts": rng.choice((0.0, 20.0))}
        room = rng.randint(0, 40)
        good = 0
        for n in range(1, room + 1):
            dig = B.ore_for({"structural_parts": n * 17.8 + keep["structural_parts"], "avionics": n * 2.4}, stock)
            if any(dig[c] > ore[c] for c in ore):
                break
            good = n
        assert B.ahead(stock, ore, BOM, room, keep) == good
        seen.add(good)
    assert len(seen) > 15


def test_an_unknown_deposit_is_said_and_not_guessed():
    poor = {"structural_parts": 20.0, "avionics": 3.0}
    assert B.ahead(poor, None, BOM, 10) is None
    assert B.ahead(poor, {"regolith": 1e6}, BOM, 10) is None                       # rare earths were never surveyed
    assert B.ahead(poor, {"regolith": 1e6, "rare_earths": math.nan}, BOM, 10) is None
    assert B.ahead(poor, {"regolith": 0.0, "rare_earths": 0.0}, BOM, 10) == 1
    assert B.ahead({"structural_parts": 900.0, "avionics": 90.0}, None, BOM, 10) == 10   # needs no ore at all


def test_a_repair_is_served_before_another_copy():
    ore = {"regolith": 0.0, "rare_earths": 0.0}
    stock = {"structural_parts": 40.0, "avionics": 9.0}
    assert B.ahead(stock, ore, BOM, 10) == B.now(stock, BOM, 10, 10) == 2
    assert B.ahead(stock, ore, BOM, 10, {"structural_parts": 5.0}) == B.now(stock, BOM, 10, 10, {"structural_parts": 5.0}) == 1


def test_what_no_recipe_makes_must_be_in_the_store():
    bom = {"structural_parts": 1.0, "zero_g_semiconductors": 0.5}
    ore = {"regolith": 1e6, "rare_earths": 1e6}
    assert B.ore_for(bom, {}) is None
    assert B.ahead({}, ore, bom, 5) == 0
    assert B.ahead({"zero_g_semiconductors": 1.2}, ore, bom, 5) == 2
    assert B.ahead({"zero_g_semiconductors": 1.2}, None, bom, 5) is None


def test_only_assemblies_near_their_repair_hold_parts_back():
    rows = [(10, 0.80, 17.8), (4, 0.95, 20.0), (2, 0.0, 20.0), (1, None, 10.0)]
    assert B.repair_keep(rows)["structural_parts"] == pytest.approx(17.8 + 1.0)


def test_ore_matches_the_offline_model():
    rng = random.Random(9)
    for _ in range(300):
        stock = {c: rng.choice((0.0, rng.uniform(0.0, 30.0))) for c in ("structural_parts", "avionics", "metals", "silicon", "refined_rare", "regolith", "rare_earths")}
        want = {"structural_parts": rng.uniform(0.0, 90.0), "avionics": rng.uniform(0.0, 12.0)}
        theirs = industry.requirements(want, stock)[0]
        for c, x in B.ore_for(want, stock).items():
            assert x == pytest.approx(theirs.get(c, 0.0), abs=1e-6)


def test_recipes_are_the_catalog():
    path = ROOT / "docs-v2/catalog.json"
    if not path.exists():
        path = ROOT / "tests/fixtures/industry-catalog.json"
    book = [(r["inputs"], r["outputs"]) for r in json.loads(path.read_text())["recipes"]]
    for _, inputs, outputs in B.RECIPES:
        assert (inputs, outputs) in book


def test_it_agrees_with_the_planner_on_its_own_blueprints():
    rng = random.Random(5)
    for name, b in P.BLUEPRINTS.items():
        for _ in range(50):
            stock = {"structural_parts": rng.uniform(0.0, 900.0), "avionics": rng.uniform(0.0, 120.0)}
            by_hand = min(int(stock[c] / q) for c, q in b["bom"].items())
            assert B.now(stock, b["bom"], 10_000, 10_000) == by_hand, name
