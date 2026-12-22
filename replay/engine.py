"""Replay engine: walk the recorded match and evaluate the operating rules at
every real decision point.

    from replay import engine
    result = engine.run_replay()          # JSON-serialisable dict

Inputs come from two modules that this file does not own:

  replay.data    merged recording (timeline, stations, world, market, decisions)
  rules.bridge   the operating rules (launch, shelter, borrow, irreversible,
                 reserve), all-integer inputs

Nothing here calls a server. Every figure in the result is either read from
the recording, computed from it by a rule stated in `ASSUMPTIONS`, or reported
as None (unknown).

Units handed to the rules: whole dollars, permille (0..1000) for health and
collision risk, kilograms for debris, ticks for time.
"""

from __future__ import annotations

import bisect
import importlib
import math
from dataclasses import asdict, dataclass, field

RULE_FUNCS = {
    "launch": "launch_decision",
    "shelter": "shelter_decision",
    "borrow": "borrow_decision",
    "irreversible": "irreversible_decision",
    "reserve": "reserve_decision",
    "retire": "retire_decision",       # optional in the bridge
}
BATCH_CALL_THRESHOLD = 8


class DependencyMissing(RuntimeError):
    """A module the engine depends on is absent or does not import."""


class RuleEngineError(RuntimeError):
    """The rules gave a fail-closed answer that is not a rule's own verdict
    (the engine behind the bridge is unavailable, or an input was refused).
    The replay stops instead of reporting such an answer as a finding."""


# Reasons the bridge uses when it fails closed; never a rule's own answer.
NOT_AN_ANSWER = ("engine_error", "invalid_input")


@dataclass
class Params:
    """Everything the replay assumes that is not in the recording."""

    match_end_tick: int = 10080
    seconds_per_tick: float = 2.5
    interest_per_tick: float = 0.00015          # 0.015 % per tick, simple
    # Orbit a ground-side decision (node earth_*) is aimed at, by log phase.
    phase_orbit: dict = field(default_factory=lambda: {
        "leo": "leo_freeflyer", "geo": "geo_ring"})
    # Robotic repair capability on site, per orbit, as half-open tick windows
    # [from, until). yard1 was a shipyard core: it counts from its deploy
    # (3479) until it was lost (4488). Nothing of the kind was at geo_ring.
    # This changes launch-gate answers; see result["sensitivity"].
    repair_on_site: dict = field(default_factory=lambda: {
        "leo_freeflyer": [[3479, 4488]]})
    # Units that earn no power revenue (left out of revenue apportioning).
    non_earning_units: tuple = ("yard1",)
    launch_kinds: tuple = ("build", "launch", "deploy")
    # Rows this many ticks apart or closer form one spending batch.
    batch_window_ticks: int = 8
    # A batch's logged cash flow must match recorded cash within this share of
    # its cost before the reservation rule is evaluated on it.
    cash_log_tolerance: float = 0.05
    # Irreversible steps whose dependency is known from the log notes.
    # tick -> facts and the ticks whose rows are attributed as follow-on cost.
    irreversible_steps: dict = field(default_factory=lambda: {
        5828: {"depends_on_step": True, "dependency_verified": False,
               "follow_on_ticks": [5862]}})
    # Whether a person approved each credit draw. Not in the recording:
    # None evaluates both cases.
    human_approved: bool | None = None
    # Whether a deployed station can be packed again. Not in the recording:
    # None evaluates the retire rule both ways.
    can_pack: bool | None = None
    # Bus temperature above which thermal runaway fires, and the debris one
    # shattered station added to its own orbit. Both are read off the
    # recorded stream and collision events (see the lost rows of the
    # decision log); they are not modelled here.
    runaway_temp_k: float = 395.0
    shatter_debris_t: float = 8.0


ASSUMPTIONS = [
    "Debris and collision risk at a decision are the latest sample at or "
    "before that tick for that orbit ('at the time'). The sample tick and its "
    "age are carried with every verdict. A second verdict ('nearest') uses "
    "whichever sample is nearest in time to the decision, before or after, "
    "as the best estimate of the real state; it differs from the first only "
    "where a later sample is closer than the last earlier one.",
    "A ground-side decision (node earth_*) is aimed at the orbit of its log "
    "phase: leo -> leo_freeflyer, geo -> geo_ring.",
    "repair_on_site is a parameter, not a measurement: true at leo_freeflyer "
    "for ticks 3479..4487 (the shipyard core yard1 on station), false "
    "elsewhere.",
    "Units in an orbit are counted from the decision log: deploy rows less "
    "lost rows and scrap rows naming the unit.",
    "The trial is passed at a decision when the first unit deployed to that "
    "orbit (of any type) was deployed at least trial_ticks earlier.",
    "cash_after at a decision is the first recorded cash at or after the "
    "decision tick. In the per-tick recording this is the same tick; in the "
    "sparse recording it can be up to one sampling step later and then "
    "includes revenue earned in between.",
    "Debt at a credit draw is principal from the decision log (gross draws "
    "less logged repayments). The recording has no debt field after the "
    "per-tick stream ends, so accrued interest is not in the debt figure and "
    "the debt cap test is lenient by that amount.",
    "A spend or credit row belongs to the mission of the next deploy in the "
    "same phase. Mission cost at a draw is the mission's logged spend up to "
    "and including the draw tick.",
    "Payback ticks = mission cost / revenue per earning station per tick, "
    "rounded up. 'At the time' uses the latest timeline sample at or before "
    "the draw with revenue above zero and at least one earning station "
    "alive, however old; where none of those stations is still alive at the "
    "draw the figure is flagged stale. 'Realised' uses the funded station's "
    "own apportioned revenue divided by the ticks it was alive (hindsight).",
    "Revenue is apportioned from differences of cumulative revenue between "
    "consecutive timeline samples, spread evenly over the ticks between "
    "them, then split equally among earning stations alive at each tick. A "
    "station is alive from its deploy tick until its lost or scrap tick "
    "while its latest health sample is above zero.",
    "A station is dead at its first health sample at zero (a dead station "
    "stays listed at zero until it shatters); where no sample reaches zero "
    "the lost or scrap row of the decision log is used. Lead times are "
    "measured to that tick. The shelter and retire walks stop there.",
    "The runaway tick of a station is, in order: the tick stated in its "
    "lost row ('thermal runaway at N'), the first sample above 395 K, the "
    "first sample at zero health, the lost row itself.",
    "Health degradation of a packed station is not modelled: the shelter "
    "and retire walks use the health and temperature actually recorded.",
    "A station packed or scrapped before its runaway does not shatter. The "
    "debris not added is 8 t per such station, the amount each shattered "
    "station added in the recorded collision events; it is a measured "
    "per-event figure, not a debris model.",
    "can_pack (whether a deployed station can be packed again) is not in "
    "the recording; the retire rule is evaluated both ways.",
    "In the shelter walk debris_prev_kg is the debris known one walk step "
    "earlier (the station's previous health sample). Between samples debris "
    "is taken as unchanged. clear_ticks is the observed length of the latest "
    "unbroken run of samples at or below clear_at_kg (first to last sample "
    "of the run); time since the last sample is not counted as clear.",
    "A decision a rule denies stops its mission from that row on: later "
    "spend and credit rows of the mission are counted as avoided, as is a "
    "credit draw of the mission at the same tick (it funded the denied "
    "spend); earlier rows stand, and the station is not deployed (its "
    "apportioned revenue is forgone).",
    "Interest avoided is simple interest at 0.015 % per tick on the gross "
    "draw from the draw tick to the end of the match. The high figure "
    "assumes no repayment; the low figure credits the repayments in the "
    "decision log against the denied draws from their tick on.",
    "Fees avoided are the gross draw less the proceeds in the log.",
]

