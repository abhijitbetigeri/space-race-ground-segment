"""Python face of rules/gates.bend.

Every answer comes from the Bend code: this module turns keyword arguments into
one text row per question, hands the rows to the compiled command-line face
(rules/cli.bend, built once into rules/build/rules_cli) and turns each printed
line back into a dict. No rule is decided here.

    launch_decision(cash_after=400_000, debris_kg=1200, risk_permille=80,
                    repair_on_site=False, units_in_orbit=0, trial_passed=False)
    -> {"allow": True, "action": "allow", "reason": "ok"}

The proofs in PROOF.bend cover the Bend functions. This wrapper's one job is to
keep that guarantee across the process boundary, so it fails closed: a value it
cannot encode, a row the Bend parser refuses, a missing or crashing binary all
give the answer that permits nothing:

    allow/deny rules   {"allow": False, "action": "deny", "reason": <code>}
    shelter, retire    {"allow": False, "action": "hold", "reason": <code>}

with reason "invalid_input" (a value of the wrong type or outside its range) or
"engine_error" (the Bend binary could not be built or run). Neither code is a
rule's own answer; a caller that sees one should stop and look, not carry on.
A call with a wrong or missing argument name raises TypeError, like any call.

Inputs are integers and real booleans: money in whole dollars, health and risk
in permille (0..1000), debris in kilograms, temperature in kelvin, time in
ticks. Only `cash_after` and `cash` may be negative. Floats are refused.
"""
from __future__ import annotations

import hashlib
import json
import operator
import os
import shutil
import subprocess
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIMITS_PATH = HERE / "limits.json"
SOURCES = (HERE / "gates.bend", HERE / "cli.bend")
BUILD_DIR = HERE / "build"
BINARY = BUILD_DIR / "rules_cli"
STAMP = BUILD_DIR / "rules_cli.sha256"

ROWS_PER_PROCESS = 400   # a row is under 150 bytes, so a call stays far below the OS argument limit
TIMEOUT_S = 30

LIMIT_KEYS = (
    "cash_floor", "debt_cap", "debris_gate_kg", "risk_gate_permille", "trial_ticks",
    "pack_at_kg", "debris_jump_kg", "clear_at_kg", "clear_ticks",
    "payback_safety_num", "payback_safety_den", "retire_health_permille", "retire_temp_k",
    "unpack_light_ticks", "build_light_ticks", "night_spare_ticks",
)

# The fields of each row, in the order rules/cli.bend reads them.
#   ("arg", name)          a required keyword argument, an integer
#   ("flag", name)         a required keyword argument, a real bool
#   ("step", name)         a required keyword argument naming a dependency (see _step)
#   ("limit", key)         a number from limits.json
#   ("word", name)         a required keyword argument, one of the words cli.bend knows
#   ("facts", name)        a required keyword argument, a list of assumptions (see _facts)
#   ("arg_or_limit", name) a keyword argument that defaults to limits.json when None
_FIELDS = {
    "launch": (
        ("arg", "cash_after"), ("arg_or_limit", "cash_floor"),
        ("arg", "debris_kg"), ("limit", "debris_gate_kg"),
        ("arg", "risk_permille"), ("limit", "risk_gate_permille"),
        ("flag", "repair_on_site"), ("arg", "units_in_orbit"), ("flag", "trial_passed"),
    ),
    "shelter": (
        ("arg", "health_permille"), ("arg", "debris_kg"), ("arg", "debris_prev_kg"),
        ("flag", "packed"), ("arg", "clear_ticks"),
        ("limit", "pack_at_kg"), ("limit", "debris_jump_kg"), ("limit", "clear_at_kg"), ("limit", "clear_ticks"),
    ),
    "borrow": (
        ("arg", "amount"), ("arg", "debt"), ("arg_or_limit", "debt_cap"),
        ("arg", "payback_ticks"), ("arg", "ticks_left"),
        ("limit", "payback_safety_num"), ("limit", "payback_safety_den"),
        ("flag", "human_approved"),
    ),
    "irreversible": (("step", "depends_on_step"), ("flag", "dependency_verified")),
    "reserve": (("arg", "cash"), ("arg", "reserved"), ("arg", "cost"), ("arg_or_limit", "cash_floor")),
    "retire": (
        ("arg", "health_permille"), ("arg", "temp_k"), ("flag", "can_pack"),
        ("limit", "retire_health_permille"), ("limit", "retire_temp_k"),
    ),
    "light": (("word", "state"), ("arg", "ticks_left"), ("arg", "need_ticks")),
    "night": (("arg", "battery_kwh"), ("arg", "idle_kwh"), ("arg", "dark_ticks"), ("arg_or_limit", "night_spare_ticks")),
    "charge": (("word", "state"), ("arg", "kwh"), ("arg", "gain_kwh"), ("arg", "rest_ticks"), ("arg", "cap_kwh"), ("arg", "draw_kwh"),
               ("arg", "dark_ticks"), ("arg_or_limit", "night_spare_ticks")),
    "evidence": (("facts", "facts"),),
    "spend": (("arg", "used"), ("arg", "granted"), ("arg", "spent"), ("arg", "cost"), ("arg", "max_usd")),
}

