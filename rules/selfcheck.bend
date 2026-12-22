# Sample answers computed by calling the decision functions directly, with no
# command-line parsing in between. `bend selfcheck.bend` prints one line per
# sample: "<name> <action> <reason>". tests/test_rules_bridge.py puts the same
# inputs through the Python bridge and compares, which is what catches a field
# sent in the wrong position or a flag encoded the wrong way.
#
# The limits used here are the defaults of limits.json: floor 150000, debt cap
# 600000, debris gate 5000 kg, risk gate 500, pack at 5000 kg, jump 3000 kg,
# clear under 2000 kg for 30 ticks, payback safety 2/1, retire under 250
# permille or at 345 K.
import Base
import ./gates.bend as Gates

def launch(cash_after: Gates.Balance, debris_kg: Nat, risk_permille: Nat, repair_on_site: Bool, units_in_orbit: Nat, trial_passed: Bool) -> String:
  Gates.decision_text(Gates.launch_decision(cash_after, 150000n, debris_kg, 5000n, risk_permille, 500n, repair_on_site, units_in_orbit, trial_passed))

def shelter(health_permille: Nat, debris_kg: Nat, debris_prev_kg: Nat, packed: Bool, clear_ticks: Nat) -> String:
  Gates.shelter_text(Gates.shelter_decision(health_permille, debris_kg, debris_prev_kg, packed, clear_ticks, 5000n, 3000n, 2000n, 30n))

def borrow(amount: Nat, debt: Nat, payback_ticks: Nat, ticks_left: Nat, human_approved: Bool) -> String:
  Gates.decision_text(Gates.borrow_decision(amount, debt, 600000n, payback_ticks, ticks_left, 2n, 1n, human_approved))

def irreversible(depends_on_step: Bool, dependency_verified: Bool) -> String:
  Gates.decision_text(Gates.irreversible_decision(depends_on_step, dependency_verified))

def reserve(cash: Gates.Balance, reserved: Nat, cost: Nat) -> String:
  Gates.decision_text(Gates.reserve_decision(cash, reserved, cost, 150000n))

def retire(health_permille: Nat, temp_k: Nat, can_pack: Bool) -> String:
  Gates.retire_text(Gates.retire_decision(health_permille, temp_k, can_pack, 250n, 345n))

