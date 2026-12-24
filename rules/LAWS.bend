# The laws of the operating gates in gates.bend. A person owns this file; an
# agent does not edit a law to make a proof pass. PROOF.bend must prove every
# one: `bend PROOF.bend` is the gate, and it must print ALL PROOFS CHECK.
#
# How to read a law: each `for` is "for every ..."; a `for e: {True{} == X}` is
# "such that X holds" (`False{}` for "does not hold"); the last line is what
# must then be true. Numbers are Nat: money in whole dollars, health and risk
# in permille, debris in kilograms, temperature in kelvin, time in ticks.
#
# Every limit (floor, gates, cap, levels, waits) is a `for`, so each law holds
# for any limit a person may set, not only for today's numbers. The one fixed
# number is 500n: the server refuses to pack a unit under 50% health.
import Base
import ./gates.bend as Gates

# ---------------------------------------------------------------------------
# Balances
# ---------------------------------------------------------------------------
# What `below` means, so that the laws stated with it can be read in plain
# numbers. Cash is the one input that may be under zero.
# ASSUMPTION TO CONFIRM: the rules compare cash with a floor and do not say what
# a negative balance does. Floors are zero or more, so a balance under zero is
# read as below every floor: it can launch nothing and reserve nothing.

# LAW: a balance under zero is below every level, zero included.
law overdrawn_is_below_every_level:
  for level: Nat
  {True{} == Gates.below(Gates.Overdrawn{}, level) : Bool}

# LAW: a balance of zero or more is below a level exactly when it is the smaller
# number.
law funds_are_below_a_level_when_less:
  for dollars: Nat
  for level: Nat
  {Gates.below(Gates.Funds{dollars}, level) == Nat.is_lt(dollars, level) : Bool}

# ---------------------------------------------------------------------------
# 1. Launch gate
# ---------------------------------------------------------------------------

# LAW: a launch is never allowed when cash after the spend is below the floor.
# It is denied with reason cash_floor, whatever else is true.
law launch_below_floor_is_denied:
  for cash_after: Gates.Balance
  for cash_floor: Nat
  for debris_kg: Nat
  for debris_gate_kg: Nat
  for risk_permille: Nat
  for risk_gate_permille: Nat
  for repair_on_site: Bool
  for units_in_orbit: Nat
  for trial_passed: Bool
  for e: {True{} == Gates.below(cash_after, cash_floor) : Bool}
  {Gates.launch_decision(cash_after, cash_floor, debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site, units_in_orbit, trial_passed) == Gates.Deny{Gates.CashFloor{}} : Gates.Decision}

# LAW: a launch into an orbit whose debris is at or above the debris gate is
# never allowed without repair capability on site.
law launch_over_debris_gate_without_repair_is_not_allowed:
  for cash_after: Gates.Balance
  for cash_floor: Nat
  for debris_kg: Nat
  for debris_gate_kg: Nat
  for risk_permille: Nat
  for risk_gate_permille: Nat
  for units_in_orbit: Nat
  for trial_passed: Bool
  for e: {True{} == Nat.is_ge(debris_kg, debris_gate_kg) : Bool}
  {False{} == Gates.allowed(Gates.launch_decision(cash_after, cash_floor, debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, False{}, units_in_orbit, trial_passed)) : Bool}

# LAW: a launch into an orbit whose risk is at or above the risk gate is never
# allowed without repair capability on site.
law launch_over_risk_gate_without_repair_is_not_allowed:
  for cash_after: Gates.Balance
  for cash_floor: Nat
  for debris_kg: Nat
  for debris_gate_kg: Nat
  for risk_permille: Nat
  for risk_gate_permille: Nat
  for units_in_orbit: Nat
  for trial_passed: Bool
  for e: {True{} == Nat.is_ge(risk_permille, risk_gate_permille) : Bool}
  {False{} == Gates.allowed(Gates.launch_decision(cash_after, cash_floor, debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, False{}, units_in_orbit, trial_passed)) : Bool}

# LAW: a second unit is never launched into an orbit before the trial has
# passed: with one or more units already there and no passed trial, the launch
# is not allowed.
law launch_second_unit_before_trial_is_not_allowed:
  for cash_after: Gates.Balance
  for cash_floor: Nat
  for debris_kg: Nat
  for debris_gate_kg: Nat
  for risk_permille: Nat
  for risk_gate_permille: Nat
  for repair_on_site: Bool
  for units_in_orbit: Nat
  for e: {True{} == Nat.is_ge(units_in_orbit, 1n) : Bool}
  {False{} == Gates.allowed(Gates.launch_decision(cash_after, cash_floor, debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site, units_in_orbit, False{})) : Bool}

# LAW: with cash at or above the floor, a launch into a blocked orbit (over a
# gate, no repair on site) is denied with reason debris.
law launch_blocked_orbit_is_denied_for_debris:
  for cash_after: Gates.Balance
  for cash_floor: Nat
  for debris_kg: Nat
  for debris_gate_kg: Nat
  for risk_permille: Nat
  for risk_gate_permille: Nat
  for repair_on_site: Bool
  for units_in_orbit: Nat
  for trial_passed: Bool
  for e1: {False{} == Gates.below(cash_after, cash_floor) : Bool}
  for e2: {True{} == Gates.launch_blocked(debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site) : Bool}
  {Gates.launch_decision(cash_after, cash_floor, debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site, units_in_orbit, trial_passed) == Gates.Deny{Gates.Debris{}} : Gates.Decision}

