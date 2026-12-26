"""Which orbit a mission starts from, for a mission that may start from more than one.

    "either": {"leo_freeflyer": {"ahead_ticks": [120, 450], "start_by": 166090}, "leo_return": {"ahead_ticks": [120, 1500], "start_by": 166140}}

The first of them that is open, and where its fuel may be stored (depot.wastes), is written into the mission's own "from", where every planner looks. While nothing of the mission has been approved the choice
follows the debris; with its first lift it is settled for good, because kit, fuel and ship have to meet. If all are shut, the last choice stands and the
gates hold it. The settings beside a node replace the mission's own while it starts there: a hundred stations burn the stored fuel ten times as fast as nine.
`start_by` is the last tick at which all its fuel still comes up in time, from simulations, less fifty: a mission begun later buys tankers and never leaves.
"""
from . import depot

KEY = "start_nodes"


def started(ledger, name):
    lifts = ([ledger.get("flight")] if ledger.get("flight") else []) + (ledger.get("lifts") or [])
    return any(e["name"] == name for e in ledger.get("expeditions") or []) or any(f.get("expedition") == name for f in lifts)


def where(v, ledger, name, ways):
    """Where a mission is that was begun by a version that did not note it: at its ship, its fuel or its first lift; else the last way, the only one there was."""
    e = next((e for e in ledger.get("expeditions") or [] if e["name"] == name), {})
    lifts = ([ledger.get("flight")] if ledger.get("flight") else []) + (ledger.get("lifts") or [])
    seen = [(v.asm(e["rocket"]) or {}).get("node_id") if e.get("rocket") else None, e.get("storing"), *(f.get("dest") for f in lifts if f.get("expedition") == name)]
    return next((n for n in seen if n in ways), list(ways)[-1])


def choose(v, ledger, log=lambda *a, **k: None):
    for spec in v.cfg.get("expeditions") or []:
        ways = spec.get("either")
        if not ways:
            continue
        kept = ledger.get(KEY) or {}
        node = kept.get(spec["name"])
        if started(ledger, spec["name"]):
            node = node or where(v, ledger, spec["name"], ways)
        else:
            node = node or next(iter(ways))
            node = next((n for n in ways if v.tick <= ways[n].get("start_by", v.tick) and not depot.gate(v, n, ship=True) and not depot.wastes(v, spec, n)), node)
        if node not in ways:
            node = next(iter(ways))
        if kept.get(spec["name"]) != node:
            ledger.set(KEY, dict(kept, **{spec["name"]: node}))         # before anything is approved from there
            log("start_node", mission=spec["name"], node=node)
        spec.update(ways[node], **{"from": node})
