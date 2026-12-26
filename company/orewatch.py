"""Is somebody else mining where a mission wants to go? Enough ore left does not answer that: methane-1 left for a body with 99.99% of its
ore, 5 t were missing, and 200 ticks later the rival there dug 8,000 t per tick.

Two signs, asked before the kit is bought, before every tanker and again when the ship is to leave:

    the mix     all untouched bodies of a class hold their ores in the same proportions, within 1%. Nobody digs them in those proportions, so
                a body that is off its mix has been mined, however long ago. A mine that has stopped can start again: ast_s_0092 was quiet
                for 960 ticks and then lost 18,000 t in 27.
    the record  `watch` keeps the ore of every body from the first reading on. A body that lost anything since has somebody on it.

No kit and no tanker is bought for such a body. A ship that is ready is held only while an untouched body of another mission is in its reach:
it keeps its fuel and can be sent there, by a change of `dest` and `body` in its mission. Without one it goes and says so, because what ore is
left is worth more than a ship that waits. `"dug_ok": true` in a mission says the operator knows and wants it all the same; then a loss is only
reported. It is needed for a second ship to a mine of our own. `"known_loss_t": 870.0` is narrower: an old loss of that size is known to the operator
and accepted, and one tonne more holds the mission as before.
"""
import math

from rules import bridge

QUIET = 20          # ticks a body must have been watched at the least. Rivals' mines were seen to take 5 t in their first few ticks
SAME_T = 0.5        # tonnes: a smaller difference is no digging. Counted from the first reading, so slow digging adds up
MIX_PERCENT = 97    # of the ore that is left most, measured against the mix, the one that is left least must reach this
# tonnes per tonne of the ore named first: medians of the bodies found, tick 159,296 (58 S, 14 M, 47 C bodies within 5%, all large ones within 1%)
MIX = {"S": {"silicon": 1.0, "metals": 0.750, "pgms": 0.610, "rare_earths": 0.786, "regolith": 0.964},
       "M": {"thorium_isotopes": 1.0, "metals": 2.361, "pgms": 2.517, "rare_earths": 1.941, "regolith": 0.787},
       "C": {"water_ice": 1.0, "metals": 0.184, "rare_earths": 0.469, "regolith": 0.449},
       "V": {"silicon": 1.0, "metals": 0.714, "pgms": 0.515, "rare_earths": 0.770, "regolith": 0.799}}          # tick 163,262: three bodies, within 1%


def body(spec):
    return spec.get("body") or spec["dest"]


def _concerns(spec):
    return bool(spec.get("land") and spec.get("tof_hours"))         # landings on asteroids; the Moon's ore is not counted by the game


def _ore(v, spec):
    return (v.discovered.get(body(spec)) or {}).get("commodity_reserves_t")


def kind(name):
    """S, M, C or V, from the game's own name of the body (ast_s_0092)."""
    part = str(name).split("_")
    return part[1].upper() if len(part) == 3 and part[0] == "ast" else None


def untouched_percent(name, ore):
    """How much of its mix the body still has, by its scarcest ore: 100 for an untouched one, 0 when an ore is gone or the class is unknown."""
    mix = MIX.get(kind(name))
    if not mix or not ore:
        return 0
    left = [float(ore.get(c) or 0.0) / q for c, q in mix.items()]
    return math.floor(100.0 * min(left) / max(left)) if max(left) > 0 else 0


def lost(was, now):
    """Tonnes gone between two readings, all ores together. An ore that grew does not hide one that shrank."""
    return sum(max(0.0, q - (now.get(c) or 0.0)) for c, q in was.items())


def watch(v, ledger, log):
    """Take this round's reading of every body, so that a mission added late finds its body's history."""
    gone = {e["name"] for e in ledger.get("expeditions") or [] if e.get("sent") or e.get("done")}
    wanted = {body(s) for s in v.cfg.get("expeditions") or [] if _concerns(s) and s["name"] not in gone}
    seen = ledger.get("ore_watch") or {}
    new = dict(seen)
    for name, rock in v.discovered.items():
        now, old = rock.get("commodity_reserves_t"), seen.get(name)
        if now is None:
            continue
        if old is None:
            new[name] = {"since": v.tick, "ore": now}
            continue
        if any((q or 0.0) > old["ore"].get(c, 0.0) for c, q in now.items()):
            old = new[name] = dict(old, ore={c: max(old["ore"].get(c, 0.0), now.get(c) or 0.0) for c in {*old["ore"], *now}})
        if "dug" not in old and lost(old["ore"], now) > SAME_T:
            new[name] = dict(old, dug=v.tick)
            if name in wanted:
                log("ore_loss", body=name, tonnes=round(lost(old["ore"], now), 1), watched_since=old["since"], tick=v.tick)
    if new != seen:
        ledger.set("ore_watch", new)


def why_not(v, ledger, spec):
    """Why nothing may be bought for this body, or ""."""
    if not _concerns(spec) or spec.get("dug_ok"):
        return ""
    name, now = body(spec), _ore(v, spec)
    old = (ledger.get("ore_watch") or {}).get(name)
    if now is None or old is None:
        return f"the ore of {name} was not read"
    gone, mix = lost(old["ore"], now), untouched_percent(name, now)
    long = max(0, v.tick - old["since"])
    missing = math.ceil(gone) if gone > SAME_T or "dug" in old else 0
    known = spec.get("known_loss_t")
    if type(known) in (int, float) and 0 < known < math.inf and gone <= known:
        missing = 0
    if bridge.evidence_decision(facts=[("measured", QUIET, long, True), ("measured", 0, missing, False), ("measured", MIX_PERCENT, mix, True)])["allow"]:
        return ""
    if missing:
        return f"somebody digs at {name}: ore has gone missing since tick {old['since']}"
    if mix < MIX_PERCENT:
        return f"{name} has been mined before: its scarcest ore is at {mix}% of the mix of an untouched body"
    return f"the ore of {name} has not been watched for {QUIET} ticks yet"


def leaving(v, ledger, spec, log):
    """The ship goes although somebody may be there: say how much is gone."""
    old, now = (ledger.get("ore_watch") or {}).get(body(spec)), _ore(v, spec)
    gone = lost(old["ore"], now) if _concerns(spec) and old and now is not None else 0.0
    if gone > SAME_T:
        text = f"{spec['name']} leaves for {body(spec)} although {gone:,.0f} t of its ore are gone since tick {old['since']}"
        ledger.note(v.tick, "expedition", "alarm", text)
        log("ore_alarm", expedition=spec["name"], body=body(spec), tonnes=round(gone, 1), left_t=round(sum(q or 0.0 for q in now.values())), since=old["since"], alarm=text)
