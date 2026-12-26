"""Small bodies a mission may name: what the scan found becomes a node like those of the catalogue.

Nothing here acts unless the configuration names such a body. A mission to one looks like this:

    {"name": "ast-mine-1", "evidence": "asteroid-mine-ast_c_0048", "kits": ["mn_seed_v3"], "labels": {"mn_seed_v3": "mn-parts-s-951"},
     "from": "leo_freeflyer", "dest": "ast_c_0048", "land": true, "body": "ast_c_0048", "lat": 0.0, "lon": 0.0,
     "cargo": {"structural_parts": 5.0, "avionics": 7.0, "silicon": 3.0}, "keep": {"avionics": 5.0, "silicon": 1.0},
     "cap_usd": 4000000, "max_tankers": 5, "tof_hours": [1000, 11000, 200], "look_ticks": 1500, "max_dv_km_s": 5.5,
     "mine": {"grades": null, "dark_ticks": 28}}

`tof_hours` (least, most, step) is what makes it a flight around the Sun: see routes.py. `dark_ticks` is the Moon's night, although
the catalogue shows none on these bodies: surface sites have nights by the rules. Optional: "route_margin" (1.03), "landing_share"
(0.3 t kept per tonne landed), "landing_burn_t" (1.9: a flight so long that less of the reserve is left to burn is not flown),
"not_before_tick".
"""
from __future__ import annotations

SUN_WM2 = 1361.0            # sunlight at 1 AU; the catalogue's solar_flux of an asteroid is its irradiance over this
MICRO_G = 0.05              # m/s2: below it a landing needs the grapple (physics 4.3)
RADIUS_KM = 0.3             # a scan does not tell the radius. Only the slight pull of the body on a route depends on it


def hottest_k(node):
    """The warmest the ground of a body gets on its whole way round the Sun, or None for one that goes round something else.

    312.3 K at 1 AU and the fourth root of the sunlight fit idle machines at two sites within 2 K (ticks 144675 to 145919)."""
    o = node.get("orbital_elements") or {}
    if node.get("kind") != "asteroid" or not o.get("a") or o.get("e") is None:
        return None
    return 312.3 / (o["a"] * (1.0 - o["e"])) ** 0.5


def node(body):
    """A discovered body in the catalogue's own words. It has no nights as a body; a site on it may (see `site`)."""
    state = body.get("state_vector") or {}
    watts = state.get("irradiance_wm2")
    return {"id": body["id"], "body_id": body["id"], "name": body.get("name"), "kind": "asteroid", "radius_km": body.get("radius_km") or RADIUS_KM,
            "gravity_ms2": body.get("gravity_ms2"), "ambient_temp_k": body.get("ambient_temp_k"), "orbital_elements": body["orbital_elements"],
            "state_vector": state, "solar_flux": None if watts is None else watts / SUN_WM2, "ticks_to_lighting_change": None,
            "ore_left_t": dict(body.get("commodity_reserves_t") or {})}


def wanted(cfg):
    """Bodies named by a mission that flies around the Sun, or by the charge probe."""
    out = {s.get("body") or s["dest"] for s in cfg.get("expeditions") or [] if s.get("tof_hours")}
    q = (cfg.get("trials") or {}).get("colony") or {}
    out |= {b for b in q.get("mines") or ()}                 # our own ships land there, see trials.colony_mines
    return out | ({cfg["charge_probe"]["body"]} if cfg.get("charge_probe") else set())


def nodes(snap, cfg, known):
    """What the catalogue lacks of the bodies in the configuration, and our own landing sites on them."""
    names, found = wanted(cfg), snap.get("discovered_asteroids") or {}
    if not names:
        return {}
    out = {n: node(found[n]) for n in names if n not in known and (found.get(n) or {}).get("orbital_elements")}
    here = {k: (known.get(k) or out.get(k)) for k in names}
    units = snap.get("assemblies") or {}
    places = {a.get("node_id") for a in (units.values() if isinstance(units, dict) else units)} | set(snap.get("inventories") or {})
    for p in places:
        body = str(p).split(":")[1] if str(p).startswith("site:") else None
        if p not in known and here.get(body):
            out[p] = dict(here[body], id=p)
    return out


def micro(spec, known):
    """Does this mission land where a ship floats? Then the other descent program flies it."""
    g = (known.get(spec.get("body") or spec["dest"]) or {}).get("gravity_ms2")
    return bool(spec.get("land") and spec.get("tof_hours") and g is not None and g < MICRO_G)


def lands_softly(cfg, known):
    """Must the descent program for small bodies be registered?"""
    return bool(cfg.get("charge_probe")) or any(micro(s, known) for s in cfg.get("expeditions") or [])


def dark_ticks(planned, there):
    """The night a mine must be built for. A site planned without nights that then announces a change of light is an unknown one."""
    return None if planned == 0 and there.get("ticks_to_lighting_change") is not None else planned


def grades(intel, where):
    """Ore grades of the body a site lies on, as the scan revealed them, or None."""
    body = str(where).split(":")[1] if str(where).startswith("site:") else where
    return ((intel or {}).get(body) or {}).get("revealed_deposits") or None
