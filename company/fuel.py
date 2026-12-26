"""Pure upper-stage fuel planning. Quantities are tonnes, time is in simulation ticks."""
import math
from dataclasses import dataclass

from . import designs as D

LANDING_SHARE = 0.51        # what our descent program burns, per tonne landed
MICRO_SHARE = 0.085         # the same for descent_micro_v2, with room: 0.035 was the worst simulated from 100 km, 0.002 on the stand
RESERVE_SHARE = 0.584       # what the server holds back for it: 33.5 t for the stage and 26.2 t, refusal at tick 135790
TANK = D.HEAVY_SPEC["stages"][1]["propellant_mass_t"]
CAP = {c: round(TANK * ratio, 3) for c, ratio in D.HYDROLOX.items()}


@dataclass(frozen=True)
class Ship:
    """What the plans must know about a ship that goes on from low orbit. Masses in tonnes, speeds in km/s."""
    blueprint: str
    dry: float              # empty, as the plans count it
    ve: float               # exhaust speed
    mix: tuple              # ((propellant, share), ...)
    tank: float
    dv_most: float          # no plan above it
    weighed: float          # empty, as the server charged for it
    boil: float = D.LH2_BOILOFF     # of its fuel, per tick, while it waits
    fade: float = 0.0057    # the same on the way, as planned for the landing
    lift: int = 14          # ticks from one tanker to the next
    engine: tuple = ()      # what the engine burns, where the tanks are filled with more fuel than that: only the fuel is lost on the way, the oxygen is not
    room: float = 0.9       # of the tanks a plan may fill
    unproven: bool = False  # nobody has seen the server count all of its tanks: it must say so before fuel is bought

    @property
    def cap(self):
        return {c: round(self.tank * q, 3) for c, q in self.mix}

    @property
    def burns(self):
        """Its fuel, next to the oxygen."""
        return next(c for c, _ in self.mix if c != "lox")

    @property
    def thin(self):
        """The share of its fuel, next to the oxygen, in what the engine burns."""
        return dict(self.engine or self.mix)[self.burns]


CHEMICAL = Ship(D.HEAVY, D.STAGE_DRY_T, D.STAGE_VE, tuple(D.HYDROLOX.items()), TANK, 7.5, 27.35)
# Built by our yard in orbit. Dry mass as the server answered to the design; the exhaust speed is the published 880 s with a nozzle of 120.
NUCLEAR = Ship("nuclear_ship_v1", 42.5, 880 * 1.04 * 9.80665 / 1000, (("lh2", 1.0),), 320.0, 14.0, 42.5)
# Built by our yard from parts and avionics alone. Dry mass by the published floor for a tank built in vacuum, with the 5.1 t the server adds for the
# frame; 378 s with a nozzle of 120. Docked with a full tank it lost at most 0.0006% of its methane per tick (ticks 158,100-158,276): planned with three times that.
# Nobody has watched it on the way: counted there like the oxygen that was watched, twice over.
METHANE = Ship("methane_ship_450c", 24.5, 378 * 1.04 * 9.80665 / 1000, (("lox", 0.78), ("lch4", 0.22)), 450.0, 8.0, 24.5, 0.00002, 0.0014, 28)
# The same ship with a larger tank, for bodies in the inner belt. Dry mass as the server answered to the design (31.80 t); its cargo hold takes 40 t. Six ships were
# watched on the way (tick 161,938): their oxygen stayed as it was, their methane lost 0.0072% to 0.072% per tick. So the methane for the way is carried on top, at twice
# the worst of that, and no oxygen with it. The server accepts loads within 1.5% of the mix. Methane keeps in low orbit, so the tank may be fuller than one of hydrogen.
METHANE_650 = Ship("methane_ship_650", 31.9, METHANE.ve, (("lox", 0.774), ("lch4", 0.226)), 650.0, 8.6, 31.9, 0.00002, 0.0014, 28, (("lox", 0.78), ("lch4", 0.22)), 0.95)
# For the largest bodies, which are farther out: two stages, 650 t and 320 t. Dry mass as the server answered to the design (45.6 t, tick 163,333). Planned as one
# stage, which is the worse case. Whether a flight from orbit may use both tanks is not known: no fuel is bought before the server has named the 970 t.
METHANE_970 = Ship("methane_ship_970", 45.8, METHANE.ve, METHANE_650.mix, 970.0, 9.3, 45.8, 0.00002, 0.0014, 28, METHANE_650.engine, 0.95, True)
# The same with a third stage of 320 t. Each such stage added 13.8 t to the dry mass (31.8 t, 45.6 t); the server named all 970 t of the two-stage ship at tick 164,252.
METHANE_1290 = Ship("methane_ship_1290", 59.8, METHANE.ve, METHANE_650.mix, 1290.0, 10.4, 59.8, 0.00002, 0.0014, 28, METHANE_650.engine, 0.97, True)
SHIPS = {s.blueprint: s for s in (CHEMICAL, NUCLEAR, METHANE, METHANE_650, METHANE_970, METHANE_1290)}
FUELS = ("lox", "lh2", "lch4")


def ship_of(spec):
    """The ship of a mission: the stage that brought its machines up, unless it names another."""
    return SHIPS[(spec or {}).get("ship", D.HEAVY)]


TANKER_LOAD = D.ROCKETS[D.HEAVY]["payload"] - 0.5
# Allow a receipt and a fresh observation before the departure command.
MIN_LEAD = 3
TOP_UP_LEAD = 16
TANKER_LEAD = 14
KG = .001


