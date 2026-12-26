"""Dug-out mines: silos where a full store keeps idle machines from being taken apart (ast_s_0034, tick 173,319), and idle machines that become banks (ast_s_0030)."""
import copy

import pytest

from company import longevity as L, mine as P
from tests.test_company import CFG
from tests.test_refit import asm

END = 181_440
WEAR = {"bank": 1.53e-5, "silo": 1.53e-5}
SPEC = {x["dest"]: x["mine"] for x in CFG["expeditions"] if x.get("mine")}
RULES = {d: m["refit"]["last"] for d, m in SPEC.items() if (m.get("refit") or {}).get("last")}
FULL = dict(sizes={"parts": [1500, 1500], "refine": [200] * 6, "rare": [120, 200], "sili": [200, 178], "avionics": [112, 200, 200]}, banks=(6, 2000, 0.96), health=0.8, tick=173_510,
            stock={"avionics": 57_000.0, "pgms": 436_900.0, "refined_rare": 95_438.0, "silicon": 31_628.0, "structural_parts": 67.0})
IDLE = dict(sizes={"alloy": [2548], "refine": [1629], "metal": [1529], "smelt": [1061], "parts": [532], "rare": [473]}, banks=(3, 3700, 0.96), health=0.98, tick=173_510,
            stock={"avionics": 1.0, "pgms": 133_864.0, "refined_rare": 17_235.0, "silicon": 92_692.0, "structural_parts": 19_765.0})


class Yard:
    def __init__(self, dest, sizes, banks, health, tick, stock, last=True, arrives=1.0, **rule):
        self.asm, self.n = {}, 0
        for t, groups in [("bank", [banks[1]] * banks[0]), *sizes.items()]:
            for i, n in enumerate(groups):
                a = dict(asm("bank", i, banks[2] if t == "bank" else health, n), assembly_id=f"asm-{t}-{i}", label=f"mn-{t}-f-{i + 1}", blueprint=P.bank_for(SPEC[dest]) if t == "bank" else P.blueprint_for(t, "f", True))
                self.asm[a["assembly_id"]] = dict(a, battery_kwh=P.BLUEPRINTS[a["blueprint"]]["battery_kwh"] * n, site_autonomy_program_id=P.program_for(t))
        self.stock = {"metals": 0.0, **stock}
        self.site = dict(copy.deepcopy(SPEC[dest]), node="site:x:0.0:0.0")
        self.site["refit"] = {"groups": {}, "shops": {}, **({"last": dict(self.site["refit"]["last"], **rule)} if last else {})}
        self.mem = {"gone": ["metals", "pgms", "rare_earths", "regolith", "silicon"], "spent": True, "alloy": dest != "ast_s_0034", "unit_cap": 10_000, "cap_seen": [], "alarms": [], "dug": {}}
        self.nozzles, self.tick, self.scrapped, self.alarms, self.arrives, self.fullest = True, tick, [], set(), arrives, 0.0

    room = lambda self: 32.0 + sum(P.BLUEPRINTS[a["blueprint"]]["store"] * a["unit_count"] for a in self.asm.values())
    units = lambda self, *t: sum(a["unit_count"] for a in self.asm.values() if P._role(a["label"])[0] in t)
    job = staticmethod(lambda a: P._role(a["label"])[0])

    def look(self, step=4):
        view = {"tick": self.tick, "in_contact": True, "light": {"flux": 0.75, "change": None}, "inventory": dict(self.stock), "assemblies": copy.deepcopy(list(self.asm.values())), "kits": [], "programs": {},
                "refusals": [], "until": END, "loss_ahead": 1.53e-5 * (END - self.tick), "left": {}, "designs": list(P.BLUEPRINTS)}
        batches, self.mem = P.plan(self.site, view, self.mem)
        self.alarms |= set(self.mem.get("alarms") or ())
        for a in (a for b, _ in batches for a in b):
            x = self.asm.get(a.get("assembly_id")) or next((y for y in self.asm.values() if y["label"] == a.get("assembly_id")), None)
            if a["kind"] == "scrap_assembly":
                b, h, n = P.BLUEPRINTS[x["blueprint"]], x["health"], x["unit_count"]
                for c, q in (("metals", 0.426 * b["mass_t"]), ("structural_parts", 0.284 * b["mass_t"]), ("avionics", 0.34 * b["bom"].get("avionics", 0.0))):
                    self.stock[c] += self.arrives * q * h * n
                self.scrapped.append((self.tick, self.job(x), n))
                del self.asm[x["assembly_id"]]
            elif a["kind"] == "repair_assembly":
                gain, bom = min(0.25, 1.0 - x["health"]), P.BLUEPRINTS[x["blueprint"]]["bom"]
                self.stock["structural_parts"] -= 0.51 * bom["structural_parts"] * gain * x["unit_count"]
                x["health"] += gain
            elif a["kind"] in ("build_assembly", "expand_facility"):
                name, n = a.get("blueprint_id") or x["blueprint"], a.get("add_units", 1)
                for c, q in P.BLUEPRINTS[name]["bom"].items():
                    self.stock[c] -= q * n
                if a["kind"] == "expand_facility":
                    x["health"], x["unit_count"] = (x["health"] * x["unit_count"] + n) / (x["unit_count"] + n), x["unit_count"] + n
                else:
                    self.n += 1
                    self.asm[f"new-{self.n}"] = dict(asm("bank", 0, 1.0, 1), assembly_id=f"new-{self.n}", label=a["label"], blueprint=name, site_autonomy_program_id="")
            elif a["kind"] == "bind_site_autonomy" and x:
                x["site_autonomy_program_id"] = a["program_id"]
            elif a["kind"] == "set_policy" and x:
                x["policy"] = dict(x.get("policy") or {}, **(a.get("policy") or {}))
        assert min(self.stock.values()) > -1e-6
        if self.scrapped and self.scrapped[-1][0] == self.tick:
            self.fullest = max(self.fullest, sum(self.stock.values()) / self.room())
        s = self.stock
        # the planner gives the older factories the nozzle program too
        lots = min(0.5 * step * (self.units("alloy", "parts") if self.mem.get("alloy") and self.nozzles else 0), s["metals"] / 1.2, s["pgms"] / 0.15, s["refined_rare"] / 0.2)
        for c, q in (("metals", -1.2), ("pgms", -0.15), ("refined_rare", -0.2), ("structural_parts", 1.25), ("avionics", 0.18)):
            s[c] += q * lots
        plain = min(0.5 * step * self.units("alloy", "parts") - lots, s["metals"] / 1.4, s["silicon"] / 0.3)
        for c, q in (("metals", -1.4), ("silicon", -0.3), ("structural_parts", 1.25)):
            s[c] += q * plain
        for a in self.asm.values():
            a["health"] -= WEAR.get(self.job(a), 0.95e-5) * step
            a["battery_kwh"] = P.BLUEPRINTS[a["blueprint"]]["battery_kwh"] * a["unit_count"]
        self.tick += step

    def end(self, until=END):
        while self.tick < until:
            self.look(3 if self.tick < 173_900 or self.tick > END - 120 else 40)
        price = {"pgms": 3360.0, "refined_rare": 2160.0, "avionics": 1920.0, "structural_parts": 336.0, "metals": 140.0}
        return sum(0.88 * P.BLUEPRINTS[a["blueprint"]]["price"] * a["unit_count"] * a["health"] for a in self.asm.values()) + sum(price.get(c, 0.0) * q for c, q in self.stock.items())


