"""No order to a site whose body is about to pass behind the Sun. At tick 162,715 one for ast_s_0030 got no answer, and the service stood still for 76 s."""
import pytest

from company import mine, radio
from company.dispatcher import Dispatcher
from company.ledger import Ledger
from company.mining import MiningPlanner
from company.planners import View
from tests import measured_world as M

SITE = "site:{}:0.0:0.0"


def view(tick, *names, tier="high_gain_pass", assemblies=()):
    nodes = {SITE.format(n): dict(M.KNOWN[n], id=SITE.format(n)) for n in names}
    links = {n: {"tier": tier} for n in nodes}
    return View({"tick": tick, "node_links": links, "assemblies": list(assemblies)}, {}, {}, {**nodes, "leo_freeflyer": {"id": "leo_freeflyer", "kind": "orbit"}}, {"expeditions": []})


# last tick with counts, first without, last without, first with counts again: the service's log of 25 December, dated by the ticks in the order keys, +-3
LOSSES = {"ast_m_0007": (161893, 161908, 161949, 161961), "ast_s_0092": (162687, 162705, 162805, 162817), "ast_s_0030": (162714, 162755, 162858, 162869), "ast_s_0026": (162884, 162897, None, None)}


@pytest.mark.parametrize("name", LOSSES)
def test_the_losses_that_were_seen_are_foreseen(name):
    site, (heard, lost, still, back) = SITE.format(name), LOSSES[name]
    assert all(not view(t, name).in_contact(site) for t in range(heard + 1, (still or lost) - 2, 3))      # although the game still says there is a link
    assert view(heard - 25, name).in_contact(site) and (back is None or view(back + 3, name).in_contact(site))


def test_the_order_that_stopped_the_service_would_not_have_been_sent():
    assert not view(162715, "ast_s_0030").in_contact(SITE.format("ast_s_0030"))


def test_a_site_with_radio_is_served_as_before():
    s = SITE.format("ast_s_0223")
    assert all(view(t, "ast_s_0223").in_contact(s) for t in range(162870, 163900, 10)) and not view(163000, "ast_s_0223", tier="none").in_contact(s)
    v = view(162715, "ast_s_0030")
    assert v.in_contact("leo_freeflyer") and v.in_contact("a node nobody knows")


@pytest.mark.parametrize("node", [None, {}, {"id": "m", "kind": "surface", "orbital_elements": {"a": 1.0}}, {"id": "x", "kind": "asteroid"}, {"id": "x", "kind": "asteroid", "orbital_elements": {"a": 1.2}},
                                  {"id": "x", "kind": "asteroid", "orbital_elements": {"a": 1.2, "parent": "earth"}}])
def test_what_has_no_orbit_around_the_sun_never_fades(node):
    assert radio.fades(node, 162715) is False


def test_the_angle_is_worked_out_once_for_five_ticks(monkeypatch):
    n, real = [], radio.angle
    monkeypatch.setattr(radio, "_SEEN", {})
    monkeypatch.setattr(radio, "angle", lambda *a: n.append(a) or real(*a))
    v = view(163000, "ast_s_0223")
    for t in range(163000, 163005):
        v.tick = t
        for _ in range(50):
            v.in_contact(SITE.format("ast_s_0223"))
    assert len(n) <= 5


class Server:
    """Each order is answered in the next tick, but those for a silent site never are."""
    class Rejected(RuntimeError):
        pass

    def __init__(self, silent):
        self.t, self.silent, self.queue, self.out, self.seen = 0.0, silent, [], [], []

    def latest_seq(self):
        return len(self.out)

    def receipts_after(self, mark):
        return self.out[mark:]

    def submit(self, actions, key):
        self.seen.append(key)
        self.queue += [a for a in actions if a["node_id"] != self.silent]
        return {"queued": len(actions)}

    def sleep(self, s):
        self.t += s
        if self.t % 5 < s:
            self.out += [{"tick": self.t, "ok": True, "summary": f"fabricated '{a['label']}'"} for a in self.queue]
            self.queue = []


@pytest.mark.parametrize("hold", [True, False])
def test_a_silent_mine_does_not_hold_up_the_others(tmp_path, monkeypatch, hold):
    names = ["ast_s_0030", "ast_s_0223", "ast_m_0007"]
    sites = [SITE.format(n) for n in names]
    s, led = Server(sites[0]), Ledger(tmp_path / "l.db")
    led.set("expeditions", [{"name": n, "site": x} for n, x in zip(names, sites)])
    d = Dispatcher(s, led, lambda *a, **k: None, sleep=s.sleep, clock=lambda: s.t)
    p = MiningPlanner(led, d, lambda *a, **k: None)
    p.setup, p._watch = lambda v: None, lambda *a: None
    monkeypatch.setattr(mine, "plan", lambda site, seen, memory: ([([{"kind": "build_assembly", "label": f"mn-ore-f-{sites.index(site['node'])}", "node_id": site["node"]}], "grow")] if seen["in_contact"] else [], {}))
    if not hold:
        monkeypatch.setattr(radio, "fades", lambda *a: False)
    v = view(162715, *names, assemblies=[{"node_id": x, "label": f"mn-parts-s-{i}", "unit_count": 9} for i, x in enumerate(sites)])
    v.cfg = {"expeditions": [{"name": n, "mine": {"grades": {"metals": 1.0}}} for n in names]}
    p.step(v)
    assert (s.t <= 6 and len(s.seen) == 2 and not led.unresolved()) if hold else (s.t >= 75 and len(s.seen) == 3 and led.unresolved())
