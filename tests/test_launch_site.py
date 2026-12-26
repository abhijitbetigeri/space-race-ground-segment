"""A mine that is to send ships gets a pad and a yard from its own stock and makes fuel with two idle groups of its own. No cash, no ship, nothing leaves,
and the repair stock stays."""
import json
from pathlib import Path

import pytest

from company import designs as D, mine as P, trials as T
from tests.test_trials import ALL, R, World

Q = {k: x for k, x in ALL["launch_site"].items() if k != "off"}
NODE = f"site:{Q['body']}:0:0"
CATALOG = json.loads((Path(__file__).parent / "fixtures/industry-catalog.json").read_text())


class Mine(World):
    """Stands for the server: machines appear, a drill on ice and a stack fill the store, which loses 1.15% of its hydrogen per tick. `no`: labels it refuses."""
    no, rate = (), 0.02

    def send(self, *, key, actions, **k):
        assert k.get("cost", 0) == 0 and key not in self.sent or self.sent[key][0] == "unresolved", key
        label = next((a.get("label") or a.get("name") for a in actions if a["kind"] in ("build_assembly", "register_blueprint")), None)
        state = "failed" if label in self.no else self.say.get(actions[0]["kind"], "done")
        self.sent[key] = (state, actions)
        for a in actions if state == "done" else ():
            if a["kind"] == "register_blueprint":
                self.blueprints[a["name"]] = a
            elif a["kind"] == "build_assembly":
                self.assemblies.append({"assembly_id": "id-" + a["label"], "label": a["label"], "node_id": NODE, "unit_count": 1, "health": 1.0})
            elif a["kind"] == "set_policy":
                self.asm(a["assembly_id"])["policy"] = a
        return R(state)

    def work(self):
        job = lambda x, k, val: (x.get("policy") or {}).get(k) == val
        if any(job(a, "extract_target", "water_ice") for a in self.assemblies):
            made = self.rate * sum(a["unit_count"] * job(a, "recipe", "electrolyze_ice") for a in self.assemblies)
            self.inv[NODE]["lh2"] = 0.9885 * self.stock(NODE, "lh2") + made
            self.inv[NODE]["lox"] = self.stock(NODE, "lox") + 8 * made


def world(parts=4_894.0, avionics=13_833.0, tick=Q["from_tick"], ice=1.79e6, no=(), rate=0.02, **say):     # the stock of ast_c_0081 at tick 170,579
    w = Mine({"body": ALL["body"], "launch_site": Q}, say=say)
    w.tick, w.no, w.rate = tick, no, rate
    w.blueprints.update({D.YARD: {}})
    w.site_sw = {Q["keeper"]: {"id": "e"}}
    w.discovered = {Q["body"]: {"commodity_reserves_t": {"water_ice": ice}}}
    w.inv[NODE] = {"structural_parts": parts, "avionics": avionics}
    w.assemblies += [{"assembly_id": f"id-{n}", "label": n, "node_id": NODE, "unit_count": u, "health": 1.0} for n, u in ((PAIR[0], 143), (PAIR[1], 583), ("mn-smelt-f-33", 2319))]
    return w


run = lambda w, n: w.run(n, lambda w: w.work())
state = lambda w: w.get("trial:launch_site")
labels = lambda w: [a["label"] for a in w.acts("build_assembly")]
PAIR = [Q["drill"], Q["stack"]]
BUILT = [T.SITE_PAD, T.SITE_YARD]


def test_pad_first_then_yard_then_fuel_and_the_drills_stop_when_the_store_is_full():
    w = run(world(), 150)
    st = state(w)
    assert labels(w) == BUILT and all(a["use_local_fabrication"] for a in w.acts("build_assembly"))
    assert {a["assembly_id"] for a in w.acts("bind_site_autonomy")} == {*BUILT, *(f"id-{n}" for n in PAIR)} and {a["program_id"] for a in w.acts("bind_site_autonomy")} == {Q["keeper"]}
    assert st["phase"] == "done" and st["pad"] and st["yard"] and st["ice"] and st["full"] and all(st["filled"][c] >= t for c, t in Q["full"].items()) and st["took"] < 60
    assert w.asm(PAIR[0])["policy"]["extract_target"] == T.ICE_IDLE and w.asm(PAIR[1])["policy"]["recipe"] == "electrolyze_ice"
    sent = len(w.sent)
    assert len(run(w, 100).sent) == sent


def test_it_sends_nothing_away_and_touches_only_the_two_groups_it_borrowed():
    w = run(world(), 300)
    assert {a["kind"] for _, acts in w.sent.values() for a in acts} == {"register_blueprint", "build_assembly", "bind_site_autonomy", "set_policy"}
    assert {a["assembly_id"] for k in ("set_policy", "bind_site_autonomy") for a in w.acts(k)} == {*BUILT, *(f"id-{n}" for n in PAIR)}
    assert all(P.LABEL.match(n) for n in PAIR) and not any(P.LABEL.match(n) for n in BUILT) and not any(n in (T.OWN_YARD, T.OWN_SHIP, T.TAKE_OFF, T.OWN_KIT) for n in BUILT)