LIMITS = [
    "No second-order effects: a denied launch does not change debris, "
    "prices, later cash, the need for the repair mission or any later "
    "decision. Each denial is costed against the recorded history.",
    "The value of a station that is kept on the ground or packed, and "
    "whether a packed station survives, are not in the inputs. Shelter "
    "findings give timing and forgone revenue only; the benefit is unknown.",
    "The reservation rule shows whether a batch was fully funded at its "
    "start. No saving is claimed for it: one larger draw would carry the "
    "same percentage fee.",
    "Decision-log ticks are receipt ticks. Cash can move a few ticks "
    "before the logged tick. For the reservation check the start of a "
    "batch is moved back by up to batch_window_ticks until recorded cash "
    "shows the logged flow within 5 % of the batch cost; where it never "
    "does, the check is not evaluated.",
]


# ----------------------------------------------------------------- helpers

def _import(name, role):
    try:
        return importlib.import_module(name)
    except ImportError as exc:
        raise DependencyMissing(
            "%s could not be imported (%s). The replay engine %s through "
            "%s.py; that module must exist and import cleanly before the "
            "replay can run." % (name, exc, role, name.replace(".", "/"))
        ) from exc


def load_data():
    return _import("replay.data", "reads the merged match recording")


def load_rules():
    return _import("rules.bridge", "evaluates the operating rules")


def load_dependencies():
    """Import the real data and rules modules, or fail with a clear message."""
    return load_data(), load_rules()


def _num(value):
    """Float, or None for a blank / missing / non-numeric value."""
    if value is None or value == "":
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(out) else out


def _int(value):
    num = _num(value)
    return None if num is None else int(round(num))


def kg(debris_t):
    num = _num(debris_t)
    return None if num is None else int(round(num * 1000))


def permille_from_pct(pct):
    num = _num(pct)
    return None if num is None else max(0, min(1000, int(round(num * 10))))


def permille_from_fraction(health):
    num = _num(health)
    return None if num is None else max(0, min(1000, int(round(num * 1000))))


def unit_label(item):
    """First word of a decision item: 'geo1 (salvage test ...)' -> 'geo1'."""
    parts = str(item or "").split()
    return parts[0] if parts else ""


def _money(value):
    return None if value is None else int(round(value))


class Decider:
    """Calls the rules, de-duplicating identical inputs and batching when the
    bridge offers decide_many."""

    def __init__(self, rules):
        self.rules = rules
        self.cache = {}
        self.calls = 0

    def many(self, kind, rows):
        keys = [(kind,) + tuple(sorted(r.items())) for r in rows]
        todo = []
        for key in keys:
            if key not in self.cache and key not in todo:
                todo.append(key)
        if todo:
            inputs = [dict(key[1:]) for key in todo]
            batch = getattr(self.rules, "decide_many", None)
            if batch is not None and len(inputs) >= BATCH_CALL_THRESHOLD:
                outs = list(batch(kind, inputs))
                if len(outs) != len(inputs):
                    raise ValueError(
                        "rules.decide_many(%r) returned %d results for %d rows"
                        % (kind, len(outs), len(inputs)))
            else:
                func = getattr(self.rules, RULE_FUNCS[kind])
                outs = [func(**row) for row in inputs]
            self.calls += len(inputs)
            for key, row, out in zip(todo, inputs, outs):
                self.cache[key] = self._check(kind, row, out)
        return [dict(self.cache[key]) for key in keys]

    def one(self, kind, **inputs):
        return self.many(kind, [inputs])[0]

    @staticmethod
    def _check(kind, row, out):
        if not isinstance(out, dict) or not {"allow", "action", "reason"} <= set(out):
            raise ValueError(
                "rules %s returned %r; expected a dict with allow, action, "
                "reason" % (RULE_FUNCS[kind], out))
        if out["reason"] in NOT_AN_ANSWER:
            raise RuleEngineError(
                "rules %s failed closed with %r for inputs %r; this is not a "
                "rule verdict, so the replay stops here"
                % (RULE_FUNCS[kind], out["reason"], row))
        return {"allow": bool(out["allow"]), "action": str(out["action"]),
                "reason": str(out["reason"])}


class Series:
    """Rows sorted by tick with nearest-sample lookups on one field."""

    def __init__(self, rows):
        self.rows = sorted(rows, key=lambda r: r["tick"])
        self.ticks = [r["tick"] for r in self.rows]

    def before(self, tick, fieldname=None):
        i = bisect.bisect_left(self.ticks, tick) - 1
        while i >= 0:
            if fieldname is None or _num(self.rows[i].get(fieldname)) is not None:
                return self.rows[i]
            i -= 1
        return None

    def at_or_before(self, tick, fieldname=None):
        return self.before(tick + 1, fieldname)

    def at_or_after(self, tick, fieldname=None):
        i = bisect.bisect_left(self.ticks, tick)
        while i < len(self.rows):
            if fieldname is None or _num(self.rows[i].get(fieldname)) is not None:
                return self.rows[i]
            i += 1
        return None

    def after(self, tick, fieldname=None):
        return self.at_or_after(tick + 1, fieldname)


# ------------------------------------------------------------ the recording

