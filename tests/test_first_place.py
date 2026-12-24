import json
from pathlib import Path

from tools import first_place as fp

ROOT = Path(__file__).resolve().parents[1]


def test_mass_and_control():
    assert all(sum(load.values()) == 11 for load in fp.LOADS.values())
    baseline = json.loads((ROOT/"plan/first-place-trials.json").read_text())[0]
    assert fp.trial("standard",ticks=150)["milestones"]["150"] == baseline["milestones"]["150"]


def test_replay_constraints():
    runs = json.loads((ROOT/"plan/first-place-trials.json").read_text())
    assert len(runs)==70
    for run in runs:
        previous = 0
        for point in run["milestones"].values():
            assert previous <= point["mined"] <= run["reserves"]
            assert point["assemblies"] <= 1843
            assert point["units"]+point["lost"] <= point["assemblies"]*50
            previous = point["mined"]


def test_density_replay():
    from tools import density_research as density
    records = density.sweep()
    assert records == json.loads((ROOT/"plan/density-trials.json").read_text())
    assert len(records)==160
    for place,passed in (("ridge",1),("kamo",4)):
        assert sum(r["passes"] for r in records if r["units"]==150 and r["place"]==place
                   and r["idle_heat"]==.5)==passed
