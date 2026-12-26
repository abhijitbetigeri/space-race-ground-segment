"""Groups of 2,000 machines have not been seen live. If the server refuses one above 500, as it once did, the mine takes the limit from the refusal and grows on."""
import multiprocessing as mp
from concurrent.futures import ProcessPoolExecutor

import pytest

from tests import test_launch_ready as R

NAMES = [n for n in ("methane-14", "methane-45") if n in R.SPECS]          # one with silicon, one without


def grown(job):
    """A mine on its true orbit at a server that allows `cap` machines in a group: what it is worth, and what was refused for its size."""
    name, cap = job
    from tools import native_ore as N
    N.Server.unit_cap, seen, sizes, apply = cap, [], [0], N.Server.apply

    def noted(self, acts):
        old = len(self.refusals)
        out = apply(self, acts)
        seen.extend(x for x in self.refusals[old:] if "unit_count" in x)
        sizes[0] = max(sizes[0], *(a.units for a in self.cx.asms), 0)
        return out
    N.Server.apply = noted
    first, _ = R.landings(R.SPECS[name])
    r = R.grow((name, first, "all", 3, 0.5, True, 1500, 500))
    return dict(r, refused=len(seen), biggest=sizes[0])


@pytest.fixture(scope="module")
def mines():
    jobs = [(n, cap) for n in NAMES for cap in (10_000, 500)]
    with ProcessPoolExecutor(4, mp_context=mp.get_context("spawn"), max_tasks_per_child=1) as ex:
        return dict(zip(jobs, ex.map(grown, jobs)))


@pytest.mark.parametrize("name", NAMES)
def test_a_refused_group_size_is_learned_and_costs_no_growth(mines, name):
    free, tight = mines[name, 10_000], mines[name, 500]
    print(name, free, tight)
    assert R.SPECS[name]["mine"]["night_units"] >= 2000 and free["biggest"] > 500 and not free["refused"]       # else this proves nothing
    assert 1 <= tight["refused"] <= 48 and tight["biggest"] <= 500                       # one round of orders at most is refused, then the limit is known
    assert tight["usd"] >= 0.9 * free["usd"] and tight["n"] >= 0.9 * free["n"] and not tight["wrecks"]