class Recording:
    """Indexed view of everything replay.data provides."""

    def __init__(self, data, params):
        self.data = data
        self.params = params
        self.decisions = []
        for i, row in enumerate(data.load_decisions()):
            d = dict(row)
            d["id"] = i
            d["tick"] = int(d["tick"])
            d["cash_usd"] = _num(d.get("cash_usd")) or 0.0
            self.decisions.append(d)
        self.decisions.sort(key=lambda d: (d["tick"], d["id"]))
        for pos, d in enumerate(self.decisions):
            d["pos"] = pos

        self.timeline = Series([dict(r, tick=int(r["tick"]))
                                for r in data.load_timeline()])
        world = [dict(r, tick=int(r["tick"])) for r in data.load_world()]
        self.world = {}
        for row in world:
            self.world.setdefault(row["node"], []).append(row)
        self.world = {node: Series(rows) for node, rows in self.world.items()}

        self.health = {}       # label -> Series of {tick, node, health}
        by_label = {}
        for row in data.load_stations():
            by_label.setdefault(row["label"], []).append(
                {"tick": int(row["tick"]), "node": row.get("node"),
                 "health": _num(row.get("health")),
                 "temp_k": _num(row.get("temp_k"))})
        for label, rows in by_label.items():
            self.health[label] = Series(rows)

        self._build_units()
        self._build_missions()
        self._attribute_revenue()

    # -- world ---------------------------------------------------------

    def world_known(self, tick, node):
        """Latest sample at or before tick, through the data module."""
        row = self.data.world_at(tick, node)
        return self._world_view(row, tick)

    def world_next(self, tick, node):
        series = self.world.get(node)
        row = series.after(tick, "debris_t") if series else None
        return self._world_view(row, tick)

    @staticmethod
    def _world_view(row, tick):
        if not row:
            return None
        sample_tick = int(row["tick"])
        return {
            "sample_tick": sample_tick,
            "age_ticks": tick - sample_tick,
            "debris_kg": kg(row.get("debris_t")),
            "risk_permille": permille_from_pct(row.get("collision_risk_pct")),
            "source": row.get("source"),
        }

    def clear_run_ticks(self, tick, node, clear_at_kg):
        """Observed length of the latest unbroken run of samples at or below
        clear_at_kg: last sample tick less first sample tick of the run. Time
        since the last sample is not counted (nobody looked); 0 when the
        latest sample is above the level."""
        series = self.world.get(node)
        if not series:
            return 0
        last = i = bisect.bisect_right(series.ticks, tick) - 1
        start = None
        while i >= 0:
            debris = kg(series.rows[i].get("debris_t"))
            if debris is None or debris > clear_at_kg:
                break
            start = series.ticks[i]
            i -= 1
        return 0 if start is None else series.ticks[last] - start

    # -- units ---------------------------------------------------------

    def _build_units(self):
        self.units = {}
        for d in self.decisions:
            if d["kind"] != "deploy":
                continue
            label = unit_label(d["item"])
            self.units[label] = {
                "label": label, "node": d["node"], "deploy_tick": d["tick"],
                "deploy_pos": d["pos"], "end_tick": None, "end_kind": None,
                "end_source": None, "end_inclusive": False,
                "earning": label not in self.params.non_earning_units,
            }
        for d in self.decisions:
            label = unit_label(d["item"])
            unit = self.units.get(label)
            if unit is None or unit["end_tick"] is not None:
                continue
            if d["kind"] in ("lost", "scrap") and d["tick"] >= unit["deploy_tick"]:
                unit["end_tick"] = d["tick"]
                unit["end_kind"] = "lost" if d["kind"] == "lost" else "scrapped"
                unit["end_source"] = "decision log"
        for label, unit in self.units.items():
            series = self.health.get(label)
            zero = None
            if series:
                for row in series.rows:
                    if row["health"] is not None and row["health"] <= 0:
                        zero = row["tick"]
                        break
            unit["health_zero_tick"] = zero
            unit["removed_tick"] = unit["end_tick"]
            unit["removed_kind"] = unit["end_kind"]
            unit["health_first_tick"] = series.ticks[0] if series else None
            unit["health_last_tick"] = series.ticks[-1] if series else None
            if unit["end_tick"] is None and series:
                # No lost/scrap row: the station drops out of the recording.
                unit["end_tick"] = zero if zero is not None else series.ticks[-1]
                unit["end_kind"] = ("health reached zero" if zero is not None
                                    else "last seen")
                unit["end_source"] = "station health series"
                unit["end_inclusive"] = True
            # Death: first sample at zero health, else the end found above.
            if zero is not None:
                unit["death_tick"] = zero
                unit["death_source"] = "first health sample at zero"
            else:
                unit["death_tick"] = unit["end_tick"]
                unit["death_source"] = (
                    None if unit["end_tick"] is None else
                    "%s (%s)" % (unit["end_kind"], unit["end_source"]))
            self._find_runaway(unit, series)

    def _find_runaway(self, unit, series):
        unit["runaway_tick"] = unit["runaway_source"] = None
        unit["shattered"] = unit["end_kind"] == "lost"
        if not unit["shattered"]:
            return
        lost = next(d for d in self.decisions if d["kind"] == "lost"
                    and unit_label(d["item"]) == unit["label"])
        words = str(lost.get("note") or "").replace(";", " ").split()
        for i in range(len(words) - 2):
            if words[i] == "runaway" and words[i + 1] == "at" and words[i + 2].isdigit():
                unit["runaway_tick"] = int(words[i + 2])
                unit["runaway_source"] = "decision log note"
                return
        if series:
            for row in series.rows:
                temp = _num(row.get("temp_k"))
                if temp is not None and temp > self.params.runaway_temp_k:
                    unit["runaway_tick"] = row["tick"]
                    unit["runaway_source"] = ("first sample above %g K"
                                              % self.params.runaway_temp_k)
                    return
        if unit["health_zero_tick"] is not None:
            unit["runaway_tick"] = unit["health_zero_tick"]
            unit["runaway_source"] = "first health sample at zero"
        else:
            unit["runaway_tick"] = unit["end_tick"]
            unit["runaway_source"] = ("lost row (runaway not seen in the "
                                      "samples; no later than this tick)")

    def alive(self, label, tick):
        unit = self.units[label]
        if tick < unit["deploy_tick"]:
            return False
        end = unit["end_tick"]
        if end is not None and (tick > end or (tick == end and not unit["end_inclusive"])):
            return False
        series = self.health.get(label)
        if series:
            row = series.at_or_before(tick, "health")
            if row is not None and row["health"] <= 0:
                return False
        return True

    def units_in_orbit(self, node, tick, pos):
        """Units at node just before the decision at (tick, pos)."""
        labels = []
        for unit in self.units.values():
            if unit["node"] != node or unit["deploy_pos"] >= pos:
                continue
            end = unit["end_tick"]
            if unit["end_source"] == "decision log" and end is not None and end <= tick:
                continue
            labels.append(unit["label"])
        return labels

    def first_unit(self, node):
        units = [u for u in self.units.values() if u["node"] == node]
        return min(units, key=lambda u: u["deploy_pos"]) if units else None

    # -- missions ------------------------------------------------------

    def _build_missions(self):
        """Attach every spend / credit row to the next deploy of its phase."""
        deploys = [d for d in self.decisions if d["kind"] == "deploy"]
        self.missions = {unit_label(d["item"]): [] for d in deploys}
        for d in self.decisions:
            d["mission"] = None
            if d["kind"] not in ("buy", "build", "stand", "launch", "borrow", "deploy"):
                continue
            for dep in deploys:
                if dep["phase"] == d["phase"] and dep["pos"] >= d["pos"]:
                    d["mission"] = unit_label(dep["item"])
                    self.missions[d["mission"]].append(d)
                    break

    def mission_cost_until(self, mission, tick):
        return sum(-d["cash_usd"] for d in self.missions.get(mission, [])
                   if d["kind"] != "borrow" and d["cash_usd"] < 0 and d["tick"] <= tick)

    # -- revenue -------------------------------------------------------

    def _attribute_revenue(self):
        self.unit_revenue = {label: 0.0 for label in self.units}
        self.unit_revenue_by_tick = {label: {} for label in self.units}
        self.unit_earning_ticks = {label: 0 for label in self.units}
        self.unattributed_revenue = 0.0
        self.revenue_known = False
        self.revenue_first_tick = self.revenue_last_tick = None
        earning = [label for label, u in self.units.items() if u["earning"]]
        prev = None
        for row in self.timeline.rows:
            total = _num(row.get("revenue_total"))
            if total is None:
                continue
            if self.revenue_first_tick is None:
                self.revenue_first_tick = row["tick"]
            self.revenue_last_tick = row["tick"]
            self.revenue_known = True
            if prev is not None and row["tick"] > prev[0]:
                span = row["tick"] - prev[0]
                per_tick = max(0.0, total - prev[1]) / span
                for tick in range(prev[0] + 1, row["tick"] + 1):
                    alive = [label for label in earning if self.alive(label, tick)]
                    for label in alive:
                        self.unit_earning_ticks[label] += 1
                    if not per_tick:
                        continue
                    if not alive:
                        self.unattributed_revenue += per_tick
                        continue
                    share = per_tick / len(alive)
                    for label in alive:
                        self.unit_revenue[label] += share
                        self.unit_revenue_by_tick[label][tick] = share
            prev = (row["tick"], total)

    def revenue_between(self, label, first_tick, last_tick):
        """Apportioned revenue of one unit over first_tick..last_tick."""
        return sum(v for t, v in self.unit_revenue_by_tick.get(label, {}).items()
                   if first_tick <= t <= last_tick)

    def revenue_per_station_at(self, tick):
        """Latest measured revenue per earning station at or before tick."""
        i = bisect.bisect_right(self.timeline.ticks, tick) - 1
        while i >= 0:
            row = self.timeline.rows[i]
            rate = _num(row.get("rev_per_tick"))
            if rate is not None and rate > 0:
                alive = [l for l, u in self.units.items()
                         if u["earning"] and self.alive(l, row["tick"])]
                if alive:
                    return {
                        "sample_tick": row["tick"],
                        "age_ticks": tick - row["tick"],
                        "rev_per_tick": round(rate, 2),
                        "earning_stations": len(alive),
                        "rev_per_station_per_tick": round(rate / len(alive), 2),
                        "orbits": sorted({self.units[l]["node"] for l in alive}),
                        "timeline_n_stations": _int(row.get("n_stations")),
                        "stations_since_lost": not any(
                            self.alive(l, tick) for l in alive),
                    }
            i -= 1
        return None

    def realised_rate(self, label):
        ticks = self.unit_earning_ticks.get(label, 0)
        revenue = self.unit_revenue.get(label, 0.0)
        if not self.revenue_known or not ticks or revenue <= 0:
            return None
        return revenue / ticks


