# Operating gates of the space-company agent: pure decisions, no IO.
#
# The host gathers facts, calls one function here, and does what the answer
# says. Each function is a thin outer def that turns numbers into yes/no facts
# and an inner `*_pick` def that decides on those facts alone. LAWS.bend states
# what must hold; PROOF.bend proves it for every input.
#
# Units: money in whole dollars, health and risk in permille (0..1000), debris
# in kilograms, temperature in kelvin, time in ticks. Every number is a Nat, so
# sums and products are exact: nothing wraps around.
import Base

# Why a request was refused.
type Reason is Data:
  CashFloor{}             # cash after the spend would be under the floor
  Debris{}                # orbit over the debris or risk gate, no repair on site
  Trial{}                 # orbit already has a unit and its trial has not passed
  NotApproved{}           # no person approved the loan
  DebtCap{}               # the loan would take debt past the cap
  Payback{}               # payback does not fit in the time left
  UnverifiedDependency{}  # the step it depends on has no confirmed receipt
  Insufficient{}          # the reservation would take cash under the floor
  UnknownLight{}          # nobody read the sunlight at the site
  NoLight{}               # it is dark there
  Dusk{}                  # too little light is left to charge for the night
  NoPower{}               # the battery cannot carry the machine through the night
  UnknownCharge{}         # nobody read the batteries of the site
  Uncharged{}             # the site would not enter the night with enough charge for every machine
  NoEvidence{}            # a mission without a single checked assumption
  Guessed{}               # an assumption nobody measured and no person accepted
  Rosier{}                # the plan assumes something better than what was measured
  Units{}                 # every approved ship or tanker has flown
  Budget{}                # the flight would pass the approved amount

type Decision is Data:
  Allow{}
  Deny{reason: Reason}

# A cash balance. No rule needs to know how far below zero a balance is: an
# overdrawn balance is under every level.
type Balance is Data:
  Funds{dollars: Nat}   # zero or more
  Overdrawn{}           # below zero

# What made the shelter rule pack.
type Trigger is Data:
  Level{}   # debris at or above the pack level
  Jump{}    # debris rose by the jump amount or more since the last reading

# Why the shelter rule does nothing.
type HoldReason is Data:
  NoThreat{}    # deployed, and neither pack trigger is met
  HealthLow{}   # a pack trigger is met but health is under 50%: the server refuses to pack
  NotClear{}    # packed, and debris is still at or above the clear level
  ClearWait{}   # packed, debris is clear, but not for long enough yet

type Shelter is Data:
  Pack{trigger: Trigger}
  Deploy{}
  Hold{why: HoldReason}

# Why the retire rule scraps.
type Cause is Data:
  Hot{}    # at or above the retire temperature
  Worn{}   # under the retire health

type Retire is Data:
  Stow{}                # pack the unit: it is hot, can pack, and is healthy enough to
  Scrap{cause: Cause}
  Keep{}                # leave it running

def allowed(d: Decision) -> Bool:
  match d:
    case Allow{}:
      True{}
    case Deny{reason}:
      False{}

def below(balance: Balance, level: Nat) -> Bool:
  match balance:
    case Funds{dollars}:
      Nat.is_lt(dollars, level)
    case Overdrawn{}:
      True{}

# ---------------------------------------------------------------------------
# 1. Launch gate
# ---------------------------------------------------------------------------

# The orbit is over the debris gate or the risk gate, and the site cannot repair.
def launch_blocked(debris_kg: Nat, debris_gate_kg: Nat, risk_permille: Nat, risk_gate_permille: Nat, repair_on_site: Bool) -> Bool:
  Bool.and(Bool.or(Nat.is_ge(debris_kg, debris_gate_kg), Nat.is_ge(risk_permille, risk_gate_permille)), Bool.not(repair_on_site))

# The orbit already holds a unit and that unit's trial has not passed.
def launch_untried(units_in_orbit: Nat, trial_passed: Bool) -> Bool:
  Bool.and(Nat.is_ge(units_in_orbit, 1n), Bool.not(trial_passed))

def launch_pick(below_floor: Bool, blocked: Bool, untried: Bool) -> Decision:
  match below_floor:
    case True{}:
      Deny{CashFloor{}}
    case False{}:
      match blocked:
        case True{}:
          Deny{Debris{}}
        case False{}:
          match untried:
            case True{}:
              Deny{Trial{}}
            case False{}:
              Allow{}

