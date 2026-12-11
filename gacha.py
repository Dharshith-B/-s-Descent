"""Gacha rolls, pity counters, and salvage."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import items

if TYPE_CHECKING:
    import entities

BATCH_SIZE = 10
SINGLE_BASE = 60
SINGLE_PER_FLOOR = 10
RARE_PITY = 10
EPIC_PITY = 50

RARITY_RANK = {rarity: index for index, rarity in enumerate(items.RARITIES)}


def single_cost(floor: int) -> int:
    return SINGLE_BASE + SINGLE_PER_FLOOR * max(0, floor - 1)


def batch_cost(floor: int) -> int:
    """A 10-pull costs nine singles, with a guaranteed Rare+."""
    return single_cost(floor) * (BATCH_SIZE - 1)


@dataclass
class GachaState:
    rare_pity: int = 0
    epic_pity: int = 0
    pulls: int = 0

    def rare_guaranteed(self) -> bool:
        return self.rare_pity >= RARE_PITY

    def epic_guaranteed(self) -> bool:
        return self.epic_pity >= EPIC_PITY

    def pity_text(self) -> str:
        if self.epic_guaranteed():
            return "Epic+ guaranteed on the next pull!"
        if self.rare_guaranteed():
            return "Rare+ guaranteed on the next pull!"
        rare_left = RARE_PITY - self.rare_pity
        epic_left = EPIC_PITY - self.epic_pity
        return f"Pity: Rare+ in {rare_left}, Epic+ in {epic_left}"


@dataclass
class GachaResult:
    spec: items.ItemSpec
    rarity: str


def _forced_minimum(state: GachaState) -> str | None:
    if state.epic_guaranteed():
        return items.EPIC
    if state.rare_guaranteed():
        return items.RARE
    return None


def _record(state: GachaState, rarity: str) -> None:
    state.pulls += 1
    if RARITY_RANK[rarity] >= RARITY_RANK[items.RARE]:
        state.rare_pity = 0
    else:
        state.rare_pity += 1

    if RARITY_RANK[rarity] >= RARITY_RANK[items.EPIC]:
        state.epic_pity = 0
    else:
        state.epic_pity += 1


def roll(
    rng: random.Random,
    floor: int,
    state: GachaState,
    *,
    minimum_rarity: str | None = None,
) -> GachaResult:
    """Roll one item, honouring and updating pity counters."""
    forced = _forced_minimum(state)
    if forced is not None:
        if (
            minimum_rarity is None
            or RARITY_RANK[forced] > RARITY_RANK[minimum_rarity]
        ):
            minimum_rarity = forced

    spec = items.roll_generated(rng, floor, minimum_rarity)
    _record(state, spec.rarity)
    return GachaResult(spec, spec.rarity)


def roll_batch(
    rng: random.Random,
    floor: int,
    state: GachaState,
) -> list[GachaResult]:
    """Roll ten items; the last is at least Rare if none were Rare+."""
    results: list[GachaResult] = []
    has_rare = False
    for index in range(BATCH_SIZE):
        minimum = None
        if index == BATCH_SIZE - 1 and not has_rare:
            minimum = items.RARE
        result = roll(rng, floor, state, minimum_rarity=minimum)
        results.append(result)
        if RARITY_RANK[result.rarity] >= RARITY_RANK[items.RARE]:
            has_rare = True
    return results


def salvage(player: "entities.Player", index: int) -> str:
    """Destroy a generated item for its fixed salvage value."""
    if not 0 <= index < len(player.inventory):
        return "Nothing to salvage."
    spec = player.inventory[index]
    if not spec.generated:
        return f"The {spec.name} is not gacha gear; sell it at a shop."
    value = items.salvage_value(spec)
    player.inventory.pop(index)
    player.gold += value
    return f"You salvage the {spec.name} for {value} gold."
