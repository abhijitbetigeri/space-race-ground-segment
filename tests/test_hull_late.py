"""The landed hull is metal the first machines need. The service does not take it apart at once: a new site has no room for it until three machines stand, or for 15 ticks
(`Expeditions._landed`), and live it took 5 to 27 ticks in fifteen landings of methane ships, one of which gave only 54% of its hull. The simulator takes it apart within three.
So each ship that may still be bought is shown to get its order in time, and its mine to start when the hull comes 28 ticks late and is poor."""
import multiprocessing as mp
from concurrent.futures import ProcessPoolExecutor

import pytest

from tests import test_light_92, test_light_95
from tests.test_company import run

SHIPS = {"methane-92": test_light_92, "methane-95": test_light_95}
LATEST, POOR = 28, 0.54


@pytest.mark.parametrize("name", list(SHIPS))
def test_the_hull_is_taken_apart_soon_after_the_landing(tmp_path, monkeypatch, name):
    L = SHIPS[name]
    spec, (a, b) = L.SPECS[name], L.WINDOWS[name][0]
    w, c, led = L.world(tmp_path, monkeypatch, a - spec["ahead_ticks"][1] + 10, spec)
    w.pace, cut, real = 3, [], w._apply

    def noted(act):
        r = real(act)
        if act["kind"] == "scrap_assembly" and w.landings:
            cut.append((w.tick - w.landings[0]["down"], len(cut)))
        return r
    monkeypatch.setattr(w, "_apply", noted)
    while w.tick < b + 1_900 and not (w.landings and (cut or w.tick > w.landings[0]["down"] + 60)):
        run(c, 1)
    print("HULL", name, w.landings, cut)
    assert w.landings and cut and cut[0][0] <= LATEST


def late_hull(name, end=False):
    """(machines, dollars, wrecks) of the mine of the rule for late landings when nothing of the hull is there for 28 ticks; `end`: of the exception for small bodies instead, at the end of the mandate."""
    from tests import test_launch_ready as R
    from tools import native_ore as N
    R.FACTS["hull"][name] = POOR
    real = N.M.Complex.scrap
    N.M.Complex.scrap = lambda self: None if self.wrecks and self.tick - self.landed < LATEST else real(self)
    last = R.landings(R.SPECS[name])[1]
    r = R.grow((name, last, "least, end" if end else "least, rival", 8, 0.5, True, 1500, R.CFG["mandate"]["until_tick"] - last if end else 900))
    return r["n"], r["usd"], r["wrecks"]


def test_every_mine_starts_with_a_late_and_poor_hull():
    with ProcessPoolExecutor(2, mp_context=mp.get_context("spawn"), max_tasks_per_child=1) as ex:
        got = dict(zip(SHIPS, ex.map(late_hull, SHIPS)))
        end = ex.submit(late_hull, "methane-95", True).result()
    print("LATE", got, end)
    assert not any(wrecks for n, usd, wrecks in got.values()), got
    assert got["methane-92"][0] >= 2_000 and got["methane-92"][1] >= 400e6, got
    assert got["methane-95"][0] >= 1_000 and end[1] >= 8 * test_light_95.GRANT["max_usd"], (got, end)       # a small body: what the exception in test_launch_ready.py asks for
