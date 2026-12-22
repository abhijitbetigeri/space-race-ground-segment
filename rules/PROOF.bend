# The proofs of LAWS.bend. An agent writes these, with the code.
#
# Shape of most proofs: a law fixes one or two facts about the inputs (a
# comparison is true, a flag is off). `%e : P` rewrites that fact into the
# `*_pick` call the decision unfolds to; what is left either computes ({==}) or
# is a lemma that holds for any value of the remaining yes/no facts, proved by
# listing the cases. A rewrite `%e : P` with `e : {a == b}` turns b into a, which
# is why the laws put the constant on the left.
import Base
import ./gates.bend as Gates
import ./LAWS.bend as Laws

# Sends False{} to Unit and True{} to Empty, so that an equation {False{} == True{}}
# can be turned into a value of Empty.
def only_false(b: Bool) -> Type:
  match b:
    case False{}:
      Unit
    case True{}:
      Empty

def false_is_not_true(e: {False{} == True{} : Bool}) -> Empty:
  %e : only_false(_)
  Unit{}

# The same for decisions: Allow{} is the inhabited side.
def only_allow(d: Gates.Decision) -> Type:
  match d:
    case Gates.Allow{}:
      Unit
    case Gates.Deny{reason}:
      Empty

def allow_is_not_insufficient(e: {Gates.Allow{} == Gates.Deny{Gates.Insufficient{}} : Gates.Decision}) -> Empty:
  %e : only_allow(_)
  Unit{}

# ---------------------------------------------------------------------------
# Balances
# ---------------------------------------------------------------------------

def Laws.overdrawn_is_below_every_level(level):
  {==}

def Laws.funds_are_below_a_level_when_less(dollars, level):
  {==}

# ---------------------------------------------------------------------------
# 1. Launch gate
# ---------------------------------------------------------------------------

def blocked_is_not_allowed(b: Bool, u: Bool) -> {False{} == Gates.allowed(Gates.launch_pick(b, True{}, u)) : Bool}:
  match b:
    case True{}:
      {==}
    case False{}:
      {==}

def risk_gate_is_not_allowed(b: Bool, x: Bool, u: Bool) -> {False{} == Gates.allowed(Gates.launch_pick(b, Bool.and(Bool.or(x, True{}), True{}), u)) : Bool}:
  match b x:
    case True{} True{}:
      {==}
    case True{} False{}:
      {==}
    case False{} True{}:
      {==}
    case False{} False{}:
      {==}

def untried_is_not_allowed(b: Bool, k: Bool) -> {False{} == Gates.allowed(Gates.launch_pick(b, k, True{})) : Bool}:
  match b k:
    case True{} True{}:
      {==}
    case True{} False{}:
      {==}
    case False{} True{}:
      {==}
    case False{} False{}:
      {==}

def repair_unblocks(k: Bool) -> {Gates.launch_pick(False{}, Bool.and(k, Bool.not(True{})), False{}) == Gates.Allow{} : Gates.Decision}:
  match k:
    case True{}:
      {==}
    case False{}:
      {==}

def trial_unblocks(w: Bool) -> {Gates.launch_pick(False{}, False{}, Bool.and(w, Bool.not(True{}))) == Gates.Allow{} : Gates.Decision}:
  match w:
    case True{}:
      {==}
    case False{}:
      {==}

def launch_answer_any(b: Bool, k: Bool, u: Bool) -> {True{} == Gates.launch_answer(Gates.launch_pick(b, k, u)) : Bool}:
  match b k u:
    case True{} True{} True{}:
      {==}
    case True{} True{} False{}:
      {==}
    case True{} False{} True{}:
      {==}
    case True{} False{} False{}:
      {==}
    case False{} True{} True{}:
      {==}
    case False{} True{} False{}:
      {==}
    case False{} False{} True{}:
      {==}
    case False{} False{} False{}:
      {==}

def Laws.launch_below_floor_is_denied(cash_after, cash_floor, debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site, units_in_orbit, trial_passed, e):
  %e : {Gates.launch_pick(_, Gates.launch_blocked(debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site), Gates.launch_untried(units_in_orbit, trial_passed)) == Gates.Deny{Gates.CashFloor{}} : Gates.Decision}
  {==}

def Laws.launch_over_debris_gate_without_repair_is_not_allowed(cash_after, cash_floor, debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, units_in_orbit, trial_passed, e):
  %e : {False{} == Gates.allowed(Gates.launch_pick(Gates.below(cash_after, cash_floor), Bool.and(Bool.or(_, Nat.is_ge(risk_permille, risk_gate_permille)), Bool.not(False{})), Gates.launch_untried(units_in_orbit, trial_passed))) : Bool}
  blocked_is_not_allowed(Gates.below(cash_after, cash_floor), Gates.launch_untried(units_in_orbit, trial_passed))

