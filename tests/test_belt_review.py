import json
import pytest
from tools import belt_review as b


def read(name):
    return json.loads((b.ROOT/f"plan/belt-{name}.json").read_text())


def test_replay():
    result = b.compare(read("search"), read("race"), speeds=())
    saved = read("results")
    for mode, row in result["best"].items():
        assert row == saved["best"][mode]
    assert result["best_direct"] == saved["best_direct"]
    assert result["decision"]=="hold" and result["approved_usd"]==0
    assert result["earliest_departure"]==136050


def test_stale():
    race = read("race")
    race["tick"]=136051
    with pytest.raises(ValueError):
        b.compare(read("search"), race)
    assert b.shifted_start(race)==136200
    with pytest.raises(ValueError):
        b.shifted_start(race, 10000)


def test_low_credit_case():
    r = read("results")
    assert r["low_credit"]["share"]==.79
    for mode, low in r["low_credit"]["delta"].items():
        assert low["materials"]<r["best"][mode]["delta"]["materials"]


def test_hurdles():
    assert b.hurdles(dict(tick=100,end=200,gap=200,closing={"fast":4,"slow":-2}))==dict(fast=0,slow=400)


def test_bad_slots():
    search = read("search")
    search["portfolio"][-1]["sites"][0]["depart"]=search["portfolio"][-1]["sites"][1]["depart"]
    with pytest.raises(ValueError):
        b.compare(search, read("race"), speeds=())
