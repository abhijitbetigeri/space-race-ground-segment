"""The mine at ast_m_0181, which has neither regolith nor silicon: it opens with the nozzle recipe and the designs for constant sunlight."""
import copy

import pytest

from company import bodies, mine as P
from tests import measured_world as W, test_mine_planner as T
from tests.test_company import CFG as LIVE
from tools import native_ore as N

BODY = "ast_m_0181"
SPEC = next(x for x in LIVE["expeditions"] if x["body"] == BODY)
GRADES = {"metals": 2.48, "pgms": 2.65, "rare_earths": 2.04, "regolith": 0.83}
ORBIT = {"a": 1.2998, "arg_periapsis_deg": 45.2, "e": 0.0722, "inc_deg": 0.0, "lat_deg": None, "lon_asc_node_deg": 143.26, "lon_deg": None,
         "mean_anomaly_0_deg": 309.04, "parent": "sun", "period_hours": 12989.656179539095}
LAND = 159_665


@pytest.fixture
def grown(monkeypatch):
    """(machines, hottest machine, wrecks) on the body's true orbit. `hull`: share of the 24.4 t hull won back. `fab`: share of the simulated factory output."""
    def go(hull, fab, designs=(*P.BLUEPRINTS,), ticks=420, until=10_000, **site):
        load, step, hot = N.M.Blueprint.load, N.M.Complex.step, [0.0]

        def slower(self, recipe, **k):
            kw, heat, n = load(self, recipe, **k)
            return kw, heat, n * (fab if recipe in ("fabricate_parts", "fabricate_avionics", "alloy_niobium_nozzles") else 1.0)

        def watched(self, *a, **k):
            step(self, *a, **k)
            hot[0] = max([hot[0], *(x.temp for x in self.asms if x.health > 0.05)])
        monkeypatch.setattr(N.M.Blueprint, "load", slower)
        monkeypatch.setattr(N.M.Complex, "step", watched)
        monkeypatch.setattr(T.Server, "designs", [*designs])
        monkeypatch.setattr(N, "CARGO", SPEC["cargo"])
        monkeypatch.setattr(N.P, "MAX_SITE", N.P.MAX_SITE)
        monkeypatch.setattr(N.M, "SCRAP", {"metals": 24.4 * 0.6 * hull, "structural_parts": 24.4 * 0.4 * hull + 1e-6})
        node = {"id": BODY, "kind": "asteroid", "radius_km": 0.3, "orbital_elements": ORBIT}
        node = {**node, **(W.KNOWN.get(BODY) or bodies.node(node))}
        cat, seen = {"nodes": [*(n for n in N.M.CAT["nodes"] if n["id"] != BODY), node]}, {}

        def light(t):
            k = (LAND + int(t)) // 10
            if k not in seen:
                N.A._FLUX.clear()
                seen[k] = N.A.flux(BODY, 10 * k, cat)
            return seen[k]
        mine = {k: v for k, v in copy.deepcopy(SPEC["mine"]).items() if k in ("sun", "nozzle_start", "preserve", "refit", "spare")}
        out, srv = N.run({o: float(SPEC["mine"]["least_ore_t"].get(o, 0.0)) for o in N.ORES}, {o: GRADES.get(o, 0.0) for o in N.ORES}, ticks=ticks, units=200, switch=8000,
                         nozzles=True, dark=28, look=3, orbit=light, more={**mine, **site}, stop=lambda i, o: o[-1][0] >= until)
        N.A._FLUX.clear()
        return out[-1][0], hot[0], sum(a.units for a in srv.cx.asms if a.health <= 0.05)
    return go


@pytest.mark.parametrize("hull", [0.0, 0.12, 0.25])
def test_with_the_least_ore_and_half_the_factory_output_it_still_grows(grown, hull):
    n, hot, wrecks = grown(hull, 0.5)
    assert n >= 10_000 and hot < 345.0 and not wrecks, (n, hot, wrecks)


def test_with_a_design_refused_it_grows_on_the_usual_ones(grown):
    n, hot, wrecks = grown(0.0, 0.5, designs=[d for d in P.BLUEPRINTS if d != "mn_miner_sun_s_v1"], until=100)
    assert n >= 100 and hot < 390.0 and not wrecks, (n, hot, wrecks)


def test_an_ordinary_start_would_stall_there(grown):
    assert grown(0.12, 1.0, nozzle_start=False)[0] < 10