def test_the_two_groups_are_lent_before_the_order_and_given_back_at_the_end():
    w, seen = world(), []
    first = lambda: next((i for i, (_, acts) in enumerate(w.sent.values()) if acts[0]["kind"] == "bind_site_autonomy"), None)
    for _ in range(150):
        out = T.lent(w.cfg, w)
        n = first()
        run(w, 1)
        seen.append((bool(out), n is None and first() is not None, state(w)["phase"]))
        assert out in ({}, {Q["body"]: PAIR})
    i = next(i for i, x in enumerate(seen) if x[1])
    assert seen[i][0] and seen[i - 1][0] and not seen[0][0]           # the mine planner had at least one look before the order in which it left them alone
    assert seen[-1][2] == "done" and not seen[-1][0]


@pytest.mark.parametrize("no,left", [((T.PAD["name"],), [T.SITE_YARD]), ((T.SITE_PAD,), BUILT), ((T.SITE_YARD,), BUILT)])
def test_one_refusal_is_noted_and_the_others_go_on(no, left):
    w = run(world(no=no), 200)
    st = state(w)
    assert labels(w) == left and st["phase"] == "done" and st["ice"] and (st["pad"], st["yard"]) == (no[0] == T.SITE_YARD, no[0] != T.SITE_YARD)


def test_a_refused_fuel_order_ends_it_with_the_drills_at_rest_and_the_oxygen_is_not_kept():
    w = run(world(bind_site_autonomy="failed"), 200)
    assert state(w)["phase"] == "done" and not state(w)["ice"] and w.acts("set_policy")[-1]["extract_target"] == T.ICE_IDLE
    assert T.oxygen_kept(w.cfg, w) == set() == set(T.lent(w.cfg, w))


@pytest.mark.parametrize("gone", PAIR)
def test_without_one_of_the_two_groups_no_order_goes_to_the_other(gone):
    w = world()
    w.assemblies.remove(w.asm(gone))
    run(w, 100)
    assert state(w)["phase"] == "done" and not state(w)["ice"] and "missing" in state(w)["why"] and not w.acts("set_policy")


def test_a_slow_fill_ends_in_time_and_says_so():
    w = run(world(rate=1e-4), Q["fill_ticks"] + 30)
    st = state(w)
    assert st["phase"] == "done" and st["full"] is False and Q["fill_ticks"] <= st["took"] <= Q["fill_ticks"] + 1
    assert w.asm(PAIR[0])["policy"]["extract_target"] == T.ICE_IDLE


def test_the_oxygen_stays_from_the_fuel_order_on_and_after_the_trial():
    w = run(world(), 1)
    assert T.oxygen_kept(w.cfg, w) == set()
    run(w, 6)
    assert state(w)["phase"] == "fill" and T.oxygen_kept(w.cfg, w) == {Q["body"]}
    assert state(run(w, 200))["phase"] == "done" and T.oxygen_kept(w.cfg, w) == {Q["body"]}
    assert T.oxygen_kept({"trials": {k: x for k, x in w.cfg["trials"].items() if k != "launch_site"}}, w) == set()


def test_nothing_before_its_tick_or_without_contact_or_ice():
    assert not run(world(tick=Q["from_tick"] - 50), 50).sent
    w = world()
    w.contact = False
    assert not run(w, 30).sent
    w = run(world(ice=Q["least_ice_t"] - 1), 60)
    assert labels(w) == BUILT and not w.acts("set_policy")


@pytest.mark.parametrize("parts,avionics", [(Q["keep_parts_t"] + 5.0, 13_000.0), (4_800.0, Q["keep_avionics_t"] + 0.5)])
def test_the_repair_stock_stays(parts, avionics):
    assert labels(run(world(parts, avionics), 60)) == []
    w = run(world(), 2)                                      # the pad stands, then a repair takes the stock
    w.inv[NODE].update(structural_parts=parts, avionics=avionics)
    assert len(labels(run(w, 60))) <= 2 and labels(w) == labels(run(w, 1))


@pytest.mark.parametrize("kind", ["register_blueprint", "build_assembly", "set_policy"])
def test_nothing_goes_on_while_an_answer_is_late(kind):
    w = run(world(**{kind: "unresolved"}), 150)
    seen = [x for x, _ in w.sent.values()]
    assert seen.count("unresolved") == 1 and seen[-1] == "unresolved" and state(w) is None or state(w)["phase"] != "done"
    w.say = {}
    assert state(run(w, 200))["phase"] == "done" and len(labels(w)) == len(set(labels(w))) == 2


def test_a_refused_stop_is_asked_again():
    w = run(world(), 5)
    w.say = {"set_policy": "failed"}
    st = state(run(w, 200))
    assert st["phase"] == "done" and sum(k.startswith("trial-launch_site-stop") for k in w.sent) == 6


def test_bills_and_power_from_the_catalogue():
    module = {m["kind"]: m for m in CATALOG["modules"]}
    all_ = [module[T.PAD["frame"]], *(module[m] for m in T.PAD["modules"])]
    assert {"structural_parts": round(sum(m["fab_parts_t"] for m in all_), 2), "avionics": round(sum(m["fab_avionics_t"] for m in all_), 2)} == T.PAD_BOM
    assert sum(m["pad_capacity"] for m in all_) >= 1 and sum(m["heat_reject_kw"] for m in all_) > sum(m["heat_gen_kw"] for m in all_)
    far = 0.08                                               # sunlight of the darkest body this is meant for, as a share of that at the Earth
    assert far * sum(m["power_gen_kw"] for m in all_) > sum(m["power_draw_kw"] for m in all_)
    bills = [T.PAD_BOM, D.STATIONS[D.YARD]["bom"]]
    assert sum(b["structural_parts"] for b in bills) < 20 and sum(b["avionics"] for b in bills) < 4