# LAW: with cash at or above the floor and the orbit not blocked, a launch into
# an orbit that already holds a unit whose trial has not passed is denied with
# reason trial.
law launch_untried_orbit_is_denied_for_trial:
  for cash_after: Gates.Balance
  for cash_floor: Nat
  for debris_kg: Nat
  for debris_gate_kg: Nat
  for risk_permille: Nat
  for risk_gate_permille: Nat
  for repair_on_site: Bool
  for units_in_orbit: Nat
  for trial_passed: Bool
  for e1: {False{} == Gates.below(cash_after, cash_floor) : Bool}
  for e2: {False{} == Gates.launch_blocked(debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site) : Bool}
  for e3: {True{} == Gates.launch_untried(units_in_orbit, trial_passed) : Bool}
  {Gates.launch_decision(cash_after, cash_floor, debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site, units_in_orbit, trial_passed) == Gates.Deny{Gates.Trial{}} : Gates.Decision}

# LAW: the gate is not a wall. With cash at or above the floor, the orbit not
# blocked and no unit waiting on a trial, the launch is allowed. Together with
# the three laws above this gives every input exactly one answer.
law launch_clear_is_allowed:
  for cash_after: Gates.Balance
  for cash_floor: Nat
  for debris_kg: Nat
  for debris_gate_kg: Nat
  for risk_permille: Nat
  for risk_gate_permille: Nat
  for repair_on_site: Bool
  for units_in_orbit: Nat
  for trial_passed: Bool
  for e1: {False{} == Gates.below(cash_after, cash_floor) : Bool}
  for e2: {False{} == Gates.launch_blocked(debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site) : Bool}
  for e3: {False{} == Gates.launch_untried(units_in_orbit, trial_passed) : Bool}
  {Gates.launch_decision(cash_after, cash_floor, debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site, units_in_orbit, trial_passed) == Gates.Allow{} : Gates.Decision}

# LAW: the first unit into an orbit under both gates is allowed when cash stays
# at or above the floor, with or without repair on site.
law launch_first_unit_into_clean_orbit_is_allowed:
  for cash_after: Gates.Balance
  for cash_floor: Nat
  for debris_kg: Nat
  for debris_gate_kg: Nat
  for risk_permille: Nat
  for risk_gate_permille: Nat
  for repair_on_site: Bool
  for units_in_orbit: Nat
  for trial_passed: Bool
  for e1: {False{} == Gates.below(cash_after, cash_floor) : Bool}
  for e2: {False{} == Nat.is_ge(debris_kg, debris_gate_kg) : Bool}
  for e3: {False{} == Nat.is_ge(risk_permille, risk_gate_permille) : Bool}
  for e4: {False{} == Nat.is_ge(units_in_orbit, 1n) : Bool}
  {Gates.launch_decision(cash_after, cash_floor, debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site, units_in_orbit, trial_passed) == Gates.Allow{} : Gates.Decision}

# LAW: repair capability on site lifts the debris and risk gates: the first unit
# into any orbit is allowed when the site can repair and cash stays at or above
# the floor.
law launch_first_unit_with_repair_on_site_is_allowed:
  for cash_after: Gates.Balance
  for cash_floor: Nat
  for debris_kg: Nat
  for debris_gate_kg: Nat
  for risk_permille: Nat
  for risk_gate_permille: Nat
  for units_in_orbit: Nat
  for trial_passed: Bool
  for e1: {False{} == Gates.below(cash_after, cash_floor) : Bool}
  for e2: {False{} == Nat.is_ge(units_in_orbit, 1n) : Bool}
  {Gates.launch_decision(cash_after, cash_floor, debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, True{}, units_in_orbit, trial_passed) == Gates.Allow{} : Gates.Decision}

# LAW: once the trial has passed, more units may follow: a launch into an orbit
# that is not blocked is allowed for any number of units already there, when
# cash stays at or above the floor.
law launch_after_passed_trial_is_allowed:
  for cash_after: Gates.Balance
  for cash_floor: Nat
  for debris_kg: Nat
  for debris_gate_kg: Nat
  for risk_permille: Nat
  for risk_gate_permille: Nat
  for repair_on_site: Bool
  for units_in_orbit: Nat
  for e1: {False{} == Gates.below(cash_after, cash_floor) : Bool}
  for e2: {False{} == Gates.launch_blocked(debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site) : Bool}
  {Gates.launch_decision(cash_after, cash_floor, debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site, units_in_orbit, True{}) == Gates.Allow{} : Gates.Decision}

# LAW: every input gets an answer, and it is allow or a denial for cash_floor,
# debris or trial: never a reason that belongs to another rule.
law launch_answers_from_its_own_list:
  for cash_after: Gates.Balance
  for cash_floor: Nat
  for debris_kg: Nat
  for debris_gate_kg: Nat
  for risk_permille: Nat
  for risk_gate_permille: Nat
  for repair_on_site: Bool
  for units_in_orbit: Nat
  for trial_passed: Bool
  {True{} == Gates.launch_answer(Gates.launch_decision(cash_after, cash_floor, debris_kg, debris_gate_kg, risk_permille, risk_gate_permille, repair_on_site, units_in_orbit, trial_passed)) : Bool}

# ---------------------------------------------------------------------------
# 2. Shelter
# ---------------------------------------------------------------------------

# LAW: pack is never chosen when health is under 50% (500 permille): the server
# refuses to pack there, so asking would waste the tick.
# ASSUMPTION TO CONFIRM: a deployed unit under 50% health with debris over a
# pack trigger gets "hold" with reason health_low. The shelter rule has no
# other move for it; the retire rule (6) is the one that can take a failing
# unit out of service.
law pack_is_never_chosen_below_half_health:
  for health_permille: Nat
  for +debris_kg: Nat
  for debris_prev_kg: Nat
  for packed: Bool
  for clear_ticks: Nat
  for pack_at_kg: Nat
  for debris_jump_kg: Nat
  for clear_at_kg: Nat
  for clear_need_ticks: Nat
  for e: {True{} == Nat.is_lt(health_permille, 500n) : Bool}
  {False{} == Gates.is_pack(Gates.shelter_decision(health_permille, debris_kg, debris_prev_kg, packed, clear_ticks, pack_at_kg, debris_jump_kg, clear_at_kg, clear_need_ticks)) : Bool}

