"""Write the replay result as report.json and report.md.

    from replay import engine, report
    report.write_reports(engine.run_replay(), "replay/out")
"""

from __future__ import annotations

import json
from pathlib import Path


def usd(value):
    if value is None:
        return "unknown"
    return ("-$" if value < 0 else "$") + format(abs(int(round(value))), ",")


def _pct(permille):
    return "unknown" if permille is None else "%g %%" % (permille / 10)


def _tonnes(kg):
    return "unknown" if kg is None else "%g t" % (kg / 1000)


def _age(age_ticks):
    if age_ticks is None:
        return ""
    if age_ticks >= 0:
        return "%d ticks old" % age_ticks
    return "%d ticks later" % -age_ticks


def _sample(world):
    if not world:
        return "no debris sample"
    return "debris %s, risk %s, sample of tick %d (%s)" % (
        _tonnes(world["debris_kg"]), _pct(world["risk_permille"]),
        world["sample_tick"], _age(world["age_ticks"]))


def _verdict(v):
    if not v or not v.get("evaluated"):
        return (v or {}).get("reason") or "unknown"
    return "**%s** (%s)" % (v["action"], v["reason"])


def _cell(text):
    return str(text).replace("|", "/").replace("\n", " ")


def _row(*cells):
    return "| " + " | ".join(_cell(c) for c in cells) + " |"


def _ticks(values):
    return ", ".join(str(v) for v in values) if values else "none"


# ---------------------------------------------------------------- findings

def _launch_rows(result):
    stops = {}      # mission -> earliest stop across the scenarios
    for scenario in result["counterfactual"]["scenarios"]:
        for m in scenario["missions_denied"]:
            if m["mission"] not in stops or m["denied_at_tick"] < stops[m["mission"]]["denied_at_tick"]:
                stops[m["mission"]] = m
    rows, quiet = [], []
    for entry in result["launch_gate"]:
        d, inp, v = entry["decision"], entry["inputs"], entry["verdicts"]
        at, near = v["at_time"], v["nearest"]
        if all(x["evaluated"] and x["allow"] for x in (at, near)):
            quiet.append(d["tick"])
            continue
        happened = (
            "%s %s, aimed at %s; cash after %s; %d unit(s) there; repair on "
            "site: %s; trial passed: %s" % (
                d["kind"], d["item"], entry["orbit"], usd(inp["cash_after"]),
                inp["units_in_orbit"], "yes" if inp["repair_on_site"] else "no",
                "yes" if inp["trial_passed"] else "no"))
        says = "at the time [%s]: %s" % (_sample(at["world"]), _verdict(at))
        same = (at["world"] and near["world"]
                and at["world"]["sample_tick"] == near["world"]["sample_tick"])
        if not same:
            says += "; nearest sample [%s]: %s" % (_sample(near["world"]), _verdict(near))
        stop = stops.get(d.get("mission"))
        if stop and stop["denied_decision_id"] == d["id"]:
            effect = ("stops mission %s: spend avoided %s, already spent %s, "
                      "revenue forgone %s" % (
                          stop["mission"], usd(stop["spend_avoided_usd"]),
                          usd(stop["spend_already_made_usd"]),
                          usd(stop["revenue_forgone_usd"])))
        elif stop:
            effect = "mission %s is already stopped at tick %d by %s" % (
                stop["mission"], stop["denied_at_tick"], stop["denied_by"])
        else:
            effect = "none counted"
        rows.append(_row("Launch gate", d["tick"], happened, says, effect))
    if quiet:
        used = {"at_time": {}, "nearest": {}}
        for entry in result["launch_gate"]:
            if entry["decision"]["tick"] not in quiet:
                continue
            for basis in used:
                world = entry["verdicts"][basis]["world"]
                used[basis].setdefault(world["sample_tick"], []).append(world["age_ticks"])

        def spans(samples):
            return ", ".join(
                "tick %d (%s)" % (tick, _age(ages[0]) if min(ages) == max(ages) else
                                  "%d to %s" % (min(abs(a) for a in ages), _age(max(ages, key=abs))))
                for tick, ages in sorted(samples.items()))

        rows.append(_row("Launch gate", _ticks(quiet),
                         "%d other build, launch and deploy decisions" % len(quiet),
                         "**allow** on both debris bases; samples used at the time: %s; "
                         "nearest: %s" % (spans(used["at_time"]), spans(used["nearest"])),
                         "none"))
    return rows


