"""The ships for far asteroids stay within the published limits, and nothing uses them before a mission names them."""
import json
from pathlib import Path

import pytest

from company import designs as D

LARGE = {"methane_ship_1930": 5, "methane_ship_2570": 7}
SPEC = {p["name"]: p for p in D.PROTOTYPES}


@pytest.mark.parametrize("name, count", LARGE.items())
def test_every_stage_is_within_the_published_limits(name, count):
    first, *upper = SPEC[name]["stages"]
    assert len(upper) == count - 1 and first["propellant_mass_t"] <= 650.0
    assert sum(s["propellant_mass_t"] for s in SPEC[name]["stages"]) == float(name.rsplit("_", 1)[1])
    for s in upper:
        assert s["propellant_mass_t"] <= 320.0 and 1 <= s["engine_count"] <= 33 and s["engine_count"] * s["thrust_per_engine_kn"] <= 12_000.0
    assert len({s["name"] for s in SPEC[name]["stages"]}) == count


@pytest.mark.parametrize("name", LARGE)
def test_they_differ_from_the_ship_the_server_took_only_in_the_number_of_stages(name):
    known, new = SPEC["methane_ship_1290"], SPEC[name]
    assert {k: v for k, v in known.items() if k not in ("name", "stages")} == {k: v for k, v in new.items() if k not in ("name", "stages")}
    assert new["stages"][:3] == known["stages"]
    assert all(dict(s, name="") == dict(known["stages"][1], name="") for s in new["stages"][1:])


@pytest.mark.parametrize("name", LARGE)
def test_no_mission_and_no_other_code_uses_them_yet(name):
    root = Path(D.__file__).parent
    assert [p.name for p in sorted(root.glob("*.py")) if name in p.read_text()] == ["designs.py"]
    assert name not in (root / "config.json").read_text() if (root / "config.json").exists() else True