# Every line the Bend code can print for a rule. Anything else is not an answer.
_ANSWERS = {
    "launch": ("allow ok", "deny cash_floor", "deny debris", "deny trial"),
    "shelter": ("pack debris_level", "pack debris_jump", "deploy clear", "hold no_threat",
                "hold health_low", "hold debris_not_clear", "hold clear_wait"),
    "borrow": ("allow ok", "deny not_approved", "deny debt_cap", "deny payback"),
    "irreversible": ("allow ok", "deny unverified_dependency"),
    "reserve": ("allow ok", "deny insufficient"),
    "retire": ("pack temp_high", "scrap temp_high", "scrap health_low", "hold within_limits"),
    "light": ("allow ok", "deny unknown_light", "deny no_light", "deny dusk"),
    "night": ("allow ok", "deny no_power"),
    "charge": ("allow ok", "deny unknown_charge", "deny uncharged"),
    "evidence": ("allow ok", "deny no_evidence", "deny guessed", "deny rosier"),
    "spend": ("allow ok", "deny units", "deny budget"),
}
_GO = {"allow", "pack", "deploy", "scrap"}          # actions that permit or call for a step
_CLOSED_ACTION = {"shelter": "hold", "retire": "hold"}   # every other rule closes to "deny"

_lock = threading.Lock()
_engine_ok: Path | None = None


class EngineError(RuntimeError):
    """The Bend binary could not be built or run."""


# --------------------------------------------------------------------- limits

def _read_limits() -> dict:
    data = json.loads(LIMITS_PATH.read_text())
    out = {}
    for key in LIMIT_KEYS:
        value = data[key]
        if type(value) is not int:
            raise ValueError(f"{LIMITS_PATH.name}: {key} must be an integer, got {value!r}")
        out[key] = value
    return out


def limits() -> dict:
    """The human-approved numbers of limits.json, plus `engine`: "bend" when the
    compiled Bend code is answering, "unavailable" (with `engine_error`) when it
    cannot be built or found, in which case every decision fails closed.
    Raises if limits.json is missing, unreadable or incomplete."""
    out = _read_limits()
    try:
        _engine()
        out["engine"] = "bend"
    except EngineError as err:
        out["engine"] = "unavailable"
        out["engine_error"] = str(err)
    return out


# --------------------------------------------------------------------- engine

def _digest() -> str:
    h = hashlib.sha256()
    for src in SOURCES:
        h.update(src.name.encode() + b"\0" + src.read_bytes() + b"\0")
    return h.hexdigest()


def _find_bend() -> str | None:
    found = shutil.which("bend")
    if found:
        return found
    home = Path.home() / ".bend" / "bin" / "bend"
    return str(home) if home.is_file() else None


def _engine() -> Path:
    """Path of a binary built from the current Bend sources, building it if the
    sources changed since the last build."""
    global _engine_ok
    if _engine_ok is not None:
        return _engine_ok
    with _lock:
        if _engine_ok is not None:
            return _engine_ok
        try:
            digest = _digest()
        except OSError as err:
            raise EngineError(f"cannot read the Bend sources: {err}") from err
        fresh = BINARY.is_file() and STAMP.is_file() and STAMP.read_text().strip() == digest
        if not fresh:
            _build(digest)
        _engine_ok = BINARY
        return BINARY


def _build(digest: str) -> None:
    bend = _find_bend()
    if bend is None:
        raise EngineError("bend is not installed (looked on PATH and in ~/.bend/bin); "
                          "install: curl -fsSL https://bend-lang.com/install.sh | sh")
    BUILD_DIR.mkdir(exist_ok=True)
    tmp = BUILD_DIR / f"rules_cli_new_{os.getpid()}"
    try:
        r = subprocess.run([bend, "cli.bend", "-o", str(tmp)], cwd=HERE, capture_output=True, text=True,
                           timeout=180, env={**os.environ, "BEND_NO_TELEMETRY": "1"})
    except (OSError, subprocess.TimeoutExpired) as err:
        raise EngineError(f"bend cli.bend -o failed to run: {err}") from err
    if r.returncode != 0 or not tmp.is_file():
        tail = (r.stdout + r.stderr).strip()[-600:]
        raise EngineError(f"bend cli.bend -o exited {r.returncode}: {tail}")
    os.replace(tmp, BINARY)
    STAMP.write_text(digest + "\n")


