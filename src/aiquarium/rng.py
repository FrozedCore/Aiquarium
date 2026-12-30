"""Deterministic random streams.

Rules: never use the global ``random`` module, ``time`` or ``hash()`` inside the simulation.
Every random draw comes from a stream derived from the run seed and a purpose label, so
independent subsystems never reshuffle each other's draws.
"""

from __future__ import annotations

import random


def derive_rng(seed: int, *labels: object) -> random.Random:
    """Return a ``random.Random`` stream for one purpose.

    ``random.Random(str)`` seeds from SHA-512 of the string, which is stable across runs,
    machines and Python versions.  Example labels: ``derive_rng(seed, "turn-order", day, turn)``.
    """
    key = "|".join([str(seed), *(str(label) for label in labels)])
    return random.Random(key)
