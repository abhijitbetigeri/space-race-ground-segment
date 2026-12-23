"""The small-body mission table: the ship against its receipts, and the order and safety of what the table offers."""
import math

import pytest

from company import astro
from tools import asteroid_mission as A

FIRST = 136_820


def test_one_dry_mass_explains_both_departure_receipts():
    dry = A.SHIPS["heavy"][0]
    for dv, reserve, cruise in ((5.831, 33.5, 226.8), (4.891, 35.5, 172.16)):
        assert (dry + 26.2 + reserve) * math.expm1(dv / A.VE) == pytest.approx(cruise, rel=0.005)


def test_reserve_room_is_the_edge_of_the_tank():
    dry, tank = A.SHIPS["heavy"]
    room = A.reserve_room(5.0, "1.20")
    assert (dry + A.PAYLOAD_T + room) * math.expm1(1.2 * 5.0 / A.VE) + room == pytest.approx(tank)
    assert A.reserve_room(5.0, "1.42") < room < A.reserve_room(5.0, "doc")


def test_the_tanks_refuse_what_they_cannot_hold():
    assert A.fuel(5.0, 700, "1.20") and A.fuel(9.0, 700, "doc") is None
    assert A.fuel(7.5, 500, "doc") and A.fuel(7.5, 3000, "doc") is None                  # the landing hydrogen boils off
    assert A.fuel(6.2, 1000, "1.20", loss=A.LH2_LOSS[0]) and A.fuel(6.2, 1000, "1.20", loss=A.LH2_LOSS[1]) is None
    assert A.fuel(5.8, 800, "1.42") is None and A.fuel(5.8, 800, "1.42", "stretched")


def test_no_flight_survives_an_arrival_burn_from_the_tanks():
    x = A.earliest(A.routes("nea_kamooalewa", FIRST, FIRST + 1000), "doc")
    leg = astro.transfer(A.M.CAT, "leo_freeflyer", "nea_kamooalewa", x[1], x[2])
    assert leg.dv_total == pytest.approx(x[3]) and leg.arrive_tick == x[0]
    assert not A.late_burn(leg.dv_dep, leg.dv_arr, x[0] - x[1], "doc")


def test_the_hop_rule_is_the_one_that_fits_the_moon_receipts():
    """The same formula on Earth and Moon, where astro._Hop reproduces the charges."""
    r = astro._Route(A.M.CAT, "leo_freeflyer", "llo_depot")
    assert sum(r.hop.burns) == pytest.approx(4.569, rel=0.003)
    dv, slow = A.hop("mars_phobos")
    mu, au = astro.MU["sun"], astro.AU_KM
    assert slow == pytest.approx(math.pi * math.sqrt((au * (1 + 1.5237) / 2) ** 3 / mu) / 3600, rel=0.002)
    assert dv > 2.94 + 2.65 + 3.1                                                       # both Hohmann burns and the climb from low orbit
    out = A.hop_routes("nea_apophis", FIRST)
    assert all(a[3] >= b[3] for a, b in zip(out, out[1:]))                              # slower is never dearer


def test_sunlight_is_the_catalogues():
    """No night in the published figure: it is the distance to the Sun and nothing else."""
    nodes = [n for n in A.M.CAT["nodes"] if n["id"].startswith("nea_")]
    assert len(nodes) >= 8
    for n in nodes:
        assert A.flux(n["id"], A.M.CAT["tick"]) == pytest.approx(n["solar_flux"], rel=0.01)


def test_the_seed_grows_keeps_its_mass_balance_and_repeats():
    a, b = (A.mine(lambda t: A.DIM[0], A.DIM[1], 700, "moon-like") for _ in range(2))
    assert a["worth"] == b["worth"] and a["units"] > 500
    assert abs(a["tonnes_off"]) < 1e-3 * a["ore_t"]
    assert A.nev(a, 700) > 0 > A.nev(a, 1)


def test_without_rare_earths_the_seed_is_lost_money(monkeypatch):
    monkeypatch.setitem(A.MINES, "none", (0.9, 0.0, 700_000.0, 3))
    assert A.nev(A.mine(lambda t: 1.0, 200.0, 600, "none"), 600) < 0


def test_rows_are_ordered_by_their_worst_case():
    row = lambda name, **left: {"target": name, "flights": {k: {"left": v, "left_if_leaky": v} for k, v in left.items()}}
    everywhere = row("a", **{c: 1500 for c in A.FACTOR})
    fast_once = row("b", doc=4000, hop=4000)
    better = row("c", **{c: 1600 for c in A.FACTOR})
    assert [r["target"] for r in sorted([fast_once, everywhere, better], key=A.worst_first, reverse=True)] == ["c", "a", "b"]


@pytest.mark.parametrize("dest", ["nea_kamooalewa", "nea_bennu", "nea_ryugu"])
def test_a_probe_can_never_leave(dest):
    p = A.probe(dest, FIRST)
    dry, tank = A.SHIPS["heavy"]
    assert all(dry * math.expm1(v / A.VE) > 1.3 * tank for v in p["expect"].values())