# ------------------------------------------------------------- rule passes

def _decision_view(d):
    return {"id": d["id"], "tick": d["tick"], "phase": d["phase"],
            "kind": d["kind"], "item": d["item"], "node": d["node"],
            "cash_usd": _money(d["cash_usd"]), "note": d.get("note") or "",
            "mission": d.get("mission")}


def _repair_on_site(params, node, tick):
    return any(lo <= tick < hi for lo, hi in params.repair_on_site.get(node, []))


def _target_orbit(rec, d):
    node = d["node"] or ""
    if node and not node.startswith("earth"):
        return node
    return rec.params.phase_orbit.get(d["phase"])


def evaluate_launches(rec, decider, limits, repair_override=None):
    """Launch gate at every build / launch / deploy row."""
    trial_ticks = int(limits["trial_ticks"])
    out = []
    for d in rec.decisions:
        if d["kind"] not in rec.params.launch_kinds:
            continue
        tick = d["tick"]
        orbit = _target_orbit(rec, d)
        units = rec.units_in_orbit(orbit, tick, d["pos"])
        first = rec.first_unit(orbit)
        first_tick = (first["deploy_tick"]
                      if first and first["deploy_pos"] < d["pos"] else None)
        observed = None if first_tick is None else tick - first_tick
        trial_passed = observed is not None and observed >= trial_ticks
        repair = (_repair_on_site(rec.params, orbit, tick)
                  if repair_override is None else repair_override.get(orbit, False))
        cash_row = rec.timeline.at_or_after(tick, "cash")
        cash_after = _int(cash_row["cash"]) if cash_row else None

        entry = {
            "decision": _decision_view(d),
            "orbit": orbit,
            "inputs": {
                "cash_after": cash_after,
                "cash_sample_tick": cash_row["tick"] if cash_row else None,
                "repair_on_site": repair,
                "units_in_orbit": len(units),
                "units": units,
                "first_unit_tick": first_tick,
                "first_unit_observed_ticks": observed,
                "trial_passed": trial_passed,
            },
            "verdicts": {},
        }
        known = rec.world_known(tick, orbit)
        later = rec.world_next(tick, orbit)
        nearest = known
        if later is not None and (known is None or -later["age_ticks"] < known["age_ticks"]):
            nearest = later
        entry["next_sample"] = later
        for name, sample in (("at_time", known), ("nearest", nearest)):
            verdict = {"world": sample, "evaluated": False, "allow": None,
                       "action": None, "reason": None}
            if cash_after is None:
                verdict["reason"] = "unknown: no cash recorded at or after this tick"
            elif sample is None:
                verdict["reason"] = "unknown: no debris sample for %s" % orbit
            elif sample["debris_kg"] is None or sample["risk_permille"] is None:
                verdict["reason"] = "unknown: the sample has a blank debris or risk value"
            else:
                verdict.update(decider.one(
                    "launch", cash_after=cash_after,
                    debris_kg=sample["debris_kg"],
                    risk_permille=sample["risk_permille"],
                    repair_on_site=repair, units_in_orbit=len(units),
                    trial_passed=trial_passed))
                verdict["evaluated"] = True
            entry["verdicts"][name] = verdict
        out.append(entry)
    return out


def summarise_trial(rec, launches, limits):
    trial_ticks = int(limits["trial_ticks"])
    orbits = {}
    for entry in launches:
        orbit = entry["orbit"]
        if orbit in orbits:
            continue
        first = rec.first_unit(orbit)
        info = {"first_unit": None, "first_unit_tick": None,
                "trial_end_tick": None, "first_unit_health_at_trial_end": None}
        if first:
            end = first["deploy_tick"] + trial_ticks
            series = rec.health.get(first["label"])
            row = series.at_or_before(end, "health") if series else None
            info = {
                "first_unit": first["label"],
                "first_unit_tick": first["deploy_tick"],
                "trial_end_tick": end,
                "first_unit_health_at_trial_end": row["health"] if row else None,
                "first_unit_health_sample_tick": row["tick"] if row else None,
            }
        orbits[orbit] = info
    rows = []
    for entry in launches:
        inp = entry["inputs"]
        if inp["units_in_orbit"] == 0 and inp["first_unit_tick"] is None:
            status = "no unit in orbit yet (trial unit or its preparation)"
        elif inp["trial_passed"]:
            status = "after trial"
        else:
            status = "before trial complete"
        rows.append({"decision": entry["decision"], "orbit": entry["orbit"],
                     "units_in_orbit": inp["units_in_orbit"],
                     "first_unit_observed_ticks": inp["first_unit_observed_ticks"],
                     "status": status})
    return {"trial_ticks": trial_ticks, "orbits": orbits, "launches": rows,
            "before_trial_complete": [r for r in rows
                                      if r["status"] == "before trial complete"]}