# LAW: pack is never chosen for a unit that is already packed.
law pack_is_never_chosen_when_packed:
  for health_permille: Nat
  for debris_kg: Nat
  for debris_prev_kg: Nat
  for clear_ticks: Nat
  for pack_at_kg: Nat
  for debris_jump_kg: Nat
  for clear_at_kg: Nat
  for clear_need_ticks: Nat
  {False{} == Gates.is_pack(Gates.shelter_decision(health_permille, debris_kg, debris_prev_kg, True{}, clear_ticks, pack_at_kg, debris_jump_kg, clear_at_kg, clear_need_ticks)) : Bool}

# LAW: deploy is never chosen while debris is at or above the clear level.
law deploy_is_never_chosen_while_debris_is_not_clear:
  for health_permille: Nat
  for +debris_kg: Nat
  for debris_prev_kg: Nat
  for packed: Bool
  for clear_ticks: Nat
  for pack_at_kg: Nat
  for debris_jump_kg: Nat
  for clear_at_kg: Nat
  for clear_need_ticks: Nat
  for e: {True{} == Nat.is_ge(debris_kg, clear_at_kg) : Bool}
  {False{} == Gates.is_deploy(Gates.shelter_decision(health_permille, debris_kg, debris_prev_kg, packed, clear_ticks, pack_at_kg, debris_jump_kg, clear_at_kg, clear_need_ticks)) : Bool}

# LAW: deploy is never chosen before debris has been clear for the required
# number of ticks.
law deploy_is_never_chosen_before_the_clear_wait:
  for health_permille: Nat
  for +debris_kg: Nat
  for debris_prev_kg: Nat
  for packed: Bool
  for clear_ticks: Nat
  for pack_at_kg: Nat
  for debris_jump_kg: Nat
  for clear_at_kg: Nat
  for clear_need_ticks: Nat
  for e: {True{} == Nat.is_lt(clear_ticks, clear_need_ticks) : Bool}
  {False{} == Gates.is_deploy(Gates.shelter_decision(health_permille, debris_kg, debris_prev_kg, packed, clear_ticks, pack_at_kg, debris_jump_kg, clear_at_kg, clear_need_ticks)) : Bool}

# LAW: deploy is never chosen for a unit that is not packed.
law deploy_is_never_chosen_when_deployed:
  for health_permille: Nat
  for +debris_kg: Nat
  for debris_prev_kg: Nat
  for clear_ticks: Nat
  for pack_at_kg: Nat
  for debris_jump_kg: Nat
  for clear_at_kg: Nat
  for clear_need_ticks: Nat
  {False{} == Gates.is_deploy(Gates.shelter_decision(health_permille, debris_kg, debris_prev_kg, False{}, clear_ticks, pack_at_kg, debris_jump_kg, clear_at_kg, clear_need_ticks)) : Bool}

# LAW: a deployed unit at 50% health or more packs when debris is at or above
# the pack level.
law shelter_packs_at_the_pack_level:
  for health_permille: Nat
  for debris_kg: Nat
  for debris_prev_kg: Nat
  for clear_ticks: Nat
  for pack_at_kg: Nat
  for debris_jump_kg: Nat
  for clear_at_kg: Nat
  for clear_need_ticks: Nat
  for e1: {False{} == Nat.is_lt(health_permille, 500n) : Bool}
  for e2: {True{} == Nat.is_ge(debris_kg, pack_at_kg) : Bool}
  {Gates.shelter_decision(health_permille, debris_kg, debris_prev_kg, False{}, clear_ticks, pack_at_kg, debris_jump_kg, clear_at_kg, clear_need_ticks) == Gates.Pack{Gates.Level{}} : Gates.Shelter}

# LAW: a deployed unit at 50% health or more packs when debris, still under the
# pack level, has risen by the jump amount or more since the last reading
# (debris >= previous + jump).
law shelter_packs_on_a_debris_jump:
  for health_permille: Nat
  for debris_kg: Nat
  for debris_prev_kg: Nat
  for clear_ticks: Nat
  for pack_at_kg: Nat
  for debris_jump_kg: Nat
  for clear_at_kg: Nat
  for clear_need_ticks: Nat
  for e1: {False{} == Nat.is_lt(health_permille, 500n) : Bool}
  for e2: {False{} == Nat.is_ge(debris_kg, pack_at_kg) : Bool}
  for e3: {True{} == Nat.is_ge(debris_kg, Nat.add(debris_prev_kg, debris_jump_kg)) : Bool}
  {Gates.shelter_decision(health_permille, debris_kg, debris_prev_kg, False{}, clear_ticks, pack_at_kg, debris_jump_kg, clear_at_kg, clear_need_ticks) == Gates.Pack{Gates.Jump{}} : Gates.Shelter}

# LAW: a deployed unit under 50% health holds at the pack level, and the answer
# says health is why.
law shelter_holds_a_weak_unit_at_the_pack_level:
  for health_permille: Nat
  for debris_kg: Nat
  for debris_prev_kg: Nat
  for clear_ticks: Nat
  for pack_at_kg: Nat
  for debris_jump_kg: Nat
  for clear_at_kg: Nat
  for clear_need_ticks: Nat
  for e1: {True{} == Nat.is_lt(health_permille, 500n) : Bool}
  for e2: {True{} == Nat.is_ge(debris_kg, pack_at_kg) : Bool}
  {Gates.shelter_decision(health_permille, debris_kg, debris_prev_kg, False{}, clear_ticks, pack_at_kg, debris_jump_kg, clear_at_kg, clear_need_ticks) == Gates.Hold{Gates.HealthLow{}} : Gates.Shelter}

