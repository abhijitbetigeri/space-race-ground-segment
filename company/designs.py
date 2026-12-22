"""Station and rocket designs, with the masses and yields the planners reason about."""
from __future__ import annotations

HUB_COMPUTE, HUB_POWER, YARD = "station_compute_v1", "station_power_v1", "station_yard_v1"
STARTER_BP, HEAVY = "bp_starter_lifter_mk1", "lifter_heavy_v1"

# modules; mass in tonnes; output per tick in low orbit at full health
STATIONS = {
    HUB_COMPUTE: {"modules": ["compute_cluster"] * 2 + ["solar_array"] * 4 + ["radiator"] * 2,
                  "mass": 13.2, "list_usd": 256_000, "pflop": 7.4, "mwh": 0.0, "prefix": "cs"},
    HUB_POWER: {"modules": ["solar_power_transmitter", "radiator"],
                "mass": 7.8, "list_usd": 111_000, "pflop": 0.0, "mwh": 1.48, "prefix": "ps"},
    YARD: {"modules": ["shipyard_core", "fabricator", "solar_array", "solar_array", "radiator"],
           "mass": 13.4, "list_usd": 161_000, "pflop": 0.0, "mwh": 0.0, "prefix": "yd"},
}

HEAVY_SPEC = {
    "kind": "design_parametric_vehicle", "name": HEAVY, "frame": "frame_launcher",
    "stages": [
        {"name": "S1", "propellant": "methalox", "propellant_mass_t": 650.0, "engine_count": 19,
         "thrust_per_engine_kn": 1100.0, "nozzle_expansion_ratio": 16.0, "reusable": False},
        {"name": "S2", "propellant": "hydrolox", "propellant_mass_t": 240.0, "engine_count": 6,
         "thrust_per_engine_kn": 600.0, "nozzle_expansion_ratio": 78.0, "reusable": False}],
    "fairing": {"diameter_m": 7.0, "length_m": 20.0, "max_q_pa": 54000.0},
    "solar_area_m2": 14.0, "radiator_area_m2": 12.0, "cargo_capacity_t": 56.0,
}

ROCKETS = {
    STARTER_BP: {"payload": 13.4, "lox": 414.07, "lch4": 90.2, "lh2": 15.73},
    HEAVY: {"payload": 54.5, "lox": 650 * 0.78 + 240 * 0.857, "lch4": 650 * 0.22, "lh2": 240 * 0.143},
}

PRICE = {"lox": 140.4, "lch4": 330.0, "lh2": 616.0, "avionics": 30_000.0, "structural_parts": 3_577.0, "silicon": 1_800.0}
IMPACT = {"lox": 0.00026, "lch4": 0.00026, "lh2": 0.00026, "avionics": 0.0052, "structural_parts": 0.0052, "silicon": 0.0052}


def buy_cost(commodity: str, tonnes: float, mult: float) -> float:
    """Upper estimate of a spot purchase: ask price with the published price impact, plus 8% margin."""
    import math
    return PRICE[commodity] * 1.07 * math.exp(IMPACT[commodity] * tonnes) * tonnes * mult * 1.08


def fuel_actions(rocket: str, node: str) -> list[dict]:
    r, acts = ROCKETS[rocket], []
    for com in ("lox", "lch4", "lh2"):
        left = r[com] * 1.0005 + 0.05
        while left > 1e-6:
            q = min(left, 495.0)
            acts.append({"kind": "spot_trade", "node_id": node, "commodity": com, "delta_tonnes": round(q, 3)})
            left -= q
    return acts


def fuel_cost(rocket: str, mult: float) -> float:
    r = ROCKETS[rocket]
    return sum(buy_cost(com, r[com], mult) for com in ("lox", "lch4", "lh2"))


def kind_of(label: str) -> str | None:
    for name, s in STATIONS.items():
        if (label or "").startswith(s["prefix"] + "-"):
            return name
    return None


def is_rocket(label: str) -> bool:
    return (label or "").startswith(("lift-", "Starter"))