def evaluate_shelter(rec, decider, limits):
    """Walk every station's health with the debris known at each sample."""
    clear_at = int(limits["clear_at_kg"])
    spt = rec.params.seconds_per_tick
    out = []
    for label, unit in sorted(rec.units.items(), key=lambda kv: kv[1]["deploy_pos"]):
        series = rec.health.get(label)
        entry = {
            "label": label, "node": unit["node"],
            "deploy_tick": unit["deploy_tick"],
            "death_tick": unit["death_tick"],
            "death_source": unit["death_source"],
            "removed_tick": unit["removed_tick"],
            "removed_kind": unit["removed_kind"],
            "health_samples": len(series.rows) if series else 0,
            "pack": None, "events": [], "note": None,
            "revenue_forgone_while_packed_usd": None,
        }
        if not series:
            entry["note"] = "unknown: no health series recorded for this station"
            out.append(entry)
            continue
        node = unit["node"]
        world_series = rec.world.get(node)
        steps = []
        prev_debris = None
        death = unit["death_tick"]
        for row in series.rows:
            if death is not None and row["tick"] >= death:
                break
            health = permille_from_fraction(row["health"])
            world = rec.world_known(row["tick"], node)
            if health is None or world is None or world["debris_kg"] is None:
                continue
            debris = world["debris_kg"]
            steps.append({
                "tick": row["tick"], "health_permille": health,
                "debris_kg": debris,
                "debris_prev_kg": debris if prev_debris is None else prev_debris,
                "clear_ticks": rec.clear_run_ticks(row["tick"], node, clear_at),
                "world": world,
            })
            prev_debris = debris
        entry["steps_evaluated"] = len(steps)
        life_end = death if death is not None else series.ticks[-1]
        entry["debris_samples_in_life"] = [
            t for t in (world_series.ticks if world_series else [])
            if unit["deploy_tick"] <= t <= life_end]
        if not steps:
            entry["note"] = ("unknown: no debris sample for %s at or before any "
                             "health sample of this station" % node)
            out.append(entry)
            continue

        def rows_for(packed):
            return [{"health_permille": s["health_permille"],
                     "debris_kg": s["debris_kg"],
                     "debris_prev_kg": s["debris_prev_kg"],
                     "packed": packed, "clear_ticks": s["clear_ticks"]}
                    for s in steps]

        answers = {False: decider.many("shelter", rows_for(False)),
                   True: decider.many("shelter", rows_for(True))}
        # When did a debris trigger first show in the data, health aside?
        # Ask the same questions for a station at full health.
        healthy = decider.many("shelter", [dict(row, health_permille=1000)
                                           for row in rows_for(False)])
        seen_at = next((i for i, v in enumerate(healthy) if v["action"] == "pack"), None)
        if seen_at is not None:
            step = steps[seen_at]
            sample_tick = step["world"]["sample_tick"]
            prev = world_series.before(sample_tick) if world_series else None
            entry["debris_trigger_first_seen"] = {
                "tick": step["tick"], "debris_sample_tick": sample_tick,
                "debris_kg": step["debris_kg"],
                "health_permille": step["health_permille"],
                "answer_then": answers[False][seen_at]["action"],
                "reason_then": answers[False][seen_at]["reason"],
                "previous_debris_sample_tick": prev["tick"] if prev else None,
            }
        else:
            entry["debris_trigger_first_seen"] = None
        packed = False
        packed_since = None
        packed_spans = []
        for i, step in enumerate(steps):
            verdict = answers[packed][i]
            if verdict["action"] == "pack" and not packed:
                packed, packed_since = True, step["tick"]
            elif verdict["action"] == "deploy" and packed:
                packed = False
                packed_spans.append((packed_since, step["tick"] - 1))
            else:
                continue
            entry["events"].append({
                "tick": step["tick"], "action": verdict["action"],
                "reason": verdict["reason"],
                "health_permille": step["health_permille"],
                "debris_kg": step["debris_kg"],
                "debris_prev_kg": step["debris_prev_kg"],
                "debris_sample_tick": step["world"]["sample_tick"],
                "debris_sample_age_ticks": step["world"]["age_ticks"],
            })
        if packed:
            packed_spans.append((packed_since, life_end))

        first = next((e for e in entry["events"] if e["action"] == "pack"), None)
        seen = entry["debris_trigger_first_seen"]
        if first is None and seen is None:
            entry["note"] = (
                "the rule never says pack before the station is dead: none of "
                "the %d debris sample(s) for %s inside the station's life "
                "meets a pack trigger, and between samples nothing is known; "
                "no tick is guessed" % (len(entry["debris_samples_in_life"]), node))
        elif first is None:
            entry["note"] = (
                "the rule never says pack before the station is dead. A debris "
                "trigger first shows at tick %d (sample of tick %d, %g t), "
                "where the rule says %s (%s) at health %g %%, and it does not "
                "say pack at any later sample. The previous debris sample is "
                "%s, so whether the trigger was met earlier is unknown; no "
                "tick is guessed" % (
                    seen["tick"], seen["debris_sample_tick"], seen["debris_kg"] / 1000,
                    seen["answer_then"], seen["reason_then"],
                    seen["health_permille"] / 10,
                    "absent" if seen["previous_debris_sample_tick"] is None
                    else "tick %d" % seen["previous_debris_sample_tick"]))
        else:
            step = next(s for s in steps if s["tick"] == first["tick"])
            # Would health alone have triggered? Ask again with no debris.
            alone = decider.one("shelter", health_permille=step["health_permille"],
                                debris_kg=0, debris_prev_kg=0, packed=False,
                                clear_ticks=0)
            driver = "health" if alone["action"] == "pack" else "debris sample"
            lead = None if death is None else death - first["tick"]
            pack = dict(first)
            pack.update({
                "driver": driver,
                "lead_ticks_before_death": lead,
                "lead_minutes_before_death": (None if lead is None
                                              else round(lead * spt / 60, 1)),
                "lead_ticks_before_removed": (
                    None if unit["removed_tick"] is None
                    else unit["removed_tick"] - first["tick"]),
            })
            if seen is not None and seen["tick"] <= first["tick"]:
                prev_tick = seen["previous_debris_sample_tick"]
                pack["sampling_note"] = (
                    "a debris trigger first shows in the sample of tick %d; "
                    "the previous sample is %s, so the trigger could have "
                    "been met anywhere in between and tick %d is the latest "
                    "it could have been seen, not the earliest" % (
                        seen["debris_sample_tick"],
                        "absent" if prev_tick is None else "tick %d" % prev_tick,
                        seen["tick"]))
            entry["pack"] = pack
            if rec.revenue_known:
                entry["revenue_forgone_while_packed_usd"] = _money(sum(
                    rec.revenue_between(label, lo, hi) for lo, hi in packed_spans))
            entry["packed_spans"] = [list(span) for span in packed_spans]
        out.append(entry)
    return out


def evaluate_retire(rec, decider):
    """Retire rule per station: first tick it says pack or scrap."""
    if not hasattr(decider.rules, RULE_FUNCS["retire"]):
        return {"evaluated": False, "stations": [], "summary": [],
                "note": "rules.bridge has no retire_decision; the retire rule "
                        "was not evaluated"}
    params = rec.params
    cases = [params.can_pack] if params.can_pack is not None else [True, False]
    stations = []
    for label, unit in sorted(rec.units.items(), key=lambda kv: kv[1]["deploy_pos"]):
        series = rec.health.get(label)
        entry = {
            "label": label, "node": unit["node"],
            "death_tick": unit["death_tick"], "death_source": unit["death_source"],
            "runaway_tick": unit["runaway_tick"],
            "runaway_source": unit["runaway_source"],
            "shattered": unit["shattered"], "shatter_tick":
                unit["removed_tick"] if unit["shattered"] else None,
            "removed_kind": unit["removed_kind"],
            "cases": {}, "note": None,
        }
        steps = []
        for row in (series.rows if series else []):
            if unit["death_tick"] is not None and row["tick"] >= unit["death_tick"]:
                break
            health = permille_from_fraction(row["health"])
            temp = _int(row.get("temp_k"))
            if health is not None and temp is not None:
                steps.append({"tick": row["tick"], "health_permille": health,
                              "temp_k": temp})
        entry["steps_evaluated"] = len(steps)
        if not steps:
            entry["note"] = ("unknown: no health and temperature samples for "
                             "this station before its death")
        for can_pack in cases:
            name = "can_pack" if can_pack else "cannot_pack"
            answers = decider.many("retire", [
                {"health_permille": s["health_permille"], "temp_k": s["temp_k"],
                 "can_pack": can_pack} for s in steps])
            hit = next(((s, a) for s, a in zip(steps, answers)
                        if a["action"] in ("pack", "scrap")), None)
            if hit is None:
                entry["cases"][name] = None
                continue
            step, verdict = hit
            before_runaway = (None if unit["runaway_tick"] is None
                              else unit["runaway_tick"] - step["tick"])
            entry["cases"][name] = {
                "tick": step["tick"], "action": verdict["action"],
                "reason": verdict["reason"],
                "health_permille": step["health_permille"],
                "temp_k": step["temp_k"],
                "ticks_before_runaway": before_runaway,
                "ticks_before_death": (None if unit["death_tick"] is None
                                       else unit["death_tick"] - step["tick"]),
                "revenue_forgone_after_usd": (
                    _money(rec.revenue_between(label, step["tick"],
                                               params.match_end_tick))
                    if rec.revenue_known else None),
                "debris_not_added_t": (
                    params.shatter_debris_t
                    if unit["shattered"] and before_runaway is not None
                    and before_runaway > 0 else 0.0),
            }
        stations.append(entry)
    summary = []
    for can_pack in cases:
        name = "can_pack" if can_pack else "cannot_pack"
        hits = [s["cases"][name] for s in stations if s["cases"].get(name)]
        summary.append({
            "case": name,
            "stations_retired": len(hits),
            "stations_retired_before_runaway": sum(
                1 for h in hits if h["debris_not_added_t"] > 0),
            "debris_not_added_t": sum(h["debris_not_added_t"] for h in hits),
            "revenue_forgone_after_usd": (
                sum(h["revenue_forgone_after_usd"] or 0 for h in hits)
                if rec.revenue_known else None),
        })
    return {
        "evaluated": True, "stations": stations, "summary": summary,
        "debris_per_shattered_station_t": params.shatter_debris_t,
        "debris_figure_source": "collision events in the recorded stream, as "
                                "noted on the lost rows of the decision log; "
                                "measured per event, not modelled",
        "note": None,
    }