def _trial_rows(result):
    trial = result["trial"]
    firsts = "; ".join(
        "%s: first unit %s at tick %s, trial over at tick %s (health then %s)" % (
            orbit, info["first_unit"], info["first_unit_tick"], info["trial_end_tick"],
            "unknown" if info.get("first_unit_health_at_trial_end") is None
            else "%g %%" % (info["first_unit_health_at_trial_end"] * 100))
        for orbit, info in trial["orbits"].items())
    early = trial["before_trial_complete"]
    after = [r for r in trial["launches"] if r["status"] == "after trial"]
    if early:
        says = "%d decision(s) came before the %d-tick trial was complete: %s" % (
            len(early), trial["trial_ticks"],
            "; ".join("tick %d %s (%d ticks observed)" % (
                r["decision"]["tick"], r["decision"]["item"],
                r["first_unit_observed_ticks"]) for r in early))
    else:
        says = "no decision came before the %d-tick trial was complete" % trial["trial_ticks"]
    if after:
        tight = min(after, key=lambda r: r["first_unit_observed_ticks"])
        says += "; narrowest margin: tick %d %s, %d ticks after the first unit" % (
            tight["decision"]["tick"], tight["decision"]["item"],
            tight["first_unit_observed_ticks"])
    return [_row("Trial", _ticks([r["decision"]["tick"] for r in early]) if early else "-",
                 firsts, says,
                 "none of its own; a failed trial enters through the launch gate")]


def _shelter_rows(result):
    rows = []
    for s in result["shelter"]:
        happened = "%s at %s: dead at tick %s (%s)" % (
            s["label"], s["node"], s["death_tick"], s["death_source"])
        if s.get("removed_tick") and s["removed_tick"] != s["death_tick"]:
            happened += ", %s at tick %s" % (s["removed_kind"], s["removed_tick"])
        pack = s["pack"]
        if not pack:
            rows.append(_row("Shelter", "-", happened, s["note"], "unknown"))
            continue
        says = "**pack** (%s) at health %g %%, debris known %s (sample of tick %d, %s)" % (
            pack["reason"], pack["health_permille"] / 10, _tonnes(pack["debris_kg"]),
            pack["debris_sample_tick"], _age(pack["debris_sample_age_ticks"]))
        seen = s.get("debris_trigger_first_seen")
        if pack["driver"] == "health":
            says += "; driven by health, not by a debris sample"
        elif seen:
            prev = seen["previous_debris_sample_tick"]
            gap = ("previous sample tick %d, nothing known in between" % prev
                   if prev is not None else "no earlier sample")
            if seen["tick"] < pack["tick"]:
                says += ". The trigger first shows in the sample of tick %d (%s; %s); the rule then said %s (%s) at health %g %%" % (
                    seen["debris_sample_tick"], _tonnes(seen["debris_kg"]), gap,
                    seen["answer_then"], seen["reason_then"], seen["health_permille"] / 10)
            else:
                says += ". The trigger first shows in that sample (%s), so this is the latest tick the rule could have fired, not the earliest" % gap
        later = len(s["events"]) - 1
        if later:
            says += "; %d further pack/deploy change(s) follow" % later
        effect = "%s ticks (%s min) before death; revenue forgone while packed %s; value of the station kept: unknown" % (
            pack["lead_ticks_before_death"], pack["lead_minutes_before_death"],
            usd(s["revenue_forgone_while_packed_usd"]))
        rows.append(_row("Shelter", pack["tick"], happened, says, effect))
    return rows


