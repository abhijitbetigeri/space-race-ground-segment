"""A body stripped of its metals (ast_m_0065): the landed parts must become drills first, not silos, or the mine stops at three machines.
    .venv/bin/python -m pytest tests/test_silos_from.py -q"""
import pytest

from company import mine as P
from tests.test_company import CFG as LIVE
from tools import native_ore as N

SPECS = {x["name"]: x for x in LIVE["expeditions"]}
SPEC = SPECS["methane-1"]
GRADES = {"metals": 2.33, "pgms": 2.49, "rare_earths": 1.92, "regolith": 0.78, "silicon": 0.0}
LEFT = {"metals": 0.0, "pgms": 1_050_000.0, "rare_earths": 130_000.0, "regolith": 299_000.0, "silicon": 0.0}


def play(monkeypatch, ore, ticks, **site):
    """(machines, tonnes of platinum metals in store, silos) of the mine of methane-1 on that ore."""
    monkeypatch.setattr(N, "CARGO", SPEC["cargo"])
    monkeypatch.setattr(N.M, "SCRAP", {"metals": 24.4 * 0.6 * 0.12, "structural_parts": 24.4 * 0.4 * 0.12})
    mine = {k: v for k, v in SPEC["mine"].items() if k in ("sun", "preserve", "refit", "silos_from")}
    out, srv = N.run(dict(ore), GRADES, 0.8, ticks=ticks, units=200, switch=8000, nozzles=True, dark=28, look=3, more={**mine, **site})
    return out[-1][0], srv.cx.inv.get("pgms", 0.0), sum(a.units for a in srv.cx.asms if a.bp.name == "mn_silo_v1")


def test_without_metals_it_grows_and_then_stores_the_platinum_metals(monkeypatch):
    n, stored, silos = play(monkeypatch, LEFT, 1000)
    assert n > 1000 and silos > 500 and stored > 300_000.0, (n, stored, silos)


def test_without_the_setting_it_stops_at_the_landed_machines(monkeypatch):
    assert play(monkeypatch, LEFT, 300, silos_from=0)[0] < 10


def test_only_mines_that_rivals_empty_carry_the_setting():
    assert {n for n, x in SPECS.items() if "silos_from" in (x.get("mine") or {})} == {"methane-1", "methane-4", "methane-5", "methane-19", *["methane-7", "methane-10", "methane-14", "methane-16", "methane-18", "methane-25", "methane-38", "methane-105", "methane-106", "methane-107", "methane-97", "methane-101", "methane-104", "methane-95", "methane-98", "methane-100", "methane-103", "methane-89", "methane-86", "methane-88", "methane-91", "methane-92", "methane-93", "methane-84", "methane-85", "methane-83", "methane-39", "methane-45", "methane-40", "methane-43", "methane-46", "methane-44", "methane-57", "methane-54", "methane-55", "methane-56", "methane-58", "methane-73", "methane-72", "methane-71", "methane-74", "methane-75"]}


@pytest.mark.parametrize("units, asked", [(0, False), (3, False), (399, False), (400, True)])
def test_the_line_is_drawn_at_the_machines_that_dig_and_build(monkeypatch, units, asked):
    """Silos and banks do not count; a site without the setting asks at once, as before."""
    calls = []
    monkeypatch.setattr(P, "_silos_ahead", lambda *a: calls.append(a) or 0)

    def look(**site):
        calls.clear()
        live = [("miner_v3", "mn-ore-f-1", units), ("silo_v1", "mn-silo-f-1", 5000), ("bank_v3", "mn-bank-f-1", 5000)]
        view = {"tick": 100, "taken": [], "in_contact": True, "inventory": {"structural_parts": 10.0}, "left": LEFT, "light": {"flux": 0.8, "change": None}, "kits": [], "programs": {}, "designs": [*P.BLUEPRINTS],
                "assemblies": [{"id": str(i), "label": label, "blueprint": f"mn_{b}", "unit_count": n, "health": 1.0, "status": "active", "battery_kwh": 1e6} for i, (b, label, n) in enumerate(live) if n]}
        P.plan({"node": "x", "dark_ticks": 0, "direct": ["metals", "silicon", "pgms"], "grades": GRADES, "switch_units": 8000, **site}, view, {})
        return bool(calls)
    assert look() is True
    assert look(silos_from=400) is asked