def evaluate_borrowing(rec, decider, limits):
    """Every credit draw against the debt cap and the payback test."""
    out = []
    debt = 0
    for d in rec.decisions:
        if d["kind"] == "repay":
            debt = max(0, debt - int(round(-d["cash_usd"])))
            continue
        if d["kind"] != "borrow":
            continue
        proceeds = int(round(d["cash_usd"]))
        gross = _gross_draw(d)
        mission = d["mission"]
        cost = int(round(rec.mission_cost_until(mission, d["tick"]))) if mission else None
        ticks_left = rec.params.match_end_tick - d["tick"]
        at_time = rec.revenue_per_station_at(d["tick"])
        realised = rec.realised_rate(mission) if mission else None
        bases = {
            "at_time": None if at_time is None else at_time["rev_per_station_per_tick"],
            "realised": None if realised is None else round(realised, 2),
        }
        entry = {
            "decision": _decision_view(d),
            "inputs": {
                "amount": gross, "proceeds": proceeds, "fee": gross - proceeds,
                "debt_before": debt, "debt_source": "decision log principal",
                "ticks_left": ticks_left, "mission": mission,
                "mission_cost": cost,
                "revenue_at_time": at_time,
                "realised_rev_per_station_per_tick": bases["realised"],
            },
            "payback_ticks": {}, "verdicts": {},
        }
        approvals = ([rec.params.human_approved]
                     if rec.params.human_approved is not None else [False, True])
        for basis, rate in bases.items():
            payback = (None if not cost or not rate or rate <= 0
                       else int(math.ceil(cost / rate)))
            entry["payback_ticks"][basis] = payback
            for approved in approvals:
                name = "%s/%s" % (basis, "approved" if approved else "not_approved")
                verdict = {"evaluated": False, "allow": None, "action": None,
                           "reason": None, "payback_ticks": payback,
                           "human_approved": approved}
                if payback is None:
                    verdict["reason"] = ("unknown: no measured revenue per station "
                                         "on this basis, so payback cannot be computed")
                else:
                    verdict.update(decider.one(
                        "borrow", amount=gross, debt=debt,
                        payback_ticks=payback, ticks_left=ticks_left,
                        human_approved=approved))
                    verdict["evaluated"] = True
                entry["verdicts"][name] = verdict
        out.append(entry)
        debt += gross
    return out


def _gross_draw(d):
    """Gross amount of a credit draw: 'drew 520000 less ...' in the note,
    else the proceeds."""
    words = str(d.get("note") or "").replace(",", "").split()
    for i, word in enumerate(words[:-1]):
        if word == "drew" and words[i + 1].isdigit():
            return int(words[i + 1])
    return int(round(d["cash_usd"]))


def evaluate_irreversible(rec, decider):
    """Every scrap row: did it ride behind a step that was not verified?"""
    out = []
    rate = rec.params.interest_per_tick
    for d in rec.decisions:
        if d["kind"] != "scrap":
            continue
        facts = rec.params.irreversible_steps.get(d["tick"], {})
        depends = bool(facts.get("depends_on_step", False))
        verified = bool(facts.get("dependency_verified", False))
        verdict = decider.one("irreversible", depends_on_step=depends,
                              dependency_verified=verified)
        entry = {
            "decision": _decision_view(d),
            "inputs": {"depends_on_step": depends, "dependency_verified": verified,
                       "source": ("decision-log note" if facts
                                  else "no dependency recorded for this step")},
            "verdict": verdict, "follow_on": None,
        }
        follow_ticks = facts.get("follow_on_ticks") or []
        if follow_ticks:
            rows = [r for r in rec.decisions if r["tick"] in follow_ticks
                    and (r["kind"] == "borrow" or r["cash_usd"] < 0)]
            spend = sum(-r["cash_usd"] for r in rows if r["kind"] != "borrow")
            draws = [r for r in rows if r["kind"] == "borrow"]
            credit = sum(_gross_draw(r) for r in draws)
            entry["follow_on"] = {
                "rows": [_decision_view(r) for r in rows],
                "row_ids": [r["id"] for r in rows],
                "spend_usd": _money(spend),
                "credit_drawn_usd": credit,
                "fee_usd": sum(_gross_draw(r) - int(round(r["cash_usd"])) for r in draws),
                "interest_to_match_end_usd": _money(sum(
                    _gross_draw(r) * rate * (rec.params.match_end_tick - r["tick"])
                    for r in draws)),
                "attribution": "rows at tick(s) %s of the decision log; the log "
                               "records the consequence in the note of this step "
                               "and does not link the rows itself"
                               % ", ".join(str(t) for t in follow_ticks),
            }
        out.append(entry)
    return out


def evaluate_reservations(rec, decider):
    """Group spending into batches and ask whether each was funded up front."""
    params = rec.params
    rows = [d for d in rec.decisions
            if d["cash_usd"] != 0 and d["kind"] in
            ("buy", "build", "stand", "deploy", "repair", "launch", "borrow")]
    batches = []
    for d in rows:
        if batches and d["tick"] - batches[-1][-1]["tick"] <= params.batch_window_ticks:
            batches[-1].append(d)
        else:
            batches.append([d])
    out = []
    for batch in batches:
        spends = [d for d in batch if d["kind"] != "borrow" and d["cash_usd"] < 0]
        if not spends:
            continue
        draws = [d for d in batch if d["kind"] == "borrow"]
        first_tick, last_tick = batch[0]["tick"], batch[-1]["tick"]
        cost = sum(-d["cash_usd"] for d in spends)
        first_draws = sum(d["cash_usd"] for d in draws if d["tick"] == first_tick)
        later_draws = [d for d in draws if d["tick"] > first_tick]
        after = rec.timeline.at_or_after(last_tick, "cash")
        logged_net = sum(d["cash_usd"] for d in batch)

        # Receipt ticks can trail the cash movement by a few ticks: move the
        # start of the window back, one tick at a time, until recorded cash
        # (less revenue earned in the window) shows the logged flow.
        before = residual = None
        matches, lookback = False, 0
        for back in range(params.batch_window_ticks + 1):
            candidate = rec.timeline.before(first_tick - back, "cash")
            if candidate is None or after is None:
                break
            moved = _num(after["cash"]) - _num(candidate["cash"])
            rev0, rev1 = _num(candidate.get("revenue_total")), _num(after.get("revenue_total"))
            earned = (rev1 - rev0) if rev0 is not None and rev1 is not None else 0.0
            miss = moved - earned - logged_net
            if before is None:
                before, residual = candidate, miss
            if abs(miss) <= params.cash_log_tolerance * cost:
                before, residual, matches, lookback = candidate, miss, True, back
                break

        entry = {
            "ticks": sorted({d["tick"] for d in batch}),
            "rows": [_decision_view(d) for d in batch],
            "cost_usd": _money(cost),
            "cash_before_usd": _money(_num(before["cash"])) if before else None,
            "cash_before_sample_tick": before["tick"] if before else None,
            "first_tick_draw_proceeds_usd": _money(first_draws),
            "logged_net_usd": _money(logged_net),
            "recorded_cash_residual_usd": _money(residual),
            "log_matches_recorded_cash": matches,
            "window_moved_back_ticks": lookback,
            "ran_out_mid_batch": bool(later_draws),
            "later_draws": [{"tick": d["tick"], "gross": _gross_draw(d),
                             "fee": _gross_draw(d) - int(round(d["cash_usd"]))}
                            for d in later_draws],
            "ticks_to_complete": last_tick - first_tick,
            "verdict": {"evaluated": False, "allow": None, "action": None,
                        "reason": None},
        }
        if before is None or after is None:
            entry["verdict"]["reason"] = "unknown: no cash recorded around this batch"
        elif not matches:
            entry["verdict"]["reason"] = (
                "not evaluated: recorded cash does not show the logged flow in "
                "this window (off by %s usd), so cash at the start of the batch "
                "is not known" % format(_money(residual), ","))
        else:
            cash = int(round(_num(before["cash"]) + first_draws))
            entry["inputs"] = {"cash": cash, "reserved": 0, "cost": int(round(cost))}
            entry["verdict"].update(decider.one(
                "reserve", cash=cash, reserved=0, cost=int(round(cost))))
            entry["verdict"]["evaluated"] = True
        out.append(entry)
    return out


