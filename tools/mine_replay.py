"""One replay of the mine planner against the simulator, with the ground as measured. Offline, deterministic.

The study in first_place.py gives both ores one shared reserve and a yield equal to the surveyed grade. The live
mine ran out of regolith while rare earths kept coming, and dug faster than the grade says. Both are inputs here.
Imports the test server: never import this from the watcher.
"""
from dataclasses import asdict, dataclass, replace
import math
from unittest.mock import patch

from tests import test_mine_planner as twin

M, P = twin.M, twin.P
DEFAULT_SWITCH = 20_000
BENCHMARK_CREDIT = M.INFRA


@dataclass(frozen=True)
class Ground:
    """Start and ground of a run. Tonnes, ticks, shares."""
    phase: int = 8                              # ticks after sunrise at landing
    regolith: float = .87                       # surveyed grade, which the planner is told
    rare: float = .23
    ore_yield: float = 1.                       # tonnes dug over tonnes expected from the grade
    rare_yield: float = 1.
    regolith_t: float = math.inf                # separate deposits
    rare_t: float = math.inf
    shared_t: float = math.inf                  # one deposit for both, as in the historical benchmark
    cargo: tuple = (("structural_parts", 3.), ("avionics", 5.), ("silicon", 3.))
    stock: tuple = tuple(twin.STOCK.items())    # on the ground before landing
    hull: tuple = tuple(twin.SALVAGE.items())   # what the landed stage gives
    flux: float = 1.
    fixed_builds: bool = False                  # three builds a tick, whatever stands there
    cycle: int = 1                              # ticks between looks of the planner
    dark: int = 28

    def but(self, **kw):
        return replace(self, **kw)


def replay(ground, ticks, switch=DEFAULT_SWITCH, marks=(), heard=0):
    """`switch` is a number of units, or a function of the planner's view that returns one at every look.
    `heard` is the first tick at which the planner follows its present rules for spent ore and for the charge of the site.
    Planners before that had neither, and a recorded run has to be replayed with what its planner did."""
    site = M.make_site("ridge", {"regolith": ground.regolith, "rare_earths": ground.rare}, reserves=ground.shared_t)
    site.light = lambda t: M.ridge(t)*ground.flux
    kit = dict(P.SEED_KIT, label="mn-parts-s-2")
    srv = twin.Server(site, ships=1, every=82, manifest=[dict(kits=[kit], cargo=dict(ground.cargo))])
    cx = srv.cx
    if ground.fixed_builds:
        cx.build_cap = lambda: (3 if cx.fabs() else 0)-cx.used_builds
    limits = dict(regolith=(ground.ore_yield, ground.regolith_t), rare_earths=(ground.rare_yield, ground.rare_t))

    def dig(ore):                               # a machine that starts a tick on the last tonne finishes the tick
        factor, most = limits[ore]
        return 0. if cx.led["mined"].get(ore, 0.) >= most else site.grades[ore]*factor
    site.f = dig
    cx.tick = cx.landed = ground.phase
    for c, q in ground.stock:
        cx.add(c, q, "in")
    memory, series, points, chosen = {}, [], {}, []
    start = cx.value()
    where = dict(node="site", grades=dict(site.grades), dark_ticks=ground.dark)

    def books():
        live = [a for a in cx.asms if a.health > .05]
        listed = sum(a.bp.cost*a.units for a in live)
        ore = sum(M.GROUND*M.PRICE[c]*q for c, q in cx.inv.items())
        return dict(units=sum(a.units for a in live), lost=sum(a.units for a in cx.asms if a.health <= .05), listed=round(listed, 2), stock_usd=round(ore, 2),
                    value=round(cx.value()-start, 2), start_usd=round(start, 2), assemblies=len(cx.asms), mined={c: round(q, 1) for c, q in cx.led["mined"].items()},
                    inventory={c: round(q, 2) for c, q in cx.inv.items()})
    with patch.object(M, "SCRAP", dict(ground.hull)):
        for i in range(ticks):
            srv.arrive(i)
            if i % ground.cycle == 0:
                view = srv.view()
                if i < heard:
                    view = dict(view, assemblies=[dict(a, last_output_note=None) for a in view["assemblies"]])
                units = switch(view) if callable(switch) else switch
                if not chosen or chosen[-1][1] != units:
                    chosen.append([i, units])
                with patch.object(P, "charge_room", P.charge_room if i >= heard else lambda live, light, dark_ticks, most, sun=False: most):
                    batches, memory = P.plan(dict(where, switch_units=units), view, memory)
                for acts, _ in batches:
                    srv.apply(acts)
            cx.step()
            series.append(sum(a.units for a in cx.asms if a.health > .05))
            if i+1 in marks:
                points[i+1] = books()
    if srv.duplicates or abs(cx.mass_error()) > 1e-5:
        raise ValueError("resource balance or machine identity failed")
    return dict(books(), ticks=ticks, series=series, marks=points, switches=chosen)


def worth(run, credit=BENCHMARK_CREDIT, stock_credit=1.):
    """Incremental value of a run at another score for its machines. Stock counts once, net of what lay there."""
    return credit*run["listed"]+stock_credit*run["stock_usd"]-run["start_usd"]


def describe(ground):
    return {k: None if v == math.inf else dict(v) if isinstance(v, tuple) else v for k, v in asdict(ground).items()}
