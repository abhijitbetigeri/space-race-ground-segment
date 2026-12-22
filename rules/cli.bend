# Command-line face of gates.bend, for hosts that are not JavaScript.
#
#   rules_cli "<row>" ["<row>" ...]
#
# One argument is one question; one line is printed per argument, in order.
# A row is a rule name and its fields, separated by single spaces:
#
#   launch       cash_after cash_floor debris_kg debris_gate_kg risk_permille risk_gate_permille repair_on_site units_in_orbit trial_passed
#   shelter      health_permille debris_kg debris_prev_kg packed clear_ticks pack_at_kg debris_jump_kg clear_at_kg clear_need_ticks
#   borrow       amount debt debt_cap payback_ticks ticks_left safety_num safety_den human_approved
#   irreversible depends_on_step dependency_verified
#   reserve      cash reserved cost cash_floor
#   retire       health_permille temp_k can_pack retire_health_permille retire_temp_k
#
# The answer is "<action> <reason>", for example "deny cash_floor". A row this
# program cannot read answers "invalid", so a caller can fail closed on that
# row. Nothing here guesses: a flag is exactly 0 or 1, a number is digits only
# and inside its range, and only cash_after and cash may carry a leading "-".
#
# Ranges (they keep every sum and product under the runtime's 2^48 Nat bound):
#   money, kilograms, kelvin, counts   0 .. 10^12
#   ticks                              0 .. 10^9
#   permille                           0 .. 1000
#   safety_num, safety_den             1 .. 100000
import Base
import ./gates.bend as Gates

type Rule is Data:
  KLaunch{}
  KShelter{}
  KBorrow{}
  KIrreversible{}
  KReserve{}
  KRetire{}

def kind_pick(launch: Bool, shelter: Bool, borrow: Bool, irreversible: Bool, reserve: Bool, retire: Bool) -> Maybe<&2, Rule>:
  match launch:
    case True{}:
      Some{KLaunch{}}
    case False{}:
      match shelter:
        case True{}:
          Some{KShelter{}}
        case False{}:
          match borrow:
            case True{}:
              Some{KBorrow{}}
            case False{}:
              match irreversible:
                case True{}:
                  Some{KIrreversible{}}
                case False{}:
                  match reserve:
                    case True{}:
                      Some{KReserve{}}
                    case False{}:
                      match retire:
                        case True{}:
                          Some{KRetire{}}
                        case False{}:
                          None{}

def kind_of(+s: String) -> Maybe<&2, Rule>:
  kind_pick(String.eq(s, "launch"), String.eq(s, "shelter"), String.eq(s, "borrow"), String.eq(s, "irreversible"), String.eq(s, "reserve"), String.eq(s, "retire"))

def flag_pick(is_one: Bool, is_zero: Bool) -> Maybe<&2, Bool>:
  match is_one is_zero:
    case True{} False{}:
      Some{True{}}
    case False{} True{}:
      Some{False{}}
    case _ _:
      None{}

def read_flag(+s: String) -> Maybe<&2, Bool>:
  flag_pick(String.eq(s, "1"), String.eq(s, "0"))

def keep_if(n: Nat, ok: Bool) -> Maybe<&2, Nat>:
  match ok:
    case True{}:
      Some{n}
    case False{}:
      None{}

def in_range(m: Maybe<&2, Nat>, min: Nat, max: Nat) -> Maybe<&2, Nat>:
  match m:
    case Some{+n}:
      keep_if(n, Bool.and(Nat.is_ge(n, min), Nat.is_le(n, max)))
    case None{}:
      None{}

def read_amount(s: String) -> Maybe<&2, Nat>:
  in_range(Nat.read(s), 0n, Nat.mul(1000000n, 1000000n))

def read_ticks(s: String) -> Maybe<&2, Nat>:
  in_range(Nat.read(s), 0n, 1000000000n)

def read_permille(s: String) -> Maybe<&2, Nat>:
  in_range(Nat.read(s), 0n, 1000n)

def read_factor(s: String) -> Maybe<&2, Nat>:
  in_range(Nat.read(s), 1n, 100000n)

def funds(m: Maybe<&2, Nat>) -> Maybe<&2, Gates.Balance>:
  match m:
    case Some{n}:
      Some{Gates.Funds{n}}
    case None{}:
      None{}

def overdrawn_if(ok: Bool) -> Maybe<&2, Gates.Balance>:
  match ok:
    case True{}:
      Some{Gates.Overdrawn{}}
    case False{}:
      None{}

# "-0" is refused: zero is written "0".
def overdrawn(m: Maybe<&2, Nat>) -> Maybe<&2, Gates.Balance>:
  match m:
    case Some{n}:
      overdrawn_if(Nat.is_ge(n, 1n))
    case None{}:
      None{}

def read_balance(s: String) -> Maybe<&2, Gates.Balance>:
  match s:
    case SCon{'-', t}:
      overdrawn(read_amount(t))
    case t:
      funds(read_amount(t))

def run_launch(fields: List<&2, String>) -> Maybe<&2, String>:
  match fields:
    case Con{a, Con{b, Con{c, Con{d, Con{e, Con{f, Con{g, Con{h, Con{i, Nil{}}}}}}}}}}:
      do Maybe<&2, String>:
        cash_after  : Gates.Balance <- read_balance(a)
        cash_floor  : Nat           <- read_amount(b)
        debris_kg   : Nat           <- read_amount(c)
        debris_gate : Nat           <- read_amount(d)
        risk        : Nat           <- read_permille(e)
        risk_gate   : Nat           <- read_permille(f)
        repair      : Bool          <- read_flag(g)
        units       : Nat           <- read_amount(h)
        trial       : Bool          <- read_flag(i)
        return Gates.decision_text(Gates.launch_decision(cash_after, cash_floor, debris_kg, debris_gate, risk, risk_gate, repair, units, trial))
    case _:
      None{}