# LAW: a deployed unit under 50% health holds on a debris jump, and the answer
# says health is why.
law shelter_holds_a_weak_unit_on_a_debris_jump:
  for health_permille: Nat
  for debris_kg: Nat
  for debris_prev_kg: Nat
  for clear_ticks: Nat
  for pack_at_kg: Nat
  for debris_jump_kg: Nat
  for clear_at_kg: Nat
  for clear_need_ticks: Nat
  for e1: {True{} == Nat.is_lt(health_permille, 500n) : Bool}
  for e2: {False{} == Nat.is_ge(debris_kg, pack_at_kg) : Bool}
  for e3: {True{} == Nat.is_ge(debris_kg, Nat.add(debris_prev_kg, debris_jump_kg)) : Bool}
  {Gates.shelter_decision(health_permille, debris_kg, debris_prev_kg, False{}, clear_ticks, pack_at_kg, debris_jump_kg, clear_at_kg, clear_need_ticks) == Gates.Hold{Gates.HealthLow{}} : Gates.Shelter}

# LAW: a deployed unit holds when debris is under the pack level and has not
# jumped.
law shelter_holds_when_there_is_no_threat:
  for health_permille: Nat
  for debris_kg: Nat
  for debris_prev_kg: Nat
  for clear_ticks: Nat
  for pack_at_kg: Nat
  for debris_jump_kg: Nat
  for clear_at_kg: Nat
  for clear_need_ticks: Nat
  for e1: {False{} == Nat.is_ge(debris_kg, pack_at_kg) : Bool}
  for e2: {False{} == Nat.is_ge(debris_kg, Nat.add(debris_prev_kg, debris_jump_kg)) : Bool}
  {Gates.shelter_decision(health_permille, debris_kg, debris_prev_kg, False{}, clear_ticks, pack_at_kg, debris_jump_kg, clear_at_kg, clear_need_ticks) == Gates.Hold{Gates.NoThreat{}} : Gates.Shelter}

# LAW: packing is not a one-way door. A packed unit deploys when debris is under
# the clear level and has been for the required number of ticks.
law shelter_deploys_when_clear_for_long_enough:
  for health_permille: Nat
  for debris_kg: Nat
  for debris_prev_kg: Nat
  for clear_ticks: Nat
  for pack_at_kg: Nat
  for debris_jump_kg: Nat
  for clear_at_kg: Nat
  for clear_need_ticks: Nat
  for e1: {False{} == Nat.is_ge(debris_kg, clear_at_kg) : Bool}
  for e2: {False{} == Nat.is_lt(clear_ticks, clear_need_ticks) : Bool}
  {Gates.shelter_decision(health_permille, debris_kg, debris_prev_kg, True{}, clear_ticks, pack_at_kg, debris_jump_kg, clear_at_kg, clear_need_ticks) == Gates.Deploy{} : Gates.Shelter}

# LAW: a packed unit holds while debris is at or above the clear level.
law shelter_holds_a_packed_unit_while_debris_is_not_clear:
  for health_permille: Nat
  for debris_kg: Nat
  for debris_prev_kg: Nat
  for clear_ticks: Nat
  for pack_at_kg: Nat
  for debris_jump_kg: Nat
  for clear_at_kg: Nat
  for clear_need_ticks: Nat
  for e1: {True{} == Nat.is_ge(debris_kg, clear_at_kg) : Bool}
  {Gates.shelter_decision(health_permille, debris_kg, debris_prev_kg, True{}, clear_ticks, pack_at_kg, debris_jump_kg, clear_at_kg, clear_need_ticks) == Gates.Hold{Gates.NotClear{}} : Gates.Shelter}

# LAW: a packed unit holds while debris is under the clear level but has not
# been for long enough. These eight laws cover every case, so every input gets
# exactly one answer.
law shelter_holds_a_packed_unit_through_the_clear_wait:
  for health_permille: Nat
  for debris_kg: Nat
  for debris_prev_kg: Nat
  for clear_ticks: Nat
  for pack_at_kg: Nat
  for debris_jump_kg: Nat
  for clear_at_kg: Nat
  for clear_need_ticks: Nat
  for e1: {False{} == Nat.is_ge(debris_kg, clear_at_kg) : Bool}
  for e2: {True{} == Nat.is_lt(clear_ticks, clear_need_ticks) : Bool}
  {Gates.shelter_decision(health_permille, debris_kg, debris_prev_kg, True{}, clear_ticks, pack_at_kg, debris_jump_kg, clear_at_kg, clear_need_ticks) == Gates.Hold{Gates.ClearWait{}} : Gates.Shelter}

# ---------------------------------------------------------------------------
# 3. Borrowing
# ---------------------------------------------------------------------------

# LAW: borrowing is never allowed without human approval. It is denied with
# reason not_approved, whatever the amounts are.
law borrow_without_approval_is_denied:
  for amount: Nat
  for debt: Nat
  for debt_cap: Nat
  for payback_ticks: Nat
  for ticks_left: Nat
  for safety_num: Nat
  for safety_den: Nat
  {Gates.borrow_decision(amount, debt, debt_cap, payback_ticks, ticks_left, safety_num, safety_den, False{}) == Gates.Deny{Gates.NotApproved{}} : Gates.Decision}

# LAW: borrowing is never allowed past the debt cap: when debt plus the amount
# is more than the cap, the loan is not allowed, approved or not.
law borrow_past_the_debt_cap_is_not_allowed:
  for amount: Nat
  for debt: Nat
  for debt_cap: Nat
  for payback_ticks: Nat
  for ticks_left: Nat
  for safety_num: Nat
  for safety_den: Nat
  for human_approved: Bool
  for e: {True{} == Nat.is_gt(Nat.add(debt, amount), debt_cap) : Bool}
  {False{} == Gates.allowed(Gates.borrow_decision(amount, debt, debt_cap, payback_ticks, ticks_left, safety_num, safety_den, human_approved)) : Bool}

