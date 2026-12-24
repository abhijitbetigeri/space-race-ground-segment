import json
from pathlib import Path

from company import bodies, routes
from tools import asteroid_expansion as X

HERE = Path(__file__).parent / "fixtures"


def test_a_burst_ends_after_a_rest_and_small_ones_are_left_out():
    s = [(0, 0.0, 0.0), (25, 50e6, 20e3), (50, 150e6, 50e3), (100, 149e6, 50e3), (160, 148e6, 50e3), (185, 149e6, 52e3), (300, 149e6, 52e3), (325, 249e6, 152e3)]
    first, second = X.waves(s)
    assert (first["from"], first["to"], first["tonnes"], first["hardware_usd"]) == (0, 50, 50e3, 150e6)
    assert first["usd_per_t"] == 3000 and first["peak_usd_per_tick"] == 4e6
    assert (second["from"], second["to"], second["usd_per_t"]) == (300, 325, 1000)       # the 2,000 t between them are below SMALL


def test_a_short_pause_does_not_split_a_burst_and_no_mining_is_no_burst():
    s = [(0, 0.0, 0.0), (25, 1e6, 20e3), (75, 1e6, 20e3), (100, 2e6, 40e3)]
    assert len(X.waves(s)) == 1
    assert X.waves([(0, 5.0, 7.0), (100, 9.0, 7.0)]) == [] == X.waves([])


def test_every_flight_listed_is_one_the_service_would_take():
    nodes = json.loads((HERE / "nodes.json").read_text())
    known = {n["id"]: n for n in (nodes["nodes"] if isinstance(nodes, dict) else nodes)}
    x = json.loads((HERE / "ast-s-0169.json").read_text())["ast_s_0169"]
    known["ast_s_0169"] = bodies.node(x)
    ok = X.flights(known, "ast_s_0169", 147_200, end=151_200)
    assert ok
    spec = dict(X.TERMS, dest="ast_s_0169")
    for dv, t, h in ok:
        assert t >= 147_300 and routes.arrival(t, h) <= 151_200 - 450
        assert routes.fits(spec, X.PAYLOAD, dv) and routes.lands(spec, X.PAYLOAD, h)


def test_a_build_limit_never_helps():
    x = json.loads((HERE / "ast-s-0169.json").read_text())
    snap = {"discovered_asteroids": x, "intel": {"ast_s_0169": {"revealed_deposits": {"regolith": 1.45, "rare_earths": 1.18}}}}
    known = {"ast_s_0169": bodies.node(x["ast_s_0169"])}
    free, held = (X.mine(snap, known, "ast_s_0169", 0.7, ticks=150, builds=b)[-1] for b in (X.NO_LIMIT, 3))
    assert 0 < held < free