def _retire_rows(result):
    retire = result["retire"]
    if not retire["evaluated"]:
        return [_row("Retire", "-", "all stations", "not evaluated: " + retire["note"],
                     "unknown")]
    rows = []
    for s in retire["stations"]:
        if s["shattered"]:
            happened = "%s: runaway at tick %s (%s), shattered at tick %s" % (
                s["label"], s["runaway_tick"], s["runaway_source"], s["shatter_tick"])
        else:
            happened = "%s: %s at tick %s, no runaway" % (
                s["label"], s["removed_kind"] or "last seen", s["death_tick"])
        hits = {name: hit for name, hit in s["cases"].items() if hit}
        if not hits:
            rows.append(_row("Retire", "-", happened,
                             s["note"] or "**hold** at every sample before the station's end",
                             "none"))
            continue

        def says(hit):
            return "at tick %d (%s), health %g %%, %d K" % (
                hit["tick"], hit["reason"], hit["health_permille"] / 10, hit["temp_k"])

        def effect(hit):
            return "%s ticks before runaway; debris not added %g t; revenue forgone after %s" % (
                "unknown" if hit["ticks_before_runaway"] is None else hit["ticks_before_runaway"],
                hit["debris_not_added_t"], usd(hit["revenue_forgone_after_usd"]))

        can, cannot = hits.get("can_pack"), hits.get("cannot_pack")
        if can and cannot and can["tick"] == cannot["tick"]:
            if can["action"] == cannot["action"]:
                text = "**%s** %s, whether or not it can be packed" % (can["action"], says(can))
            else:
                text = "**%s** (**%s** if it cannot be packed) %s" % (
                    can["action"], cannot["action"], says(can))
            rows.append(_row("Retire", can["tick"], happened, text, effect(can)))
            continue
        for name, hit in hits.items():
            label = "if it can be packed" if name == "can_pack" else "if it cannot be packed"
            rows.append(_row("Retire", hit["tick"], happened,
                             "%s: **%s** %s" % (label, hit["action"], says(hit)),
                             effect(hit)))
    summaries = retire["summary"]
    if len(summaries) == 2 and all(
            summaries[0][k] == summaries[1][k] for k in summaries[0] if k != "case"):
        summaries = [dict(summaries[0], case="either case")]
    for summary in summaries:
        rows.append(_row(
            "Retire", "all", "total, %s" % summary["case"].replace("_", " "),
            "%d station(s) retired, %d before runaway" % (
                summary["stations_retired"], summary["stations_retired_before_runaway"]),
            "debris not added %g t (%g t per shattered station, measured from the "
            "collision events, not modelled); revenue forgone %s" % (
                summary["debris_not_added_t"], retire["debris_per_shattered_station_t"],
                usd(summary["revenue_forgone_after_usd"]))))
    return rows


def _borrow_rows(result, rate, end_tick):
    rows = []
    for b in result["borrowing"]:
        d, inp = b["decision"], b["inputs"]
        happened = "drew %s (fee %s) for mission %s; debt before %s; mission cost so far %s; %d ticks left" % (
            usd(inp["amount"]), usd(inp["fee"]), inp["mission"], usd(inp["debt_before"]),
            usd(inp["mission_cost"]), inp["ticks_left"])
        at = inp["revenue_at_time"]
        if at:
            basis = "payback at the time %s ticks (%s usd per station per tick, measured at tick %d, %d ticks old, %s%s)" % (
                b["payback_ticks"]["at_time"], at["rev_per_station_per_tick"],
                at["sample_tick"], at["age_ticks"], ", ".join(at["orbits"]),
                "; stale: those stations were gone by the draw" if at["stations_since_lost"] else "")
        else:
            basis = "payback at the time unknown (no revenue measured before the draw)"
        basis += "; realised %s ticks (%s usd per tick)" % (
            "unknown" if b["payback_ticks"]["realised"] is None else b["payback_ticks"]["realised"],
            "unknown" if inp["realised_rev_per_station_per_tick"] is None
            else inp["realised_rev_per_station_per_tick"])
        verdicts = _borrow_verdicts(b["verdicts"])
        interest = inp["amount"] * rate * (end_tick - d["tick"])
        effect = "if not drawn: fee %s and interest to match end %s avoided" % (
            usd(inp["fee"]), usd(interest))
        rows.append(_row("Borrowing", d["tick"], happened, basis + ". " + verdicts, effect))
    return rows