def Laws.launch_over_risk_gate_without_repair_is_not_allowed(cash_after, cash_floor, debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, units_in_orbit, trial_passed, e):
  %e : {False{} == Gates.allowed(Gates.launch_pick(Gates.below(cash_after, cash_floor), Bool.and(Bool.or(Nat.is_ge(debris_kg, debris_gate_kg), _), Bool.not(False{})), Gates.launch_untried(units_in_orbit, trial_passed))) : Bool}
  risk_gate_is_not_allowed(Gates.below(cash_after, cash_floor), Nat.is_ge(debris_kg, debris_gate_kg), Gates.launch_untried(units_in_orbit, trial_passed))

def Laws.launch_second_unit_before_trial_is_not_allowed(cash_after, cash_floor, debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site, units_in_orbit, e):
  %e : {False{} == Gates.allowed(Gates.launch_pick(Gates.below(cash_after, cash_floor), Gates.launch_blocked(debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site), Bool.and(_, Bool.not(False{})))) : Bool}
  untried_is_not_allowed(Gates.below(cash_after, cash_floor), Gates.launch_blocked(debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site))

def Laws.launch_blocked_orbit_is_denied_for_debris(cash_after, cash_floor, debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site, units_in_orbit, trial_passed, e1, e2):
  %e1 : {Gates.launch_pick(_, Gates.launch_blocked(debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site), Gates.launch_untried(units_in_orbit, trial_passed)) == Gates.Deny{Gates.Debris{}} : Gates.Decision}
  %e2 : {Gates.launch_pick(False{}, _, Gates.launch_untried(units_in_orbit, trial_passed)) == Gates.Deny{Gates.Debris{}} : Gates.Decision}
  {==}

def Laws.launch_untried_orbit_is_denied_for_trial(cash_after, cash_floor, debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site, units_in_orbit, trial_passed, e1, e2, e3):
  %e1 : {Gates.launch_pick(_, Gates.launch_blocked(debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site), Gates.launch_untried(units_in_orbit, trial_passed)) == Gates.Deny{Gates.Trial{}} : Gates.Decision}
  %e2 : {Gates.launch_pick(False{}, _, Gates.launch_untried(units_in_orbit, trial_passed)) == Gates.Deny{Gates.Trial{}} : Gates.Decision}
  %e3 : {Gates.launch_pick(False{}, False{}, _) == Gates.Deny{Gates.Trial{}} : Gates.Decision}
  {==}

def Laws.launch_clear_is_allowed(cash_after, cash_floor, debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site, units_in_orbit, trial_passed, e1, e2, e3):
  %e1 : {Gates.launch_pick(_, Gates.launch_blocked(debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site), Gates.launch_untried(units_in_orbit, trial_passed)) == Gates.Allow{} : Gates.Decision}
  %e2 : {Gates.launch_pick(False{}, _, Gates.launch_untried(units_in_orbit, trial_passed)) == Gates.Allow{} : Gates.Decision}
  %e3 : {Gates.launch_pick(False{}, False{}, _) == Gates.Allow{} : Gates.Decision}
  {==}

def Laws.launch_first_unit_into_clean_orbit_is_allowed(cash_after, cash_floor, debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site, units_in_orbit, trial_passed, e1, e2, e3, e4):
  %e1 : {Gates.launch_pick(_, Gates.launch_blocked(debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site), Gates.launch_untried(units_in_orbit, trial_passed)) == Gates.Allow{} : Gates.Decision}
  %e2 : {Gates.launch_pick(False{}, Bool.and(Bool.or(_, Nat.is_ge(risk_permille, risk_gate_permille)), Bool.not(repair_on_site)), Gates.launch_untried(units_in_orbit, trial_passed)) == Gates.Allow{} : Gates.Decision}
  %e3 : {Gates.launch_pick(False{}, Bool.and(Bool.or(False{}, _), Bool.not(repair_on_site)), Gates.launch_untried(units_in_orbit, trial_passed)) == Gates.Allow{} : Gates.Decision}
  %e4 : {Gates.launch_pick(False{}, False{}, Bool.and(_, Bool.not(trial_passed))) == Gates.Allow{} : Gates.Decision}
  {==}

def Laws.launch_first_unit_with_repair_on_site_is_allowed(cash_after, cash_floor, debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, units_in_orbit, trial_passed, e1, e2):
  %e1 : {Gates.launch_pick(_, Gates.launch_blocked(debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, True{}), Gates.launch_untried(units_in_orbit, trial_passed)) == Gates.Allow{} : Gates.Decision}
  %e2 : {Gates.launch_pick(False{}, Gates.launch_blocked(debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, True{}), Bool.and(_, Bool.not(trial_passed))) == Gates.Allow{} : Gates.Decision}
  repair_unblocks(Bool.or(Nat.is_ge(debris_kg, debris_gate_kg), Nat.is_ge(risk_permille, risk_gate_permille)))

