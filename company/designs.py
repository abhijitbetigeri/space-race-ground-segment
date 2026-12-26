"""Station and rocket designs, with the masses and yields the planners reason about."""
from __future__ import annotations

HUB_COMPUTE, HUB_POWER, YARD, SCOUT, BANK = "station_compute_v1", "station_power_v1", "station_yard_v1", "scout_survey_v1", "solar_bank_v1"
MINE_KIT = "mn_seed_v3"
STARTER_BP, HEAVY = "bp_starter_lifter_mk1", "lifter_heavy_v1"

# modules; mass in tonnes; output per tick in low orbit at full health
STATIONS = {
    HUB_COMPUTE: {"modules": ["compute_cluster"] * 2 + ["solar_array"] * 4 + ["radiator"] * 2,
                  "mass": 13.2, "list_usd": 256_000, "pflop": 7.4, "mwh": 0.0, "prefix": "cs"},
    HUB_POWER: {"modules": ["solar_power_transmitter", "radiator"],
                "mass": 7.8, "list_usd": 111_000, "pflop": 0.0, "mwh": 1.48, "prefix": "ps"},
    YARD: {"modules": ["shipyard_core", "fabricator", "solar_array", "solar_array", "radiator"],
           "mass": 13.4, "list_usd": 161_000, "pflop": 0.0, "mwh": 0.0, "prefix": "yd",
           "bom": {"structural_parts": 11.0, "avionics": 2.67}},
    BANK: {"modules": ["solar_array"] * 7 + ["radiator"],
           "mass": 9.95, "list_usd": 148_000, "pflop": 0.0, "mwh": 0.0, "prefix": "sb",
           "bom": {"structural_parts": 8.3, "avionics": 1.67}},
    "mn_factory_s_v1": {"frame": "frame_static", "modules": ["fabricator"] * 2 + ["solar_array"] * 2 + ["radiator", "battery_bank"],
               "mass": 15.7, "list_usd": 145_000, "pflop": 0.0, "mwh": 0.0, "prefix": "mnkit"},
    MINE_KIT: {"frame": "frame_static", "modules": ["fabricator", "solar_array", "radiator"] + ["battery_bank"] * 3,
               "mass": 15.35, "list_usd": 126_000, "pflop": 0.0, "mwh": 0.0, "prefix": "mnkit", "bom": {"structural_parts": 11.0, "avionics": 1.69}},
    SCOUT: {"modules": ["sensor_suite", "solar_array", "battery_bank", "radiator"],
            "mass": 7.65, "list_usd": 89_000, "pflop": 0.0, "mwh": 0.0, "prefix": "sc",
            "bom": {"structural_parts": 6.0, "avionics": 1.58}},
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

# The heavy rocket with a heat shield on its upper stage, so the stage can bring cargo home and land on its engines.
RETURN = "lifter_return_v1"


def _return_spec(name, shield_m):
    return dict(HEAVY_SPEC, name=name, heatshield={"diameter_m": shield_m, "ablator_mass_t": 1.5, "lift_to_drag": 0.3, "has_chutes": True})


# Registered so they can be flown on the test stand. Nothing here is used in operations until a planner names it.


def _orbit_spec(name, propellant, tonnes, cargo=40.0):
    """A single stage our yard could build in orbit from parts Earth sells. Registered only: the receipt gives the empty mass and the parts list."""
    return {"kind": "design_parametric_vehicle", "name": name, "frame": "frame_launcher", "vacuum_only": True,
            "stages": [{"name": "M1" if propellant == "methalox" else "K1", "propellant": propellant, "propellant_mass_t": tonnes, "engine_count": 3,
                        "thrust_per_engine_kn": 100.0, "nozzle_expansion_ratio": 120.0, "reusable": False}],
            "solar_area_m2": 14.0, "radiator_area_m2": 12.0, "cargo_capacity_t": cargo}


def _stages(name, *upper):
    """The largest ship for low orbit: a stage holds 650 t at most and every one above it 320 t (docs, StageSpec). One stage of 1,000 t was refused at tick 162,877."""
    d = _orbit_spec(name, "methalox", 650.0)
    return dict(d, stages=d["stages"] + [dict(d["stages"][0], name=f"M{i}", propellant_mass_t=t) for i, t in enumerate(upper, 2)])


PROTOTYPES = [_return_spec(RETURN, 9.0), _return_spec("lifter_return_7m_v1", 7.0), _orbit_spec("methane_ship_450", "methalox", 450.0),
              _orbit_spec("methane_ship_650", "methalox", 650.0), _orbit_spec("kerosene_ship_650", "kerolox", 650.0),
              _orbit_spec("methane_ship_450c", "methalox", 450.0, 56.0), _stages("methane_ship_970", 320.0),
              _stages("methane_ship_1290", 320.0, 320.0),       # its light hull yields little scrap, so it takes the parts along
              _stages("methane_ship_1930", *[320.0] * 4), _stages("methane_ship_2570", *[320.0] * 6)]      # for asteroids beyond 2.5 AU; no mission uses them yet


def _sun_spec(name, **count):
    return {"kind": "register_blueprint", "name": name, "frame": "frame_static", "modules": [m for m, n in count.items() for _ in range(n)]}


# Mine designs for sites in constant sunlight: one battery, the saved tonnes in radiators, because heat holds the v3 set back there.
# Registered ahead of any use, so that the server's answer is known before a ship lands. No mine builds them yet.
PROTOTYPES += [_sun_spec("mn_miner_sun_v1", extractor=6, solar_array=2, radiator=3, battery_bank=1),
               _sun_spec("mn_refinery_sun_v1", processor=4, solar_array=4, radiator=3, battery_bank=1),
               _sun_spec("mn_factory_sun_v1", fabricator=4, solar_array=3, radiator=4, battery_bank=1),
               _sun_spec("mn_miner_sun_s_v1", extractor=2, solar_array=1, radiator=1, battery_bank=1),
               _sun_spec("mn_refinery_sun_s_v1", processor=2, solar_array=2, radiator=2, battery_bank=1),
               _sun_spec("mn_factory_sun_s_v1", fabricator=2, solar_array=2, radiator=2, battery_bank=1)]

STAGE_DRY_T, STAGE_VE = 31.2, 4.548      # the heavy upper stage as the server counts it in orbit; exhaust speed in km/s
DV_FACTOR = 1.01                         # over astro.transfer; the charges on record are within 0.3% of it
LH2_BOILOFF = 0.0023                     # per tick, a little above the published 0.0022
HYDROLOX = {"lox": 0.857, "lh2": 0.143}

ROCKETS = {
    STARTER_BP: {"payload": 13.4, "lox": 414.07, "lch4": 90.2, "lh2": 15.73},
    RETURN: {"payload": 50.0, "lox": 650 * 0.78 + 240 * 0.857, "lch4": 650 * 0.22, "lh2": 240 * 0.143},
    HEAVY: {"payload": 54.5, "lox": 650 * 0.78 + 240 * 0.857, "lch4": 650 * 0.22, "lh2": 240 * 0.143},
}

PRICE = {"lox": 140.4, "lch4": 330.0, "lh2": 616.0, "avionics": 30_000.0, "structural_parts": 3_577.0, "silicon": 1_800.0,
         "refined_rare": 58_500.0, "water_ice": 105.0, "thorium_isotopes": 92_000.0, "zero_g_semiconductors": 138_000.0}
IMPACT = {"lox": 0.00026, "lch4": 0.00026, "lh2": 0.00026, "avionics": 0.0052, "structural_parts": 0.0052, "silicon": 0.0052,
          "refined_rare": 0.0052, "water_ice": 0.0052, "thorium_isotopes": 0.0052, "zero_g_semiconductors": 0.0052}

# made by a shipyard core in orbit, sold on Earth: inputs and output in tonnes per batch, price before our own effect
PRODUCTS = {
    "zero_g_biopharma": {"recipe": "zero_g_biopharma", "inputs": {"refined_rare": 0.25, "silicon": 0.2, "water_ice": 0.8}, "output": 0.45, "usd_per_t": 241_787.0},
    "metals": {"recipe": None, "inputs": {}, "output": 0.0, "usd_per_t": 650.0},       # scrap: worth little, enough to prove the way home
}


def buy_cost(commodity: str, tonnes: float, mult: float) -> float:
    """Upper estimate of a spot purchase: ask price with the published price impact, plus 8% margin."""
    import math
    x = IMPACT[commodity] * tonnes
    if commodity in LIVE:                                   # the impact builds up over the purchase, so its average counts
        return LIVE[commodity] * 1.07 * (math.expm1(x) / x if x > 1e-9 else 1.0) * tonnes * mult * 1.08
    return PRICE[commodity] * 1.07 * math.exp(x) * tonnes * mult * 1.08


LIVE: dict = {}             # today's prices before the port's own factor, from the catalogue; PRICE is the fallback


def live_prices(spot: dict, ports: dict) -> None:
    """Our own steady buying moves the market: oxygen stood at 2.5 times and parts at 2.4 times the list price."""
    LIVE.clear()
    for c in PRICE:
        seen = []
        for port, book in (spot or {}).items():
            p = ports.get(port)
            mult = float((p or {}).get("propellant_cost_mult" if c in ("lox", "lch4", "lh2") else "manufacturing_cost_mult") or 0)
            if mult > 0 and float((book or {}).get(c) or 0) > 0:
                seen.append(float(book[c]) / mult)
        if seen:
            LIVE[c] = max(seen)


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