def test_which_mines_have_the_options():
    assert {d for d, r in RULES.items() if r.get("recast")} == {"ast_s_0030", "ast_m_0007", "ast_m_0119"}
    assert RULES["ast_s_0034"] == {"from": 173_500, "jobs": ["refine", "rare", "sili", "avionics"], "silos": True, "most": 0.984, "stuck": 0.994}
    assert not any(d in RULES for d in ("ast_s_0169", "ast_c_0038", "ast_c_0081"))          # their parts are wanted for other things
    assert not any("bank" in r["jobs"] for r in RULES.values() if r.get("recast"))


def test_a_full_store_gets_silos_and_then_the_idle_machines_mend_the_others():
    m, old = Yard("ast_s_0034", **FULL), Yard("ast_s_0034", **FULL, silos=False)
    assert sum(m.stock.values()) > 0.96 * m.room()
    assert m.end() > old.end() + 1e8
    assert m.units("silo") > 100 and {j for _, j, _ in m.scrapped} == {"refine", "rare", "sili", "avionics"} and len(old.scrapped) < 2
    assert m.fullest < P.STUCK_MOST and m.units("parts") == 3000
    assert m.stock["refined_rare"] > 95_000.0 and m.stock["pgms"] > 435_000.0          # the machine that throws out surplus never woke up
    assert sum(m.stock.values()) < 0.985 * m.room() and not [x for x in m.alarms if "did not arrive" in x]


def test_the_share_of_the_room_stays_under_the_valve():
    assert P._last_most({"most": 2.0}) == P.VENT_START - 0.001 and P._last_most({}) == P.SCRAP_MOST and P._last_most({"most": 0.9}) == 0.9