def rebuild() -> None:
    """Forget the cached binary and build it again from the Bend sources."""
    global _engine_ok
    with _lock:
        _engine_ok = None
        STAMP.unlink(missing_ok=True)
    _engine()


def _ask(rows: list[str]) -> list[str | None]:
    """One printed line per row, or None where no answer could be had."""
    try:
        r = subprocess.run([str(_engine()), *rows], capture_output=True, text=True, timeout=TIMEOUT_S)
        lines = r.stdout.splitlines()
        if r.returncode == 0 and len(lines) == len(rows):
            return list(lines)
    except (EngineError, OSError, ValueError, subprocess.TimeoutExpired):
        pass
    if len(rows) > 1:   # one bad row must not cost the others their answers
        return [_ask([row])[0] for row in rows]
    return [None]


# ------------------------------------------------------------------- encoding

class _Unencodable(Exception):
    pass


def _number(value) -> str:
    if isinstance(value, bool):
        raise _Unencodable
    try:
        return str(operator.index(value))   # ints and integer-like types; floats, strings and None are refused
    except TypeError:
        raise _Unencodable from None


def _flag(value) -> str:
    if value is True:
        return "1"
    if value is False:
        return "0"
    raise _Unencodable


def _step(value) -> str:
    """Does the step depend on an earlier one? True/False say so directly; None
    means no dependency; a step id (a non-empty string, or an integer index)
    names one, so it means yes."""
    if value is None or value is False:
        return "0"
    if value is True:
        return "1"
    if isinstance(value, str) and value:
        return "1"
    if not isinstance(value, (str, float)):
        try:
            operator.index(value)
            return "1"
        except TypeError:
            pass
    raise _Unencodable


def _word(value) -> str:
    if isinstance(value, str) and value.isalpha():
        return value
    raise _Unencodable


def _facts(value) -> list[str]:
    """Each assumption is (kind, model, seen, low_is_safe) with kind "measured", "accepted" or "guess"."""
    if not isinstance(value, (list, tuple)):
        raise _Unencodable
    out = []
    for fact in value:
        if not isinstance(fact, (list, tuple)) or len(fact) != 4:
            raise _Unencodable
        kind, model, seen, low = fact
        out += [_word(kind), _number(model), _number(seen), _flag(low)]
    return out


def _row(kind: str, args: dict, lim: dict) -> str | None:
    """The text row for one question, or None if a value cannot be encoded."""
    fields = _FIELDS[kind]
    names = {name for how, name in fields if how != "limit"}
    optional = {name for how, name in fields if how == "arg_or_limit"}
    unknown, missing = set(args) - names, names - optional - set(args)
    if unknown or missing:
        raise TypeError(f"{kind}_decision: " + "; ".join(
            f"{label} {sorted(group)}" for label, group in (("unexpected", unknown), ("missing", missing)) if group))
    parts = [kind]
    try:
        for how, name in fields:
            if how == "limit":
                parts.append(_number(lim[name]))
            elif how == "flag":
                parts.append(_flag(args[name]))
            elif how == "step":
                parts.append(_step(args[name]))
            elif how == "word":
                parts.append(_word(args[name]))
            elif how == "facts":
                parts += _facts(args[name])
            elif how == "arg_or_limit" and args.get(name) is None:
                parts.append(_number(lim[name]))
            else:
                parts.append(_number(args[name]))
    except _Unencodable:
        return None
    return " ".join(parts)


def _closed(kind: str, reason: str) -> dict:
    return {"allow": False, "action": _CLOSED_ACTION.get(kind, "deny"), "reason": reason}


def _answer(kind: str, line: str | None) -> dict:
    if line == "invalid":
        return _closed(kind, "invalid_input")
    if line not in _ANSWERS[kind]:
        return _closed(kind, "engine_error")
    action, reason = line.split(" ")
    return {"allow": action in _GO, "action": action, "reason": reason}


# ------------------------------------------------------------------ decisions

def decide_many(kind: str, rows: list[dict]) -> list[dict]:
    """Answer many questions of one kind in a few process starts.

    `kind` is "launch", "shelter", "borrow", "irreversible", "reserve",
    "retire", "light", "night", "charge", "evidence" or "spend"; each row is a dict of that rule's keyword arguments. Returns one
    answer per row, in order, each the same dict the single-call function gives.
    """
    if kind not in _FIELDS:
        raise ValueError(f"unknown rule {kind!r}; expected one of {sorted(_FIELDS)}")
    rows = list(rows)
    try:
        lim = _read_limits()
    except (OSError, ValueError, KeyError):
        return [_closed(kind, "engine_error") for _ in rows]
    out: list[dict | None] = [None] * len(rows)
    todo: list[tuple[int, str]] = []
    for i, args in enumerate(rows):
        text = _row(kind, dict(args), lim)
        if text is None:
            out[i] = _closed(kind, "invalid_input")
        else:
            todo.append((i, text))
    for start in range(0, len(todo), ROWS_PER_PROCESS):
        part = todo[start:start + ROWS_PER_PROCESS]
        for (i, _), line in zip(part, _ask([text for _, text in part])):
            out[i] = _answer(kind, line)
    return out   # type: ignore[return-value]