# ----------------------------------------------------------- counterfactual

def _denied(verdict):
    return bool(verdict and verdict.get("evaluated") and not verdict.get("allow"))


def build_counterfactual(rec, launches, borrowing, irreversible):
    """Money effect of the denials, per scenario. An estimate, not a
    re-simulation: see ASSUMPTIONS and LIMITS."""
    params = rec.params
    rate = params.interest_per_tick
    by_id = {d["id"]: d for d in rec.decisions}
    repayments = [(d["tick"], -d["cash_usd"]) for d in rec.decisions
                  if d["kind"] == "repay"]
    approvals = ([params.human_approved]
                 if params.human_approved is not None else [False, True])
    scenarios = []
    for basis in ("at_time", "nearest"):
        for approved in approvals:
            borrow_key = "%s/%s" % ("at_time" if basis == "at_time" else "realised",
                                    "approved" if approved else "not_approved")
            denial_pos = {}     # mission -> (pos, rule, decision id)

            def note(d_view, rule):
                d = by_id[d_view["id"]]
                mission = d.get("mission")
                if mission is None:
                    return
                if mission not in denial_pos or d["pos"] < denial_pos[mission][0]:
                    denial_pos[mission] = (d["pos"], rule, d["id"])

            for entry in launches:
                if _denied(entry["verdicts"].get(basis)):
                    note(entry["decision"], "launch gate")
            for entry in borrowing:
                if _denied(entry["verdicts"].get(borrow_key)):
                    note(entry["decision"], "borrowing")

            avoided = set()
            not_deployed = []
            missions = []
            for mission, (pos, rule, did) in sorted(denial_pos.items(),
                                                    key=lambda kv: kv[1][0]):
                tick = by_id[did]["tick"]
                rows = [d for d in rec.missions[mission]
                        if (d["pos"] >= pos and (d["kind"] == "borrow" or d["cash_usd"] < 0))
                        or (d["kind"] == "borrow" and d["tick"] == tick)]
                sunk = sum(-d["cash_usd"] for d in rec.missions[mission]
                           if d["pos"] < pos and d["kind"] != "borrow"
                           and d["cash_usd"] < 0)
                avoided.update(d["id"] for d in rows)
                not_deployed.append(mission)
                missions.append({
                    "mission": mission, "denied_by": rule,
                    "denied_at_tick": by_id[did]["tick"],
                    "denied_decision_id": did,
                    "spend_avoided_usd": _money(sum(
                        -d["cash_usd"] for d in rows if d["kind"] != "borrow")),
                    "spend_already_made_usd": _money(sunk),
                    "revenue_forgone_usd": (_money(rec.unit_revenue.get(mission))
                                            if rec.revenue_known else None),
                })
            follow_on_added = []
            for entry in irreversible:
                if not entry["verdict"]["allow"] and entry["follow_on"]:
                    new = [i for i in entry["follow_on"]["row_ids"] if i not in avoided]
                    avoided.update(new)
                    follow_on_added.append({
                        "tick": entry["decision"]["tick"],
                        "rows_added": new,
                        "already_counted": len(entry["follow_on"]["row_ids"]) - len(new),
                    })

            rows = [by_id[i] for i in sorted(avoided)]
            spend = sum(-d["cash_usd"] for d in rows if d["kind"] != "borrow")
            draws = [d for d in rows if d["kind"] == "borrow"]
            credit = sum(_gross_draw(d) for d in draws)
            fees = sum(_gross_draw(d) - int(round(d["cash_usd"])) for d in draws)
            interest_high = sum(_gross_draw(d) * rate * (params.match_end_tick - d["tick"])
                                for d in draws)
            interest_low = interest_high
            for tick, amount in repayments:
                drawn_before = sum(_gross_draw(d) for d in draws if d["tick"] <= tick)
                interest_low -= (min(amount, drawn_before) * rate
                                 * (params.match_end_tick - tick))
            interest_low = max(0.0, interest_low)
            revenue = (sum(rec.unit_revenue.get(m, 0.0) for m in not_deployed)
                       if rec.revenue_known else None)
            net_low = net_high = None
            if revenue is not None:
                net_low = spend + fees + interest_low - revenue
                net_high = spend + fees + interest_high - revenue
            scenarios.append({
                "name": "%s, borrowing %s" % (
                    "information at the time" if basis == "at_time"
                    else "nearest debris sample and realised revenue",
                    "approved by a person" if approved else "not approved by a person"),
                "launch_basis": basis, "borrow_basis": borrow_key,
                "human_approved": approved,
                "missions_denied": missions,
                "irreversible_follow_on": follow_on_added,
                "avoided_decision_ids": sorted(avoided),
                "spend_avoided_usd": _money(spend),
                "credit_not_drawn_usd": credit,
                "fees_avoided_usd": fees,
                "interest_avoided_low_usd": _money(interest_low),
                "interest_avoided_high_usd": _money(interest_high),
                "revenue_forgone_usd": _money(revenue),
                "net_low_usd": _money(net_low),
                "net_high_usd": _money(net_high),
            })
    lows = [s["net_low_usd"] for s in scenarios if s["net_low_usd"] is not None]
    highs = [s["net_high_usd"] for s in scenarios if s["net_high_usd"] is not None]
    return {
        "label": "estimate",
        "definition": "net = spend avoided + fees avoided + interest avoided "
                      "- revenue forgone; positive means the rules would have "
                      "left the operator better off by that amount",
        "scenarios": scenarios,
        "net_low_usd": min(lows) if lows else None,
        "net_high_usd": max(highs) if highs else None,
    }


# ------------------------------------------------------------------ driver