def test_no_repair_takes_the_parts_the_silos_need():
    m = Yard("ast_s_0034", **FULL)
    m.mem["last_short"] = 3000.0
    assert P._held_for_silos(m.site["refit"], m.mem) == pytest.approx(11 * P.BLUEPRINTS["mn_silo_v1"]["bom"]["structural_parts"])
    assert P._held_for_silos({"groups": {}}, m.mem) == P._held_for_silos(m.site["refit"], {"last_short": -5.0}) == P._held_for_silos(None, {}) == 0.0


def test_idle_machines_become_banks():
    m, old = Yard("ast_s_0030", **IDLE), Yard("ast_s_0030", **IDLE, last=False)
    assert m.end() > old.end() + 1e8
    assert m.units("bank") > old.units("bank") + 5000 and m.units("alloy", "parts") >= 400
    assert not [x for x in m.alarms if "did not arrive" in x]          # the parts are built in at once, that is no loss
    assert len({t for t, _, _ in m.scrapped}) == len(m.scrapped)       # one group at a look


def test_nothing_is_recast_just_before_the_count_nor_while_the_mine_digs():
    late = Yard("ast_s_0030", **dict(IDLE, tick=END - P.RECAST_ENDS + 1))
    late.end()
    digs = Yard("ast_s_0030", **IDLE)
    digs.mem["gone"] = ["metals", "silicon"]
    early = Yard("ast_s_0030", **dict(IDLE, tick=173_400))
    early.end(173_496)
    for _ in range(20):
        digs.look()
    assert not late.scrapped and not digs.scrapped and not early.scrapped


@pytest.mark.parametrize("lacks", [dict(silicon=0.0, pgms=0.0), dict(silicon=0.0, refined_rare=0.0), dict(avionics=0.0, pgms=0.0)])
def test_nothing_is_recast_where_the_banks_could_not_be_built(lacks):
    m = Yard("ast_s_0030", **dict(IDLE, stock={**IDLE["stock"], **lacks}))
    for _ in range(40):
        m.look()
    assert not m.scrapped


def test_the_last_factories_stay():
    m = Yard("ast_s_0030", **dict(IDLE, sizes={"alloy": [300, 300], "metal": [500]}))
    m.end()
    assert m.units("alloy", "parts") == 600


def test_scrap_that_never_comes_stops_it_even_with_a_store_full_of_parts():
    m = Yard("ast_s_0030", **IDLE, arrives=0.0)
    m.end(174_000)
    assert len(m.scrapped) == 1 and [x for x in m.alarms if "did not arrive" in x]


def test_a_memory_from_before_the_change_is_read():
    m = Yard("ast_s_0030", **IDLE)
    m.mem.update(last_due=["asm-gone", 900.0], last_scrap=["asm-gone", 173_400])
    for _ in range(4):
        m.look()
    assert "last_hold" not in m.mem and m.scrapped


def test_it_stops_after_one_small_group_when_the_factories_make_plain_parts():
    m = Yard("ast_s_0030", **IDLE)
    m.nozzles = False
    m.end(174_000)
    assert [j for _, j, _ in m.scrapped] == ["rare"] and [x for x in m.alarms if "plain parts" in x]
    m.end()
    assert len(m.scrapped) == 2                              # once more after the pause, then never again


def test_a_little_silicon_used_on_the_side_does_not_stop_it():
    m = Yard("ast_s_0030", **IDLE)
    m.mem.update(last_sili=[92_692.0 + 80.0, 1000.0, 0.0], last_scrap=["asm-gone", 173_400])          # 80 t of 214
    for _ in range(4):
        m.look()
    assert m.scrapped and not [x for x in m.alarms if "plain parts" in x]


def rows(m):
    return [{"id": i, "a": a, "task": P._role(a["label"])[0], "units": a["unit_count"], "health": a["health"], "bp": a["blueprint"]} for i, a in m.asm.items()]


def test_what_a_mine_holds_does_not_change_when_parts_become_banks_or_health():
    m = Yard("ast_s_0030", **IDLE)
    live, stock, bank = rows(m), dict(m.stock, avionics=5000.0), P.BLUEPRINTS["mn_bank_sun_v1"]["bom"]
    before = P._holds(live, stock)
    built = live + [{"id": "new", "task": "bank", "units": 1000, "health": 1.0, "bp": "mn_bank_sun_v1"}]
    assert P._holds(built, dict(stock, **{c: stock[c] - 1000 * bank[c] for c in ("structural_parts", "avionics")})) == pytest.approx(before)
    x = live[0]
    mended = [dict(x, health=x["health"] + 0.02), *live[1:]]
    assert P._holds(mended, dict(stock, structural_parts=stock["structural_parts"] - 0.5 * 0.02 * x["units"] * P.BLUEPRINTS[x["bp"]]["bom"]["structural_parts"])) == pytest.approx(before, rel=1e-3)
    assert P._holds(live, stock, x["id"]) < before