def Laws.launch_after_passed_trial_is_allowed(cash_after, cash_floor, debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site, units_in_orbit, e1, e2):
  %e1 : {Gates.launch_pick(_, Gates.launch_blocked(debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site), Gates.launch_untried(units_in_orbit, True{})) == Gates.Allow{} : Gates.Decision}
  %e2 : {Gates.launch_pick(False{}, _, Gates.launch_untried(units_in_orbit, True{})) == Gates.Allow{} : Gates.Decision}
  trial_unblocks(Nat.is_ge(units_in_orbit, 1n))

def Laws.launch_answers_from_its_own_list(cash_after, cash_floor, debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site, units_in_orbit, trial_passed):
  launch_answer_any(Gates.below(cash_after, cash_floor), Gates.launch_blocked(debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site), Gates.launch_untried(units_in_orbit, trial_passed))

# ---------------------------------------------------------------------------
# 2. Shelter
# ---------------------------------------------------------------------------

def deployed_never_deploys(w: Bool, a: Bool, j: Bool) -> {False{} == Gates.is_deploy(Gates.pack_pick(w, a, j)) : Bool}:
  match w a j:
    case True{} True{} True{}:
      {==}
    case True{} True{} False{}:
      {==}
    case True{} False{} True{}:
      {==}
    case True{} False{} False{}:
      {==}
    case False{} True{} True{}:
      {==}
    case False{} True{} False{}:
      {==}
    case False{} False{} True{}:
      {==}
    case False{} False{} False{}:
      {==}

def packed_never_packs(d: Bool, y: Bool) -> {False{} == Gates.is_pack(Gates.deploy_pick(d, y)) : Bool}:
  match d y:
    case True{} True{}:
      {==}
    case True{} False{}:
      {==}
    case False{} True{}:
      {==}
    case False{} False{}:
      {==}

def weak_never_packs(a: Bool, j: Bool) -> {False{} == Gates.is_pack(Gates.pack_pick(True{}, a, j)) : Bool}:
  match a j:
    case True{} True{}:
      {==}
    case True{} False{}:
      {==}
    case False{} True{}:
      {==}
    case False{} False{}:
      {==}

def weak_shelter_never_packs(p: Bool, a: Bool, j: Bool, d: Bool, y: Bool) -> {False{} == Gates.is_pack(Gates.shelter_pick(p, True{}, a, j, d, y)) : Bool}:
  match p:
    case False{}:
      weak_never_packs(a, j)
    case True{}:
      packed_never_packs(d, y)

def dirty_never_deploys(p: Bool, w: Bool, a: Bool, j: Bool, y: Bool) -> {False{} == Gates.is_deploy(Gates.shelter_pick(p, w, a, j, True{}, y)) : Bool}:
  match p:
    case False{}:
      deployed_never_deploys(w, a, j)
    case True{}:
      {==}

def early_never_deploys(p: Bool, w: Bool, a: Bool, j: Bool, d: Bool) -> {False{} == Gates.is_deploy(Gates.shelter_pick(p, w, a, j, d, True{})) : Bool}:
  match p:
    case False{}:
      deployed_never_deploys(w, a, j)
    case True{}:
      match d:
        case True{}:
          {==}
        case False{}:
          {==}

def Laws.pack_is_never_chosen_below_half_health(health_permille, debris_kg, debris_prev_kg, packed, clear_ticks, pack_at_kg, debris_jump_kg, clear_at_kg, clear_need_ticks, e):
  %e : {False{} == Gates.is_pack(Gates.shelter_pick(packed, _, Nat.is_ge(debris_kg, pack_at_kg), Nat.is_ge(debris_kg, Nat.add(debris_prev_kg, debris_jump_kg)), Nat.is_ge(debris_kg, clear_at_kg), Nat.is_lt(clear_ticks, clear_need_ticks))) : Bool}
  weak_shelter_never_packs(packed, Nat.is_ge(debris_kg, pack_at_kg), Nat.is_ge(debris_kg, Nat.add(debris_prev_kg, debris_jump_kg)), Nat.is_ge(debris_kg, clear_at_kg), Nat.is_lt(clear_ticks, clear_need_ticks))

def Laws.pack_is_never_chosen_when_packed(health_permille, debris_kg, debris_prev_kg, clear_ticks, pack_at_kg, debris_jump_kg, clear_at_kg, clear_need_ticks):
  packed_never_packs(Nat.is_ge(debris_kg, clear_at_kg), Nat.is_lt(clear_ticks, clear_need_ticks))

def Laws.deploy_is_never_chosen_while_debris_is_not_clear(health_permille, debris_kg, debris_prev_kg, packed, clear_ticks, pack_at_kg, debris_jump_kg, clear_at_kg, clear_need_ticks, e):
  %e : {False{} == Gates.is_deploy(Gates.shelter_pick(packed, Nat.is_lt(health_permille, 500n), Nat.is_ge(debris_kg, pack_at_kg), Nat.is_ge(debris_kg, Nat.add(debris_prev_kg, debris_jump_kg)), _, Nat.is_lt(clear_ticks, clear_need_ticks))) : Bool}
  dirty_never_deploys(packed, Nat.is_lt(health_permille, 500n), Nat.is_ge(debris_kg, pack_at_kg), Nat.is_ge(debris_kg, Nat.add(debris_prev_kg, debris_jump_kg)), Nat.is_lt(clear_ticks, clear_need_ticks))

