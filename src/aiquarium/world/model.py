"""World state dataclasses. Pure data; behaviour lives in world.rules and world.actions."""

from __future__ import annotations

import math
from dataclasses import dataclass, field


def round_half_up(value: float) -> int:
    """Round halves upward (2.5 -> 3); never banker's rounding."""
    return int(math.floor(value + 0.5))


@dataclass
class Personality:
    temperament: list[str]
    values: list[str]
    fear: str
    hidden_goal: str  # never shown to other villagers


@dataclass
class Relationship:  # directed: owner -> other (used from M3)
    trust: int = 0  # -100..100
    resentment: int = 0  # 0..100


@dataclass
class MemoryEntry:  # used from M3
    id: int
    day: int
    turn: int
    kind: str  # self_action | observed | speech_heard | told | summary
    text: str
    about: list[str] = field(default_factory=list)
    source: str = "self"  # "self" | "seen" | "<villager id who told me>"
    salience: int = 1


@dataclass
class Villager:
    id: str
    name: str
    professions: list[str]
    skills: dict[str, int]  # profession name -> 0..primary_skill
    health: int = 100  # 0..100
    wounds: int = 0  # part of health lost to injuries; the only part a healer can restore (D-030)
    hunger: int = 0  # 0..100 (100 = starving)
    satchel: dict[str, int] = field(default_factory=dict)  # M3
    alive: bool = True
    left: bool = False  # migrated away
    hungry_days: int = 0  # consecutive nights ended at hunger 100
    sick: bool = False  # M4
    location: str = "village"  # M3 assigns action sites
    personality: Personality | None = None
    relationships: dict[str, Relationship] = field(default_factory=dict)
    memories: list[MemoryEntry] = field(default_factory=list)

    def is_present(self) -> bool:
        return self.alive and not self.left


@dataclass
class Village:
    name: str
    store: dict[str, int]  # resource name -> amount (from the preset's starting_store)
    tools: list[int]  # remaining durability of each tool


@dataclass
class WorldState:
    seed: int
    starting_population: int
    day: int = 1  # 1-based
    turn: int = 0  # turn index; -1 during night / day-level events
    villagers: list[Villager] = field(default_factory=list)
    village: Village = field(default_factory=lambda: Village("Aiquarium", {}, []))
    events_count: int = 0  # next event seq
    ended: bool = False

    def villager(self, villager_id: str) -> Villager:
        for v in self.villagers:
            if v.id == villager_id:
                return v
        raise KeyError(f"unknown villager id: {villager_id!r}")

    def living(self) -> list[Villager]:
        """Villagers who are alive and have not left, in id order."""
        return [v for v in self.villagers if v.is_present()]