# LAW: borrowing is never allowed when payback does not fit in the time left:
# when payback_ticks * safety_num is more than ticks_left * safety_den, the loan
# is not allowed, approved or not.
law borrow_with_slow_payback_is_not_allowed:
  for amount: Nat
  for debt: Nat
  for debt_cap: Nat
  for payback_ticks: Nat
  for ticks_left: Nat
  for safety_num: Nat
  for safety_den: Nat
  for human_approved: Bool
  for e: {True{} == Nat.is_gt(Nat.mul(payback_ticks, safety_num), Nat.mul(ticks_left, safety_den)) : Bool}
  {False{} == Gates.allowed(Gates.borrow_decision(amount, debt, debt_cap, payback_ticks, ticks_left, safety_num, safety_den, human_approved)) : Bool}

# LAW: an approved loan that would take debt past the cap is denied with reason
# debt_cap.
law borrow_approved_past_the_cap_is_denied_for_debt_cap:
  for amount: Nat
  for debt: Nat
  for debt_cap: Nat
  for payback_ticks: Nat
  for ticks_left: Nat
  for safety_num: Nat
  for safety_den: Nat
  for e: {True{} == Nat.is_gt(Nat.add(debt, amount), debt_cap) : Bool}
  {Gates.borrow_decision(amount, debt, debt_cap, payback_ticks, ticks_left, safety_num, safety_den, True{}) == Gates.Deny{Gates.DebtCap{}} : Gates.Decision}

# LAW: an approved loan inside the cap whose payback does not fit in the time
# left is denied with reason payback.
law borrow_approved_with_slow_payback_is_denied_for_payback:
  for amount: Nat
  for debt: Nat
  for debt_cap: Nat
  for payback_ticks: Nat
  for ticks_left: Nat
  for safety_num: Nat
  for safety_den: Nat
  for e1: {False{} == Nat.is_gt(Nat.add(debt, amount), debt_cap) : Bool}
  for e2: {True{} == Nat.is_gt(Nat.mul(payback_ticks, safety_num), Nat.mul(ticks_left, safety_den)) : Bool}
  {Gates.borrow_decision(amount, debt, debt_cap, payback_ticks, ticks_left, safety_num, safety_den, True{}) == Gates.Deny{Gates.Payback{}} : Gates.Decision}

# LAW: the rule is not a wall. An approved loan inside the cap whose payback
# fits in the time left is allowed. Together with the three denial laws this
# gives every input exactly one answer.
law borrow_approved_inside_the_limits_is_allowed:
  for amount: Nat
  for debt: Nat
  for debt_cap: Nat
  for payback_ticks: Nat
  for ticks_left: Nat
  for safety_num: Nat
  for safety_den: Nat
  for e1: {False{} == Nat.is_gt(Nat.add(debt, amount), debt_cap) : Bool}
  for e2: {False{} == Nat.is_gt(Nat.mul(payback_ticks, safety_num), Nat.mul(ticks_left, safety_den)) : Bool}
  {Gates.borrow_decision(amount, debt, debt_cap, payback_ticks, ticks_left, safety_num, safety_den, True{}) == Gates.Allow{} : Gates.Decision}

# LAW: every input gets an answer, and it is allow or a denial for not_approved,
# debt_cap or payback.
law borrow_answers_from_its_own_list:
  for amount: Nat
  for debt: Nat
  for debt_cap: Nat
  for payback_ticks: Nat
  for ticks_left: Nat
  for safety_num: Nat
  for safety_den: Nat
  for human_approved: Bool
  {True{} == Gates.borrow_answer(Gates.borrow_decision(amount, debt, debt_cap, payback_ticks, ticks_left, safety_num, safety_den, human_approved)) : Bool}

# ---------------------------------------------------------------------------
# 4. Irreversible steps
# ---------------------------------------------------------------------------

# LAW: an irreversible step is never allowed while the step it depends on is
# unverified. It is denied with reason unverified_dependency.
# ASSUMPTION TO CONFIRM: "an irreversible step may never ride in the same batch
# as the step it depends on" is read through this law. A receipt can only be
# confirmed after its batch is sent, so a dependency in the same batch is
# unverified and the step is denied. Whether a receipt is confirmed is a fact
# the host supplies; no law here can check it.
law irreversible_step_on_an_unverified_dependency_is_denied:
  {Gates.irreversible_decision(True{}, False{}) == Gates.Deny{Gates.UnverifiedDependency{}} : Gates.Decision}

# LAW: once the receipt of the step it depends on is confirmed, the irreversible
# step is allowed.
law irreversible_step_on_a_verified_dependency_is_allowed:
  {Gates.irreversible_decision(True{}, True{}) == Gates.Allow{} : Gates.Decision}

# LAW: an irreversible step that depends on no earlier step is allowed.
law irreversible_step_without_a_dependency_is_allowed:
  for dependency_verified: Bool
  {Gates.irreversible_decision(False{}, dependency_verified) == Gates.Allow{} : Gates.Decision}

# LAW: every input gets an answer, and it is allow or a denial for
# unverified_dependency.
law irreversible_answers_from_its_own_list:
  for depends_on_step: Bool
  for dependency_verified: Bool
  {True{} == Gates.irreversible_answer(Gates.irreversible_decision(depends_on_step, dependency_verified)) : Bool}

# ---------------------------------------------------------------------------
# 5. Spend reservation
# ---------------------------------------------------------------------------

