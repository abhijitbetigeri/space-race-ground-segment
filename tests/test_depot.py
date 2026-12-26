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
        if p.state == "load":
            assert 0.845 <= ship["lox"] / sum(ship.values()) <= 0.869
        if p.short and not due:
            cargo = depot.tanker(p.short, wait, have={c: ship[c] + stock[c] for c in ship})
            assert sum(cargo.values()) <= fuel.TANKER_LOAD + 1e-9
            if cargo:
                sent += 1
                due.append((wait - 10, cargo))
        ship["lh2"] *= math.exp(-0.0023)
        stock["lh2"] *= math.exp(-0.025)
    assert p.state == "ready" and wait >= fuel.MIN_LEAD and sent <= 3


def test_nothing_is_loaded_for_a_hopeless_or_finished_plan():
    full = {"lox": 205.0, "lh2": 34.0}
    assert depot.eager(fuel.plan(10, True, 3.0, 5, full, full), full, full).state == "ready"
    empty = {"lox": 0.0, "lh2": 0.0}
    assert depot.eager(fuel.plan(50, True, 5.5, 30, empty, full), empty, full).state == "infeasible"


def test_oxygen_is_never_loaded_alone():
    """Live at 121760: 109 t of oxygen on top of 36.5 / 3.4 t was refused, 97.7% instead of 85.7%."""
    ship, stock = {"lox": 36.5, "lh2": 3.4}, {"lox": 132.0, "lh2": 0.0}
    p = fuel.plan(31, True, DV, 60, ship, stock)
    assert depot.eager(p, ship, stock).state == "supply"
    p = depot.eager(p, ship, {"lox": 132.0, "lh2": 20.0})
    after = {c: ship[c] + p.load.get(c, 0) for c in ship}
    assert p.state == "load" and p.load["lh2"] > 18.9 and 0.846 < after["lox"] / sum(after.values()) < 0.868


def test_what_a_tanker_brings_can_all_go_aboard():
    for have in ({"lox": 45.0, "lh2": 7.5}, {"lox": 105.0, "lh2": 7.5}, {"lox": 120.0, "lh2": 20.0}):
        cargo = depot.tanker({"lox": 90.0, "lh2": 25.0}, 40, {"silicon": 12.0}, have)
        lox, lh2 = (have[c] + cargo.get(c, 0) for c in ("lox", "lh2"))
        assert cargo["silicon"] == 12.0 and cargo["lh2"] > 5.0 and sum(cargo.values()) <= fuel.TANKER_LOAD + 1e-9
        assert 0.845 <= lox / (lox + lh2) <= 0.867
    assert depot.tanker({"lox": 3.0, "lh2": 27.0}, 200) == {} == depot.tanker({}, 20)


def test_one_tanker_is_enough_for_the_light_cargo_from_a_leaking_ship():
    """Live at 121894: 164.9 t of oxygen and 19.9 t of hydrogen aboard, tanks lose 0.07% and 0.42% per tick."""
    for lead in (20, 25):
        for flight in (5, 8, 14):
            ship, stock, due = {"lox": 164.9, "lh2": 19.9}, {"lox": 0.0, "lh2": 0.0}, None
            for wait in range(lead, 0, -1):
                if due and due[0] == wait:
                    stock = {c: stock[c] + due[1].get(c, 0) for c in stock}
                p = depot.eager(fuel.plan(30.7, True, 4.0, wait, ship, stock), ship, stock)
                if p.state == "ready" and wait <= fuel.MIN_LEAD:
                    break
                for c, q in (p.load if p.state == "load" else {}).items():
                    ship[c] += q
                    stock[c] -= q
                if p.short and due is None:
                    cargo = depot.tanker(p.short, wait, {"silicon": 12.0}, ship)
                    assert not cargo or cargo["silicon"] == 12.0
                    due = (wait - flight, cargo) if cargo else None
                ship = {"lox": ship["lox"] * 0.9993, "lh2": ship["lh2"] * 0.9958}
                stock["lh2"] *= 0.975
            assert p.state == "ready", (lead, flight, wait, ship, stock)


def test_dry_cargo_never_misses_the_last_tanker():
    """In rehearsal a full ship waited 280 ticks: its silicon was left for a tanker that nobody needed any more."""
    lack = {"silicon": 4.0}
    assert depot.tanker({"lox": 34.0, "lh2": 8.0}, 33, lack, last=False)["silicon"] == 4.0        # this one may be the last
    assert depot.tanker({}, 4, lack, last=False) == lack                                          # the tanks are full already
    assert depot.tanker({}, 4, {}) == {} and depot.tanker({}, 4, {"silicon": 99.0}) == {}
    assert "silicon" not in depot.tanker({"lox": 120.0, "lh2": 25.0}, 60, lack, last=False)       # two more will come


def test_the_last_part_load_for_a_ship_not_built_yet_comes_before_it_is_too_late_to_build_it():
    """With tankers of 28 ticks it left 55 ticks before the departure, docked at 27, and the ship is not begun after HURRY: methane-72 never left."""
    ask = lambda wait, by: depot.tanker({"lox": 6.3, "lch4": 1.3}, wait, have={"lox": 700.0, "lch4": 200.0}, last=False, ship=fuel.METHANE, took=28, by=by)
    first = max(w for w in range(200) if ask(w, depot.HURRY))
    assert first - 28 - fuel.MIN_LEAD > depot.HURRY >= max(w for w in range(200) if ask(w, 0)) - 28
    assert not ask(first + 1, depot.HURRY)