def Laws.deploy_is_never_chosen_before_the_clear_wait(health_permille, debris_kg, debris_prev_kg, packed, clear_ticks, pack_at_kg, debris_jump_kg, clear_at_kg, clear_need_ticks, e):
  %e : {False{} == Gates.is_deploy(Gates.shelter_pick(packed, Nat.is_lt(health_permille, 500n), Nat.is_ge(debris_kg, pack_at_kg), Nat.is_ge(debris_kg, Nat.add(debris_prev_kg, debris_jump_kg)), Nat.is_ge(debris_kg, clear_at_kg), _)) : Bool}
  early_never_deploys(packed, Nat.is_lt(health_permille, 500n), Nat.is_ge(debris_kg, pack_at_kg), Nat.is_ge(debris_kg, Nat.add(debris_prev_kg, debris_jump_kg)), Nat.is_ge(debris_kg, clear_at_kg))

def Laws.deploy_is_never_chosen_when_deployed(health_permille, debris_kg, debris_prev_kg, clear_ticks, pack_at_kg, debris_jump_kg, clear_at_kg, clear_need_ticks):
  deployed_never_deploys(Nat.is_lt(health_permille, 500n), Nat.is_ge(debris_kg, pack_at_kg), Nat.is_ge(debris_kg, Nat.add(debris_prev_kg, debris_jump_kg)))

def Laws.shelter_packs_at_the_pack_level(health_permille, debris_kg, debris_prev_kg, clear_ticks, pack_at_kg, debris_jump_kg, clear_at_kg, clear_need_ticks, e1, e2):
  %e1 : {Gates.shelter_pick(False{}, _, Nat.is_ge(debris_kg, pack_at_kg), Nat.is_ge(debris_kg, Nat.add(debris_prev_kg, debris_jump_kg)), Nat.is_ge(debris_kg, clear_at_kg), Nat.is_lt(clear_ticks, clear_need_ticks)) == Gates.Pack{Gates.Level{}} : Gates.Shelter}
  %e2 : {Gates.shelter_pick(False{}, False{}, _, Nat.is_ge(debris_kg, Nat.add(debris_prev_kg, debris_jump_kg)), Nat.is_ge(debris_kg, clear_at_kg), Nat.is_lt(clear_ticks, clear_need_ticks)) == Gates.Pack{Gates.Level{}} : Gates.Shelter}
  {==}

def Laws.shelter_packs_on_a_debris_jump(health_permille, debris_kg, debris_prev_kg, clear_ticks, pack_at_kg, debris_jump_kg, clear_at_kg, clear_need_ticks, e1, e2, e3):
  %e1 : {Gates.shelter_pick(False{}, _, Nat.is_ge(debris_kg, pack_at_kg), Nat.is_ge(debris_kg, Nat.add(debris_prev_kg, debris_jump_kg)), Nat.is_ge(debris_kg, clear_at_kg), Nat.is_lt(clear_ticks, clear_need_ticks)) == Gates.Pack{Gates.Jump{}} : Gates.Shelter}
  %e2 : {Gates.shelter_pick(False{}, False{}, _, Nat.is_ge(debris_kg, Nat.add(debris_prev_kg, debris_jump_kg)), Nat.is_ge(debris_kg, clear_at_kg), Nat.is_lt(clear_ticks, clear_need_ticks)) == Gates.Pack{Gates.Jump{}} : Gates.Shelter}
  %e3 : {Gates.shelter_pick(False{}, False{}, False{}, _, Nat.is_ge(debris_kg, clear_at_kg), Nat.is_lt(clear_ticks, clear_need_ticks)) == Gates.Pack{Gates.Jump{}} : Gates.Shelter}
  {==}

def Laws.shelter_holds_a_weak_unit_at_the_pack_level(health_permille, debris_kg, debris_prev_kg, clear_ticks, pack_at_kg, debris_jump_kg, clear_at_kg, clear_need_ticks, e1, e2):
  %e1 : {Gates.shelter_pick(False{}, _, Nat.is_ge(debris_kg, pack_at_kg), Nat.is_ge(debris_kg, Nat.add(debris_prev_kg, debris_jump_kg)), Nat.is_ge(debris_kg, clear_at_kg), Nat.is_lt(clear_ticks, clear_need_ticks)) == Gates.Hold{Gates.HealthLow{}} : Gates.Shelter}
  %e2 : {Gates.shelter_pick(False{}, True{}, _, Nat.is_ge(debris_kg, Nat.add(debris_prev_kg, debris_jump_kg)), Nat.is_ge(debris_kg, clear_at_kg), Nat.is_lt(clear_ticks, clear_need_ticks)) == Gates.Hold{Gates.HealthLow{}} : Gates.Shelter}
  {==}

