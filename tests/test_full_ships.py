"""Three ships waited in low orbit with full tanks when their windows closed or others dug at their bodies: they take bodies they reach with one more tanker each."""
import pytest

from company import depot, fuel, routes
from tests import measured_world as M
from tests.test_company import CFG as LIVE

SPECS = {x["name"]: x for x in LIVE["expeditions"]}


@pytest.mark.parametrize("name,body,lox,lch4,first,last,read", [("methane-9", "ast_c_0125", 260.66, 73.09, 164_170, 164_380, 163_950),
                                                                 ("methane-44", "ast_s_0214", 277.43, 77.79, 163_480, 163_630, 163_100),
                                                                 ("methane-26", "ast_c_0072", 300.0, 83.0, 164_030, 164_140, 163_600)])
def test_one_more_tanker_is_enough(name, body, lox, lch4, first, last, read):
    """methane-9 needs none for its third body."""
    s = SPECS[name]
    load, lift = depot.payload(s), fuel.TANKER_LOAD / depot.LOX_MARGIN * (0 if name == "methane-9" else 1)
    assert s["dest"] == s["body"] == body and s["cargo"]["silicon"] <= 0.5
    got = routes.from_tanks(M.KNOWN, s, s["from"], load, {"lox": lox + 0.78 * lift, "lch4": lch4 + 0.22 * lift}, read, max(read + 4, s["not_before_tick"]), read + s["look_ticks"])
    assert got and first <= got[1] <= last and got[0] <= s["max_dv_km_s"]


def test_no_two_missions_share_a_ship_or_a_body():
    never = {"methane-17": "ast_c_0208"}      # planned, never bought, and without money it cannot be: methane-78 has its body now
    grants = LIVE["approved_missions"]
    assert all(not any(grants[n].get(k) for k in ("ships", "tankers", "max_usd")) and next(x["body"] for x in LIVE["expeditions"] if x["name"] == n) == b for n, b in never.items())
    live = [x for x in LIVE["expeditions"] if x["name"] in grants and x.get("vessel") and x["name"] not in never]
    assert len({x["vessel"]["label"] for x in live}) == len(live) and len({x["body"] for x in live}) == len(live)