def run_shelter(fields: List<&2, String>) -> Maybe<&2, String>:
  match fields:
    case Con{a, Con{b, Con{c, Con{d, Con{e, Con{f, Con{g, Con{h, Con{i, Nil{}}}}}}}}}}:
      do Maybe<&2, String>:
        health      : Nat  <- read_permille(a)
        debris_kg   : Nat  <- read_amount(b)
        debris_prev : Nat  <- read_amount(c)
        packed      : Bool <- read_flag(d)
        clear_ticks : Nat  <- read_ticks(e)
        pack_at     : Nat  <- read_amount(f)
        jump        : Nat  <- read_amount(g)
        clear_at    : Nat  <- read_amount(h)
        clear_need  : Nat  <- read_ticks(i)
        return Gates.shelter_text(Gates.shelter_decision(health, debris_kg, debris_prev, packed, clear_ticks, pack_at, jump, clear_at, clear_need))
    case _:
      None{}

def run_borrow(fields: List<&2, String>) -> Maybe<&2, String>:
  match fields:
    case Con{a, Con{b, Con{c, Con{d, Con{e, Con{f, Con{g, Con{h, Nil{}}}}}}}}}:
      do Maybe<&2, String>:
        amount   : Nat  <- read_amount(a)
        debt     : Nat  <- read_amount(b)
        debt_cap : Nat  <- read_amount(c)
        payback  : Nat  <- read_ticks(d)
        left     : Nat  <- read_ticks(e)
        num      : Nat  <- read_factor(f)
        den      : Nat  <- read_factor(g)
        approved : Bool <- read_flag(h)
        return Gates.decision_text(Gates.borrow_decision(amount, debt, debt_cap, payback, left, num, den, approved))
    case _:
      None{}

def run_irreversible(fields: List<&2, String>) -> Maybe<&2, String>:
  match fields:
    case Con{a, Con{b, Nil{}}}:
      do Maybe<&2, String>:
        depends  : Bool <- read_flag(a)
        verified : Bool <- read_flag(b)
        return Gates.decision_text(Gates.irreversible_decision(depends, verified))
    case _:
      None{}

def run_reserve(fields: List<&2, String>) -> Maybe<&2, String>:
  match fields:
    case Con{a, Con{b, Con{c, Con{d, Nil{}}}}}:
      do Maybe<&2, String>:
        cash       : Gates.Balance <- read_balance(a)
        reserved   : Nat           <- read_amount(b)
        cost       : Nat           <- read_amount(c)
        cash_floor : Nat           <- read_amount(d)
        return Gates.decision_text(Gates.reserve_decision(cash, reserved, cost, cash_floor))
    case _:
      None{}

def run_retire(fields: List<&2, String>) -> Maybe<&2, String>:
  match fields:
    case Con{a, Con{b, Con{c, Con{d, Con{e, Nil{}}}}}}:
      do Maybe<&2, String>:
        health        : Nat  <- read_permille(a)
        temp_k        : Nat  <- read_amount(b)
        can_pack      : Bool <- read_flag(c)
        retire_health : Nat  <- read_permille(d)
        retire_temp   : Nat  <- read_amount(e)
        return Gates.retire_text(Gates.retire_decision(health, temp_k, can_pack, retire_health, retire_temp))
    case _:
      None{}

def run(kind: Rule, fields: List<&2, String>) -> Maybe<&2, String>:
  match kind:
    case KLaunch{}:
      run_launch(fields)
    case KShelter{}:
      run_shelter(fields)
    case KBorrow{}:
      run_borrow(fields)
    case KIrreversible{}:
      run_irreversible(fields)
    case KReserve{}:
      run_reserve(fields)
    case KRetire{}:
      run_retire(fields)

def dispatch(kind: Maybe<&2, Rule>, fields: List<&2, String>) -> Maybe<&2, String>:
  match kind:
    case Some{k}:
      run(k, fields)
    case None{}:
      None{}

def parse_row(fields: List<&2, String>) -> Maybe<&2, String>:
  match fields:
    case Con{name, rest}:
      dispatch(kind_of(name), rest)
    case Nil{}:
      None{}

def text_or_invalid(m: Maybe<&2, String>) -> String:
  match m:
    case Some{text}:
      text
    case None{}:
      "invalid"

def decide_row(row: String) -> String:
  text_or_invalid(parse_row(String.split(row, ' ')))

def emit(rows: List<String>) -> IO(Unit):
  match rows:
    case Nil{}:
      IO.pure(Unit, Unit{})
    case Con{row, rest}:
      do IO<Unit>:
        IO.print(decide_row(row))
        emit(rest)

def start(args: List<String>) -> IO(Unit):
  match args:
    case Con{prog, Con{row, rest}}:
      emit(Con{row, rest})
    case _:
      IO.die(Unit, 2, "usage: rules_cli \"<rule> <field> ...\" [more rows]   (see the top of rules/cli.bend)")

def main() -> IO(Unit):
  do IO<Unit>:
    args : List<String> <- IO.args()
    start(args)