def Laws.shelter_holds_a_weak_unit_on_a_debris_jump(health_permille, debris_kg, debris_prev_kg, clear_ticks, pack_at_kg, debris_jump_kg, clear_at_kg, clear_need_ticks, e1, e2, e3):
  %e1 : {Gates.shelter_pick(False{}, _, Nat.is_ge(debris_kg, pack_at_kg), Nat.is_ge(debris_kg, Nat.add(debris_prev_kg, debris_jump_kg)), Nat.is_ge(debris_kg, clear_at_kg), Nat.is_lt(clear_ticks, clear_need_ticks)) == Gates.Hold{Gates.HealthLow{}} : Gates.Shelter}
  %e2 : {Gates.shelter_pick(False{}, True{}, _, Nat.is_ge(debris_kg, Nat.add(debris_prev_kg, debris_jump_kg)), Nat.is_ge(debris_kg, clear_at_kg), Nat.is_lt(clear_ticks, clear_need_ticks)) == Gates.Hold{Gates.HealthLow{}} : Gates.Shelter}
  %e3 : {Gates.shelter_pick(False{}, True{}, False{}, _, Nat.is_ge(debris_kg, clear_at_kg), Nat.is_lt(clear_ticks, clear_need_ticks)) == Gates.Hold{Gates.HealthLow{}} : Gates.Shelter}
  {==}

def Laws.shelter_holds_when_there_is_no_threat(health_permille, debris_kg, debris_prev_kg, clear_ticks, pack_at_kg, debris_jump_kg, clear_at_kg, clear_need_ticks, e1, e2):
  %e1 : {Gates.shelter_pick(False{}, Nat.is_lt(health_permille, 500n), _, Nat.is_ge(debris_kg, Nat.add(debris_prev_kg, debris_jump_kg)), Nat.is_ge(debris_kg, clear_at_kg), Nat.is_lt(clear_ticks, clear_need_ticks)) == Gates.Hold{Gates.NoThreat{}} : Gates.Shelter}
  %e2 : {Gates.shelter_pick(False{}, Nat.is_lt(health_permille, 500n), False{}, _, Nat.is_ge(debris_kg, clear_at_kg), Nat.is_lt(clear_ticks, clear_need_ticks)) == Gates.Hold{Gates.NoThreat{}} : Gates.Shelter}
  {==}

def Laws.shelter_deploys_when_clear_for_long_enough(health_permille, debris_kg, debris_prev_kg, clear_ticks, pack_at_kg, debris_jump_kg, clear_at_kg, clear_need_ticks, e1, e2):
  %e1 : {Gates.shelter_pick(True{}, Nat.is_lt(health_permille, 500n), Nat.is_ge(debris_kg, pack_at_kg), Nat.is_ge(debris_kg, Nat.add(debris_prev_kg, debris_jump_kg)), _, Nat.is_lt(clear_ticks, clear_need_ticks)) == Gates.Deploy{} : Gates.Shelter}
  %e2 : {Gates.shelter_pick(True{}, Nat.is_lt(health_permille, 500n), Nat.is_ge(debris_kg, pack_at_kg), Nat.is_ge(debris_kg, Nat.add(debris_prev_kg, debris_jump_kg)), False{}, _) == Gates.Deploy{} : Gates.Shelter}
  {==}

def Laws.shelter_holds_a_packed_unit_while_debris_is_not_clear(health_permille, debris_kg, debris_prev_kg, clear_ticks, pack_at_kg, debris_jump_kg, clear_at_kg, clear_need_ticks, e1):
  %e1 : {Gates.shelter_pick(True{}, Nat.is_lt(health_permille, 500n), Nat.is_ge(debris_kg, pack_at_kg), Nat.is_ge(debris_kg, Nat.add(debris_prev_kg, debris_jump_kg)), _, Nat.is_lt(clear_ticks, clear_need_ticks)) == Gates.Hold{Gates.NotClear{}} : Gates.Shelter}
  {==}

def Laws.shelter_holds_a_packed_unit_through_the_clear_wait(health_permille, debris_kg, debris_prev_kg, clear_ticks, pack_at_kg, debris_jump_kg, clear_at_kg, clear_need_ticks, e1, e2):
  %e1 : {Gates.shelter_pick(True{}, Nat.is_lt(health_permille, 500n), Nat.is_ge(debris_kg, pack_at_kg), Nat.is_ge(debris_kg, Nat.add(debris_prev_kg, debris_jump_kg)), _, Nat.is_lt(clear_ticks, clear_need_ticks)) == Gates.Hold{Gates.ClearWait{}} : Gates.Shelter}
  %e2 : {Gates.shelter_pick(True{}, Nat.is_lt(health_permille, 500n), Nat.is_ge(debris_kg, pack_at_kg), Nat.is_ge(debris_kg, Nat.add(debris_prev_kg, debris_jump_kg)), False{}, _) == Gates.Hold{Gates.ClearWait{}} : Gates.Shelter}
  {==}