def launch_decision(*, cash_after, cash_floor=None, debris_kg, risk_permille, repair_on_site, units_in_orbit,
                    trial_passed) -> dict:
    """May a unit be launched? Denials, first match wins: cash_floor, debris, trial."""
    return decide_many("launch", [dict(
        cash_after=cash_after, cash_floor=cash_floor, debris_kg=debris_kg, risk_permille=risk_permille,
        repair_on_site=repair_on_site, units_in_orbit=units_in_orbit, trial_passed=trial_passed)])[0]


def shelter_decision(*, health_permille, debris_kg, debris_prev_kg, packed, clear_ticks) -> dict:
    """pack, deploy or hold. `allow` is True for pack and deploy. Reasons: debris_level,
    debris_jump (pack); clear (deploy); no_threat, health_low, debris_not_clear, clear_wait (hold)."""
    return decide_many("shelter", [dict(
        health_permille=health_permille, debris_kg=debris_kg, debris_prev_kg=debris_prev_kg, packed=packed,
        clear_ticks=clear_ticks)])[0]


def borrow_decision(*, amount, debt, debt_cap=None, payback_ticks, ticks_left, human_approved) -> dict:
    """May the company borrow? Denials, first match wins: not_approved, debt_cap, payback."""
    return decide_many("borrow", [dict(
        amount=amount, debt=debt, debt_cap=debt_cap, payback_ticks=payback_ticks, ticks_left=ticks_left,
        human_approved=human_approved)])[0]


def irreversible_decision(*, depends_on_step, dependency_verified) -> dict:
    """May an irreversible step (scrap, sell, launch) go out? Denial: unverified_dependency."""
    return decide_many("irreversible", [dict(
        depends_on_step=depends_on_step, dependency_verified=dependency_verified)])[0]


def reserve_decision(*, cash, reserved, cost, cash_floor=None) -> dict:
    """May `cost` be set aside? Denial: insufficient."""
    return decide_many("reserve", [dict(cash=cash, reserved=reserved, cost=cost, cash_floor=cash_floor)])[0]


def retire_decision(*, health_permille, temp_k, can_pack) -> dict:
    """pack, scrap or hold. `allow` is True for pack and scrap. Reasons: temp_high (pack);
    temp_high, health_low (scrap); within_limits (hold)."""
    return decide_many("retire", [dict(health_permille=health_permille, temp_k=temp_k, can_pack=can_pack)])[0]



def light_decision(*, state, ticks_left, need_ticks) -> dict:
    """May a machine be unpacked or built at a surface site now? `state` is "unknown", "dark", "lit" or
    "always". Denials: unknown_light, no_light, dusk."""
    return decide_many("light", [dict(state=state, ticks_left=ticks_left, need_ticks=need_ticks)])[0]


def night_decision(*, battery_kwh, idle_kwh, dark_ticks, night_spare_ticks=None) -> dict:
    """Does a full battery outlast the longest night and the spare ticks? Round the battery down and the
    idle draw per tick up. Denial: no_power."""
    return decide_many("night", [dict(battery_kwh=battery_kwh, idle_kwh=idle_kwh, dark_ticks=dark_ticks,
                                      night_spare_ticks=night_spare_ticks)])[0]


def charge_decision(*, state, kwh, gain_kwh, rest_ticks, cap_kwh, draw_kwh, dark_ticks, night_spare_ticks=None) -> dict:
    """Will a site, with the machines to be added, hold enough at dusk for the longest night and the spare ticks?
    `state` is "read" or "unknown". Round charge, gain and capacity down, and draw up. Denials: unknown_charge, uncharged."""
    return decide_many("charge", [dict(state=state, kwh=kwh, gain_kwh=gain_kwh, rest_ticks=rest_ticks, cap_kwh=cap_kwh, draw_kwh=draw_kwh,
                                       dark_ticks=dark_ticks, night_spare_ticks=night_spare_ticks)])[0]


def evidence_decision(*, facts) -> dict:
    """May a mission leave on these assumptions (see _facts)? Denials: no_evidence, guessed, rosier."""
    return decide_many("evidence", [dict(facts=facts)])[0]


def spend_decision(*, used, granted, spent, cost, max_usd) -> dict:
    """May one more ship or tanker fly for an approval? Round costs up. Denials: units, budget."""
    return decide_many("spend", [dict(used=used, granted=granted, spent=spent, cost=cost, max_usd=max_usd)])[0]


if __name__ == "__main__":
    print(json.dumps(limits(), indent=2))