def after_scrap(m, metals=0.0, **stock):
    """The look after a group of 12 idle drills went at tick 174,004 of ast_s_0030: 214 t of scrap, 129 t of it metals."""
    live = rows(m)
    m.mem.update(last_scrap=["asm-gone", m.tick - 6], last_due=["asm-gone", 214.0, round(P._holds(live, m.stock), 1), m.tick - 6], last_sili=[m.stock["silicon"], 129.0, round(P._holds(live, m.stock, None, ("avionics",)) + 10.0, 1)], reserve_t=27_000.0)
    for c, q in stock.items():
        m.stock[c] += q
    m.look()
    return m.mem


def test_metals_that_became_avionics_are_no_loss():
    mem = after_scrap(Yard("ast_s_0030", **IDLE), structural_parts=88.0, avionics=300.0, silicon=-357.0, refined_rare=-156.0)          # the live reading of tick 174,010
    assert not mem.get("last_hold") and not mem.get("last_lost") and not mem.get("last_plain")


def test_plain_parts_and_missing_scrap_are_still_seen():
    plain = after_scrap(Yard("ast_s_0030", **IDLE), structural_parts=200.0, avionics=10.0, silicon=-28.0)
    assert plain["last_plain"] == 1 and plain["last_hold"] == 174_110 and not plain.get("last_lost")
    lost = after_scrap(Yard("ast_s_0030", **IDLE))
    assert lost["last_lost"] == 1 and lost["last_hold"] == 174_110


def test_parts_that_worn_machines_took_for_themselves_are_no_loss():
    m = Yard("ast_s_0034", **FULL)
    for i in range(3):
        m.asm[f"asm-refine-{i}"]["health"] = 0.49
    live = rows(m)
    m.mem.update(last_scrap=["asm-gone", m.tick - 6], last_due=["asm-gone", 1533.0, round(P._holds(live, m.stock), 1), m.tick - 6])
    for i in range(3):
        m.asm[f"asm-refine-{i}"]["health"] = 0.63            # 802 t
    m.stock["structural_parts"] += 393.0
    m.look()
    assert not m.mem.get("last_lost") and not m.mem.get("last_hold")


def test_one_good_reading_clears_the_count():
    m = Yard("ast_s_0030", **IDLE)
    m.mem.update(last_lost=1, last_plain=1)
    mem = after_scrap(m, structural_parts=88.0, avionics=300.0, silicon=-357.0)
    assert not mem["last_lost"] and not mem["last_plain"]


STUCK = dict(FULL, sizes=dict(FULL["sizes"], refine=[200] * 5), stock=dict(FULL["stock"], pgms=436_900.0 - 9_000.0, structural_parts=24.0))          # ast_s_0034 at tick 174,354: the pause cost it the parts of its silos


def test_a_mine_without_parts_for_silos_lets_one_group_go_and_goes_on():
    m, old = Yard("ast_s_0034", **STUCK), Yard("ast_s_0034", **STUCK, stuck=0.0)
    assert 0.975 < sum(m.stock.values()) / m.room() < 0.985
    m.end(173_640), old.end(173_640)
    assert not old.scrapped and old.units("silo") < 3
    assert m.scrapped[0][1:] == ("avionics", 112) and len(m.scrapped) > 4 and m.units("silo") > 60
    assert P.VENT_START < m.fullest <= P.STUCK_MOST and m.mem["vent"] is None
    assert m.stock["refined_rare"] > 95_000.0 and m.stock["silicon"] > 25_000.0          # nothing was thrown out


def test_no_group_goes_that_would_fill_the_store():
    m = Yard("ast_s_0034", **dict(STUCK, stock=dict(STUCK["stock"], pgms=436_900.0 - 2_000.0)))
    assert sum(m.stock.values()) / m.room() > 0.985
    for _ in range(20):
        m.look()
    assert not m.scrapped


def test_the_valve_stays_where_it_was_at_all_other_mines():
    assert P._vent_start(None) is P._vent_start({"last": {"silos": True}}) is None and P._vent_start({"last": {"stuck": 0.994}}) == P.STUCK_MOST + 0.002 < 1.0
    assert [d for d, r in RULES.items() if r.get("stuck")] == ["ast_s_0034"]


def test_a_pause_scraps_nothing_but_keeps_the_parts_of_the_silos():
    m = Yard("ast_s_0034", **dict(STUCK, stock=dict(STUCK["stock"], structural_parts=460.0)))
    m.mem["last_hold"] = m.tick + 600
    for _ in range(30):
        m.look()
    assert not m.scrapped and m.units("silo") > 10 and m.stock["structural_parts"] > 0.0
    m.end(m.mem["last_hold"] + 90)
    assert m.scrapped and m.fullest <= 0.984                 # with its silos there it needs no exception
