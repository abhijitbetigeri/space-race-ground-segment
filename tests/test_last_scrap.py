"""ast_s_0223 after its last hot pass: idle drills become the parts its banks lack, one group at a time and only while parts are short. Numbers of tick 168,626."""
import copy

import pytest

from company import longevity as L, mine as P
from tests.test_company import CFG
from tests.test_refit import asm

SPEC = next(x for x in CFG["expeditions"] if x["dest"] == "ast_s_0223")
RULE = SPEC["mine"]["refit"]["last"]
SIZES = {"metal": 1082, "refine": 876, "rare": 229, "pgm": 123, "sili": 16, "alloy": 4000, "avionics": 63, "silo": 1609}
WEAR = 2e-5


class Mine:
    def __init__(self, parts=2000.0, health=0.955, silicon=310_000.0, factories=True, tick=170_840, last=True):
        rows = [asm("bank", i, health, 4000) for i in range(20)] + [dict(asm("bank", 0, 0.96, n), assembly_id=f"asm-{t}-9", label=f"mn-{t}-f-9", blueprint=P.blueprint_for(t, "f", True)) for t, n in SIZES.items() if factories or t != "alloy"]
        rows += [dict(asm("bank", 0, 0.96, 1), assembly_id="asm-metal-s", label="mn-metal-s-8", blueprint="mn_miner_sun_s_v1")]
        self.asm = {a["assembly_id"]: a for a in rows}
        for a in rows:
            if "-bank-" in a["label"]:
                a["blueprint"] = "mn_bank_sun_v1"
            a["site_autonomy_program_id"] = P.program_for(P._role(a["label"])[0])
        self.stock = {"structural_parts": parts, "avionics": 125_873.0, "silicon": silicon, "metals": 0.0, "pgms": 518_232.0, "refined_rare": 0.0}
        self.site = dict(copy.deepcopy(SPEC["mine"]), node="site:x:0.0:0.0")
        if not last:
            self.site["refit"].pop("last")
        self.mem = {"gone": ["metals", "pgms", "rare_earths", "regolith", "silicon"], "spent": True, "alloy": True, "unit_cap": 10_000, "cap_seen": [], "alarms": [], "dug": {}}
        self.tick, self.scrapped, self.repairs = tick, [], 0

    def look(self, step=12):
        view = {"tick": self.tick, "in_contact": True, "light": {"flux": 0.75, "change": None}, "inventory": dict(self.stock), "assemblies": copy.deepcopy(list(self.asm.values())), "kits": [], "programs": {},
                "refusals": [], "until": L.CAMPAIGN_END, "loss_ahead": WEAR * (L.CAMPAIGN_END - self.tick), "left": {}}
        batches, self.mem = P.plan(self.site, view, self.mem)
        for a in (a for b, _ in batches for a in b):
            x = self.asm.get(a.get("assembly_id"))
            if a["kind"] == "scrap_assembly":
                t = 0.71 * P.BLUEPRINTS[x["blueprint"]]["mass_t"] * x["health"] * x["unit_count"]
                self.stock["metals"] += 0.6 * t
                self.stock["structural_parts"] += 0.4 * t
                self.scrapped.append((self.tick, x["label"]))
                del self.asm[x["assembly_id"]]
            elif a["kind"] == "repair_assembly":
                gain = min(0.25, 1.0 - x["health"])
                self.stock["structural_parts"] -= 0.51 * P.BLUEPRINTS[x["blueprint"]]["bom"]["structural_parts"] * gain * x["unit_count"]
                x["health"] += gain
                self.repairs += 1
            elif a["kind"] == "bind_site_autonomy":
                x["site_autonomy_program_id"] = a["program_id"]
            elif a["kind"] == "set_policy":
                x["policy"] = dict(x.get("policy") or {}, **(a.get("policy") or {}))
        n = min(500.0 * step, self.stock["metals"] / 1.4, self.stock["silicon"] / 0.3) if "asm-alloy-9" in self.asm else 0.0
        for c, q in (("metals", -1.4), ("silicon", -0.3), ("structural_parts", 1.25)):
            self.stock[c] += q * n
        for a in self.asm.values():
            a["health"] -= WEAR * step
        self.tick += step

    def end(self):
        while self.tick < L.CAMPAIGN_END:
            self.look()
            assert min(self.stock.values()) > -1e-6
        return sum(P.BLUEPRINTS[a["blueprint"]]["price"] * a["unit_count"] * a["health"] for a in self.asm.values())


def test_only_these_mines_have_the_rule_and_only_one_gives_banks():
    rules = {x["dest"]: x["mine"]["refit"]["last"] for x in CFG["expeditions"] if ((x.get("mine") or {}).get("refit") or {}).get("last")}
    assert set(rules) == {"ast_s_0223", "ast_s_0501", "ast_m_0007", "ast_m_0119", "ast_s_0030", "ast_s_0034"}
    assert [d for d, r in rules.items() if "bank" in r["jobs"]] == ["ast_s_0223"]
    assert rules["ast_s_0501"] == {"from": 172_700, "jobs": ["metal", "refine", "rare", "pgm", "sili", "ore", "smelt"]}
    assert RULE == {"from": 170_850, "jobs": ["metal", "refine", "rare", "pgm", "sili", "alloy", "bank"], "share": 0.12}


def test_a_mine_short_of_parts_ends_with_more():
    with_rule, without = Mine(), Mine(last=False)
    assert with_rule.end() > without.end() + 1e8 and with_rule.scrapped and not without.scrapped
    assert with_rule.repairs > without.repairs
    assert min(t for t, _ in with_rule.scrapped) >= RULE["from"] and with_rule.scrapped[0][1] == "mn-metal-f-9"
    assert all(label.split("-")[1] in RULE["jobs"] and label.split("-")[2] == "f" for _, label in with_rule.scrapped)
    ticks = [t for t, _ in with_rule.scrapped]
    assert len(set(ticks)) == len(ticks)                    # one group at a look


