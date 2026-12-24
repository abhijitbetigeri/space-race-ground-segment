"""Paired offline comparison of when a mine should stop growing. Read only: it never changes the live threshold.

Every pair shares start, cargo, costs, light phase, horizon and ground; only the policy differs. The simulator has no
random part, so there is no seed to match. Imports the test server through mine_replay: never import from the watcher.
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path

from tools import mine_replay as mr

ROOT = Path(__file__).resolve().parents[1]
VERSION = 1
THRESHOLDS = (1_000, 5_000, 20_000, 100_000)
ADAPTIVE = "adaptive"
WORKERS = 3
QUIET = 12                   # lit looks without any new material before the ore counts as gone
MATERIAL = 50_000            # USD; a smaller difference is not worth a change
MISSION = 2_258_771          # USD booked by moon-mine-4, the only mission that built a mine: same in both halves of a pair
LEAD = 89                    # ticks from the start of moon-mine-4 to its landing
HISTORICAL = dict(name="historical benchmark", ticks=650, ground=dict(shared_t=3e6))


def baseline(cfg, name=None):
    """The threshold in force: the mission's own, or the planner's default."""
    spec = next((e for e in cfg.get("expeditions", []) if e["name"] == name), {})
    return int((spec.get("mine") or {}).get("switch_units", mr.DEFAULT_SWITCH))


class Adaptive:
    """Grow while ore arrives. Once a lit site makes nothing new, spend what is left on finished hardware.

    It sees only what the planner sees. Before look `since` it follows the baseline, so a run that starts in the past
    is not credited with decisions nobody can take any more."""

    def __init__(self, base, since=0):
        self.base, self.since, self.looks, self.quiet, self.last, self.gone = base, since, 0, 0, None, False

    def __call__(self, view):
        self.looks += 1
        stock = {c: view["inventory"].get(c, 0.) for c in ("regolith", "metals", "structural_parts")}
        drills = any(a["label"].startswith("mn-ore-") and (a["health"] or 0) > .05 for a in view["assemblies"])
        if drills and view["light"]["flux"] > .3 and self.last is not None:
            idle = stock["regolith"] < .01 and all(stock[c] <= self.last[c]+1e-6 for c in stock)
            self.quiet = self.quiet+1 if idle else 0
        self.last = stock
        self.gone = self.gone or self.quiet >= QUIET
        if self.looks <= self.since:
            return self.base
        return 0 if self.gone else max(THRESHOLDS)


def execute(job):
    ground, ticks, policy, base, since = job
    switch = Adaptive(base, since) if policy == ADAPTIVE else policy
    run = mr.replay(mr.Ground(**ground), ticks, switch)
    return {k: run[k] for k in ("units", "lost", "listed", "stock_usd", "start_usd", "assemblies", "mined", "switches")} | dict(peak=max(run["series"], default=0))


def code():
    """The trials depend on these files; an edit makes every cached one invalid."""
    files = ("tools/mine.py", "tools/mine_replay.py", "tools/replication_policy.py", "company/mine.py", "tests/test_mine_planner.py", "flight_sw/miner_v2.py")
    return hashlib.sha256(b"".join((ROOT/f).read_bytes() for f in files)).hexdigest()[:16]


def key(job, stamp):
    return hashlib.sha256(json.dumps([stamp, job], sort_keys=True).encode()).hexdigest()[:20]


def clean(ground):
    """JSON-safe keywords for Ground, tuples as sorted lists of pairs, so that equal grounds hash alike."""
    return {k: tuple(map(tuple, sorted(v.items() if isinstance(v, dict) else v))) if k in ("cargo", "stock", "hull") else v for k, v in ground.items() if v is not None}


def stresses(ground):
    """The downside cases. No one has agreed them yet: they are the handoff's list, one change at a time."""
    base = mr.Ground(**ground)
    grown = lambda g, k: tuple((c, q*k) for c, q in g)
    return {
        "low grade": dict(ground, rare=min(base.rare, .02)),
        "limited reserve": dict(ground, shared_t=min(base.shared_t, 50_000.)),
        "three builds a tick": dict(ground, fixed_builds=True),
        "planner every other tick": dict(ground, cycle=2),
        "a quarter less sun": dict(ground, flux=.75*base.flux),
        "no salvage": dict(ground, hull=grown(base.hull, 1e-6)),
    }