# ---------------------------------------------------------------------------
# 3. Borrowing
# ---------------------------------------------------------------------------

def over_cap_is_not_allowed(a: Bool, s: Bool) -> {False{} == Gates.allowed(Gates.borrow_pick(a, True{}, s)) : Bool}:
  match a:
    case True{}:
      {==}
    case False{}:
      {==}

def too_slow_is_not_allowed(a: Bool, c: Bool) -> {False{} == Gates.allowed(Gates.borrow_pick(a, c, True{})) : Bool}:
  match a c:
    case True{} True{}:
      {==}
    case True{} False{}:
      {==}
    case False{} True{}:
      {==}
    case False{} False{}:
      {==}

def borrow_answer_any(a: Bool, c: Bool, s: Bool) -> {True{} == Gates.borrow_answer(Gates.borrow_pick(a, c, s)) : Bool}:
  match a c s:
    case True{} True{} True{}:
      {==}
    case True{} True{} False{}:
      {==}
    case True{} False{} True{}:
      {==}
    case True{} False{} False{}:
      {==}
    case False{} True{} True{}:
      {==}
    case False{} True{} False{}:
      {==}
    case False{} False{} True{}:
      {==}
    case False{} False{} False{}:
      {==}

def Laws.borrow_without_approval_is_denied(amount, debt, debt_cap, payback_ticks, ticks_left, safety_num, safety_den):
  {==}

def Laws.borrow_past_the_debt_cap_is_not_allowed(amount, debt, debt_cap, payback_ticks, ticks_left, safety_num, safety_den, human_approved, e):
  %e : {False{} == Gates.allowed(Gates.borrow_pick(human_approved, _, Nat.is_gt(Nat.mul(payback_ticks, safety_num), Nat.mul(ticks_left, safety_den)))) : Bool}
  over_cap_is_not_allowed(human_approved, Nat.is_gt(Nat.mul(payback_ticks, safety_num), Nat.mul(ticks_left, safety_den)))

def Laws.borrow_with_slow_payback_is_not_allowed(amount, debt, debt_cap, payback_ticks, ticks_left, safety_num, safety_den, human_approved, e):
  %e : {False{} == Gates.allowed(Gates.borrow_pick(human_approved, Nat.is_gt(Nat.add(debt, amount), debt_cap), _)) : Bool}
  too_slow_is_not_allowed(human_approved, Nat.is_gt(Nat.add(debt, amount), debt_cap))

def Laws.borrow_approved_past_the_cap_is_denied_for_debt_cap(amount, debt, debt_cap, payback_ticks, ticks_left, safety_num, safety_den, e):
  %e : {Gates.borrow_pick(True{}, _, Nat.is_gt(Nat.mul(payback_ticks, safety_num), Nat.mul(ticks_left, safety_den))) == Gates.Deny{Gates.DebtCap{}} : Gates.Decision}
  {==}

def Laws.borrow_approved_with_slow_payback_is_denied_for_payback(amount, debt, debt_cap, payback_ticks, ticks_left, safety_num, safety_den, e1, e2):
  %e1 : {Gates.borrow_pick(True{}, _, Nat.is_gt(Nat.mul(payback_ticks, safety_num), Nat.mul(ticks_left, safety_den))) == Gates.Deny{Gates.Payback{}} : Gates.Decision}
  %e2 : {Gates.borrow_pick(True{}, False{}, _) == Gates.Deny{Gates.Payback{}} : Gates.Decision}
  {==}

def Laws.borrow_approved_inside_the_limits_is_allowed(amount, debt, debt_cap, payback_ticks, ticks_left, safety_num, safety_den, e1, e2):
  %e1 : {Gates.borrow_pick(True{}, _, Nat.is_gt(Nat.mul(payback_ticks, safety_num), Nat.mul(ticks_left, safety_den))) == Gates.Allow{} : Gates.Decision}
  %e2 : {Gates.borrow_pick(True{}, False{}, _) == Gates.Allow{} : Gates.Decision}
  {==}

def Laws.borrow_answers_from_its_own_list(amount, debt, debt_cap, payback_ticks, ticks_left, safety_num, safety_den, human_approved):
  borrow_answer_any(human_approved, Nat.is_gt(Nat.add(debt, amount), debt_cap), Nat.is_gt(Nat.mul(payback_ticks, safety_num), Nat.mul(ticks_left, safety_den)))

# ---------------------------------------------------------------------------
# 4. Irreversible steps
# ---------------------------------------------------------------------------

def Laws.irreversible_step_on_an_unverified_dependency_is_denied():
  {==}

def Laws.irreversible_step_on_a_verified_dependency_is_allowed():
  {==}

def Laws.irreversible_step_without_a_dependency_is_allowed(dependency_verified):
  {==}

