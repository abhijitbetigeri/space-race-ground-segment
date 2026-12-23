import math

from company import depot, fuel

DV = 4.07


def test_a_ship_fills_up_as_tankers_arrive_although_the_depot_leaks():
    """Replay of the window lost at 121628: the depot loses 2.5% of its hydrogen per tick, a tank 0.23%."""
    ship, stock, sent, due = {"lox": 36.5, "lh2": 3.8}, {"lox": 132.0, "lh2": 0.0}, 0, []
    for wait in range(110, 0, -1):
        for d in [d for d in due if d[0] == wait]:
            for c, q in d[1].items():
                stock[c] += q
            due.remove(d)
        p = depot.eager(fuel.plan(31, True, DV, wait, ship, stock), ship, stock)
        if p.state == "ready":
            break
        for c, q in (p.load if p.state == "load" else {}).items():
            ship[c] += q
            stock[c] -= q
            assert ship[c] <= fuel.CAP[c] and stock[c] >= 0
        if p.short and not due:
            cargo = depot.tanker(p.short, wait)
            assert sum(cargo.values()) <= fuel.TANKER_LOAD + 1e-9
            if cargo:
                sent += 1
                due.append((wait - 10, cargo))
        ship["lh2"] *= math.exp(-0.0023)
        stock["lh2"] *= math.exp(-0.025)
    assert p.state == "ready" and wait >= fuel.MIN_LEAD and sent <= 2


def test_nothing_is_loaded_for_a_hopeless_or_finished_plan():
    full = {"lox": 205.0, "lh2": 34.0}
    assert depot.eager(fuel.plan(10, True, 3.0, 5, full, full), full, full).state == "ready"
    empty = {"lox": 0.0, "lh2": 0.0}
    assert depot.eager(fuel.plan(50, True, 5.5, 30, empty, full), empty, full).state == "infeasible"
