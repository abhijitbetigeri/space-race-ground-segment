"""A rival empties the metals of a body without regolith (ast_m_0181, ast_s_0092): the metals that refining rare earths leaves carry the mine on."""
import pytest

from company import mine as P
from tests.test_company import CFG as LIVE
from tools import native_ore as N

SPECS = {x["name"]: x for x in LIVE["expeditions"]}
BARE = ["methane-7", "methane-10", "methane-14", "methane-16", "methane-18", "methane-25", "methane-38", "methane-105", "methane-106", "methane-107", "methane-97", "methane-101", "methane-104", "methane-95", "methane-98", "methane-100", "methane-103", "methane-89", "methane-86", "methane-88", "methane-91", "methane-92", "methane-93", "methane-84", "methane-85", "methane-83", "methane-39", "methane-45", "methane-40", "methane-43", "methane-46", "methane-44", "methane-57", "methane-54", "methane-55", "methane-56", "methane-58", "methane-73", "methane-72", "methane-71", "methane-74", "methane-75"]
GRADES = {"methane-4": {"metals": 2.48, "pgms": 2.65, "rare_earths": 2.04, "regolith": 0.83, "silicon": 0.0}, "methane-5": SPECS["methane-5"]["mine"]["grades"]}
ORE = {"methane-4": {"metals": 442_000.0, "pgms": 1_000_000.0, "rare_earths": 300_000.0, "regolith": 0.0, "silicon": 0.0},
       "methane-5": {"metals": 318_000.0, "pgms": 300_000.0, "rare_earths": 220_000.0, "regolith": 0.0, "silicon": 637_000.0}}


def play(monkeypatch, name, gone, ticks, look=3, **site):
    """The mine of a mission under constant light; the metals are gone `gone` ticks after the landing. Returns (server, [(tick, orders)], machines by tick)."""
    spec, ore, said = SPECS[name], dict(ORE[name]), []
    monkeypatch.setattr(N, "CARGO", spec["cargo"])
    monkeypatch.setattr(N.M, "SCRAP", {"metals": 0.0, "structural_parts": 1e-6})
    step, plan = N.M.Complex.step, P.plan

    def emptied(self, *a, **k):
        step(self, *a, **k)
        if self.tick >= gone:
            ore["metals"] = 0.0

    def heard(site, view, mem):
        out = plan(site, view, mem)
        said.append((view["tick"], repr(out[0])))
        return out
    with monkeypatch.context() as m:
        m.setattr(N.M.Complex, "step", emptied)
        m.setattr(P, "plan", heard)
        mine = {k: v for k, v in spec["mine"].items() if k in ("sun", "preserve", "refit", "spare", "nozzle_start", "rare_metals", "silos_from", "direct")}
        out, srv = N.run(ore, GRADES[name], 0.9, ticks=ticks, units=500, switch=8000, nozzles=True, dark=28, look=look, more={**mine, **site})
    return srv, said, [o[0] for o in out]


@pytest.mark.parametrize("name", ["methane-4", "methane-5"])
def test_while_there_are_metals_every_order_is_the_same(monkeypatch, name):
    _, on, n = play(monkeypatch, name, 10**9, 260)
    assert (on, n) == play(monkeypatch, name, 10**9, 260, rare_metals=0)[1:] and n[-1] > 1000


@pytest.mark.parametrize("name", ["methane-4", "methane-5"])
@pytest.mark.parametrize("gone,look", [(0, 3), (92, 3), (92, 8)])
def test_without_metals_it_grows_on_and_without_the_setting_it_stops(monkeypatch, name, gone, look):
    srv, _, n = play(monkeypatch, name, gone, 600, look)
    old = play(monkeypatch, name, gone, 600, look, rare_metals=0)[2]
    print(name, gone, look, n[-1], old[-1], {c: round(q) for c, q in srv.cx.inv.items() if q > 100})
    assert n[-1] > 1000 and n[-1] > 2 * old[-1] and not srv.duplicates


def test_a_mine_that_is_large_by_then_keeps_to_silos(monkeypatch):
    _, on, n = play(monkeypatch, "methane-4", 230, 420, rare_metals=100)
    assert n[225] > 100 and (on, n) == play(monkeypatch, "methane-4", 230, 420, rare_metals=0)[1:]


def test_only_the_missions_that_need_it_carry_it():
    assert {n for n, x in SPECS.items() if "rare_metals" in (x.get("mine") or {})} == {"methane-4", "methane-5", *BARE}
    assert all(SPECS[n]["mine"]["nozzle_start"] == "bare" and SPECS[n]["mine"]["silos_from"] == 400 for n in BARE)       # it has regolith: decided at the site, see test_ore_replay.py
    assert all(SPECS[n]["mine"]["nozzle_start"] and P.program_for("refine", True) == "mine_refine_v14" for n in ("methane-4", "methane-5"))