def trials(cases, base, cache=None, workers=WORKERS):
    """{(case, policy): run}. A threshold above the largest size ever reached changes nothing, so it is not run again."""
    cache = {} if cache is None else cache
    stamp, out = code(), {}
    policies = sorted({*THRESHOLDS, base})
    top = policies[-1]

    def batch(wanted):
        jobs = {(c["name"], p): (clean(c["ground"]), c["ticks"], p, base, c.get("since", 0)) for c, p in wanted}
        fresh = {k: j for k, j in jobs.items() if key(j, stamp) not in cache}
        if fresh:
            if workers > 1 and len(fresh) > 1:
                with ProcessPoolExecutor(max_workers=workers) as pool:
                    results = list(pool.map(execute, fresh.values()))
            else:
                results = [execute(j) for j in fresh.values()]
            for j, r in zip(fresh.values(), results):
                cache[key(j, stamp)] = r
        for k, j in jobs.items():
            out[k] = cache[key(j, stamp)]

    batch([(c, p) for c in cases for p in (top, ADAPTIVE)])
    rest = []
    for c in cases:
        full = out[c["name"], top]
        for p in policies[:-1]:
            if full["peak"] < p:
                out[c["name"], p] = full
            else:
                rest.append((c, p))
    batch(rest)
    return out


def compare(cases, base, credit, cache=None, workers=WORKERS):
    """One row per case and policy: ending values net of mission cost, and the paired difference."""
    runs, rows = trials(cases, base, cache, workers), []
    for c in cases:
        cost = c.get("cost", MISSION)
        score = c.get("credit", credit)
        ending = {p: mr.worth(runs[c["name"], p], score)-cost for p in (*sorted({*THRESHOLDS, base}), ADAPTIVE)}
        for p, v in ending.items():
            rows.append(dict(case=c["name"], group=c["group"], ticks=c["ticks"], policy=p, credit=score, baseline_nev=round(ending[base], 2),
                             candidate_nev=round(v, 2), difference=round(v-ending[base], 2), units=runs[c["name"], p]["units"], peak=runs[c["name"], p]["peak"]))
    return rows


def cases(ground, elapsed, remaining, credit_low, reserves=(2_050., 50_000., 500_000., 3e6)):
    """What is compared: the mine that stands, a next site over the reserves it may have, that site under stress, and the old benchmark."""
    out, ground = [], clean(ground)
    if elapsed is not None:
        out.append(dict(name="existing mine", group="existing", ticks=elapsed+remaining, since=elapsed, cost=0., ground=ground))
    left = remaining-LEAD
    if left > 0:
        # A next site: the measured yield, but its deposit is not the one that ran out.
        site = {k: v for k, v in ground.items() if k not in ("regolith_t", "rare_t", "shared_t", "stock")}
        site["stock"] = ()
        for r in reserves:
            out.append(dict(name=f"next site, {r:,.0f} t", group="reserve", ticks=left, ground=dict(site, shared_t=r)))
        rich = dict(site, shared_t=max(reserves))
        for name, g in stresses(rich).items():
            out.append(dict(name=name, group="stress", ticks=left, ground=g))
        out.append(dict(name="reduced hardware credit", group="stress", ticks=left, ground=rich, credit=credit_low))
    out.append(dict(HISTORICAL, group="historical", cost=0., credit=mr.BENCHMARK_CREDIT))
    return out


def decide(rows, base, critical):
    """hold | measure | recommend for review. `critical` is a list of (assumption, verified)."""
    groups = lambda p, *names: [r for r in rows if r["policy"] == p and r["group"] in names]
    now = [r for r in rows if r["group"] == "existing" and r["policy"] != base]
    open_ = [name for name, verified in critical if not verified]
    ahead = {}
    for p in {r["policy"] for r in rows}-{base}:
        future = groups(p, "existing", "reserve", "stress")
        if future:
            ahead[p] = dict(policy=p, worst=min(r["difference"] for r in future), best=max(r["difference"] for r in future),
                            losing=[r["case"] for r in future if r["difference"] < 0])
    ranked = sorted(ahead.values(), key=lambda x: (x["worst"], x["best"]), reverse=True)
    good = [x for x in ranked if x["worst"] >= 0 and x["best"] > MATERIAL]
    clear = [x for x in good if x["worst"] > 0]
    if clear and not open_:
        decision, why = "recommend for review", f"{clear[0]['policy']} beats {base} in every case, by {clear[0]['worst']:,.0f} USD at least"
    elif any(x["best"] > MATERIAL for x in ranked) and open_:
        decision, why = "measure", "a gain exists only under assumptions nobody has verified: "+", ".join(open_)
    else:
        decision, why = "hold", "no policy gains in every downside case" if ranked and ranked[0]["best"] > MATERIAL else "the policies end alike"
    return dict(decision=decision, reason=why, policies=ranked, unverified=open_, existing_gain=max((r["difference"] for r in now), default=None))
