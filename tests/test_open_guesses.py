"""Every other test brings its own book of accepted guesses. The real one kept mx-13 in orbit from tick 163,450 on, and nothing said so."""
import json

from company import evidence
from tests.test_company import CFG

HELD = {"methane-9", "methane-3"}          # rivals dig at both bodies: mx-9 waits in orbit for another one, methane-3 was never bought. Nothing is accepted for either
S = {x["name"]: x for x in CFG["expeditions"]}


def full(spec):
    """The body as if nothing had been taken: only the guesses can refuse."""
    least = (spec.get("mine") or {}).get("least_ore_t") or {}
    return {"ore_left_t": {k: 10.0 * q for k, q in least.items()}}


def test_no_approved_ship_waits_for_a_guess_nobody_accepted():
    open_ = {}
    for n in CFG["mandate"]["counts"]:
        if n in S and n in CFG["approved_missions"] and n not in HELD:
            try:
                ok, why = evidence.ready(S[n], full(S[n]))
            except (KeyError, TypeError) as x:
                ok, why = False, f"(guessed) not readable: {x!r}"
            if not ok and "(guessed)" in why:
                open_[n] = why
    assert not open_, json.dumps(open_, indent=1)


def test_every_approved_ship_has_a_practice_landing_passed_or_left():
    """The paid runs are counted for all bodies together: with six of six used, the ship for ast_v_0342 was never bought (tick 163,791)."""
    import json
    from pathlib import Path
    from tests.test_company import CFG
    facts = json.loads((Path(__file__).parent / "fixtures/launch-facts.json").read_text())
    done = [k.split("descent@")[1].split("/")[:2] for k in facts["stands"]]
    due = [s for s in CFG["expeditions"] if s["name"] in CFG["approved_missions"] and s["name"] not in facts["out"] and str(s.get("ship")).startswith("methane_ship")
           and [s["ship"], f"site:{s['body']}:0.0:0.0"] not in done]
    for s in due:
        used = sum(kind == s["ship"] for kind, _ in done) + sum(x["ship"] == s["ship"] for x in due)
        assert used <= s["vessel"]["stand_runs"], (s["name"], used)
    assert ["methane_ship_650", "site:ast_c_0059:0.0:0.0"] in done