def main() -> IO(Unit):
  do IO<Unit>:
    IO.print("launch_clear " ++ launch(Gates.Funds{400000n}, 1200n, 80n, False{}, 0n, False{}))
    IO.print("launch_at_floor " ++ launch(Gates.Funds{150000n}, 1200n, 80n, False{}, 0n, False{}))
    IO.print("launch_under_floor " ++ launch(Gates.Funds{149999n}, 1200n, 80n, True{}, 0n, True{}))
    IO.print("launch_overdrawn " ++ launch(Gates.Overdrawn{}, 1200n, 80n, True{}, 0n, True{}))
    IO.print("launch_debris_gate " ++ launch(Gates.Funds{400000n}, 5000n, 80n, False{}, 0n, False{}))
    IO.print("launch_under_debris_gate " ++ launch(Gates.Funds{400000n}, 4999n, 80n, False{}, 0n, False{}))
    IO.print("launch_risk_gate " ++ launch(Gates.Funds{400000n}, 1200n, 500n, False{}, 0n, False{}))
    IO.print("launch_under_risk_gate " ++ launch(Gates.Funds{400000n}, 1200n, 499n, False{}, 0n, False{}))
    IO.print("launch_gate_with_repair " ++ launch(Gates.Funds{400000n}, 9000n, 900n, True{}, 0n, False{}))
    IO.print("launch_second_untried " ++ launch(Gates.Funds{400000n}, 1200n, 80n, False{}, 1n, False{}))
    IO.print("launch_second_tried " ++ launch(Gates.Funds{400000n}, 1200n, 80n, False{}, 1n, True{}))
    IO.print("launch_floor_before_debris " ++ launch(Gates.Funds{1000n}, 9000n, 900n, False{}, 3n, False{}))
    IO.print("launch_debris_before_trial " ++ launch(Gates.Funds{400000n}, 9000n, 80n, False{}, 3n, False{}))
    IO.print("shelter_level " ++ shelter(800n, 5000n, 4900n, False{}, 0n))
    IO.print("shelter_jump " ++ shelter(800n, 4000n, 1000n, False{}, 0n))
    IO.print("shelter_small_rise " ++ shelter(800n, 3999n, 1000n, False{}, 0n))
    IO.print("shelter_half_health " ++ shelter(500n, 5000n, 4900n, False{}, 0n))
    IO.print("shelter_weak_level " ++ shelter(499n, 5000n, 4900n, False{}, 0n))
    IO.print("shelter_weak_jump " ++ shelter(499n, 4000n, 1000n, False{}, 0n))
    IO.print("shelter_falling " ++ shelter(800n, 1000n, 4000n, False{}, 0n))
    IO.print("shelter_packed_dirty " ++ shelter(800n, 2000n, 2500n, True{}, 99n))
    IO.print("shelter_packed_early " ++ shelter(800n, 1999n, 2500n, True{}, 29n))
    IO.print("shelter_packed_clear " ++ shelter(800n, 1999n, 2500n, True{}, 30n))
    IO.print("shelter_packed_weak_clear " ++ shelter(100n, 0n, 0n, True{}, 500n))
    IO.print("shelter_packed_level " ++ shelter(900n, 9000n, 1000n, True{}, 0n))
    IO.print("borrow_ok " ++ borrow(100000n, 200000n, 50n, 100n, True{}))
    IO.print("borrow_unapproved " ++ borrow(100000n, 200000n, 50n, 100n, False{}))
    IO.print("borrow_at_cap " ++ borrow(400000n, 200000n, 50n, 100n, True{}))
    IO.print("borrow_over_cap " ++ borrow(400001n, 200000n, 50n, 100n, True{}))
    IO.print("borrow_slow " ++ borrow(100000n, 200000n, 51n, 100n, True{}))
    IO.print("borrow_slow_odd " ++ borrow(100000n, 200000n, 50n, 99n, True{}))
    IO.print("borrow_cap_before_payback " ++ borrow(900000n, 0n, 500n, 10n, True{}))
    IO.print("borrow_unapproved_first " ++ borrow(900000n, 0n, 500n, 10n, False{}))
    IO.print("irreversible_unverified " ++ irreversible(True{}, False{}))
    IO.print("irreversible_verified " ++ irreversible(True{}, True{}))
    IO.print("irreversible_free " ++ irreversible(False{}, False{}))
    IO.print("irreversible_free_verified " ++ irreversible(False{}, True{}))
    IO.print("reserve_ok " ++ reserve(Gates.Funds{400000n}, 100000n, 150000n))
    IO.print("reserve_one_short " ++ reserve(Gates.Funds{400000n}, 100000n, 150001n))
    IO.print("reserve_all_reserved " ++ reserve(Gates.Funds{400000n}, 250000n, 1n))
    IO.print("reserve_overdrawn " ++ reserve(Gates.Overdrawn{}, 0n, 0n))
    IO.print("reserve_under_floor_free " ++ reserve(Gates.Funds{100000n}, 0n, 0n))
    IO.print("retire_fine " ++ retire(900n, 300n, True{}))
    IO.print("retire_hot_packs " ++ retire(500n, 345n, True{}))
    IO.print("retire_hot_weak " ++ retire(499n, 345n, True{}))
    IO.print("retire_hot_cannot_pack " ++ retire(900n, 400n, False{}))
    IO.print("retire_worn " ++ retire(249n, 300n, True{}))
    IO.print("retire_at_retire_health " ++ retire(250n, 344n, False{}))
    IO.print("retire_worn_and_hot " ++ retire(100n, 395n, False{}))