def _borrow_verdicts(verdicts):
    """Collapse the basis x approval grid where the answers agree."""
    parts = []
    for approval, label in (("not_approved", "without a person's approval"),
                            ("approved", "with a person's approval")):
        pair = {basis: verdicts.get("%s/%s" % (basis, approval))
                for basis in ("at_time", "realised")}
        pair = {k: v for k, v in pair.items() if v is not None}
        if not pair:
            continue
        texts = {k: _verdict(v) for k, v in pair.items()}
        if len(set(texts.values())) == 1:
            parts.append("%s: %s" % (label, next(iter(texts.values()))))
        else:
            parts.append("%s: %s" % (label, ", ".join(
                "%s on the %s payback" % (text, "at-the-time" if k == "at_time" else "realised")
                for k, text in texts.items())))
    return "; ".join(parts)


def _irreversible_rows(result):
    rows, quiet = [], []
    for x in result["irreversible"]:
        d = x["decision"]
        if x["verdict"]["allow"]:
            quiet.append(d["tick"])
            continue
        happened = "scrap of %s; %s" % (d["item"], d["note"])
        says = "%s; depends on an earlier step: %s, verified: %s" % (
            _verdict(dict(x["verdict"], evaluated=True)),
            "yes" if x["inputs"]["depends_on_step"] else "no",
            "yes" if x["inputs"]["dependency_verified"] else "no")
        f = x["follow_on"]
        effect = "no follow-on cost recorded"
        if f:
            effect = "follow-on in the log (%s): spend %s, credit %s, fee %s, interest to match end %s" % (
                f["attribution"].split(";")[0], usd(f["spend_usd"]),
                usd(f["credit_drawn_usd"]), usd(f["fee_usd"]),
                usd(f["interest_to_match_end_usd"]))
        rows.append(_row("Irreversible step", d["tick"], happened, says, effect))
    if quiet:
        rows.append(_row("Irreversible step", _ticks(quiet),
                         "%d other scrap decision(s), no dependency recorded" % len(quiet),
                         "**allow**", "none"))
    return rows


def _reserve_rows(result):
    rows, quiet = [], []
    for x in result["reservation"]:
        v = x["verdict"]
        if v["evaluated"] and v["allow"] and not x["ran_out_mid_batch"]:
            quiet.append("-".join(str(t) for t in (x["ticks"][0], x["ticks"][-1]))
                         if len(x["ticks"]) > 1 else str(x["ticks"][0]))
            continue
        happened = "batch of %d row(s), cost %s; cash before %s (tick %s) plus first draw %s" % (
            len(x["rows"]), usd(x["cost_usd"]), usd(x["cash_before_usd"]),
            x["cash_before_sample_tick"], usd(x["first_tick_draw_proceeds_usd"]))
        if x["ran_out_mid_batch"]:
            happened += "; cash ran out mid-batch: " + "; ".join(
                "second draw of %s at tick %d (fee %s)" % (usd(l["gross"]), l["tick"], usd(l["fee"]))
                for l in x["later_draws"])
        effect = "no saving claimed"
        if x["ran_out_mid_batch"]:
            effect = "batch took %d ticks to complete; no saving claimed (same fee rate on one larger draw)" % x["ticks_to_complete"]
        rows.append(_row("Reservation", _ticks(x["ticks"]), happened, _verdict(v), effect))
    if quiet:
        rows.append(_row("Reservation", ", ".join(quiet),
                         "%d other spending batch(es)" % len(quiet),
                         "**allow**: funded in full at the start", "none"))
    return rows


def _distinct(scenarios):
    """Scenarios with the same stops and totals, grouped: a list of lists."""
    groups = {}
    for sc in scenarios:
        key = json.dumps([[(m["mission"], m["denied_at_tick"]) for m in sc["missions_denied"]],
                          sc["avoided_decision_ids"]])
        groups.setdefault(key, []).append(sc)
    return list(groups.values())


