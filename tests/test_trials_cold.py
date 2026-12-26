"""A ship design and one paid stand run: each asked once, every answer kept."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from company import trials as T  # noqa: E402
from flight_sw.site_cooler_probe_v2 import step_site  # noqa: E402
from tests.test_trials import ALL, World  # noqa: E402
from tools import lint_vm  # noqa: E402

NAMES = [d["name"] for d in T.DESIGNS]


class Cold(World):
    runs, error = 0, None

    def send(self, *, key, actions, **k):
        r = super().send(key=key, actions=actions, **k)
        if r.ok:
            self.blueprints.update({a["name"]: {"dry_mass_t": 1.0} for a in actions})
        return r

    def site_stand(self, body):
        self.runs += 1
        assert self.get("trial:cooler_stand_2")["phase"] == "asked"           # on record before the money is spent
        assert (body["scenario"], body["ticks"]) == ("cryo_boiloff", 72) and "def step_site" in body["code"]
        if self.error:
            raise self.error
        return {"ok": True, "total_boiloff_t": 2.0, "final_mem": {}, "trace": [{"tick": 0, "boiloff_t": 0.1}]}


def test_the_live_configuration_asks_both():
    assert ALL["designs"] is ALL["cooler_stand_2"] is True


def test_each_design_goes_out_once_and_its_facts_are_kept():
    w = Cold({"designs": True}).run(30)
    assert [a["name"] for a in w.acts("design_parametric_vehicle")] == NAMES and len(w.sent) == len(NAMES)
    st = w.get("trial:designs")
    assert st["phase"] == "done" and st["facts"][NAMES[-1]]["dry_mass_t"] == 1.0 and not w.acts("build_assembly")


def test_refused_or_late_designs_never_go_twice():
    w = Cold({"designs": True}, {"design_parametric_vehicle": "failed"}).run(30)
    assert len(w.sent) == len(NAMES) and w.get("trial:designs")["phase"] == "done" and w.get("trial:designs")["facts"] == {}
    w = Cold({"designs": True}, {"design_parametric_vehicle": "unresolved"}).run(5)
    assert w.get("trial:designs")["phase"] == "start"
    w.say = {}
    assert w.run(5).get("trial:designs")["phase"] == "done" and len(w.sent) == len(NAMES)


def test_designs_already_known_are_not_sent():
    w = Cold({"designs": True})
    w.blueprints = {n: {"dry_mass_t": 2.0} for n in NAMES}
    assert not w.run(3).sent and w.get("trial:designs")["facts"][NAMES[0]]["dry_mass_t"] == 2.0


@pytest.mark.parametrize("error", [None, RuntimeError("lost")])
def test_the_stand_is_paid_for_once_even_when_the_answer_is_lost(error):
    w = Cold({"cooler_stand_2": True})
    w.error = error
    st = w.run(20).get("trial:cooler_stand_2")
    assert w.runs == 1 and st["phase"] == "done" and ("error" in st["answer"]) == bool(error)
    assert error or st["trace"][0][:2] == [0, 0.1]


def test_a_restart_during_the_run_does_not_pay_again_and_fuelling_comes_first():
    w = Cold({"cooler_stand_2": True})
    w.t.step(w, wait=True)
    assert w.runs == 0 and not w.kv
    w.set("trial:cooler_stand_2", {"phase": "asked", "at": 1, "log": []})
    assert w.run(5).runs == 0 and w.get("trial:cooler_stand_2")["phase"] == "done"


def test_a_mine_may_build_the_designs():
    for d in T.DESIGNS:
        assert d["stages"][0]["propellant_mass_t"] <= 650 and all(s["propellant_mass_t"] <= 320 for s in d["stages"][1:])
        assert d["vacuum_only"] is False and d["solar_area_m2"] <= 300 and {s["propellant"] for s in d["stages"]} == {"hydrolox"}


def fly(probe=step_site, off=0.004, on=0.0, fuel=5.0):
    """The stand as we take it to be: tonnes that fade, faster without the cooler. Returns mem and the cooler of each tick."""
    mem, kw = {}, []
    for _ in range(72):
        kw.append(probe({"bus_temp_k": 300.0, "fuel_lh2_t": fuel, "lh2_ullage_kpa": 165.0, "solar_flux": 1.0}, mem)["cryocooler_kw"])
        fuel *= 1 - (on if kw[-1] else off)
    return mem, kw


def test_the_probe_is_its_own_control_and_stops_when_hot():
    assert lint_vm.lint_vm_source("flight_sw/site_cooler_probe_v2.py", "step_site") == []
    mem, kw = fly()
    assert kw == [0.0] * 24 + [30.0] * 24 + [0.0] * 24 and len(mem["t71"]) == 5
    assert step_site({"bus_temp_k": 345.0}, {"n": 30})["cryocooler_kw"] == 0.0


def test_only_a_real_difference_counts_as_holding():
    assert T.cooler_verdict(*fly()).startswith("holds")
    assert T.cooler_verdict(*fly(on=0.003)).startswith("does not hold")
    for mem, kw in (fly(off=0.0), fly(fuel=0.0), fly(fuel=-1.0), ({}, [0.0] * 72), (fly()[0], [30.0] * 72), (fly()[0], [])):      # [30.0] * 72 is the first run
        assert T.cooler_verdict(mem, kw).startswith("not shown")


def test_the_verdict_is_kept_and_the_first_run_does_not_block_the_second():
    w = Cold({"cooler_stand_2": True})
    w.set("trial:cooler_stand", {"phase": "done"})
    st = w.run(5).get("trial:cooler_stand_2")
    assert w.runs == 1 and st["verdict"] == "not shown: the readings are missing"