def _coverage(rec):
    sources = {}
    for row in rec.timeline.rows:
        s = sources.setdefault(row.get("source") or "unknown",
                               {"rows": 0, "first_tick": row["tick"], "last_tick": row["tick"]})
        s["rows"] += 1
        s["first_tick"] = min(s["first_tick"], row["tick"])
        s["last_tick"] = max(s["last_tick"], row["tick"])
    ticks = rec.timeline.ticks
    gaps = sorted(((b - a, a, b) for a, b in zip(ticks, ticks[1:]) if b - a > 1),
                  reverse=True)
    debt_rows = [r["tick"] for r in rec.timeline.rows if _num(r.get("debt")) is not None]
    orbits = sorted({u["node"] for u in rec.units.values()})
    return {
        "timeline": {
            "rows": len(ticks),
            "first_tick": ticks[0] if ticks else None,
            "last_tick": ticks[-1] if ticks else None,
            "sources": sources,
            "largest_gaps": [{"ticks_missing": g - 1, "after_tick": a, "before_tick": b}
                             for g, a, b in gaps[:3]],
            "median_step_by_source": _median_steps(rec),
            "ticks_without_data_to_match_end": (
                max(0, rec.params.match_end_tick - ticks[-1]) if ticks else None),
            "debt_recorded_until_tick": debt_rows[-1] if debt_rows else None,
        },
        "stations": {label: {"samples": len(s.rows), "first_tick": s.ticks[0],
                             "last_tick": s.ticks[-1]}
                     for label, s in sorted(rec.health.items())},
        "debris_samples": {node: rec.world[node].ticks if node in rec.world else []
                           for node in orbits},
        "debris_sample_sources": {
            node: _count_by_source(rec.world[node].rows) if node in rec.world else {}
            for node in orbits},
        "decisions": len(rec.decisions),
    }


def _count_by_source(rows):
    out = {}
    for row in rows:
        s = out.setdefault(row.get("source") or "unknown",
                           {"samples": 0, "first_tick": row["tick"], "last_tick": row["tick"]})
        s["samples"] += 1
        s["last_tick"] = row["tick"]
    return out


def _decision_index(rec, result):
    """Every decision of the log with the rules that looked at it."""
    seen = {}

    def mark(decision, rule):
        seen.setdefault(decision["id"], []).append(rule)

    for entry in result["launch_gate"]:
        mark(entry["decision"], "launch gate")
        mark(entry["decision"], "trial")
    for entry in result["borrowing"]:
        mark(entry["decision"], "borrowing")
    for entry in result["irreversible"]:
        mark(entry["decision"], "irreversible step")
    for batch in result["reservation"]:
        for row in batch["rows"]:
            mark(row, "reservation")
    return [dict(_decision_view(d), evaluated_by=seen.get(d["id"], []))
            for d in rec.decisions]


def _recorded_net_value(rec):
    """Recorded net value just before the first credit draw and at the last
    sample: a measured cross-check on the size of the estimate."""
    draws = [d["tick"] for d in rec.decisions if d["kind"] == "borrow"]
    before = rec.timeline.before(draws[0], "nev") if draws else None
    last = rec.timeline.before(rec.params.match_end_tick + 1, "nev")
    if before is None or last is None:
        return None
    return {"before_first_draw": {"tick": before["tick"], "nev_usd": _money(_num(before["nev"]))},
            "last_sample": {"tick": last["tick"], "nev_usd": _money(_num(last["nev"]))},
            "change_usd": _money(_num(last["nev"]) - _num(before["nev"]))}


def _median_steps(rec):
    by_source = {}
    rows = rec.timeline.rows
    for a, b in zip(rows, rows[1:]):
        if a.get("source") == b.get("source"):
            by_source.setdefault(a.get("source") or "unknown", []).append(b["tick"] - a["tick"])
    out = {}
    for source, steps in by_source.items():
        steps.sort()
        out[source] = steps[len(steps) // 2]
    return out


def _units_view(rec):
    out = []
    for label, u in sorted(rec.units.items(), key=lambda kv: kv[1]["deploy_pos"]):
        rate = rec.realised_rate(label)
        out.append({
            "label": label, "node": u["node"], "deploy_tick": u["deploy_tick"],
            "end_tick": u["end_tick"], "end_kind": u["end_kind"],
            "end_source": u["end_source"],
            "death_tick": u["death_tick"], "death_source": u["death_source"],
            "runaway_tick": u["runaway_tick"],
            "runaway_source": u["runaway_source"],
            "earning": u["earning"],
            "revenue_apportioned_usd": (_money(rec.unit_revenue[label])
                                        if rec.revenue_known and u["earning"] else None),
            "earning_ticks": rec.unit_earning_ticks[label] if u["earning"] else None,
            "realised_rev_per_tick": None if rate is None else round(rate, 2),
            "mission_spend_usd": _money(rec.mission_cost_until(
                label, rec.params.match_end_tick)),
        })
    return out


def run_replay(params=None, data=None, rules=None):
    """Evaluate every rule over the recording. Pass `data` and `rules` to use
    stand-ins; by default the real modules are imported."""
    params = params or Params()
    data = data if data is not None else load_data()
    rules = rules if rules is not None else load_rules()
    limits = dict(rules.limits())
    if limits.get("engine") == "unavailable":
        raise RuleEngineError(
            "the rules engine is unavailable (%s); every decision would fail "
            "closed, so nothing is replayed" % limits.get("engine_error", "no detail"))
    decider = Decider(rules)
    rec = Recording(data, params)

    launches = evaluate_launches(rec, decider, limits)
    borrowing = evaluate_borrowing(rec, decider, limits)
    irreversible = evaluate_irreversible(rec, decider)

    # Sensitivity: the same launch gate with the repair flag flipped at every
    # orbit that has a window.
    flipped = evaluate_launches(
        rec, decider, limits,
        repair_override={node: False for node in params.repair_on_site})
    changes = []
    for base, alt in zip(launches, flipped):
        for name in ("at_time", "nearest"):
            b, a = base["verdicts"][name], alt["verdicts"][name]
            if base["inputs"]["repair_on_site"] and b["allow"] != a["allow"]:
                changes.append({"decision": base["decision"], "basis": name,
                                "world": b["world"],
                                "with_repair": b["action"], "without_repair": a["action"],
                                "reason_without_repair": a["reason"]})

    params_view = asdict(params)
    params_view["non_earning_units"] = list(params.non_earning_units)
    params_view["launch_kinds"] = list(params.launch_kinds)
    params_view["irreversible_steps"] = {str(k): v for k, v
                                         in params.irreversible_steps.items()}
    result = {
        "meta": {
            "what": "replay of the recorded match against the operating rules",
            "params": params_view,
            "limits": limits,
            "coverage": _coverage(rec),
            "revenue": {
                "known": rec.revenue_known,
                "first_tick": rec.revenue_first_tick,
                "last_tick": rec.revenue_last_tick,
                "unattributed_usd": _money(rec.unattributed_revenue),
                "apportioned_usd": _money(sum(rec.unit_revenue.values())),
            },
        },
        "units": _units_view(rec),
        "launch_gate": launches,
        "trial": summarise_trial(rec, launches, limits),
        "shelter": evaluate_shelter(rec, decider, limits),
        "retire": evaluate_retire(rec, decider),
        "borrowing": borrowing,
        "irreversible": irreversible,
        "reservation": evaluate_reservations(rec, decider),
        "counterfactual": dict(
            build_counterfactual(rec, launches, borrowing, irreversible),
            recorded_net_value=_recorded_net_value(rec)),
        "sensitivity": {
            "repair_on_site_false": changes,
            "repair_on_site_false_counterfactual": (
                build_counterfactual(rec, flipped, borrowing, irreversible)
                if changes else None),
        },
        "assumptions": list(ASSUMPTIONS),
        "limits": list(LIMITS),
    }
    result["meta"]["rule_evaluations"] = decider.calls
    result["decisions"] = _decision_index(rec, result)
    return result