def test_a_mine_with_enough_parts_takes_nothing_apart():
    m = Mine(parts=60_000.0)
    m.end()
    assert not m.scrapped


def test_nothing_goes_before_its_tick():
    m = Mine(tick=170_700)
    while m.tick < RULE["from"]:
        m.look()
    assert not m.scrapped


@pytest.mark.parametrize("k", [dict(silicon=0.0), dict(factories=False)])
def test_without_silicon_or_factories_it_still_loses_nothing(k):
    assert Mine(**k).end() >= Mine(last=False, **k).end() - 1e6


def test_the_next_group_waits_until_the_last_is_gone_from_the_telemetry():
    m = Mine(tick=170_852)
    live = [{"id": i, "a": a, "task": P._role(a["label"])[0], "units": a["unit_count"], "health": a["health"], "bp": a["blueprint"]} for i, a in m.asm.items()]
    mem = dict(m.mem)
    one = P._last_scrap(RULE, live, m.stock, mem, 170_852)
    assert one["id"] == "asm-metal-9" and P._last_scrap(RULE, live, m.stock, mem, 170_860) is None
    two = P._last_scrap(RULE, [x for x in live if x["id"] != one["id"]], dict(m.stock, metals=12_000.0), mem, 170_860)          # its scrap is in the store
    assert two["id"] == "asm-refine-9"
    assert P._last_scrap(RULE, live, m.stock, dict(m.mem, gone=["metals"]), 170_852) is None      # still digging for platinum metals


class Worn(Mine):
    """The mine of tick 172,706: no drills left, no parts, banks at 0.89. `arrives`: the share of the scrap that reaches the store."""
    def __init__(self, arrives=1.0, **k):
        super().__init__(**{"parts": 58.0, "health": 0.89, "tick": 170_860, **k})
        for i in [i for i, a in self.asm.items() if P._role(a["label"])[0] in ("metal", "refine", "rare", "pgm", "sili")]:
            del self.asm[i]
        self.arrives, self.most = arrives, 0

    def look(self, step=12):
        before, n = dict(self.stock), len(self.scrapped)
        if self.arrives < 1.0:                               # the scrap of this look is lost on the way: it is taken out again before the factories see it
            real, self.stock = self.stock, dict(self.stock)
        super().look(step)
        if self.arrives < 1.0 and len(self.scrapped) > n:
            self.stock = before

    def banks(self):
        return sum(a["unit_count"] for a in self.asm.values() if "-bank-" in a["label"])


def test_a_few_worn_banks_mend_the_others():
    m, idle = Worn(health=0.80), Worn(health=0.80, last=False)
    assert m.end() > 1.05 * idle.end() and m.scrapped and all("-bank-" in label for _, label in m.scrapped)
    assert sum(a["health"] * a["unit_count"] for a in m.asm.values() if "-bank-" in a["label"]) > 0.90 * m.banks() and m.banks() >= 0.88 * idle.banks()


def test_drills_go_before_banks():
    m = Mine(parts=58.0, health=0.80)
    m.end()
    kinds = [label.split("-")[1] for _, label in m.scrapped]
    assert "bank" in kinds and kinds == sorted(kinds, key=lambda k: k == "bank")


def test_never_more_than_the_share_of_the_banks_in_600_ticks():
    m = Worn()
    for a in m.asm.values():
        if "-bank-" in a["label"]:
            a["health"] = 0.35                               # far more is lacking than two groups give
    all_, end = m.banks(), m.tick + 480
    while m.tick < end:
        m.look()
    assert 0 < all_ - m.banks() <= 0.12 * all_
    assert sum(n for _, n in m.mem["last_banks"]) == all_ - m.banks()


def test_scrap_that_does_not_arrive_stops_it_for_600_ticks():
    m = Worn(arrives=0.0)
    all_ = m.banks()
    for _ in range(40):
        m.look()
    assert all_ - m.banks() == 4000 and m.tick < m.mem["last_hold"] <= m.tick + 600
    m.tick = m.mem["last_hold"]
    for _ in range(200):
        m.look()
    assert all_ - m.banks() == 8000 and m.mem["last_hold"] > m.tick + 5000          # the second time it ends


@pytest.mark.parametrize("k", [dict(silicon=0.0), dict(factories=False)])
def test_no_bank_goes_where_its_metal_is_of_no_use(k):
    m = Worn(**k)
    m.end()
    assert not m.scrapped


@pytest.mark.parametrize("dest", ["ast_m_0119", "ast_s_0501", "ast_m_0007"])
def test_drills_whose_scrap_does_not_arrive_stop_it_too(dest):
    m = Worn(arrives=0.0)
    m.site["refit"] = dict(copy.deepcopy(next(x for x in CFG["expeditions"] if x["dest"] == dest and x.get("mine"))["mine"]["refit"]), groups={})          # the rule alone, without the one group that goes in any case
    m.site["refit"]["last"]["from"] = 172_700
    for i, n in enumerate((900, 800, 700, 600)):
        a = dict(asm("bank", 0, 0.9, n), assembly_id=f"asm-metal-{i}", label=f"mn-metal-f-{i}", blueprint=P.blueprint_for("metal", "f", True), site_autonomy_program_id=P.program_for("metal"))
        m.asm[a["assembly_id"]] = a
    m.tick, all_ = 172_710, m.banks()
    for _ in range(60):
        m.look()
        if m.tick > 173_500:
            break
    assert m.banks() == all_ and 1 <= len(m.scrapped) <= 2 and m.mem["last_hold"] > m.tick
