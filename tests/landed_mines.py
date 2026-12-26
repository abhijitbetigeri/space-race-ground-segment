"""Mines our own hydrogen ships found: settings and bodies in the words of tests/test_launch_ready.py, so that its simulation runs them by the rules of the methane ships."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
Q = json.loads((ROOT / "company/config.json").read_text())["trials"]["colony"]
BODIES = json.loads((ROOT / "tests/fixtures/volley-bodies.json").read_text())
LANDS = {}          # filled below: first and last tick on which a ship can land, from Trials.flight over the window (research/volley/fine3.py)
HULL_T = 110.4


def spec(body, **more):
    m = {**Q["mine"], **Q["mines"][body]}
    ore = BODIES[body]["commodity_reserves_t"]
    m.setdefault("grades", m.pop("grades_guess", None))
    return dict({"name": body, "ship": "hydrogen_ship_1290p", "dest": body, "body": body, "cargo": {**Q["cargo"], "silicon": 0.0}, "kits": [Q["kit"]], "mine": dict(m, least_ore_t=ore)}, **more)


def grow(case):
    """(body, landing, "all" or "all, rival" or "all, end", look, output, sun designs, places, ticks, hull aboard?, already dug, *radio gap)"""
    from tests import test_launch_ready as L
    body, land, ore, look, output, sun, places, ticks, hull, dug, *gap = case
    s = spec(body)
    s["mine"]["least_ore_t"] = {o: t * (1.0 - dug) for o, t in s["mine"]["least_ore_t"].items()}
    L.SPECS[body], L.FACTS["bodies"][body] = s, {"node": BODIES[body], "ore": s["mine"]["least_ore_t"], "grades": s["mine"]["grades"]}
    L.FACTS["hull"][body] = HULL_T / 24.4 if hull else 0.0
    return L.grow((body, land, ore.replace("all", "least"), look, output, sun, places, ticks, *gap))