def launch_decision(cash_after: Balance, cash_floor: Nat, debris_kg: Nat, debris_gate_kg: Nat, risk_permille: Nat, risk_gate_permille: Nat, repair_on_site: Bool, units_in_orbit: Nat, trial_passed: Bool) -> Decision:
  launch_pick(
    below(cash_after, cash_floor),
    launch_blocked(debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site),
    launch_untried(units_in_orbit, trial_passed))

# ---------------------------------------------------------------------------
# 2. Shelter
# ---------------------------------------------------------------------------

def pack_if_able(weak: Bool, trigger: Trigger) -> Shelter:
  match weak:
    case True{}:
      Hold{HealthLow{}}
    case False{}:
      Pack{trigger}

# A deployed unit.
def pack_pick(weak: Bool, at_level: Bool, jumped: Bool) -> Shelter:
  match at_level:
    case True{}:
      pack_if_able(weak, Level{})
    case False{}:
      match jumped:
        case True{}:
          pack_if_able(weak, Jump{})
        case False{}:
          Hold{NoThreat{}}

# A packed unit.
def deploy_pick(dirty: Bool, early: Bool) -> Shelter:
  match dirty:
    case True{}:
      Hold{NotClear{}}
    case False{}:
      match early:
        case True{}:
          Hold{ClearWait{}}
        case False{}:
          Deploy{}

def shelter_pick(packed: Bool, weak: Bool, at_level: Bool, jumped: Bool, dirty: Bool, early: Bool) -> Shelter:
  match packed:
    case False{}:
      pack_pick(weak, at_level, jumped)
    case True{}:
      deploy_pick(dirty, early)

# weak     health under 50% (500 permille), below which the server refuses to pack
# at_level debris at or above the pack level
# jumped   debris rose by the jump amount or more: debris - prev >= jump,
#          written as debris >= prev + jump so that no subtraction is needed
# dirty    debris at or above the clear level
# early    debris has not been clear for the required number of ticks
def shelter_decision(health_permille: Nat, +debris_kg: Nat, debris_prev_kg: Nat, packed: Bool, clear_ticks: Nat, pack_at_kg: Nat, debris_jump_kg: Nat, clear_at_kg: Nat, clear_need_ticks: Nat) -> Shelter:
  shelter_pick(
    packed,
    Nat.is_lt(health_permille, 500n),
    Nat.is_ge(debris_kg, pack_at_kg),
    Nat.is_ge(debris_kg, Nat.add(debris_prev_kg, debris_jump_kg)),
    Nat.is_ge(debris_kg, clear_at_kg),
    Nat.is_lt(clear_ticks, clear_need_ticks))

def is_pack(s: Shelter) -> Bool:
  match s:
    case Pack{trigger}:
      True{}
    case Deploy{}:
      False{}
    case Hold{why}:
      False{}

def is_deploy(s: Shelter) -> Bool:
  match s:
    case Pack{trigger}:
      False{}
    case Deploy{}:
      True{}
    case Hold{why}:
      False{}

# ---------------------------------------------------------------------------
# 3. Borrowing
# ---------------------------------------------------------------------------

def borrow_pick(approved: Bool, over_cap: Bool, too_slow: Bool) -> Decision:
  match approved:
    case False{}:
      Deny{NotApproved{}}
    case True{}:
      match over_cap:
        case True{}:
          Deny{DebtCap{}}
        case False{}:
          match too_slow:
            case True{}:
              Deny{Payback{}}
            case False{}:
              Allow{}

# over_cap  debt + amount > debt_cap
# too_slow  payback_ticks * safety_num > ticks_left * safety_den
#           (with 2/1: payback must fit in half the time left)
def borrow_decision(amount: Nat, debt: Nat, debt_cap: Nat, payback_ticks: Nat, ticks_left: Nat, safety_num: Nat, safety_den: Nat, human_approved: Bool) -> Decision:
  borrow_pick(
    human_approved,
    Nat.is_gt(Nat.add(debt, amount), debt_cap),
    Nat.is_gt(Nat.mul(payback_ticks, safety_num), Nat.mul(ticks_left, safety_den)))

