"""When a body near the Sun in our sky will be without radio.

A site on an asteroid loses contact while the body stands within 3.5 degrees of the Sun, seen from Earth (all contacts read until 25 December fit).
An order that is under way at that moment gets no answer: at tick 162,715 one for ast_s_0030 stopped the whole service for 76 seconds. The mine itself
works on without us. So nothing is ordered there from AHEAD ticks before the loss; afterwards the link the game reports decides, as always."""
from __future__ import annotations

import math

from . import astro

CONE = 3.6                  # degrees; 0.1 more than measured, one to three ticks
AHEAD, STEP = 15, 5         # ticks: an order may rest on a view one round old; ticks between two angles
_SEEN = {}


def angle(node, tick):
    """Degrees between a body that circles the Sun and the Sun, seen from Earth."""
    h = tick * astro.TICK_H
    earth, body = astro._helio("earth", h)[0], astro.node_state({"nodes": [node]}, node["id"], h)[0]
    to, sun = astro._sub(body, earth), tuple(-q for q in earth)
    return math.degrees(math.acos(max(-1.0, min(1.0, astro._dot(to, sun) / astro._norm(to) / astro._norm(sun)))))


def _hidden(node, tick):
    at = node["orbital_elements"]
    key = (node["id"], tick, at.get("a"), at.get("mean_anomaly_0_deg"))
    if key not in _SEEN:
        while len(_SEEN) > 2000:
            _SEEN.pop(next(iter(_SEEN)))
        _SEEN[key] = angle(node, tick) < CONE
    return _SEEN[key]


def fades(node, tick):
    """The body is behind the Sun, or will be within AHEAD ticks. False for all that does not circle the Sun, and where no orbit can be read."""
    at = (node or {}).get("orbital_elements") or {}
    if (node or {}).get("kind") != "asteroid" or at.get("parent", "sun") != "sun":
        return False
    first = tick // STEP * STEP
    try:
        return any(_hidden(node, t) for t in range(first, tick + AHEAD + 1, STEP))
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return False