def _scenario_row(group, total):
    sc = group[0]
    name = ("all %d scenarios" % total if len(group) == total and total > 1
            else " / ".join(g["name"] for g in group))
    stopped = []
    for i, m in enumerate(sc["missions_denied"]):
        by = []
        for g in group:
            rule = g["missions_denied"][i]["denied_by"]
            if rule not in by:
                by.append(rule)
        stopped.append("%s at tick %d by %s" % (m["mission"], m["denied_at_tick"], " or ".join(by)))
    stopped = "; ".join(stopped) or "none"
    extra = [f for f in sc["irreversible_follow_on"] if f["rows_added"]]
    if extra:
        stopped += "; plus the follow-on rows of the tick-%s step" % ", ".join(
            str(f["tick"]) for f in extra)
    return _row(name, stopped, usd(sc["spend_avoided_usd"]), usd(sc["fees_avoided_usd"]),
                "%s to %s" % (usd(sc["interest_avoided_low_usd"]), usd(sc["interest_avoided_high_usd"])),
                usd(sc["revenue_forgone_usd"]),
                "%s to %s" % (usd(sc["net_low_usd"]), usd(sc["net_high_usd"])))


# ------------------------------------------------------------------ report

def render_markdown(result):
    meta = result["meta"]
    cov = meta["coverage"]
    tl = cov["timeline"]
    params = meta["params"]
    lim = meta["limits"]
    out = []
    add = out.append

    add("# Match replay against the operating rules")
    add("")
    add("The recorded match is walked decision by decision. At each one the "
        "operating rules are asked what they would have said with the data "
        "available at that tick, and the answer is costed against what was "
        "recorded. Money figures are estimates under the assumptions listed "
        "at the end; anything the inputs cannot support is reported as "
        "unknown.")
    add("")
    add("## What was replayed")
    add("")
    add("- Decisions: %d rows of the operator's decision log (`replay/inputs/decisions.csv`)." % cov["decisions"])
    for name, s in tl["sources"].items():
        add("- Timeline, source `%s`: %d rows, ticks %d to %d, median step %s tick(s)." % (
            name, s["rows"], s["first_tick"], s["last_tick"],
            tl["median_step_by_source"].get(name, "unknown")))
    add("- Timeline gaps: %s. No data for the last %s ticks before the match end at tick %d." % (
        "; ".join("%d ticks missing between %d and %d" % (g["ticks_missing"], g["after_tick"], g["before_tick"])
                  for g in tl["largest_gaps"]) or "none",
        tl["ticks_without_data_to_match_end"], params["match_end_tick"]))
    add("- Debt is recorded only to tick %s; after that it is rebuilt from the decision log (principal only)." % tl["debt_recorded_until_tick"])
    add("- Station health and temperature: %d stations, %d samples (per tick in the first phase, about every 12 ticks in the second)." % (
        len(cov["stations"]), sum(s["samples"] for s in cov["stations"].values())))
    for node, ticks in cov["debris_samples"].items():
        by_source = "; ".join(
            "%d from `%s`, ticks %d to %d" % (v["samples"], name, v["first_tick"], v["last_tick"])
            for name, v in cov["debris_sample_sources"].get(node, {}).items())
        add("- Debris and risk samples for `%s`: %d (%s). Ticks: %s." % (
            node, len(ticks), by_source,
            _ticks(ticks[:10]) + (" ... %d" % ticks[-1] if len(ticks) > 10 else "")))
    add("- Revenue: cumulative revenue from tick %s to %s; %s apportioned to stations, %s not attributable to any live station." % (
        meta["revenue"]["first_tick"], meta["revenue"]["last_tick"],
        usd(meta["revenue"]["apportioned_usd"]), usd(meta["revenue"]["unattributed_usd"])))
    add("- Rule limits in force: " + ", ".join(
        "%s %s" % (k, v) for k, v in lim.items() if isinstance(v, int)) + ".")
    add("- Parameters that are not measurements: repair capability on site %s; credit approval by a person %s; station can be packed again %s." % (
        "; ".join("%s ticks %s" % (node, ", ".join("%d to %d" % (lo, hi - 1) for lo, hi in spans))
                  for node, spans in params["repair_on_site"].items()),
        "evaluated both ways" if params["human_approved"] is None else params["human_approved"],
        "evaluated both ways" if params["can_pack"] is None else params["can_pack"]))
    add("- %d rule evaluations (identical inputs evaluated once)." % meta["rule_evaluations"])
    add("")
    add("## Findings")
    add("")
    add("| Rule | Tick | What happened | What the rule says | Estimated effect |")
    add("|---|---|---|---|---|")
    rows = (_launch_rows(result) + _trial_rows(result) + _shelter_rows(result)
            + _retire_rows(result)
            + _borrow_rows(result, params["interest_per_tick"], params["match_end_tick"])
            + _irreversible_rows(result) + _reserve_rows(result))
    out.extend(rows)
    add("")
    flips = result["sensitivity"]["repair_on_site_false"]
    if flips:
        add("Repair capability on site is a parameter. With it set to false, %d launch-gate answer(s) change: %s." % (
            len(flips), "; ".join("tick %d %s (%s basis, %s) %s -> %s" % (
                f["decision"]["tick"], f["decision"]["item"], f["basis"].replace("_", " "),
                _sample(f["world"]), f["with_repair"], f["without_repair"]) for f in flips)))
    else:
        add("Repair capability on site is a parameter. Setting it to false changes no launch-gate answer in this recording.")
    add("")
    add("## Counterfactual estimate")
    add("")
    cf = result["counterfactual"]
    add("Estimate, not a re-simulation. %s." % cf["definition"].capitalize())
    add("")
    add("| Scenario | Missions stopped | Spend avoided | Fees avoided | Interest avoided (low to high) | Revenue forgone | Net (low to high) |")
    add("|---|---|---|---|---|---|---|")
    for group in _distinct(cf["scenarios"]):
        add(_scenario_row(group, len(cf["scenarios"])))
    add("")
    add("The scenarios are: debris and revenue as known at the time, or the "
        "nearest debris sample and realised revenue; each with credit draws "
        "approved by a person or not. Across them the net estimate runs from %s to %s. Shelter and "
        "retire findings are not in these totals: their cost (revenue forgone) "
        "is measured, their benefit (a station kept, debris not added) has no "
        "price in the inputs." % (usd(cf["net_low_usd"]), usd(cf["net_high_usd"])))
    nev = cf.get("recorded_net_value")
    if nev:
        add("")
        add("Measured cross-check: recorded net value was %s at tick %d, just "
            "before the first credit draw, and %s at the last sample (tick "
            "%d), a change of %s." % (
                usd(nev["before_first_draw"]["nev_usd"]), nev["before_first_draw"]["tick"],
                usd(nev["last_sample"]["nev_usd"]), nev["last_sample"]["tick"],
                usd(nev["change_usd"])))
    alt = result["sensitivity"].get("repair_on_site_false_counterfactual")
    if alt:
        add("")
        add("With repair capability on site set to false the same estimate becomes:")
        add("")
        add("| Scenario | Missions stopped | Spend avoided | Fees avoided | Interest avoided (low to high) | Revenue forgone | Net (low to high) |")
        add("|---|---|---|---|---|---|---|")
        for group in _distinct(alt["scenarios"]):
            add(_scenario_row(group, len(alt["scenarios"])))
    add("")
    add("## Assumptions")
    add("")
    out.extend("- " + a for a in result["assumptions"])
    add("")
    add("## Limits")
    add("")
    out.extend("- " + a for a in result["limits"])
    add("")
    return "\n".join(out)


def write_reports(result, out_dir):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "report.json"
    md_path = out_dir / "report.md"
    json_path.write_text(json.dumps(result, indent=2) + "\n")
    md_path.write_text(render_markdown(result))
    return json_path, md_path