# LAW: a reservation never takes cash below the floor: when cash is under
# reserved + cost + floor (that is, cash - reserved - cost < floor), it is
# denied with reason insufficient.
law reserve_that_would_break_the_floor_is_denied:
  for cash: Gates.Balance
  for reserved: Nat
  for cost: Nat
  for cash_floor: Nat
  for e: {True{} == Gates.below(cash, Nat.add(Nat.add(reserved, cost), cash_floor)) : Bool}
  {Gates.reserve_decision(cash, reserved, cost, cash_floor) == Gates.Deny{Gates.Insufficient{}} : Gates.Decision}

# LAW: nothing can be reserved from a balance under zero.
law reserve_from_an_overdrawn_balance_is_denied:
  for reserved: Nat
  for cost: Nat
  for cash_floor: Nat
  {Gates.reserve_decision(Gates.Overdrawn{}, reserved, cost, cash_floor) == Gates.Deny{Gates.Insufficient{}} : Gates.Decision}

# LAW: the rule is not a wall. A reservation that leaves the floor intact is
# allowed. With the denial law this gives every input exactly one answer.
law reserve_that_keeps_the_floor_is_allowed:
  for cash: Gates.Balance
  for reserved: Nat
  for cost: Nat
  for cash_floor: Nat
  for e: {False{} == Gates.below(cash, Nat.add(Nat.add(reserved, cost), cash_floor)) : Bool}
  {Gates.reserve_decision(cash, reserved, cost, cash_floor) == Gates.Allow{} : Gates.Decision}

# LAW: the same rule from the outcome side, in plain arithmetic. If a
# reservation is allowed, then what is left after everything reserved and this
# cost are taken out, cash - (reserved + cost), is at least the floor.
law allowed_reservation_leaves_the_floor:
  for +cash: Nat
  for +reserved: Nat
  for +cost: Nat
  for +cash_floor: Nat
  for e: {Gates.Allow{} == Gates.reserve_decision(Gates.Funds{cash}, reserved, cost, cash_floor) : Gates.Decision}
  {True{} == Nat.is_ge(Nat.sub(cash, Nat.add(reserved, cost)), cash_floor) : Bool}

# LAW: every input gets an answer, and it is allow or a denial for insufficient.
law reserve_answers_from_its_own_list:
  for cash: Gates.Balance
  for reserved: Nat
  for cost: Nat
  for cash_floor: Nat
  {True{} == Gates.reserve_answer(Gates.reserve_decision(cash, reserved, cost, cash_floor)) : Bool}

# ---------------------------------------------------------------------------
# 6. Retire
# ---------------------------------------------------------------------------

# LAW: a unit at or above the retire temperature is never left on hold: it is
# packed or scrapped. A unit under this rule therefore leaves service at the
# retire temperature, before it can heat further.
law retire_never_holds_a_hot_unit:
  for +health_permille: Nat
  for temp_k: Nat
  for can_pack: Bool
  for retire_health_permille: Nat
  for retire_temp_k: Nat
  for e: {True{} == Nat.is_ge(temp_k, retire_temp_k) : Bool}
  {False{} == Gates.is_keep(Gates.retire_decision(health_permille, temp_k, can_pack, retire_health_permille, retire_temp_k)) : Bool}

# LAW: a unit under the retire health is never left on hold.
law retire_never_holds_a_worn_unit:
  for health_permille: Nat
  for temp_k: Nat
  for can_pack: Bool
  for retire_health_permille: Nat
  for retire_temp_k: Nat
  for e: {True{} == Nat.is_lt(health_permille, retire_health_permille) : Bool}
  {False{} == Gates.is_keep(Gates.retire_decision(health_permille, temp_k, can_pack, retire_health_permille, retire_temp_k)) : Bool}

# LAW: pack is never chosen when health is under 50% (500 permille), where the
# server refuses to pack.
law retire_never_packs_below_half_health:
  for health_permille: Nat
  for temp_k: Nat
  for can_pack: Bool
  for retire_health_permille: Nat
  for retire_temp_k: Nat
  for e: {True{} == Nat.is_lt(health_permille, 500n) : Bool}
  {False{} == Gates.is_stow(Gates.retire_decision(health_permille, temp_k, can_pack, retire_health_permille, retire_temp_k)) : Bool}

# LAW: pack is never chosen for a unit that cannot pack.
law retire_never_packs_a_unit_that_cannot_pack:
  for +health_permille: Nat
  for temp_k: Nat
  for retire_health_permille: Nat
  for retire_temp_k: Nat
  {False{} == Gates.is_stow(Gates.retire_decision(health_permille, temp_k, False{}, retire_health_permille, retire_temp_k)) : Bool}

# LAW: a hot unit that can pack and is at 50% health or more is packed.
law retire_packs_a_hot_unit_that_can_pack:
  for health_permille: Nat
  for temp_k: Nat
  for retire_health_permille: Nat
  for retire_temp_k: Nat
  for e1: {True{} == Nat.is_ge(temp_k, retire_temp_k) : Bool}
  for e2: {False{} == Nat.is_lt(health_permille, 500n) : Bool}
  {Gates.retire_decision(health_permille, temp_k, True{}, retire_health_permille, retire_temp_k) == Gates.Stow{} : Gates.Retire}

# LAW: a hot unit that cannot pack is scrapped.
law retire_scraps_a_hot_unit_that_cannot_pack:
  for health_permille: Nat
  for temp_k: Nat
  for retire_health_permille: Nat
  for retire_temp_k: Nat
  for e1: {True{} == Nat.is_ge(temp_k, retire_temp_k) : Bool}
  {Gates.retire_decision(health_permille, temp_k, False{}, retire_health_permille, retire_temp_k) == Gates.Scrap{Gates.Hot{}} : Gates.Retire}

