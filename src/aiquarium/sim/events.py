"""Event stream. Every engine-visible fact is an Event with a monotonic sequence number.

Sequence numbers are assigned when an event is created (``new_event``), so events must be
created in the order they should appear in the log.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from aiquarium.world.model import WorldState


@dataclass(frozen=True)
class Event:
    seq: int
    day: int
    turn: int  # turn index; -1 for night and day-level events; day 0 = run-level
    type: str
    actor: str | None
    payload: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "seq": self.seq,
            "day": self.day,
            "turn": self.turn,
            "type": self.type,
            "actor": self.actor,
            "payload": self.payload,
        }


def new_event(state: WorldState, day: int, turn: int, type_: str, /, actor: str | None = None, **payload: Any) -> Event:
    """Create the next event for ``state`` (advancing ``state.events_count``).

    ``day``, ``turn`` and ``type_`` are positional-only so payload fields may reuse those names
    (e.g. ``night_resolved`` carries ``day=...`` in its payload).
    """
    event = Event(seq=state.events_count, day=day, turn=turn, type=type_, actor=actor, payload=payload)
    state.events_count += 1
    return event