def Laws.irreversible_answers_from_its_own_list(depends_on_step, dependency_verified):
  match depends_on_step dependency_verified:
    case True{} True{}:
      {==}
    case True{} False{}:
      {==}
    case False{} True{}:
      {==}
    case False{} False{}:
      {==}

# ---------------------------------------------------------------------------
# 5. Spend reservation
# ---------------------------------------------------------------------------

def reserve_answer_any(b: Bool) -> {True{} == Gates.reserve_answer(Gates.reserve_pick(b)) : Bool}:
  match b:
    case True{}:
      {==}
    case False{}:
      {==}

# If the reservation was allowed, the "short" fact was false.
def allowed_reservation_is_not_short(b: Bool, e: {Gates.Allow{} == Gates.reserve_pick(b) : Gates.Decision}) -> {False{} == b : Bool}:
  match b:
    case True{}:
      Empty.absurd({False{} == True{} : Bool}, allow_is_not_insufficient(e))
    case False{}:
      {==}

def not_lt_is_ge(c: Cmp, e: {False{} == Cmp.is_lt(c) : Bool}) -> {True{} == Cmp.is_ge(c) : Bool}:
  match c:
    case LT{}:
      Empty.absurd({True{} == False{} : Bool}, false_is_not_true(e))
    case EQ{}:
      {==}
    case GT{}:
      {==}

# Arithmetic: if c is not less than k + f, then c - k is at least f.
# By induction on c and k together; Nat.sub stops at zero, which is why the
# case c = 0, k > 0 has to be impossible rather than true by luck.
def not_short_leaves_the_level(c: Nat, k: Nat, f: Nat, e: {False{} == Nat.is_lt(c, Nat.add(k, f)) : Bool}) -> {True{} == Nat.is_ge(Nat.sub(c, k), f) : Bool}:
  match c k:
    case 0n 0n:
      not_lt_is_ge(Nat.cmp(0n, f), e)
    case 0n 1n+kp:
      Empty.absurd({True{} == Nat.is_ge(0n, f) : Bool}, false_is_not_true(e))
    case 1n+cp 0n:
      not_lt_is_ge(Nat.cmp(1n+cp, f), e)
    case 1n+cp 1n+kp:
      not_short_leaves_the_level(cp, kp, f, e)

def Laws.reserve_that_would_break_the_floor_is_denied(cash, reserved, cost, cash_floor, e):
  %e : {Gates.reserve_pick(_) == Gates.Deny{Gates.Insufficient{}} : Gates.Decision}
  {==}

def Laws.reserve_from_an_overdrawn_balance_is_denied(reserved, cost, cash_floor):
  {==}

def Laws.reserve_that_keeps_the_floor_is_allowed(cash, reserved, cost, cash_floor, e):
  %e : {Gates.reserve_pick(_) == Gates.Allow{} : Gates.Decision}
  {==}

def Laws.allowed_reservation_leaves_the_floor(cash, reserved, cost, cash_floor, e):
  not_short_leaves_the_level(cash, Nat.add(reserved, cost), cash_floor, allowed_reservation_is_not_short(Nat.is_lt(cash, Nat.add(Nat.add(reserved, cost), cash_floor)), e))

def Laws.reserve_answers_from_its_own_list(cash, reserved, cost, cash_floor):
  reserve_answer_any(Gates.below(cash, Nat.add(Nat.add(reserved, cost), cash_floor)))

# ---------------------------------------------------------------------------
# 6. Retire
# ---------------------------------------------------------------------------

def hot_is_not_kept(c: Bool, w: Bool, n: Bool) -> {False{} == Gates.is_keep(Gates.retire_pick(True{}, c, w, n)) : Bool}:
  match c w:
    case True{} True{}:
      {==}
    case True{} False{}:
      {==}
    case False{} True{}:
      {==}
    case False{} False{}:
      {==}

def worn_is_not_kept(h: Bool, c: Bool, w: Bool) -> {False{} == Gates.is_keep(Gates.retire_pick(h, c, w, True{})) : Bool}:
  match h c w:
    case True{} True{} True{}:
      {==}
    case True{} True{} False{}:
      {==}
    case True{} False{} True{}:
      {==}
    case True{} False{} False{}:
      {==}
    case False{} True{} True{}:
      {==}
    case False{} True{} False{}:
      {==}
    case False{} False{} True{}:
      {==}
    case False{} False{} False{}:
      {==}

def weak_is_not_stowed(h: Bool, c: Bool, n: Bool) -> {False{} == Gates.is_stow(Gates.retire_pick(h, c, True{}, n)) : Bool}:
  match h c n:
    case True{} True{} True{}:
      {==}
    case True{} True{} False{}:
      {==}
    case True{} False{} True{}:
      {==}
    case True{} False{} False{}:
      {==}
    case False{} True{} True{}:
      {==}
    case False{} True{} False{}:
      {==}
    case False{} False{} True{}:
      {==}
    case False{} False{} False{}:
      {==}

