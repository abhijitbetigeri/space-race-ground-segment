"""Merge the partial recordings of one match into tidy CSVs under replay/out/.

    python -m replay.build_timeline            # fetch new hub commits, rebuild
    python -m replay.build_timeline --offline  # rebuild from the cache only

Sources
  local_db      data/ground_segment.db, one telemetry pulse per tick
  hub_snapshot  data.json at every commit of the Hugging Face dataset
  recorder      records/world.jsonl in the same dataset
  manual        replay/inputs/*.csv

Downloads are cached under replay/out/cache/, so a re-run only fetches the
commits it has not seen and the current world.jsonl.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sqlite3
import statistics
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "ground_segment.db"
INPUTS = ROOT / "replay" / "inputs"
OUT = ROOT / "replay" / "out"

HUB_REPO = "abhijitbetigeri/space-race-ground-segment-live"
HUB_BASE = f"https://huggingface.co/datasets/{HUB_REPO}/resolve"

MATCH_START_TICK = 3200
MATCH_END_TICK = 10080
SECONDS_PER_TICK = 2.5

STATION_PREFIXES = ("beam", "yard", "geo")

TIMELINE_COLS = ["tick", "source", "cash", "debt", "nev", "revenue_total",
                 "rev_per_tick", "n_stations", "min_health", "mean_health"]
STATION_COLS = ["tick", "label", "node", "health", "temp_k"]
WORLD_COLS = ["tick", "node", "collision_risk_pct", "debris_t", "source"]
MARKET_COLS = ["tick", "sector", "price_usd", "world_supply", "demand_capacity", "source"]
DECISION_COLS = ["tick", "phase", "kind", "item", "node", "cash_usd", "note"]
SERIES_COLS = ["tick", "rev_per_tick"]


# ---------------------------------------------------------------- helpers

def is_station(label) -> bool:
    return str(label or "").strip().lower().startswith(STATION_PREFIXES)


def infer_node(label) -> str:
    """Hub snapshots carry no node: geo* sits at geo_ring, the rest in LEO."""
    return "geo_ring" if str(label or "").strip().lower().startswith("geo") else "leo_freeflyer"


def to_float(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def to_int(v):
    f = to_float(v)
    return None if f is None else int(f)


def normalise_health(h):
    """Health as a 0..1 fraction. A value above 1.5 is read as a percentage."""
    f = to_float(h)
    if f is None:
        return None
    return f / 100.0 if f > 1.5 else f


def fmt(v, nd=2) -> str:
    """Blank for None; otherwise a short decimal with no trailing zeros."""
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    if isinstance(v, int):
        return str(v)
    s = f"{v:.{nd}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def write_csv(path: Path, cols, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(cols)
        for r in rows:
            w.writerow([r[c] for c in cols])
    os.replace(tmp, path)


def read_input_csv(path: Path) -> list[dict]:
    """Rows of a hand-compiled CSV; lines starting with '#' are comments."""
    if not path.exists():
        return []
    with path.open(newline="") as f:
        lines = [ln for ln in f if ln.strip() and not ln.lstrip().startswith("#")]
    return [{(k or "").strip(): (v or "").strip() for k, v in row.items()}
            for row in csv.DictReader(lines)]


def health_stats(healths):
    hs = [h for h in healths if h is not None]
    if not hs:
        return None, None
    return min(hs), sum(hs) / len(hs)


# ---------------------------------------------------------------- local db

def dedupe_pulses(payloads):
    """One payload per tick; on a repeat keep the one with more assemblies
    (the first seen wins a tie). Input order is the tie-break order."""
    best = {}
    for p in payloads:
        t = to_int(p.get("tick"))
        if t is None:
            continue
        cur = best.get(t)
        if cur is None or len(p.get("assemblies") or []) > len(cur.get("assemblies") or []):
            best[t] = p
    return [best[t] for t in sorted(best)]


def read_local_pulses(db_path: Path = DB_PATH):
    """(payloads deduplicated by tick, raw row count). Empty if no database."""
    if not db_path.exists():
        return [], 0
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        rows = con.execute(
            "SELECT tick, payload_json FROM stream_packets "
            "WHERE kind='telemetry_pulse' ORDER BY tick, stream_epoch DESC, seq DESC"
        ).fetchall()
    finally:
        con.close()
    payloads = []
    for tick, raw in rows:
        try:
            p = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(p, dict):
            continue
        p.setdefault("tick", tick)
        payloads.append(p)
    return dedupe_pulses(payloads), len(rows)


def local_rows(pulses):
    """Timeline and station rows from deduplicated telemetry pulses."""
    timeline, stations = [], []
    prev_tick = prev_rev = None
    for p in pulses:
        tick = to_int(p.get("tick"))
        rev = to_float(p.get("beamed_power_revenue_usd"))
        if prev_tick is None:
            # No earlier sample to difference against. Nothing earned so far
            # means the rate is zero; otherwise it is unknown.
            rpt = 0.0 if rev == 0 else None
        elif rev is None or prev_rev is None:
            rpt = None
        else:
            rpt = (rev - prev_rev) / max(1, tick - prev_tick)
        sts = [a for a in (p.get("assemblies") or []) if is_station(a.get("label"))]
        healths = []
        for a in sts:
            h = normalise_health(a.get("health"))
            healths.append(h)
            stations.append({"tick": tick, "label": str(a.get("label")).strip(),
                             "node": a.get("node_id") or infer_node(a.get("label")),
                             "health": h, "temp_k": to_float(a.get("bus_temp_k"))})
        mn, mean = health_stats(healths)
        timeline.append({"tick": tick, "source": "local_db",
                         "cash": to_float(p.get("cash")),
                         "debt": to_float(p.get("credit_debt")),
                         "nev": None, "revenue_total": rev, "rev_per_tick": rpt,
                         "n_stations": len(sts), "min_health": mn, "mean_health": mean})
        prev_tick, prev_rev = tick, rev
    return timeline, stations


# ---------------------------------------------------------------- hub

def _http_get(url: str, timeout: float = 30.0, tries: int = 3) -> bytes | None:
    """Body of a public URL; None on 404. Raises after `tries` failures."""
    last = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "replay-build/1"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            last = e
        except Exception as e:  # network errors, timeouts
            last = e
        time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"GET {url} failed: {last}")


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def list_commits(cache: Path, offline: bool, notes: list) -> list[dict]:
    """Commits oldest first as {id, created_at, title}; cached for offline use."""
    cfile = cache / "commits.json"
    if not offline:
        try:
            from huggingface_hub import HfApi
            cs = HfApi().list_repo_commits(HUB_REPO, repo_type="dataset")
            commits = [{"id": c.commit_id,
                        "created_at": c.created_at.isoformat() if c.created_at else "",
                        "title": c.title or ""} for c in cs]
            commits.reverse()   # the API lists newest first; keep git order
            _atomic_write(cfile, json.dumps(commits, indent=0).encode())
            return commits
        except Exception as e:
            notes.append(f"Listing hub commits failed ({type(e).__name__}: {e}); "
                         "used the cached commit list.")
    if cfile.exists():
        return json.loads(cfile.read_text())
    if offline:
        notes.append("Offline and no cached commit list: no hub snapshots.")
    return []


def fetch_snapshots(commits, cache: Path, offline: bool, workers: int):
    """Make sure data.json of every commit is cached.
    Returns (number fetched this run, [commit ids that could not be fetched])."""
    snap_dir = cache / "snapshots"
    snap_dir.mkdir(parents=True, exist_ok=True)
    todo = [c["id"] for c in commits if not (snap_dir / f"{c['id']}.json").exists()]
    if offline or not todo:
        return 0, ([] if not offline else todo)

    def one(cid):
        try:
            body = _http_get(f"{HUB_BASE}/{cid}/data.json")
            if body is None:           # commit predates data.json
                body = b"{}"
            json.loads(body)           # refuse to cache a truncated body
            _atomic_write(snap_dir / f"{cid}.json", body)
            return cid, None
        except Exception as e:
            return cid, str(e)

    failed = []
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        for cid, err in ex.map(one, todo):
            if err:
                failed.append(cid)
    return len(todo) - len(failed), failed


def load_snapshots(commits, cache: Path) -> list[dict]:
    """Cached snapshots in commit order, each tagged with its commit id.
    Empty documents (the first commit) and unreadable files are skipped."""
    out = []
    for c in commits:
        p = cache / "snapshots" / f"{c['id']}.json"
        if not p.exists():
            continue
        try:
            d = json.loads(p.read_text())
        except ValueError:
            continue
        if not isinstance(d, dict) or to_int(d.get("tick")) is None:
            continue
        d["_commit"] = c["id"]
        out.append(d)
    return out


def dedupe_snapshots(snaps):
    """One snapshot per tick: more stations wins, then the later publish."""
    best = {}
    for d in snaps:
        t = to_int(d.get("tick"))
        key = (len(d.get("stations") or []), to_float(d.get("published_at")) or 0.0)
        if t not in best or key >= best[t][0]:
            best[t] = (key, d)
    return [best[t][1] for t in sorted(best)]


def hub_rows(snaps):
    """Timeline and station rows from snapshots deduplicated by tick."""
    timeline, stations = [], []
    for d in snaps:
        tick = to_int(d.get("tick"))
        score = d.get("score") if isinstance(d.get("score"), dict) else {}
        sts = [s for s in (d.get("stations") or []) if is_station(s.get("label"))]
        healths = []
        for s in sts:
            h = normalise_health(s.get("health"))
            healths.append(h)
            stations.append({"tick": tick, "label": str(s.get("label")).strip(),
                             "node": s.get("node") or s.get("node_id") or infer_node(s.get("label")),
                             "health": h,
                             "temp_k": to_float(s.get("temp_k", s.get("bus_temp_k")))})
        mn, mean = health_stats(healths)
        debt = d.get("credit_debt", d.get("debt"))
        timeline.append({"tick": tick, "source": "hub_snapshot",
                         "cash": to_float(d.get("cash")), "debt": to_float(debt),
                         "nev": to_float(score.get("net_economic_value")),
                         "revenue_total": to_float(d.get("revenue_total")),
                         "rev_per_tick": to_float(d.get("rev_per_tick")),
                         "n_stations": len(sts), "min_health": mn, "mean_health": mean})
    return timeline, stations


def build_revenue_series(snaps) -> list[dict]:
    """Union of the `series` ([tick, rev_per_tick]) carried by every snapshot.
    Later snapshots thin the series to bucket means, so the first snapshot
    that mentions a tick has the finest value and wins."""
    seen = {}
    for d in snaps:
        for item in d.get("series") or []:
            try:
                t, v = to_int(item[0]), to_float(item[1])
            except (TypeError, IndexError, KeyError):
                continue
            if t is not None and v is not None:
                seen.setdefault(t, v)
    return [{"tick": t, "rev_per_tick": seen[t]} for t in sorted(seen)]


_DEBT_RE = re.compile(r"(drew|repaid) \$([\d,.]+) venture credit.*?debt (?:now )?\$([\d,.]+)", re.I)


def debt_readings(snaps) -> list[dict]:
    """Debt figures quoted in action receipts: {tick, kind, amount, debt}.
    Each snapshot holds only its last ten receipts, so this is incomplete."""
    seen = {}
    for d in snaps:
        for r in d.get("receipts") or []:
            m = _DEBT_RE.search(str(r.get("summary") or ""))
            t = to_int(r.get("tick"))
            if not m or t is None or r.get("ok") is False:
                continue
            kind = "borrow" if m.group(1).lower() == "drew" else "repay"
            amount = to_float(m.group(2).replace(",", ""))
            debt = to_float(m.group(3).replace(",", ""))
            seen[(t, kind, amount)] = {"tick": t, "kind": kind, "amount": amount, "debt": debt}
    return [seen[k] for k in sorted(seen)]


def fetch_world_jsonl(cache: Path, offline: bool, notes: list) -> list[dict]:
    """Recorder samples from records/world.jsonl; [] if it does not exist."""
    wfile = cache / "world.jsonl"
    if not offline:
        try:
            body = _http_get(f"{HUB_BASE}/main/records/world.jsonl")
            if body is None:
                notes.append("records/world.jsonl is not in the dataset yet.")
            else:
                _atomic_write(wfile, body)
        except Exception as e:
            notes.append(f"Fetching world.jsonl failed ({e}); used the cached copy if any.")
    if not wfile.exists():
        return []
    return parse_world_jsonl(wfile.read_text(errors="replace"))


def parse_world_jsonl(text: str) -> list[dict]:
    """One dict per valid line; a torn last line (file still being written)
    and anything without a tick are dropped."""
    out = []
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln:
            continue
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if isinstance(d, dict) and to_int(d.get("tick")) is not None:
            out.append(d)
    return out


# ---------------------------------------------------------------- merging

def merge_timeline(local, hub):
    """One row per tick. Where both sources sampled a tick the hub row is
    kept, because only it carries the score."""
    by_tick = {r["tick"]: r for r in local}
    overlap = sorted(set(by_tick) & {r["tick"] for r in hub})
    by_tick.update({r["tick"]: r for r in hub})
    return [by_tick[t] for t in sorted(by_tick)], overlap


def merge_stations(local, hub, timeline):
    """Station rows of whichever source owns each tick in the timeline."""
    owner = {r["tick"]: r["source"] for r in timeline}
    rows = [r for r in local if owner.get(r["tick"]) == "local_db"]
    rows += [r for r in hub if owner.get(r["tick"]) == "hub_snapshot"]
    rows.sort(key=lambda r: (r["tick"], r["label"]))
    return rows


def _pair(v):
    v = list(v) if isinstance(v, (list, tuple)) else [v]
    return v + [None] * (3 - len(v))


def build_world(manual_rows, recorder):
    """(tick, node) rows; a recorder sample replaces a manual one at the same
    tick and node, and a later line replaces an earlier one."""
    best = {}
    for r in manual_rows:
        t = to_int(r.get("tick"))
        if t is None or not r.get("node"):
            continue
        best[(t, r["node"])] = {"tick": t, "node": r["node"],
                                "collision_risk_pct": to_float(r.get("collision_risk_pct")),
                                "debris_t": to_float(r.get("debris_t")), "source": "manual"}
    for d in recorder:
        t = to_int(d.get("tick"))
        for node, v in (d.get("nodes") or {}).items():
            risk, debris, _ = _pair(v)
            best[(t, node)] = {"tick": t, "node": node,
                               "collision_risk_pct": to_float(risk),
                               "debris_t": to_float(debris), "source": "recorder"}
    return [best[k] for k in sorted(best)]


def build_market(manual_rows, recorder):
    best = {}
    for r in manual_rows:
        t = to_int(r.get("tick"))
        if t is None or not r.get("sector"):
            continue
        best[(t, r["sector"])] = {"tick": t, "sector": r["sector"],
                                  "price_usd": to_float(r.get("price_usd")),
                                  "world_supply": to_float(r.get("world_supply")),
                                  "demand_capacity": to_float(r.get("demand_capacity")),
                                  "source": "manual"}
    for d in recorder:
        t = to_int(d.get("tick"))
        for sector, v in (d.get("macro") or {}).items():
            price, supply, cap = _pair(v)
            best[(t, sector)] = {"tick": t, "sector": sector,
                                 "price_usd": to_float(price),
                                 "world_supply": to_float(supply),
                                 "demand_capacity": to_float(cap), "source": "recorder"}
    return [best[k] for k in sorted(best)]


def clean_decisions(rows):
    """Trimmed, typed, sorted by tick (input order kept within a tick)."""
    out = []
    for i, r in enumerate(rows):
        t = to_int(r.get("tick"))
        if t is None:
            continue
        out.append((t, i, {"tick": t, "phase": r.get("phase", ""), "kind": r.get("kind", ""),
                           "item": r.get("item", ""), "node": r.get("node", ""),
                           "cash_usd": to_float(r.get("cash_usd")),
                           "note": r.get("note", "")}))
    out.sort(key=lambda x: (x[0], x[1]))
    return [r for _, _, r in out]


# ---------------------------------------------------------------- coverage

def tick_gaps(ticks, min_missing: int):
    """[(first missing tick, last missing tick)] for every run of at least
    `min_missing` unsampled ticks between consecutive samples."""
    ticks = sorted(ticks)
    return [(a + 1, b - 1) for a, b in zip(ticks, ticks[1:]) if b - a - 1 >= min_missing]


def station_spans(station_rows):
    """{label: (first tick, last tick, node, samples)} in order of first tick."""
    spans = {}
    for r in station_rows:
        s = spans.get(r["label"])
        if s is None:
            spans[r["label"]] = [r["tick"], r["tick"], r["node"], 1]
        else:
            s[0] = min(s[0], r["tick"]); s[1] = max(s[1], r["tick"]); s[3] += 1
    return dict(sorted(spans.items(), key=lambda kv: (kv[1][0], kv[0])))


def _rng(ticks):
    ticks = list(ticks)
    return f"{min(ticks)}-{max(ticks)}" if ticks else "none"


def _span_list(spans, limit=40):
    s = ", ".join(f"{a}-{b}" if a != b else f"{a}" for a, b in spans[:limit])
    if len(spans) > limit:
        s += f", ... ({len(spans) - limit} more)"
    return s or "none"


def write_coverage(path: Path, ctx: dict) -> None:
    tl, st, world, market = ctx["timeline"], ctx["stations"], ctx["world"], ctx["market"]
    local = [r for r in tl if r["source"] == "local_db"]
    hub = [r for r in tl if r["source"] == "hub_snapshot"]
    L = []
    L.append("# Replay data coverage")
    L.append("")
    L.append(f"Generated by `python -m replay.build_timeline`. One tick is {SECONDS_PER_TICK} s. "
             f"The match is taken to run from tick {MATCH_START_TICK} to {MATCH_END_TICK}.")
    L.append("")
    L.append("## Rows per source")
    L.append("")
    L.append("| output | source | rows | ticks |")
    L.append("|---|---|---|---|")
    L.append(f"| timeline.csv | local_db | {len(local)} | {_rng(r['tick'] for r in local)} |")
    L.append(f"| timeline.csv | hub_snapshot | {len(hub)} | {_rng(r['tick'] for r in hub)} |")
    for src in ("local_db", "hub_snapshot"):
        owner = {r["tick"] for r in tl if r["source"] == src}
        rows = [r for r in st if r["tick"] in owner]
        L.append(f"| stations.csv | {src} | {len(rows)} | {_rng(r['tick'] for r in rows)} |")
    for name, rows in (("world.csv", world), ("market.csv", market)):
        for src in ("manual", "recorder"):
            rs = [r for r in rows if r["source"] == src]
            n_ticks = len({r["tick"] for r in rs})
            L.append(f"| {name} | {src} | {len(rs)} | {_rng(r['tick'] for r in rs)} "
                     f"({n_ticks} sampled ticks) |")
    dec = ctx["decisions"]
    L.append(f"| decisions.csv | manual | {len(dec)} | {_rng(r['tick'] for r in dec)} |")
    L.append("")
    L.append(f"Local database: {ctx['local_raw']} telemetry rows, {len(ctx['pulses'])} distinct ticks "
             f"({ctx['local_raw'] - len(ctx['pulses'])} repeats across stream epochs dropped).")
    L.append(f"Hub: {ctx['n_commits']} commits, {ctx['n_snapshots']} non-empty snapshots read, "
             f"{ctx['n_hub_ticks']} distinct ticks; {len(ctx['failed'])} commits could not be fetched.")
    if ctx["overlap"]:
        L.append(f"Ticks sampled by both sources (hub row kept): "
                 f"{', '.join(str(t) for t in ctx['overlap'])}.")
    L.append("")
    L.append("## Gaps in timeline.csv")
    L.append("")
    # Local gaps are judged on what the database holds, not on the rows left
    # after a hub snapshot took over a tick both sources sampled.
    lt = sorted(to_int(p.get("tick")) for p in ctx["pulses"])
    ht = [r["tick"] for r in hub]
    all_t = [r["tick"] for r in tl]
    if all_t:
        if min(all_t) > MATCH_START_TICK:
            L.append(f"- Start: no data for ticks {MATCH_START_TICK}-{min(all_t) - 1}.")
        else:
            L.append(f"- Start: the first sample is tick {min(all_t)}, at or before the match start.")
    lg = tick_gaps(lt, 1)
    L.append(f"- Local database (one row per tick): missing ticks {_span_list(lg)}.")
    if lt and ht:
        seam = [g for g in tick_gaps(all_t, 1) if g[0] > max(lt) and g[1] < min(t for t in ht if t > max(lt))] \
            if any(t > max(lt) for t in ht) else []
        if seam:
            L.append(f"- Between the two sources: ticks {_span_list(seam)}.")
    if len(ht) > 1:
        steps = [b - a for a, b in zip(ht, ht[1:])]
        med = statistics.median(steps)
        L.append(f"- Hub snapshots are not per tick: the median step is {med:g} ticks "
                 f"(min {min(steps)}, max {max(steps)}), so about {max(0.0, med - 1):g} of every "
                 f"{med:g} ticks has no row.")
        thr = ctx["hub_gap_ticks"]
        hg = tick_gaps(ht, thr)
        L.append(f"- Hub runs of {thr} or more missing ticks: {_span_list(hg)}.")
    if all_t and max(all_t) < MATCH_END_TICK:
        L.append(f"- End: no data for ticks {max(all_t) + 1}-{MATCH_END_TICK} "
                 f"(the dataset was still being written when this was built; re-run to extend).")
    total = MATCH_END_TICK - MATCH_START_TICK + 1
    have = len({t for t in all_t if MATCH_START_TICK <= t <= MATCH_END_TICK})
    L.append(f"- Of the {total} ticks in {MATCH_START_TICK}-{MATCH_END_TICK}, {have} have a timeline row "
             f"and {total - have} do not.")
    L.append("")
    L.append("## Gaps in world.csv and market.csv")
    L.append("")
    for name, rows, key in (("world.csv", world, "node"), ("market.csv", market, "sector")):
        ticks = sorted({r["tick"] for r in rows})
        keys = sorted({r[key] for r in rows})
        L.append(f"- {name}: {len(ticks)} sampled ticks, {_rng(ticks)}; {len(keys)} {key}s "
                 f"({', '.join(keys)}).")
        if ticks:
            big = sorted(tick_gaps(ticks, 1), key=lambda g: g[0] - g[1])[:5]
            L.append(f"  Longest unsampled runs: {_span_list(sorted(big))}.")
        per = {k: sorted(r['tick'] for r in rows if r[key] == k) for k in keys}
        L.append("  First and last sample per " + key + ": "
                 + "; ".join(f"{k} {v[0]}-{v[-1]} ({len(v)})" for k, v in per.items()) + ".")
    L.append("")
    L.append("## Stations")
    L.append("")
    L.append("| label | node | first tick | last tick | samples |")
    L.append("|---|---|---|---|---|")
    for label, (a, b, node, n) in ctx["spans"].items():
        L.append(f"| {label} | {node} | {a} | {b} | {n} |")
    L.append("")
    L.append("## Revenue rate")
    L.append("")
    rated = [r for r in tl if r["rev_per_tick"] is not None]
    if rated:
        pk = max(rated, key=lambda r: r["rev_per_tick"])
        L.append(f"- Peak `rev_per_tick` in timeline.csv: {fmt(pk['rev_per_tick'])} at tick {pk['tick']} "
                 f"({pk['source']}).")
        for src, rows in (("local_db", local), ("hub_snapshot", hub)):
            rs = [r for r in rows if r["rev_per_tick"] is not None]
            if rs:
                p2 = max(rs, key=lambda r: r["rev_per_tick"])
                L.append(f"  Peak among {src} rows: {fmt(p2['rev_per_tick'])} at tick {p2['tick']}.")
    series = ctx["series"]
    if series:
        sp = max(series, key=lambda r: r["rev_per_tick"])
        st_ticks = [r["tick"] for r in series]
        L.append(f"- Extra file `revenue_series.csv` (not part of the timeline): the revenue-rate series "
                 f"embedded in the hub snapshots, {len(series)} ticks over {_rng(st_ticks)}. "
                 f"It is per tick where a snapshot was taken soon after, and a mean over a few ticks "
                 f"elsewhere. Its peak is {fmt(sp['rev_per_tick'])} at tick {sp['tick']}; the "
                 f"snapshots, about 12 ticks apart, can miss a short peak.")
    L.append("")
    L.append("## Debt quoted in receipts (hub rows have no debt column)")
    L.append("")
    if ctx["debts"]:
        L.append("| tick | kind | amount | debt after |")
        L.append("|---|---|---|---|")
        for r in ctx["debts"]:
            L.append(f"| {r['tick']} | {r['kind']} | {fmt(r['amount'])} | {fmt(r['debt'])} |")
        L.append("")
        L.append("Each snapshot keeps only its last ten receipts, so draws and repayments are missing "
                 "from this list. Debt grows between readings (interest).")
    else:
        L.append("None found.")
    L.append("")
    L.append("## Assumptions")
    L.append("")
    for a in ctx["assumptions"]:
        L.append(f"- {a}")
    if ctx["notes"]:
        L.append("")
        L.append("## Notes from this build")
        L.append("")
        for n in ctx["notes"]:
            L.append(f"- {n}")
    L.append("")
    path.write_text("\n".join(L))


ASSUMPTIONS = [
    "A station is an assembly whose label starts with `beam`, `yard` or `geo` (case ignored); "
    "everything else (`lifter...`, `Starter...`) is a rocket and is left out.",
    "Hub snapshots carry no node: `geo...` labels are placed at `geo_ring`, all others at `leo_freeflyer`.",
    "Health is written as a 0..1 fraction in both sources; a source value above 1.5 would be read as a percentage.",
    "`rev_per_tick` on local rows is the change in cumulative `beamed_power_revenue_usd` since the previous "
    "sampled tick, divided by the tick distance (the distance is 1 everywhere in this recording). "
    "The first local row gets 0 because nothing had been earned yet.",
    "`rev_per_tick` on hub rows is the snapshot's own figure, an instantaneous rate at that tick, not an "
    "average over the ticks since the previous snapshot.",
    "`revenue_total` on local rows is `beamed_power_revenue_usd` only; `orbital_compute_revenue_usd` is 0 "
    "in every local pulse.",
    "Hub snapshots have no debt field, so `debt` is blank on hub rows (it is not derived from the score). "
    "`nev` is blank on local rows.",
    "A tick recorded under two stream epochs is kept once: the row with more assemblies, else the later epoch.",
    "Several hub commits with the same tick are kept once: the one with more stations, else the later publish. "
    "Commits that only touched `records/world.jsonl` repeat the previous `data.json` and fall out here.",
    "Where the local database and a hub snapshot cover the same tick, the hub row is kept (it has the score).",
    "In `world.csv` and `market.csv` a recorder sample replaces a manual one at the same tick and key. "
    "A blank in a manual sample stays blank; nothing is carried forward or interpolated.",
    "`decisions.csv` is the input with comments dropped, fields trimmed and rows sorted by tick "
    "(input order kept within a tick); no row is added, removed or altered.",
]


# ---------------------------------------------------------------- main

def build(out: Path = OUT, offline: bool = False, workers: int = 6,
          hub_gap_ticks: int = 30, quiet: bool = False) -> dict:
    cache = out / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    notes: list[str] = []

    pulses, local_raw = read_local_pulses()
    if not pulses:
        notes.append(f"No telemetry found in {DB_PATH}.")
    local_tl, local_st = local_rows(pulses)

    commits = list_commits(cache, offline, notes)
    fetched, failed = fetch_snapshots(commits, cache, offline, workers)
    if failed:
        notes.append(f"{len(failed)} hub commits have no cached data.json "
                     f"({'offline' if offline else 'fetch failed'}); a re-run retries them.")
    snaps = load_snapshots(commits, cache)
    hub_snaps = dedupe_snapshots(snaps)
    hub_tl, hub_st = hub_rows(hub_snaps)
    series = build_revenue_series(snaps)
    debts = debt_readings(snaps)

    order = [to_int(d.get("tick")) for d in snaps]
    backwards = sum(1 for a, b in zip(order, order[1:]) if b < a)
    if backwards:
        notes.append(f"Hub ticks went backwards {backwards} time(s) in commit order.")

    recorder = fetch_world_jsonl(cache, offline, notes)

    timeline, overlap = merge_timeline(local_tl, hub_tl)
    stations = merge_stations(local_st, hub_st, timeline)
    world = build_world(read_input_csv(INPUTS / "observations.csv"), recorder)
    market = build_market(read_input_csv(INPUTS / "market.csv"), recorder)
    decisions = clean_decisions(read_input_csv(INPUTS / "decisions.csv"))

    write_csv(out / "timeline.csv", TIMELINE_COLS, [
        {"tick": r["tick"], "source": r["source"], "cash": fmt(r["cash"]), "debt": fmt(r["debt"]),
         "nev": fmt(r["nev"]), "revenue_total": fmt(r["revenue_total"]),
         "rev_per_tick": fmt(r["rev_per_tick"]), "n_stations": r["n_stations"],
         "min_health": fmt(r["min_health"], 4), "mean_health": fmt(r["mean_health"], 4)}
        for r in timeline])
    write_csv(out / "stations.csv", STATION_COLS, [
        {"tick": r["tick"], "label": r["label"], "node": r["node"],
         "health": fmt(r["health"], 4), "temp_k": fmt(r["temp_k"])} for r in stations])
    write_csv(out / "world.csv", WORLD_COLS, [
        {"tick": r["tick"], "node": r["node"],
         "collision_risk_pct": fmt(r["collision_risk_pct"]),
         "debris_t": fmt(r["debris_t"]), "source": r["source"]} for r in world])
    write_csv(out / "market.csv", MARKET_COLS, [
        {"tick": r["tick"], "sector": r["sector"], "price_usd": fmt(r["price_usd"]),
         "world_supply": fmt(r["world_supply"]), "demand_capacity": fmt(r["demand_capacity"]),
         "source": r["source"]} for r in market])
    write_csv(out / "decisions.csv", DECISION_COLS, [
        {**r, "cash_usd": fmt(r["cash_usd"])} for r in decisions])

    write_csv(out / "revenue_series.csv", SERIES_COLS, [
        {"tick": r["tick"], "rev_per_tick": fmt(r["rev_per_tick"])} for r in series])

    spans = station_spans(stations)
    ctx = {"timeline": timeline, "stations": stations, "world": world, "market": market,
           "decisions": decisions, "pulses": pulses, "local_raw": local_raw,
           "n_commits": len(commits), "n_snapshots": len(snaps), "n_hub_ticks": len(hub_snaps),
           "failed": failed, "fetched": fetched, "overlap": overlap, "spans": spans,
           "notes": notes, "assumptions": ASSUMPTIONS, "hub_gap_ticks": hub_gap_ticks,
           "recorder_lines": len(recorder), "series": series, "debts": debts}
    write_coverage(out / "coverage.md", ctx)
    if not quiet:
        print_summary(ctx, out)
    return ctx


def print_summary(ctx: dict, out: Path) -> None:
    tl = ctx["timeline"]
    local = [r for r in tl if r["source"] == "local_db"]
    hub = [r for r in tl if r["source"] == "hub_snapshot"]
    print(f"replay data written to {out}")
    print(f"  hub: {ctx['n_commits']} commits, {ctx['fetched']} fetched this run, "
          f"{len(ctx['failed'])} missing, {ctx['n_snapshots']} snapshots, "
          f"{ctx['recorder_lines']} world.jsonl lines")
    print(f"  timeline.csv   {len(tl):6d} rows  ticks {_rng(r['tick'] for r in tl)}  "
          f"(local_db {len(local)} @ {_rng(r['tick'] for r in local)}, "
          f"hub_snapshot {len(hub)} @ {_rng(r['tick'] for r in hub)})")
    print(f"  stations.csv   {len(ctx['stations']):6d} rows  ticks {_rng(r['tick'] for r in ctx['stations'])}  "
          f"{len(ctx['spans'])} labels")
    for name in ("world", "market"):
        rows = ctx[name]
        by = {s: sum(1 for r in rows if r["source"] == s) for s in ("manual", "recorder")}
        print(f"  {name + '.csv':14s} {len(rows):6d} rows  ticks {_rng(r['tick'] for r in rows)}  "
              f"(manual {by['manual']}, recorder {by['recorder']})")
    print(f"  decisions.csv  {len(ctx['decisions']):6d} rows  ticks {_rng(r['tick'] for r in ctx['decisions'])}")
    rated = [r for r in tl if r["rev_per_tick"] is not None]
    if rated:
        peak = max(rated, key=lambda r: r["rev_per_tick"])
        print(f"  peak rev_per_tick {peak['rev_per_tick']:.2f} at tick {peak['tick']} ({peak['source']})")
    if ctx["series"]:
        sp = max(ctx["series"], key=lambda r: r["rev_per_tick"])
        print(f"  revenue_series.csv {len(ctx['series'])} rows (extra); its peak is "
              f"{sp['rev_per_tick']:.2f} at tick {sp['tick']}")
    for label, (a, b, node, n) in ctx["spans"].items():
        print(f"  station {label:10s} {node:14s} ticks {a}-{b}  ({n} samples)")
    for n in ctx["notes"]:
        print(f"  note: {n}")
    print(f"  gaps and assumptions: {out / 'coverage.md'}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--offline", action="store_true", help="use the download cache only")
    ap.add_argument("--workers", type=int, default=6, help="concurrent hub downloads")
    ap.add_argument("--hub-gap-ticks", type=int, default=30,
                    help="report hub runs of at least this many missing ticks")
    args = ap.parse_args(argv)
    build(offline=args.offline, workers=args.workers, hub_gap_ticks=args.hub_gap_ticks)
    return 0


if __name__ == "__main__":
    sys.exit(main())
