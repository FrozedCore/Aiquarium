"""Initial village: names, personalities, profession assignment, starting resources."""

from __future__ import annotations

from aiquarium.presets import Preset
from aiquarium.rng import derive_rng
from aiquarium.world.model import (
    Personality,
    Relationship,
    Village,
    Villager,
    WorldState,
    round_half_up,
)

NAMES = [
    "Aldric", "Berta", "Cedric", "Dagmar", "Edwin", "Freya", "Godwin", "Hilda",
    "Ivo", "Jorunn", "Kenric", "Leofric", "Mabel", "Nesta", "Oswin", "Petra",
    "Quentin", "Rowena", "Sigurd", "Tilda", "Ulric", "Verena", "Wulfric", "Ysolde",
]
TEMPERAMENTS = [
    "stubborn", "kind", "proud", "anxious", "cheerful", "suspicious", "patient", "restless",
    "humble", "bold", "quiet", "sharp-tongued", "generous", "guarded", "playful", "solemn",
]
VALUES = [
    "family", "fairness", "faith", "freedom", "loyalty", "tradition", "honesty", "hard work",
    "community", "prudence", "generosity", "order",
]
FEARS = [
    "being forgotten", "the coming winter", "falling ill", "losing their home", "being called a coward",
    "fire", "hunger", "being alone", "dishonouring their family", "the forest at night",
]
HIDDEN_GOALS = [
    "become the village elder", "keep their family fed through every winter", "own the finest tools in the village",
    "be remembered in songs", "never owe anyone anything", "earn the healer's respect", "build a house of stone",
    "see the village grow to a hundred souls", "find out who really runs this village",
    "leave the village richer than they found it",
]

VILLAGE_NAME = "Aiquarium"


def assign_professions(count: int, professions: list[str], repeat_order: list[str]) -> list[list[str]]:
    """Hand out professions to ``count`` villagers (D-004 / D-024).

    Professions go round-robin to villagers 0..count-1, so with fewer villagers than professions
    the first villagers hold a second (or further) profession. Villagers beyond
    ``len(professions)`` take professions from ``repeat_order`` (cycling).
    """
    assignments: list[list[str]] = [[] for _ in range(count)]
    for idx, profession in enumerate(professions):
        assignments[idx % count].append(profession)
    for k in range(count - len(professions)):
        assignments[len(professions) + k].append(repeat_order[k % len(repeat_order)])
    return assignments


def make_personality(rng) -> Personality:
    return Personality(
        temperament=rng.sample(TEMPERAMENTS, 2),
        values=rng.sample(VALUES, 2),
        fear=rng.choice(FEARS),
        hidden_goal=rng.choice(HIDDEN_GOALS),
    )


def create_world(preset: Preset, seed: int | None = None) -> WorldState:
    """Build the starting world deterministically from a preset and a seed."""
    effective_seed = preset.run.seed if seed is None else seed
    rng = derive_rng(effective_seed, "world")
    pop = preset.population

    names = rng.sample(NAMES, pop.count)
    assignments = assign_professions(pop.count, pop.professions, pop.repeat_order)

    villagers: list[Villager] = []
    for i in range(pop.count):
        professions = list(assignments[i])
        # First profession gets primary_skill, any further profession gets secondary_skill.
        skills = {
            profession: (pop.primary_skill if j == 0 else pop.secondary_skill)
            for j, profession in enumerate(professions)
        }
        villagers.append(
            Villager(
                id=f"v{i + 1:02d}",
                name=names[i],
                professions=professions,
                skills=skills,
                personality=make_personality(rng),
            )
        )

    for v in villagers:
        for other in villagers:
            if other.id != v.id:
                v.relationships[other.id] = Relationship()

    mult = preset.difficulty.starting_resources_multiplier
    store = {res: round_half_up(amount * mult) for res, amount in preset.world.starting_store.items()}
    n_tools = round_half_up(preset.world.starting_tools * mult)
    if preset.world.starting_tools > 0:
        n_tools = max(1, n_tools)
    tools = [preset.world.tool_durability] * n_tools

    return WorldState(
        seed=effective_seed,
        starting_population=pop.count,
        villagers=villagers,
        village=Village(name=VILLAGE_NAME, store=store, tools=tools),
    )