def cannot_pack_is_not_stowed(h: Bool, w: Bool, n: Bool) -> {False{} == Gates.is_stow(Gates.retire_pick(h, False{}, w, n)) : Bool}:
  match h n:
    case True{} True{}:
      {==}
    case True{} False{}:
      {==}
    case False{} True{}:
      {==}
    case False{} False{}:
      {==}

def Laws.retire_never_holds_a_hot_unit(health_permille, temp_k, can_pack, retire_health_permille, retire_temp_k, e):
  %e : {False{} == Gates.is_keep(Gates.retire_pick(_, can_pack, Nat.is_lt(health_permille, 500n), Nat.is_lt(health_permille, retire_health_permille))) : Bool}
  hot_is_not_kept(can_pack, Nat.is_lt(health_permille, 500n), Nat.is_lt(health_permille, retire_health_permille))

def Laws.retire_never_holds_a_worn_unit(health_permille, temp_k, can_pack, retire_health_permille, retire_temp_k, e):
  %e : {False{} == Gates.is_keep(Gates.retire_pick(Nat.is_ge(temp_k, retire_temp_k), can_pack, Nat.is_lt(health_permille, 500n), _)) : Bool}
  worn_is_not_kept(Nat.is_ge(temp_k, retire_temp_k), can_pack, Nat.is_lt(health_permille, 500n))

def Laws.retire_never_packs_below_half_health(health_permille, temp_k, can_pack, retire_health_permille, retire_temp_k, e):
  %e : {False{} == Gates.is_stow(Gates.retire_pick(Nat.is_ge(temp_k, retire_temp_k), can_pack, _, Nat.is_lt(health_permille, retire_health_permille))) : Bool}
  weak_is_not_stowed(Nat.is_ge(temp_k, retire_temp_k), can_pack, Nat.is_lt(health_permille, retire_health_permille))

def Laws.retire_never_packs_a_unit_that_cannot_pack(health_permille, temp_k, retire_health_permille, retire_temp_k):
  cannot_pack_is_not_stowed(Nat.is_ge(temp_k, retire_temp_k), Nat.is_lt(health_permille, 500n), Nat.is_lt(health_permille, retire_health_permille))

def Laws.retire_packs_a_hot_unit_that_can_pack(health_permille, temp_k, retire_health_permille, retire_temp_k, e1, e2):
  %e1 : {Gates.retire_pick(_, True{}, Nat.is_lt(health_permille, 500n), Nat.is_lt(health_permille, retire_health_permille)) == Gates.Stow{} : Gates.Retire}
  %e2 : {Gates.retire_pick(True{}, True{}, _, Nat.is_lt(health_permille, retire_health_permille)) == Gates.Stow{} : Gates.Retire}
  {==}

def Laws.retire_scraps_a_hot_unit_that_cannot_pack(health_permille, temp_k, retire_health_permille, retire_temp_k, e1):
  %e1 : {Gates.retire_pick(_, False{}, Nat.is_lt(health_permille, 500n), Nat.is_lt(health_permille, retire_health_permille)) == Gates.Scrap{Gates.Hot{}} : Gates.Retire}
  {==}

def Laws.retire_scraps_a_hot_unit_too_weak_to_pack(health_permille, temp_k, retire_health_permille, retire_temp_k, e1, e2):
  %e1 : {Gates.retire_pick(_, True{}, Nat.is_lt(health_permille, 500n), Nat.is_lt(health_permille, retire_health_permille)) == Gates.Scrap{Gates.Hot{}} : Gates.Retire}
  %e2 : {Gates.retire_pick(True{}, True{}, _, Nat.is_lt(health_permille, retire_health_permille)) == Gates.Scrap{Gates.Hot{}} : Gates.Retire}
  {==}

def Laws.retire_scraps_a_worn_unit(health_permille, temp_k, can_pack, retire_health_permille, retire_temp_k, e1, e2):
  %e1 : {Gates.retire_pick(_, can_pack, Nat.is_lt(health_permille, 500n), Nat.is_lt(health_permille, retire_health_permille)) == Gates.Scrap{Gates.Worn{}} : Gates.Retire}
  %e2 : {Gates.retire_pick(False{}, can_pack, Nat.is_lt(health_permille, 500n), _) == Gates.Scrap{Gates.Worn{}} : Gates.Retire}
  {==}

def Laws.retire_holds_a_unit_inside_both_limits(health_permille, temp_k, can_pack, retire_health_permille, retire_temp_k, e1, e2):
  %e1 : {Gates.retire_pick(_, can_pack, Nat.is_lt(health_permille, 500n), Nat.is_lt(health_permille, retire_health_permille)) == Gates.Keep{} : Gates.Retire}
  %e2 : {Gates.retire_pick(False{}, can_pack, Nat.is_lt(health_permille, 500n), _) == Gates.Keep{} : Gates.Retire}
  {==}