def floor_kg(value):
    return math.floor(max(0, value) * 1000 + 1e-9) / 1000


def ceil_kg(value):
    return math.ceil(max(0, value) * 1000 - 1e-9) / 1000


def departure_fuel(payload, landing, dv, share=RESERVE_SHARE, margin=1.0, ship=CHEMICAL):
    """Unclipped requirement. A full tank is not a substitute for a feasible trajectory.

    `share` is the landing reserve the server keeps, per tonne that lands: the Moon's, unless it has quoted another for the body.
    `margin` multiplies a delta-v whose charge was never seen, as for a flight around the Sun."""
    if not (0.0 <= share <= 2.0 and 1.0 <= margin <= 2.0):
        raise ValueError("invalid landing share or margin")
    mass = ship.dry + payload
    reserve = share * mass if landing else 0.0
    return reserve + 1.01 * (mass + reserve) * math.expm1(margin * D.DV_FACTOR * dv / ship.ve) + 0.3


@dataclass(frozen=True)
class Plan:
    state: str
    departure_t: float
    target: dict
    reserve: dict
    short: dict
    load: dict
    earliest_lead: int


def plan(payload, landing, dv, wait, aboard, stock, share=RESERVE_SHARE, margin=1.0, ship=CHEMICAL):
    """Project both depot and onboard LH2 losses. Keep the excess in depot until it fits."""
    cap = ship.cap
    if not (math.isfinite(payload) and 0 <= payload <= D.ROCKETS[D.HEAVY]["payload"]
            and math.isfinite(dv) and 0 < dv < 100 and 0 < wait <= 10000):
        raise ValueError("invalid transfer inputs")
    for side in (aboard, stock):
        if any(type(side.get(c)) not in (float, int) or not math.isfinite(side[c]) or side[c] < 0 for c in cap):
            raise ValueError("invalid fuel observation")
    if any(aboard[c] > cap[c] + 1e-8 for c in cap):
        raise ValueError("invalid upper-stage loading")
    burn = departure_fuel(payload, landing, dv, share, margin, ship)
    need = {c: burn * ratio for c, ratio in ship.mix}
    thin = ship.burns
    max_wait = math.floor(math.log((cap[thin] - KG) / need[thin]) / ship.boil)
    need[thin] *= math.exp(ship.boil * wait)
    target = {c: ceil_kg(q) for c,q in need.items()}
    reserve = {c: ceil_kg(target[c] - aboard[c]) for c in cap}
    if not any(reserve.values()):
        return Plan("ready", burn, target, reserve, {}, {}, max_wait)
    if max_wait < MIN_LEAD or target.get("lox", 0.0) > cap.get("lox", 0.0):
        return Plan("infeasible", burn, target, {}, {}, {}, max_wait)
    # Never call a tanker when even a local top-up would be too late.
    if wait < MIN_LEAD:
        return Plan("missed", burn, target, {}, {}, {}, max_wait)
    short = {c: ceil_kg(reserve[c] - stock[c]) for c in cap if reserve[c] > stock[c] + 1e-9}
    if short:
        return Plan("supply", burn, target, reserve, short, {}, max_wait)
    if wait > min(TOP_UP_LEAD, max_wait):
        return Plan("wait", burn, target, reserve, {}, {}, max_wait)
    # Limit both the requested margin and the final onboard amount. Leave one kg
    # for quantization and allow a tick of boil-off before execution at the depot.
    load = {}
    for c in cap:
        if reserve[c]:
            available = stock[c] * (math.exp(-ship.boil) if c == thin else 1)
            q = floor_kg(min(available, min(target[c]*1.05, cap[c]-KG) - aboard[c]))
            if q:
                load[c] = q
    if any(aboard[c] + load.get(c, 0) + 1e-9 < need[c] for c in cap):
        return Plan("wait", burn, target, reserve, {}, {}, max_wait)
    return Plan("load", burn, target, reserve, {}, load, max_wait)


def tanker(short, wait):
    """Deliver oxygen first, then hydrogen close to departure. Never round above payload."""
    if not short:
        return {}
    trips = math.ceil(sum(short.values()) / TANKER_LOAD)
    if wait > MIN_LEAD + (trips + 1) * TANKER_LEAD or wait < MIN_LEAD:
        return {}
    cargo = {}
    for c in ("lox", "lh2"):
        if short.get(c, 0) <= 0:
            continue
        # LH2 is already priced in current-tick tonnes including waiting losses.
        order = ceil_kg(short[c] * 1.03 + 0.1)
        q = min(order, floor_kg(TANKER_LOAD - sum(cargo.values())))
        if q:
            cargo[c] = q
    return cargo


def supply_schedule(short, now, departure, remaining):
    """Latest nominal dispatch ticks for a shadow review. Reforecast at every load."""
    if any(k not in CAP or not math.isfinite(q) or q < 0 for k, q in short.items()):
        raise ValueError("invalid tanker deficit")
    trips = math.ceil(sum(short.values()) / TANKER_LOAD)
    latest = departure - MIN_LEAD - trips*TANKER_LEAD
    if departure <= now:
        return "Window elapsed", []
    if not trips:
        return "No supply required", []
    if trips > remaining:
        return "Tanker limit", []
    if latest < now:
        return "Insufficient delivery time", []
    return "Review supply", [latest+i*TANKER_LEAD for i in range(trips)]