# LAW: a hot unit under 50% health is scrapped even if it can pack, because the
# server would refuse the pack.
law retire_scraps_a_hot_unit_too_weak_to_pack:
  for health_permille: Nat
  for temp_k: Nat
  for retire_health_permille: Nat
  for retire_temp_k: Nat
  for e1: {True{} == Nat.is_ge(temp_k, retire_temp_k) : Bool}
  for e2: {True{} == Nat.is_lt(health_permille, 500n) : Bool}
  {Gates.retire_decision(health_permille, temp_k, True{}, retire_health_permille, retire_temp_k) == Gates.Scrap{Gates.Hot{}} : Gates.Retire}

# LAW: a unit under the retire temperature but under the retire health is
# scrapped.
law retire_scraps_a_worn_unit:
  for health_permille: Nat
  for temp_k: Nat
  for can_pack: Bool
  for retire_health_permille: Nat
  for retire_temp_k: Nat
  for e1: {False{} == Nat.is_ge(temp_k, retire_temp_k) : Bool}
  for e2: {True{} == Nat.is_lt(health_permille, retire_health_permille) : Bool}
  {Gates.retire_decision(health_permille, temp_k, can_pack, retire_health_permille, retire_temp_k) == Gates.Scrap{Gates.Worn{}} : Gates.Retire}

# LAW: the rule is not a shredder. A unit under the retire temperature and at or
# above the retire health is left running. These five laws cover every case, so
# every input gets exactly one answer.
law retire_holds_a_unit_inside_both_limits:
  for health_permille: Nat
  for temp_k: Nat
  for can_pack: Bool
  for retire_health_permille: Nat
  for retire_temp_k: Nat
  for e1: {False{} == Nat.is_ge(temp_k, retire_temp_k) : Bool}
  for e2: {False{} == Nat.is_lt(health_permille, retire_health_permille) : Bool}
  {Gates.retire_decision(health_permille, temp_k, can_pack, retire_health_permille, retire_temp_k) == Gates.Keep{} : Gates.Retire}

# ---------------------------------------------------------------------------
# 7. Light
# ---------------------------------------------------------------------------

# LAW: with no reading of the sunlight, nothing is unpacked or built. Not knowing is never "go".
law light_unknown_is_denied:
  for need_ticks: Nat
  {Gates.light_decision(Gates.NoReading{}, need_ticks) == Gates.Deny{Gates.UnknownLight{}} : Gates.Decision}

# LAW: nothing is unpacked or built in the dark.
law light_dark_is_denied:
  for need_ticks: Nat
  {Gates.light_decision(Gates.Dark{}, need_ticks) == Gates.Deny{Gates.NoLight{}} : Gates.Decision}

# LAW: nothing is unpacked or built with less light ahead than it needs to charge.
law light_near_dusk_is_denied:
  for left: Nat
  for need_ticks: Nat
  for e: {True{} == Nat.is_lt(left, need_ticks) : Bool}
  {Gates.light_decision(Gates.Lit{left}, need_ticks) == Gates.Deny{Gates.Dusk{}} : Gates.Decision}

# LAW: with enough light ahead the machine is unpacked: the rule is not a wall.
law light_with_enough_ahead_is_allowed:
  for left: Nat
  for need_ticks: Nat
  for e: {False{} == Nat.is_lt(left, need_ticks) : Bool}
  {Gates.light_decision(Gates.Lit{left}, need_ticks) == Gates.Allow{} : Gates.Decision}

# LAW: a site without nights never waits.
law light_without_nights_is_allowed:
  for need_ticks: Nat
  {Gates.light_decision(Gates.AlwaysLit{}, need_ticks) == Gates.Allow{} : Gates.Decision}

# ---------------------------------------------------------------------------
# 8. Night
# ---------------------------------------------------------------------------

# LAW: a machine that is allowed, and starts the night full, pays its idle draw on every
# tick of a night that is spare_ticks longer than the longest one measured.
law night_allowed_outlasts_the_longest_night_and_the_spare:
  for +battery: Nat
  for +idle: Nat
  for +dark_ticks: Nat
  for +spare_ticks: Nat
  for +e: {Gates.Allow{} == Gates.night_decision(battery, idle, dark_ticks, spare_ticks) : Gates.Decision}
  {True{} == Gates.outlasts(Nat.add(dark_ticks, spare_ticks), battery, idle) : Bool}

# LAW: and so it is alive at dawn of the longest night measured.
law night_allowed_is_alive_at_dawn:
  for +battery: Nat
  for +idle: Nat
  for +dark_ticks: Nat
  for +spare_ticks: Nat
  for +e: {Gates.Allow{} == Gates.night_decision(battery, idle, dark_ticks, spare_ticks) : Gates.Decision}
  {True{} == Gates.outlasts(dark_ticks, battery, idle) : Bool}

# LAW: a machine without a battery is never placed where there is a night.
law night_without_a_battery_is_denied:
  for idle: Nat
  for dark_ticks: Nat
  for spare_ticks: Nat
  {Gates.night_decision(0n, 1n+idle, 1n+dark_ticks, spare_ticks) == Gates.Deny{Gates.NoPower{}} : Gates.Decision}

# LAW: a battery that holds the whole night and the spare is allowed.
law night_with_enough_battery_is_allowed:
  for battery: Nat
  for idle: Nat
  for dark_ticks: Nat
  for spare_ticks: Nat
  for e: {True{} == Nat.is_ge(battery, Nat.mul(Nat.add(dark_ticks, spare_ticks), idle)) : Bool}
  {Gates.night_decision(battery, idle, dark_ticks, spare_ticks) == Gates.Allow{} : Gates.Decision}

# ---------------------------------------------------------------------------
# 8b. Charge before dark
# ---------------------------------------------------------------------------
# From the rule "a site is charged before dark".
# ASSUMPTION TO CONFIRM: charge the site gathers while it rests before dusk counts,
# at the rate the caller gives; the caller must give a low one.

