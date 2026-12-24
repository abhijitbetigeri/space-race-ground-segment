"""What the dashboard shows of the decision report. Light on purpose: it runs in the telemetry loop and simulates nothing."""
import json

from tools import build_audit, production_diagnosis, world_state

VERSION = 1
FILE = "architecture.json"
EXPIRES = 82                 # ticks, one cycle of light at the ridge
JOURNAL = "site-snapshots.json"
KEPT = 40
RECENT = 200                 # ticks of snapshots a diagnosis looks back on


def save(path, text):
    tmp = path.with_suffix(path.suffix+".tmp")
    tmp.write_text(text)
    tmp.replace(path)


def snapshots(directory, ledger, node):
    """Recent snapshots, oldest first, ending with the current one. The watcher overwrites its observation, so each is kept here."""
    records = world_state.collect(directory, ledger, node)
    now, path = world_state.build(records), directory/JOURNAL
    try:
        kept = json.loads(path.read_text()) if path.exists() else []
    except ValueError:
        kept = []                                                        # a damaged journal costs history, not monitoring
    kept = [s for s in kept if s.get("version") == now["version"] and s["node"] == node and s["tick"] is not None]
    if now["tick"] is not None and all(s["tick"] < now["tick"] for s in kept):
        save(path, json.dumps([*kept, now][-KEPT:], allow_nan=False))
    older = {s["tick"]: s for s in production_diagnosis.series(directory, records, RECENT)}
    older.update({s["tick"]: s for s in kept if s["tick"] >= now["now"]-RECENT})
    return records, [older[t] for t in sorted(older) if now["tick"] is None or t < now["tick"]]+[now]


def panel(directory, ledger=None, node="malapert_ridge"):
    """Current state and constraint, with the stored decision marked stale once its inputs moved on."""
    _, seen = snapshots(directory, ledger or build_audit.latest(), node)
    now = seen[-1]
    out = dict(tick=now["now"], evidence_tick=now["tick"], units=now["units"], missions=now["missions"], unattributed=now["unattributed"],
               issues=now["issues"][:6], diagnosis=production_diagnosis.diagnose(seen), decision=None, stale=[])
    path = directory/FILE
    if not path.exists():
        return dict(out, note="No decision report yet")
    kept = json.loads(path.read_text())
    if kept.get("version") != VERSION:
        return dict(out, note="Decision report has another format")
    if kept["input"] != now["input"]:
        out["stale"].append("the site changed since the report")
    if not 0 <= now["now"]-kept["tick"] <= EXPIRES:
        out["stale"].append(f"report is {now['now']-kept['tick']} ticks old")
    out["stale"] += [i["code"] for i in now["issues"] if i["code"].endswith((" stale", " missing"))]
    best = max((r for r in kept["rows"] if r["group"] == "historical"), key=lambda r: r["difference"], default=None)
    out.update(decision="hold" if out["stale"] else kept["decision"], reason=kept["reason"], reported=kept["tick"], baseline=kept["baseline"], unverified=kept["unverified"],
               diagnosis=out["diagnosis"] if out["stale"] else kept["diagnosis"], verdict=kept["calibration"]["verdict"], next_measurement=kept["next_measurement"],
               historical=best and best["difference"],
               rows=[{k: r[k] for k in ("case", "group", "policy", "baseline_nev", "candidate_nev", "difference")} for r in kept["rows"] if r["policy"] != kept["baseline"]])
    return out
