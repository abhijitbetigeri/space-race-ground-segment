# Operating gates

Ten decisions the agent must get right every time, written in [Bend 2](https://github.com/bendlang/bend) so
that each rule is a law with a machine-checked proof. The host gathers facts, asks one question, and does
what the answer says.

| File | What it is |
| --- | --- |
| `gates.bend` | The decisions. Pure functions, no IO. |
| `LAWS.bend` | 71 laws: what the decisions must and must not do, for every input. |
| `PROOF.bend` | One proof per law. `bend PROOF.bend` must print `ALL PROOFS CHECK`. |
| `cli.bend` | Command-line face of `gates.bend`: one text row in, one answer line out. |
| `selfcheck.bend` | 66 sample questions asked by calling the functions directly. |
| `limits.json` | The numbers a person approves (floors, gates, caps, waits). |
| `bridge.py` | Python face. Formats rows, runs the compiled `cli.bend`, parses answers. |
| `cloud/` | Scripts that check the proofs on a cloud CPU job. |
| `PROVED` | Digest of the Bend sources that last passed the check. Written by `cloud/submit.sh`. |
| `build/` | The compiled binary. Build output, not source. |

## Units

All inputs are integers: money in whole dollars, health and risk in permille (0..1000), debris in
kilograms, temperature in kelvin, time in ticks. Flags are booleans. Inside Bend every number is a `Nat`,
so sums and products are exact and nothing wraps around. Only cash (`cash_after`, `cash`) may be negative;
a negative balance is below every floor.

## The rules and what is proved about each

Conditions are checked in the order listed; the first that matches gives the answer.

### 1. Launch gate

`launch_decision(cash_after, cash_floor, debris_kg, risk_permille, repair_on_site, units_in_orbit, trial_passed)`

1. deny `cash_floor` if `cash_after < cash_floor`
2. deny `debris` if (`debris_kg >= debris_gate_kg` or `risk_permille >= risk_gate_permille`) and not `repair_on_site`
3. deny `trial` if `units_in_orbit >= 1` and not `trial_passed`
4. allow

Proved: a launch below the cash floor is always denied with `cash_floor`. A launch into an orbit at or over
the debris gate, or at or over the risk gate, is never allowed without repair on site. A launch into an
orbit that already holds a unit is never allowed before the trial has passed. In the other direction: the
first unit into an orbit under both gates is allowed; repair on site lifts both gates; a passed trial lets
further units follow. Four laws give the exact answer for each of the four cases above, so every input has
exactly one answer, and it is `allow` or one of these three reasons.

`trial_passed` is a fact the host supplies: a new orbit gets one unit, which is watched for `trial_ticks`
before the host may report the trial as passed.

### 2. Shelter

`shelter_decision(health_permille, debris_kg, debris_prev_kg, packed, clear_ticks)` answers `pack`,
`deploy` or `hold`.

- A deployed unit packs if `health_permille >= 500` and (`debris_kg >= pack_at_kg` or
  `debris_kg - debris_prev_kg >= debris_jump_kg`). Reason `debris_level` or `debris_jump`.
- A packed unit deploys if `debris_kg < clear_at_kg` and `clear_ticks >= limits.clear_ticks`. Reason `clear`.
- Otherwise it holds, and the reason says why: `no_threat`, `health_low` (a pack trigger is met but the
  server refuses to pack under 50% health), `debris_not_clear`, `clear_wait`.

Proved: pack is never chosen under 50% health and never for a packed unit. Deploy is never chosen while
debris is at or above the clear level, never before the clear wait is over, and never for a unit that is
not packed. Eight laws give the exact answer for each of the eight cases, including that a healthy unit
does pack on either trigger and a packed unit does deploy once clear for long enough.

The jump test is computed as `debris_kg >= debris_prev_kg + debris_jump_kg`, which is the same statement
without a subtraction.

### 3. Borrowing

`borrow_decision(amount, debt, debt_cap, payback_ticks, ticks_left, human_approved)`

1. deny `not_approved` if not `human_approved`
2. deny `debt_cap` if `debt + amount > debt_cap`
3. deny `payback` if `payback_ticks * payback_safety_num > ticks_left * payback_safety_den`
4. allow

With the default 2/1, payback must fit in half the remaining time.

Proved: without approval the answer is always `deny not_approved`. A loan past the cap is never allowed,
and neither is one whose payback does not fit, approved or not. An approved loan inside both limits is
allowed. Each of the four cases has its exact answer.

### 4. Irreversible steps

`irreversible_decision(depends_on_step, dependency_verified)` for a scrap, sell or launch.

Deny `unverified_dependency` if the step depends on an earlier step whose receipt has not been confirmed;
otherwise allow.

Proved: a dependent step with an unverified dependency is denied; a step with a verified dependency, or
with none, is allowed.

A receipt can only be confirmed after its batch has been sent. A step and the step it depends on can
therefore never ride in the same batch: while they share one, the dependency is unverified. Whether a
receipt is confirmed is a host fact.

### 5. Spend reservation

`reserve_decision(cash, reserved, cost, cash_floor)`

Deny `insufficient` if `cash - reserved - cost < cash_floor`; otherwise allow. Computed as
`cash < (reserved + cost) + cash_floor`.

Proved: a reservation that would break the floor is denied, as is any reservation from a negative
balance; one that keeps the floor is allowed. Stated from the outcome side as arithmetic: whenever a
reservation is allowed, `cash - (reserved + cost) >= cash_floor`.

### 6. Retire

`retire_decision(health_permille, temp_k, can_pack)` answers `pack`, `scrap` or `hold`.

1. `pack` if `can_pack` and `health_permille >= 500` and `temp_k >= retire_temp_k` (reason `temp_high`)
2. `scrap` if `temp_k >= retire_temp_k` (reason `temp_high`) or `health_permille < retire_health_permille`
   (reason `health_low`)
3. `hold` (reason `within_limits`)

Proved: a unit at or above the retire temperature is never left on hold, and neither is a unit under the
retire health. Pack is never chosen under 50% health or for a unit that cannot pack. Five laws give the
exact answer for each case, including that a unit inside both limits is left running.

### 7. Light

`light_decision(state, ticks_left, need_ticks)` for unpacking or building at a surface site. `state` is
`unknown`, `dark`, `lit` or `always`; `ticks_left` counts only when `lit`.

1. deny `unknown_light` if nobody read the sunlight
2. deny `no_light` if it is dark
3. deny `dusk` if `ticks_left < need_ticks`
4. allow

Proved: an unknown reading, darkness, and too little light ahead are always denied. Enough light ahead, or
a site without nights, is allowed.

### 8. Night

`night_decision(battery_kwh, idle_kwh, dark_ticks, night_spare_ticks)`

Deny `no_power` if `battery_kwh < (dark_ticks + night_spare_ticks) * idle_kwh`; otherwise allow.

Proved against a model of the night itself, `outlasts`, which pays the idle draw tick by tick: an allowed
machine that enters the night fully charged is still powered at dawn of the longest night given, and for
the spare ticks after it. A machine with an idle draw and no battery is always denied where there is a
night. A battery that holds the whole night and the spare is allowed.

### 8b. Charge before dark

`charge_decision(state, kwh, gain_kwh, rest_ticks, cap_kwh, draw_kwh, dark_ticks, night_spare_ticks)`

The night rule looks at one machine and takes a full battery for granted. The machines of a site share one
charge, and work drains it by day, so this rule asks for the reading of the whole site before a machine is
added. What it holds at dusk is `min(cap_kwh, kwh + rest_ticks * gain_kwh)`. First match wins:

1. deny `unknown_charge` if the batteries were not read
2. deny `uncharged` if that is less than `(dark_ticks + night_spare_ticks) * draw_kwh`
3. allow

`draw_kwh` and `cap_kwh` count every machine, those to be added included. Proved: an allowed site pays the
draw of all of them on every tick of the longest night given and of the spare ticks; batteries too small
for the night are denied whatever sunlight is promised; an unread site is denied; a site that will hold
enough is allowed. Not proved, and taken from the host: the gain per tick of rest, and that the site rests.

### 9. Evidence

`evidence_decision(facts)` for a mission about to leave. Each fact is one number its simulation relies on:

- `measured`: the simulated value, the measured value, and which direction is the cautious one
- `accepted`: cannot be measured beforehand; a person took this risk by name
- `guess`: neither

Deny `no_evidence` for an empty list, `guessed` for a guess, `rosier` for a simulated value better than
its measurement; the first bad fact gives the reason. Otherwise allow.

Proved: one guess, or one rosier value, stops the mission wherever it stands in a list of any length. A
list in which every fact is cautious or accepted is allowed.

The facts live in `company/evidence.json` with their sources, and `company/evidence.py` turns them into
rows. A test compares every simulated value in the register with the simulator's own constant. Each field
the landing site publishes must be classified there too; an unclassified field, or a site that was never
read, counts as a guess.

### 10. Mission budget

`spend_decision(used, granted, spent, cost, max_usd)` before each flight of an approved mission.

1. deny `units` if `used >= granted`
2. deny `budget` if `spent + cost > max_usd`
3. allow

Proved over whole missions, not single flights: for any sequence of requested flights at any prices, the
booked total never passes the approved amount and the number of flights never passes the approved number.
A flight inside both limits is allowed.

### Every rule answers every input

Bend accepts a function only if it terminates and its matches cover every case, so each decision returns
exactly one value for every input. The exact-answer laws say which value, case by case, and for the first four
allow/deny rules a law states that the reason is one of that rule's own.

## Limits

`limits.json` holds the approved numbers. Every limit is a parameter of the Bend function and a `for` in
the laws, so the proofs hold for any values, not only these.

| Key | Default | Used by |
| --- | --- | --- |
| `cash_floor` | 150000 | launch, reserve (default when the argument is `None`) |
| `debt_cap` | 600000 | borrow (default when the argument is `None`) |
| `debris_gate_kg` | 5000 | launch |
| `risk_gate_permille` | 500 | launch |
| `trial_ticks` | 40 | the host, to decide `trial_passed` |
| `pack_at_kg` | 30000 | shelter |
| `debris_jump_kg` | 20000 | shelter |
| `clear_at_kg` | 8000 | shelter |
| `clear_ticks` | 10 | shelter |
| `payback_safety_num` / `payback_safety_den` | 2 / 1 | borrow |
| `retire_health_permille` | 250 | retire |
| `retire_temp_k` | 345 | retire |
| `unpack_light_ticks` | 10 | light, for unpacking |
| `build_light_ticks` | 18 | light, for construction |
| `night_spare_ticks` | 5 | night (default when the argument is `None`) |

The 50% health threshold for packing is not a limit: it is the server's own rule, fixed as `500n` in the
code and in the laws.

## Python bridge

```python
from rules import bridge

bridge.limits()                       # the numbers in use, plus "engine": "bend"
bridge.launch_decision(cash_after=400_000, debris_kg=1200, risk_permille=80,
                       repair_on_site=False, units_in_orbit=0, trial_passed=False)
# {"allow": True, "action": "allow", "reason": "ok"}

bridge.decide_many("shelter", rows)   # rows: list of keyword-argument dicts; answers in the same order
```

Functions: `launch_decision`, `shelter_decision`, `borrow_decision`, `irreversible_decision`,
`reserve_decision`, `retire_decision`, `light_decision`, `night_decision`, `charge_decision`,
`evidence_decision`, `spend_decision`, all keyword-only, and `decide_many(kind, rows)` with `kind` one of `launch`, `shelter`,
`borrow`, `irreversible`, `reserve`, `retire`, `light`, `night`, `charge`, `evidence`, `spend`. `cash_floor` and `debt_cap` default to
`limits.json` when `None`.

Each answer is `{"allow": bool, "action": str, "reason": str}`.

| Rule | `action` | `allow` is true for | `reason` |
| --- | --- | --- | --- |
| launch | `allow`, `deny` | `allow` | `ok`, `cash_floor`, `debris`, `trial` |
| shelter | `pack`, `deploy`, `hold` | `pack`, `deploy` | `debris_level`, `debris_jump`, `clear`, `no_threat`, `health_low`, `debris_not_clear`, `clear_wait` |
| borrow | `allow`, `deny` | `allow` | `ok`, `not_approved`, `debt_cap`, `payback` |
| irreversible | `allow`, `deny` | `allow` | `ok`, `unverified_dependency` |
| reserve | `allow`, `deny` | `allow` | `ok`, `insufficient` |
| retire | `pack`, `scrap`, `hold` | `pack`, `scrap` | `temp_high`, `health_low`, `within_limits` |
| light | `allow`, `deny` | `allow` | `ok`, `unknown_light`, `no_light`, `dusk` |
| night | `allow`, `deny` | `allow` | `ok`, `no_power` |
| charge | `allow`, `deny` | `allow` | `ok`, `unknown_charge`, `uncharged` |
| evidence | `allow`, `deny` | `allow` | `ok`, `no_evidence`, `guessed`, `rosier` |
| spend | `allow`, `deny` | `allow` | `ok`, `units`, `budget` |

`depends_on_step` may be `True`/`False`, `None` (no dependency), or a step id (a non-empty string or an
integer), which means the step has a dependency.

### How an answer is produced

`bridge.py` holds no rule. It writes each question as a text row (`launch 400000 150000 1200 5000 80 500 0
0 0`), runs `build/rules_cli` with one row per argument, and reads one line per row (`allow ok`). The
binary is `cli.bend` compiled with `bend cli.bend -o build/rules_cli` (needs `bend` and clang 14+). The
bridge builds it on first use and rebuilds it whenever `gates.bend` or `cli.bend` changes, by comparing a
hash of the sources with the one stored beside the binary.

A single call costs one process start, about 2 ms. `decide_many` sends 400 rows per process: 5000 rows
take about 50 ms.

### Failing closed

Anything that is not a clean answer becomes a refusal: `deny` for the allow/deny rules, `hold` for shelter
and retire, always with `allow: False`.

- `invalid_input`: a value of the wrong type (a float, a string, an integer where a boolean belongs) or
  outside its range. Ranges are enforced by the Bend parser in `cli.bend`: money, kilograms, kelvin and
  counts 0..10^12 (cash may also be negative), ticks 0..10^9, permille 0..1000, safety factors 1..100000.
  These bounds keep every intermediate value under the runtime's 2^48 limit for `Nat`.
- `engine_error`: the binary could not be built or run, timed out, printed something that is not one of
  the rule's answers, or `limits.json` is unreadable. `limits()` then reports `"engine": "unavailable"`.

Neither code is a rule's own answer. For shelter and retire a `hold` with one of these reasons means "no
decision was made", not "holding is safe". A misspelled or missing argument name raises `TypeError`.

## Checking the proofs

The check is `bend PROOF.bend`. It exits 0 and prints `ALL PROOFS CHECK` only if every law in `LAWS.bend`
has a proof that the checker accepts.

On a cloud CPU job (Hugging Face Jobs; needs the `hf` CLI and `hf auth login`):

```bash
rules/cloud/submit.sh                       # bend PROOF.bend, then the sample answers
BREAKS=1 rules/cloud/submit.sh              # also break each rule on purpose
VERDICT=1 rules/cloud/submit.sh             # also recheck with the Lean-proven kernel
```

The job installs Bend, unpacks the five `.bend` files, and runs `cloud/check.sh`. Expected output:

```
ALL PROOFS CHECK
--- bend PROOF.bend: exit 0; laws: 71; proofs: 71
--- bend selfcheck.bend: 66 samples
...
RESULT: PASS
```

- `BREAKS=1` applies each of the 38 edits in `cloud/breaks.json` to its own copy of `gates.bend` (a gate
  removed, a threshold moved, a rule that refuses everything) and checks that copy. Each must print
  `SOME PROOFS FAIL`, at a proof the entry names. This shows the laws can fail, on the safety side and on
  the "does something" side.
- `VERDICT=1` installs Lean 4.34.0 inside the job and runs `bend PROOF.bend --verdict`, a second check by
  a small kernel that itself has a proof in Lean.

A passing run writes the digest of `gates.bend`, `cli.bend`, `LAWS.bend` and `PROOF.bend` to `PROVED`.
`cloud/stamp.sh check` compares it with the files as they are now. Both deployment scripts run that check
first and stop if it fails, and so does a test, so changed rules cannot ship before they are proved again.

The same check on a machine with Bend installed:

```bash
cd rules && bend PROOF.bend
```

## Tests

```bash
.venv/bin/python -m pytest tests/test_rules_bridge.py -q
```

The tests are about the bridge, since the rules are proved. They cover the allow path and every reason of
every rule; compare the bridge with `selfcheck.bend`, which calls the Bend functions directly on the same
inputs (this is what catches a field sent in the wrong position); compare it with a second, test-only
statement of the rules on 3000 seeded random inputs per rule; and check that bad values, a broken limits
file, and a missing or misbehaving binary all come back as refusals.

## What the proofs cover

- Every law in `LAWS.bend` holds for every input of the stated types and for every value of the limits.
  Rules nobody wrote down are not covered. The evidence rule narrows this: an assumption that is on the
  list and unmeasured stops a mission, but one missing from the list does not.
- The proofs are about `gates.bend`. `cli.bend` (row parsing and range checks) and `bridge.py` are not
  proved; the tests above are what checks them.
- Facts the host supplies are outside the proof: whether a trial has passed, whether a receipt is
  confirmed, whether repair capability is on site, the charge a site gains while it rests before dusk, the length of
  the longest night, the entries of the evidence register, the readings themselves, and the conversion of
  readings to integers.
- The laws say what each decision is. Acting on it (sending the command, and not sending it on a refusal)
  is the caller's job.

## Changing a rule

1. State the change as a law in `LAWS.bend`, in plain words above it. Existing laws are changed only by
   the person who owns the rule, never to make a proof pass.
2. Change `gates.bend`, then `PROOF.bend`, until the check prints `ALL PROOFS CHECK`.
3. Add an entry to `cloud/breaks.json` that breaks the new rule, and run with `BREAKS=1`.
4. If the answers or fields changed, update `cli.bend`, `selfcheck.bend`, `bridge.py` and the tests.
