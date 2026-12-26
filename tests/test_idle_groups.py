"""Dug out mines ast_m_0155 and ast_s_0169: named idle machines are taken apart once and pay for the repair of the others."""
import json
import unittest
from pathlib import Path

from company import mine as P
from tests.test_refit import asm

GONE = {"gone": ["regolith", "metals", "silicon", "rare_earths", "pgms"], "spent": True}
CONFIG = json.loads((Path(__file__).resolve().parent.parent / "company" / "config.json").read_text())


class Config(unittest.TestCase):
    def test_which_mines_ask(self):
        mines = {(e["dest"], e["name"]): e["mine"] for e in CONFIG["expeditions"] if e.get("mine")}
        self.assertEqual([m["refit"]["groups"] for (d, _), m in mines.items() if d == "ast_m_0155"], [{"silo": 2, "ore": 5, "avionics": 1, "parts": 2, "alloy": 1, "bank": 1}])
        self.assertEqual({n: m["refit"] for (d, n), m in mines.items() if d == "ast_s_0169"}, {"ast-mine-3": {"groups": {}}, "methane-18": {"groups_from": 172800, "groups": {"rare": 1, "metal": 1, "pgm": 1}}})      # the first ship was lost

    def test_the_worn_drills_of_two_mines_go_before_the_better_refineries(self):
        """Tick 173,146: "last" takes the refineries of ast_s_0145 at 0.98 and leaves the metal drills at 0.86."""
        refit = {e["name"]: e["mine"]["refit"] for e in CONFIG["expeditions"] if (e.get("mine") or {}).get("refit")}
        self.assertEqual(refit["methane-14"], {"groups_from": 173200, "groups": {"metal": 1}})
        self.assertEqual({k: v for k, v in refit["methane-54"].items() if k != "last"}, {"groups_from": 173200, "groups": {"metal": 1, "pgm": 1}})
        site = dict(next(e["mine"] for e in CONFIG["expeditions"] if e["name"] == "methane-14"), node="site", grades={"metals": 1.0})
        rows = [asm("bank", 0, 0.97, 4000), asm("metal", 21, 0.86, 1819), asm("refine", 42, 0.98, 815), asm("rare", 42, 0.91, 252), asm("alloy", 39, 0.98, 4000), asm("metal", 3, 0.9, 1)]
        view = {"tick": 173_210, "in_contact": True, "light": {"flux": 0.8, "change": None}, "inventory": {"pgms": 160836.0, "refined_rare": 4345.0, "silicon": 88443.0, "avionics": 19099.0, "structural_parts": 34.0}, "assemblies": rows, "kits": [], "programs": {}, "refusals": []}
        batches, mem = P.plan(site, view, dict(GONE, alloy=True))
        self.assertEqual([a["assembly_id"] for b, _ in batches for a in b if a["kind"] == "scrap_assembly"], ["asm-metal-21"])
        batches, _ = P.plan(site, dict(view, tick=173_220, assemblies=[x for x in rows if x["assembly_id"] != "asm-metal-21"]), mem)
        self.assertFalse([a for b, _ in batches for a in b if a["kind"] == "scrap_assembly"])

    def test_a_mine_that_has_just_landed_keeps_its_drills(self):
        site = dict(next(e["mine"] for e in CONFIG["expeditions"] if e["name"] == "methane-18"), node="site", grades={"metals": 1.0})
        rows = [asm("bank", 0, 0.9, 2885), asm("metal", 1, 0.9), asm("rare", 1, 0.9), asm("pgm", 1, 0.9), asm("alloy", 1, 0.9)]
        for tick, gone in ((172_799, set()), (172_800, {"asm-metal-1", "asm-rare-1", "asm-pgm-1"})):
            view = {"tick": tick, "in_contact": True, "light": {"flux": 0.8, "change": None}, "inventory": {"pgms": 6353.0, "refined_rare": 5617.0, "silicon": 22845.0}, "assemblies": rows, "kits": [], "programs": {}, "refusals": []}
            batches, _ = P.plan(site, view, dict(GONE, alloy=True))
            self.assertEqual({a["assembly_id"] for b, _ in batches for a in b if a["kind"] == "scrap_assembly"}, gone)

    def test_the_idle_drills_of_ast_m_0155_pay_for_its_two_large_groups_of_banks(self):
        """Tick 173,067: a repair of 1,813 banks takes 2.8 kt of parts, 2.2 kt lay there, and nothing went on."""
        silos = [dict(asm("silo", i, 0.98), blueprint="mn_silo_v1") for i in range(9)]
        rows = [asm("bank", 194, 0.742, 2000), asm("bank", 360, 0.745, 1813), asm("alloy", 3, 0.99), *silos, *[asm("ore", i, 0.7) for i in range(4)], asm("ore", 4, 0.69, 180), asm("ore", 9, 0.7, 1), asm("smelt", 1, 0.72, 824), asm("metal", 1, 0.7, 201)]
        site = dict(next(e["mine"] for e in CONFIG["expeditions"] if e.get("dest") == "ast_m_0155"), node="site", grades={"metals": 1.0})
        stock = {"avionics": 14013.0, "pgms": 628853.0, "refined_rare": 77761.0, "structural_parts": 2163.0}
        view = {"tick": 173_100, "in_contact": True, "light": {"flux": 0.8, "change": None}, "inventory": stock, "assemblies": rows, "kits": [], "programs": {}, "refusals": []}
        done = {"silo": 2, "avionics": 1, "parts": 2, "alloy": 1, "bank": 1}
        batches, mem = P.plan(site, view, dict(GONE, alloy=True, scrapped=done, pack={"stopped": "x"}))
        gone = {a["assembly_id"] for b, _ in batches for a in b if a["kind"] == "scrap_assembly"}
        self.assertEqual(gone, {f"asm-ore-{i}" for i in range(5)})                # the single drill, the silos, banks and factories stay
        room = 32.0 + sum(P.BLUEPRINTS[x["blueprint"]]["store"] * x["unit_count"] for x in rows if x["assembly_id"] not in gone)
        self.assertLess(sum(stock.values()), 0.98 * room)
        batches, _ = P.plan(site, dict(view, tick=173_110, assemblies=[x for x in rows if x["assembly_id"] not in gone]), mem)
        self.assertFalse([a for b, _ in batches for a in b if a["kind"] == "scrap_assembly"])      # once, not again

    def test_scrap_at_ast_m_0155_leaves_factories_room_and_most_machines(self):
        """The live groups of tick 172,661: the platinum metals keep their room, and factories stay to turn metals into parts."""
        rows = [asm("silo", i, 0.74) for i in range(11)] + [asm("silo", 11, 0.82, 47)] + [asm("alloy", 1, 0.83), asm("alloy", 3, 0.84), asm("alloy", 4, 0.85, 62)]
        rows += [asm("avionics", 5, 0.82, 176), asm("parts", 1, 0.8), asm("parts", 2, 0.8, 191), asm("bank", 135, 0.75), asm("bank", 194, 0.75, 2000), asm("bank", 360, 0.75, 1813), asm("metal", 4, 0.06, 1)]
        rows += [asm("ore", 1, 0.06, 980), asm("smelt", 1, 0.06, 823), asm("refine", 1, 0.06, 180)]      # worn down, but they still give room
        for x in rows:
            if "silo" in x["label"]:
                x["blueprint"] = "mn_silo_v1"
        site = dict(next(e["mine"] for e in CONFIG["expeditions"] if e.get("dest") == "ast_m_0155"), node="site")
        stock = {"avionics": 12618.0, "pgms": 630293.0, "refined_rare": 79680.0}
        view = {"tick": 1000, "in_contact": True, "light": {"flux": 0.8, "change": None}, "inventory": stock, "assemblies": rows, "kits": [], "programs": {}, "refusals": []}
        batches, mem = P.plan(site, view, dict(GONE, alloy=True, pack={"stopped": "x"}))
        gone = {a["assembly_id"] for b, _ in batches for a in b if a["kind"] == "scrap_assembly"}
        left = [x for x in rows if x["assembly_id"] not in gone]
        units = lambda t: sum(x["unit_count"] for x in left if f"-{t}-" in x["label"])
        room = 32.0 + sum(P.BLUEPRINTS[x["blueprint"]]["store"] * x["unit_count"] for x in left)
        self.assertGreater(len(gone), 0)
        self.assertGreater(room, 1.05 * sum(stock.values()))
        self.assertGreaterEqual(units("alloy"), 200)
        self.assertGreaterEqual(units("bank"), 3813)
        self.assertGreaterEqual(units("silo"), 1800)


if __name__ == "__main__":
    unittest.main()