# ---------------------------------------------------------------------------
# 4. Irreversible steps (scrap, sell, launch)
# ---------------------------------------------------------------------------

def irreversible_decision(depends_on_step: Bool, dependency_verified: Bool) -> Decision:
  match depends_on_step:
    case False{}:
      Allow{}
    case True{}:
      match dependency_verified:
        case True{}:
          Allow{}
        case False{}:
          Deny{UnverifiedDependency{}}

# ---------------------------------------------------------------------------
# 5. Spend reservation
# ---------------------------------------------------------------------------

def reserve_pick(short: Bool) -> Decision:
  match short:
    case True{}:
      Deny{Insufficient{}}
    case False{}:
      Allow{}

# short  cash - reserved - cost < cash_floor, written as
#        cash < (reserved + cost) + cash_floor so that no subtraction is needed
def reserve_decision(cash: Balance, reserved: Nat, cost: Nat, cash_floor: Nat) -> Decision:
  reserve_pick(below(cash, Nat.add(Nat.add(reserved, cost), cash_floor)))

# ---------------------------------------------------------------------------
# 6. Retire
# ---------------------------------------------------------------------------

def retire_pick(hot: Bool, can_pack: Bool, weak: Bool, worn: Bool) -> Retire:
  match hot:
    case True{}:
      match can_pack:
        case True{}:
          match weak:
            case False{}:
              Stow{}
            case True{}:
              Scrap{Hot{}}
        case False{}:
          Scrap{Hot{}}
    case False{}:
      match worn:
        case True{}:
          Scrap{Worn{}}
        case False{}:
          Keep{}

# hot   at or above the retire temperature
# weak  health under 50% (500 permille): the server refuses to pack
# worn  health under the retire health
def retire_decision(+health_permille: Nat, temp_k: Nat, can_pack: Bool, retire_health_permille: Nat, retire_temp_k: Nat) -> Retire:
  retire_pick(
    Nat.is_ge(temp_k, retire_temp_k),
    can_pack,
    Nat.is_lt(health_permille, 500n),
    Nat.is_lt(health_permille, retire_health_permille))

def is_keep(r: Retire) -> Bool:
  match r:
    case Stow{}:
      False{}
    case Scrap{cause}:
      False{}
    case Keep{}:
      True{}

def is_stow(r: Retire) -> Bool:
  match r:
    case Stow{}:
      True{}
    case Scrap{cause}:
      False{}
    case Keep{}:
      False{}

# ---------------------------------------------------------------------------
# 7. Light: may a machine be unpacked or built at a surface site now?
# ---------------------------------------------------------------------------

type Light is Data:
  NoReading{}        # the site's sunlight is not known
  Dark{}
  Lit{left: Nat}     # sunlit, and dark again in so many ticks
  AlwaysLit{}        # a site without nights

def dusk_pick(late: Bool) -> Decision:
  match late:
    case True{}:
      Deny{Dusk{}}
    case False{}:
      Allow{}

def light_decision(l: Light, need_ticks: Nat) -> Decision:
  match l:
    case NoReading{}:
      Deny{UnknownLight{}}
    case Dark{}:
      Deny{NoLight{}}
    case Lit{left}:
      dusk_pick(Nat.is_lt(left, need_ticks))
    case AlwaysLit{}:
      Allow{}

# ---------------------------------------------------------------------------
# 8. Night: does the battery outlast the dark?
# ---------------------------------------------------------------------------

# The night itself, tick by tick: a machine that cannot pay its idle draw goes
# cold and is lost. True means it is still alive at dawn.
def outlasts(dark_ticks: Nat, +charge: Nat, +idle: Nat) -> Bool:
  match dark_ticks:
    case 0n:
      True{}
    case 1n+left:
      Bool.and(Nat.is_ge(charge, idle), outlasts(left, Nat.sub(charge, idle), idle))

def night_pick(enough: Bool) -> Decision:
  match enough:
    case True{}:
      Allow{}
    case False{}:
      Deny{NoPower{}}

# spare_ticks  how much longer than the longest measured night it must last
def night_decision(battery: Nat, idle: Nat, dark_ticks: Nat, spare_ticks: Nat) -> Decision:
  night_pick(Nat.is_ge(battery, Nat.mul(Nat.add(dark_ticks, spare_ticks), idle)))

