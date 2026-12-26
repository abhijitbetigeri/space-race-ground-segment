"""ast_m_0119 may take worn banks apart to repair the others, as ast_s_0026 does. No other mine changed with it."""
import copy
import json
from pathlib import Path

from company import mine as P
from tests.test_recycle import Mine, GRADES

SPECS = {e["name"]: e["mine"] for e in json.loads((Path(P.__file__).parent / "config.json").read_text())["expeditions"] if e.get("mine")}
SITE = SPECS["ast-mine-4"]


class Here(Mine):
    """The small mine of test_recycle, planned with the settings of ast_m_0119."""
    def look(self, flux=0.8, rule=None):
        view = {"tick": self.tick, "in_contact": True, "light": {"flux": flux, "change": None}, "inventory": dict(self.stock), "assemblies": [dict(a) for a in self.asm.values()], "kits": [], "programs": {}, "refusals": []}
        out, self.mem = P.plan({**copy.deepcopy(SITE), "node": "site", "grades": GRADES}, view, self.mem)
        self.tick += 3
        return [a["assembly_id"] for b, _ in out for a in b if a["kind"] == "scrap_assembly"]


def taken(flux=0.8, looks=40, **k):
    m, out = Here(**k), []
    for _ in range(looks):
        ids = m.look(flux)
        out += [m.asm[i]["label"] for i in ids]
        for i in ids:
            del m.asm[i]
    return m, out


def test_only_these_two_mines_recycle_and_with_these_numbers():
    assert {n: m["refit"]["recycle"] for n, m in SPECS.items() if (m.get("refit") or {}).get("recycle")} == {"ast-mine-2": {"cool": 1.0, "share": 0.12}, "ast-mine-4": {"cool": 1.4, "share": 0.12}}
    assert SITE["preserve"] == {"below": 0.94, "closing": 280} and SITE["refit"]["groups"] == {}


def test_worn_banks_go_for_the_repair_of_the_others_and_never_more_than_the_share():
    m, out = taken()
    assert out and all("bank" in label for label in out) and any("alloy" in a["label"] for a in m.asm.values())
    assert 0 < len(out) <= 12                      # 100 banks, 12% in 600 ticks


def test_nothing_goes_while_there_are_parts_when_it_is_hot_or_with_no_factory():
    m = Here()
    m.stock["structural_parts"] = 60_000.0
    assert not [i for _ in range(20) for i in m.look()]
    assert not taken(flux=1.5)[1] and not taken(flux=None)[1] and not taken(alloy=0)[1] and not taken(health=0.97)[1]
