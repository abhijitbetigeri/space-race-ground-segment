"""Loaders for the merged replay timeline in replay/out/.

The CSVs are produced by `python -m replay.build_timeline`. Every loader
returns a list of dicts with numbers parsed and blank cells as None.

    load_timeline()   tick, source, cash, debt, nev, revenue_total,
                      rev_per_tick, n_stations, min_health, mean_health
    load_stations()   tick, label, node, health, temp_k
    load_world()      tick, node, collision_risk_pct, debris_t, source
    load_market()     tick, sector, price_usd, world_supply, demand_capacity, source
    load_decisions()  tick, phase, kind, item, node, cash_usd, note

Health is a 0..1 fraction. `debt` is None on hub_snapshot rows and `nev` is
None on local_db rows. `demand_capacity` can be None on manual market samples.
"""

from __future__ import annotations

import bisect
import csv
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent / "out"

_INT = {"tick", "n_stations"}
_TEXT = {"source", "label", "node", "sector", "phase", "kind", "item", "note"}

# (path, mtime_ns, size) -> parsed rows / derived indexes, so a rebuild or a
# changed OUT_DIR is picked up without restarting the process.
_rows_cache: dict = {}
_index_cache: dict = {}


class ReplayDataMissing(FileNotFoundError):
    """A generated CSV is not there yet."""


def _parse(col: str, val):
    if col in _TEXT:
        return val if val is not None else ""
    if val is None or val.strip() == "":
        return None
    if col in _INT:
        return int(float(val))
    try:
        return float(val)
    except ValueError:
        return val


def _stamp(name: str):
    path = Path(OUT_DIR) / name
    try:
        st = path.stat()
    except FileNotFoundError:
        raise ReplayDataMissing(
            f"{path} does not exist. Build the replay data first: "
            "python -m replay.build_timeline"
        ) from None
    return (str(path), st.st_mtime_ns, st.st_size)


def _load(name: str) -> list[dict]:
    key = _stamp(name)
    rows = _rows_cache.get(key)
    if rows is None:
        with open(key[0], newline="") as f:
            rows = [{c: _parse(c, v) for c, v in r.items()} for r in csv.DictReader(f)]
        for k in [k for k in _rows_cache if k[0] == key[0]]:
            del _rows_cache[k]
        _rows_cache[key] = rows
    return [dict(r) for r in rows]


def load_timeline() -> list[dict]:
    return _load("timeline.csv")


def load_stations() -> list[dict]:
    return _load("stations.csv")


def load_world() -> list[dict]:
    return _load("world.csv")


def load_market() -> list[dict]:
    return _load("market.csv")


def load_decisions() -> list[dict]:
    return _load("decisions.csv")


def load_revenue_series() -> list[dict]:
    """Extra, not part of the timeline: rows {tick, rev_per_tick} from the
    revenue-rate series embedded in the hub snapshots. Denser than the hub
    rows of the timeline, but not every tick and partly bucket means."""
    return _load("revenue_series.csv")


def _index(name: str, key_col: str) -> dict:
    """{key: (sorted ticks, rows in the same order)} for at-or-before lookups."""
    stamp = _stamp(name) + (key_col,)
    idx = _index_cache.get(stamp)
    if idx is None:
        groups: dict = {}
        for r in _load(name):
            groups.setdefault(r[key_col], []).append(r)
        idx = {}
        for k, rs in groups.items():
            rs.sort(key=lambda r: r["tick"])
            idx[k] = ([r["tick"] for r in rs], rs)
        for s in [s for s in _index_cache if s[0] == stamp[0] and s[3] == key_col]:
            del _index_cache[s]
        _index_cache[stamp] = idx
    return idx


def _at(name: str, key_col: str, tick: int, key: str, fields) -> dict | None:
    entry = _index(name, key_col).get(key)
    if entry is None:
        return None
    ticks, rows = entry
    i = bisect.bisect_right(ticks, tick)
    if i == 0:
        return None
    r = rows[i - 1]
    return {f: r[f] for f in fields}


def world_at(tick: int, node: str) -> dict | None:
    """Latest debris sample for `node` at or before `tick`, or None if the
    node has not been sampled yet. Keys: tick, collision_risk_pct, debris_t,
    source. `tick` is the tick of the sample, which can be far behind."""
    return _at("world.csv", "node", tick, node,
               ("tick", "collision_risk_pct", "debris_t", "source"))


def market_at(tick: int, sector: str) -> dict | None:
    """Latest market sample for `sector` at or before `tick`, or None. Keys:
    tick, price_usd, world_supply, demand_capacity, source. A field the
    sample did not record is None; it is not filled from an older sample."""
    return _at("market.csv", "sector", tick, sector,
               ("tick", "price_usd", "world_supply", "demand_capacity", "source"))


def station_health(label: str) -> list[tuple[int, float]]:
    """(tick, health 0..1) for one station, sorted by tick; [] if unknown."""
    entry = _index("stations.csv", "label").get(label)
    if entry is None:
        return []
    return [(r["tick"], r["health"]) for r in entry[1]]