# ---------------------------------------------------------------------------
# 8b. Charge: will the whole site enter the night with enough in its batteries?
# ---------------------------------------------------------------------------
# The night rule above looks at one machine that starts the night full. The
# machines of a site share one charge, and work drains it by day: this rule asks
# for the charge that was measured, for all machines, the ones to be added too.

type Charge is Data:
  NoGauge{}          # nobody read the batteries
  Stored{kwh: Nat}   # what all batteries of the site hold now

def least_pick(full: Bool, cap: Nat, kwh: Nat) -> Nat:
  match full:
    case True{}:
      cap
    case False{}:
      kwh

def least(+cap: Nat, +kwh: Nat) -> Nat:
  least_pick(Nat.is_ge(kwh, cap), cap, kwh)

# What the site holds at dusk: the charge now, and what it gains on each tick of
# rest before dark, but never more than the batteries hold.
def at_dusk(kwh: Nat, gain: Nat, rest_ticks: Nat, cap: Nat) -> Nat:
  least(cap, Nat.add(kwh, Nat.mul(rest_ticks, gain)))

def charge_pick(enough: Bool) -> Decision:
  match enough:
    case True{}:
      Allow{}
    case False{}:
      Deny{Uncharged{}}

# draw  what all machines together lose on a dark tick, those to be added included
def charge_decision(c: Charge, gain: Nat, rest_ticks: Nat, cap: Nat, draw: Nat, dark_ticks: Nat, spare_ticks: Nat) -> Decision:
  match c:
    case NoGauge{}:
      Deny{UnknownCharge{}}
    case Stored{kwh}:
      charge_pick(Nat.is_ge(at_dusk(kwh, gain, rest_ticks, cap), Nat.mul(Nat.add(dark_ticks, spare_ticks), draw)))

# ---------------------------------------------------------------------------
# 9. Evidence: may a mission leave on what its simulation assumed?
# ---------------------------------------------------------------------------

type Fact is Data:
  Measured{model: Nat, seen: Nat, low_is_safe: Bool}   # what the simulation uses, what was read
  Accepted{}                                           # not measurable yet; a person took this risk by name
  Guess{}                                              # neither

# low_is_safe: a smaller number is the cautious one (battery charge at unpacking).
# Otherwise the larger one is (damage per tick, length of the night).
def rosier(low_is_safe: Bool, model: Nat, seen: Nat) -> Bool:
  match low_is_safe:
    case True{}:
      Nat.is_gt(model, seen)
    case False{}:
      Nat.is_lt(model, seen)

def measured_pick(better: Bool) -> Decision:
  match better:
    case True{}:
      Deny{Rosier{}}
    case False{}:
      Allow{}

def check_fact(f: Fact) -> Decision:
  match f:
    case Measured{model, seen, low_is_safe}:
      measured_pick(rosier(low_is_safe, model, seen))
    case Accepted{}:
      Allow{}
    case Guess{}:
      Deny{Guessed{}}

def first_no(d: Decision, rest: Decision) -> Decision:
  match d:
    case Allow{}:
      rest
    case Deny{reason}:
      Deny{reason}

def review(facts: List<&2, Fact>) -> Decision:
  match facts:
    case Nil{}:
      Allow{}
    case Con{f, rest}:
      first_no(check_fact(f), review(rest))

def evidence_decision(facts: List<&2, Fact>) -> Decision:
  match facts:
    case Nil{}:
      Deny{NoEvidence{}}
    case Con{f, rest}:
      first_no(check_fact(f), review(rest))

def all_sound(facts: List<&2, Fact>) -> Bool:
  match facts:
    case Nil{}:
      True{}
    case Con{f, rest}:
      Bool.and(allowed(check_fact(f)), all_sound(rest))

# ---------------------------------------------------------------------------
# 10. Mission budget: may one more ship or tanker fly for this approval?
# ---------------------------------------------------------------------------

def spend_pick(used_up: Bool, over: Bool) -> Decision:
  match used_up:
    case True{}:
      Deny{Units{}}
    case False{}:
      match over:
        case True{}:
          Deny{Budget{}}
        case False{}:
          Allow{}

def spend_decision(used: Nat, granted: Nat, spent: Nat, cost: Nat, max_usd: Nat) -> Decision:
  spend_pick(Nat.is_ge(used, granted), Nat.is_lt(max_usd, Nat.add(spent, cost)))