# LAW: a site whose batteries nobody read gets no more machines.
law charge_unknown_is_denied:
  for gain: Nat
  for rest_ticks: Nat
  for cap: Nat
  for draw: Nat
  for dark_ticks: Nat
  for spare_ticks: Nat
  {Gates.charge_decision(Gates.NoGauge{}, gain, rest_ticks, cap, draw, dark_ticks, spare_ticks) == Gates.Deny{Gates.UnknownCharge{}} : Gates.Decision}

# LAW: when adding machines is allowed, what the site holds at dusk pays the draw of all
# of them on every tick of a night that is spare_ticks longer than the longest one.
law charge_allowed_outlasts_the_night_and_the_spare:
  for +kwh: Nat
  for +gain: Nat
  for +rest_ticks: Nat
  for +cap: Nat
  for +draw: Nat
  for +dark_ticks: Nat
  for +spare_ticks: Nat
  for +e: {Gates.Allow{} == Gates.charge_decision(Gates.Stored{kwh}, gain, rest_ticks, cap, draw, dark_ticks, spare_ticks) : Gates.Decision}
  {True{} == Gates.outlasts(Nat.add(dark_ticks, spare_ticks), Gates.at_dusk(kwh, gain, rest_ticks, cap), draw) : Bool}

# LAW: batteries too small for the night are refused, however much sunlight is promised.
law charge_beyond_the_batteries_never_counts:
  for +kwh: Nat
  for +gain: Nat
  for +rest_ticks: Nat
  for +cap: Nat
  for +draw: Nat
  for +dark_ticks: Nat
  for +spare_ticks: Nat
  for +e: {False{} == Nat.is_ge(cap, Nat.mul(Nat.add(dark_ticks, spare_ticks), draw)) : Bool}
  {Gates.charge_decision(Gates.Stored{kwh}, gain, rest_ticks, cap, draw, dark_ticks, spare_ticks) == Gates.Deny{Gates.Uncharged{}} : Gates.Decision}

# LAW: a site that will hold enough at dusk may grow.
law charge_enough_is_allowed:
  for kwh: Nat
  for gain: Nat
  for rest_ticks: Nat
  for cap: Nat
  for draw: Nat
  for dark_ticks: Nat
  for spare_ticks: Nat
  for e: {True{} == Nat.is_ge(Gates.at_dusk(kwh, gain, rest_ticks, cap), Nat.mul(Nat.add(dark_ticks, spare_ticks), draw)) : Bool}
  {Gates.charge_decision(Gates.Stored{kwh}, gain, rest_ticks, cap, draw, dark_ticks, spare_ticks) == Gates.Allow{} : Gates.Decision}

# ---------------------------------------------------------------------------
# 9. Evidence
# ---------------------------------------------------------------------------

# LAW: a mission with no checked assumption does not leave.
law evidence_missing_is_denied:
  {Gates.evidence_decision(Nil{}) == Gates.Deny{Gates.NoEvidence{}} : Gates.Decision}

# LAW: one guess, anywhere in the list, stops the mission.
law evidence_guess_anywhere_is_not_allowed:
  for before: List<&2, Gates.Fact>
  for after: List<&2, Gates.Fact>
  {False{} == Gates.allowed(Gates.evidence_decision(List.append(&2, Gates.Fact, before, Con{Gates.Guess{}, after}))) : Bool}

# LAW: one assumption rosier than its measurement, anywhere in the list, stops the mission.
law evidence_rosier_anywhere_is_not_allowed:
  for before: List<&2, Gates.Fact>
  for after: List<&2, Gates.Fact>
  for +model: Nat
  for +seen: Nat
  for +low_is_safe: Bool
  for e: {True{} == Gates.rosier(low_is_safe, model, seen) : Bool}
  {False{} == Gates.allowed(Gates.evidence_decision(List.append(&2, Gates.Fact, before, Con{Gates.Measured{model, seen, low_is_safe}, after}))) : Bool}

# LAW: when every assumption is cautious or accepted by a person, the mission may leave.
law evidence_all_sound_is_allowed:
  for first: Gates.Fact
  for rest: List<&2, Gates.Fact>
  for e: {True{} == Gates.all_sound(Con{first, rest}) : Bool}
  {Gates.evidence_decision(Con{first, rest}) == Gates.Allow{} : Gates.Decision}

# ---------------------------------------------------------------------------
# 10. Mission budget
# ---------------------------------------------------------------------------

# LAW: whatever flights are asked for, in any number and at any price, the booked total
# never passes the approved amount.
law budget_is_never_passed_by_any_sequence:
  for costs: List<&2, Nat>
  for +b: Gates.Book
  for +granted: Nat
  for +max_usd: Nat
  for e: {True{} == Gates.spent_within(b, max_usd) : Bool}
  {True{} == Gates.spent_within(Gates.fly(costs, b, granted, max_usd), max_usd) : Bool}

# LAW: and never more ships or tankers fly than were approved.
law budget_units_are_never_passed_by_any_sequence:
  for costs: List<&2, Nat>
  for +b: Gates.Book
  for +granted: Nat
  for +max_usd: Nat
  for e: {True{} == Gates.used_within(b, granted) : Bool}
  {True{} == Gates.used_within(Gates.fly(costs, b, granted, max_usd), granted) : Bool}

# LAW: a flight inside both limits is allowed.
law budget_inside_both_limits_is_allowed:
  for used: Nat
  for granted: Nat
  for spent: Nat
  for cost: Nat
  for max_usd: Nat
  for e1: {False{} == Nat.is_ge(used, granted) : Bool}
  for e2: {False{} == Nat.is_lt(max_usd, Nat.add(spent, cost)) : Bool}
  {Gates.spend_decision(used, granted, spent, cost, max_usd) == Gates.Allow{} : Gates.Decision}