# The whole mission: flights asked for one after the other, each booked only if allowed.
type Book is Data:
  Booked{used: Nat, spent: Nat}

def enter(d: Decision, used: Nat, spent: Nat, cost: Nat) -> Book:
  match d:
    case Allow{}:
      Booked{1n+used, Nat.add(spent, cost)}
    case Deny{reason}:
      Booked{used, spent}

def fly_one(b: Book, +cost: Nat, granted: Nat, max_usd: Nat) -> Book:
  match b:
    case Booked{+used, +spent}:
      enter(spend_decision(used, granted, spent, cost, max_usd), used, spent, cost)

def fly(costs: List<&2, Nat>, b: Book, +granted: Nat, +max_usd: Nat) -> Book:
  match costs:
    case Nil{}:
      b
    case Con{cost, rest}:
      fly(rest, fly_one(b, cost, granted, max_usd), granted, max_usd)

def spent_within(b: Book, max_usd: Nat) -> Bool:
  match b:
    case Booked{used, spent}:
      Nat.is_le(spent, max_usd)

def used_within(b: Book, granted: Nat) -> Bool:
  match b:
    case Booked{used, spent}:
      Nat.is_le(used, granted)

# ---------------------------------------------------------------------------
# The answers each rule may give, and their wire text ("<action> <reason>")
# ---------------------------------------------------------------------------

def launch_answer(d: Decision) -> Bool:
  match d:
    case Allow{}:
      True{}
    case Deny{CashFloor{}}:
      True{}
    case Deny{Debris{}}:
      True{}
    case Deny{Trial{}}:
      True{}
    case Deny{other}:
      False{}

def borrow_answer(d: Decision) -> Bool:
  match d:
    case Allow{}:
      True{}
    case Deny{NotApproved{}}:
      True{}
    case Deny{DebtCap{}}:
      True{}
    case Deny{Payback{}}:
      True{}
    case Deny{other}:
      False{}

def irreversible_answer(d: Decision) -> Bool:
  match d:
    case Allow{}:
      True{}
    case Deny{UnverifiedDependency{}}:
      True{}
    case Deny{other}:
      False{}

def reserve_answer(d: Decision) -> Bool:
  match d:
    case Allow{}:
      True{}
    case Deny{Insufficient{}}:
      True{}
    case Deny{other}:
      False{}

def reason_text(r: Reason) -> String:
  match r:
    case CashFloor{}:
      "cash_floor"
    case Debris{}:
      "debris"
    case Trial{}:
      "trial"
    case NotApproved{}:
      "not_approved"
    case DebtCap{}:
      "debt_cap"
    case Payback{}:
      "payback"
    case UnverifiedDependency{}:
      "unverified_dependency"
    case Insufficient{}:
      "insufficient"
    case UnknownLight{}:
      "unknown_light"
    case NoLight{}:
      "no_light"
    case Dusk{}:
      "dusk"
    case NoPower{}:
      "no_power"
    case UnknownCharge{}:
      "unknown_charge"
    case Uncharged{}:
      "uncharged"
    case NoEvidence{}:
      "no_evidence"
    case Guessed{}:
      "guessed"
    case Rosier{}:
      "rosier"
    case Units{}:
      "units"
    case Budget{}:
      "budget"

def decision_text(d: Decision) -> String:
  match d:
    case Allow{}:
      "allow ok"
    case Deny{reason}:
      "deny " ++ reason_text(reason)

def shelter_text(s: Shelter) -> String:
  match s:
    case Pack{Level{}}:
      "pack debris_level"
    case Pack{Jump{}}:
      "pack debris_jump"
    case Deploy{}:
      "deploy clear"
    case Hold{NoThreat{}}:
      "hold no_threat"
    case Hold{HealthLow{}}:
      "hold health_low"
    case Hold{NotClear{}}:
      "hold debris_not_clear"
    case Hold{ClearWait{}}:
      "hold clear_wait"

def retire_text(r: Retire) -> String:
  match r:
    case Stow{}:
      "pack temp_high"
    case Scrap{Hot{}}:
      "scrap temp_high"
    case Scrap{Worn{}}:
      "scrap health_low"
    case Keep{}:
      "hold within_limits"
