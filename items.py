"""Item definitions shared by the dungeon, inventory, shop, and gacha."""

from __future__ import annotations

import random
from dataclasses import dataclass, replace

POTION = "potion"
WEAPON = "weapon"
ARMOR = "armor"
ELIXIR = "elixir"
AMMO = "ammo"

COMMON = "common"
UNCOMMON = "uncommon"
RARE = "rare"
EPIC = "epic"
LEGENDARY = "legendary"

RARITIES: tuple[str, ...] = (COMMON, UNCOMMON, RARE, EPIC, LEGENDARY)
RARITY_WEIGHTS: dict[str, int] = {
    COMMON: 60,
    UNCOMMON: 25,
    RARE: 10,
    EPIC: 4,
    LEGENDARY: 1,
}
RARITY_MULT: dict[str, float] = {
    COMMON: 1.00,
    UNCOMMON: 1.15,
    RARE: 1.35,
    EPIC: 1.60,
    LEGENDARY: 2.00,
}
RARITY_SALVAGE: dict[str, int] = {
    COMMON: 8,
    UNCOMMON: 15,
    RARE: 30,
    EPIC: 60,
    LEGENDARY: 120,
}
# Inclusive range of affix count per rarity.
RARITY_AFFIXES: dict[str, tuple[int, int]] = {
    COMMON: (0, 0),
    UNCOMMON: (1, 1),
    RARE: (1, 2),
    EPIC: (2, 2),
    LEGENDARY: (2, 3),
}
AFFIXES: tuple[str, ...] = (
    "Sharp",
    "Swift",
    "Vampiric",
    "Flaming",
    "Guardian",
    "Lucky",
)


@dataclass(frozen=True)
class ItemSpec:
    key: str
    name: str
    kind: str
    price: int
    glyph: str = "!"
    atk: int = 0
    defense: int = 0
    max_hp: int = 0
    min_floor: int = 1
    damage: tuple[int, int] | None = None
    speed: float = 1.0
    crit: float = 0.0
    armor_pen: int = 0
    reach: int = 1
    two_handed: bool = False
    ranged: bool = False
    ammo_key: str | None = None
    ammo: int = 0
    rarity: str = COMMON
    affixes: tuple[str, ...] = ()
    heal_on_hit: int = 0
    generated: bool = False

    @property
    def description(self) -> str:
        parts: list[str] = []
        if self.damage is not None:
            low, high = self.damage
            parts.append(f"{low}-{high} DMG")
        if self.speed != 1.0:
            parts.append(f"x{self.speed:g} SPD")
        if self.crit:
            parts.append(f"{round(self.crit * 100)}% CRIT")
        if self.armor_pen:
            parts.append(f"PEN {self.armor_pen}")
        if self.reach > 1:
            parts.append(f"REACH {self.reach}")
        if self.two_handed:
            parts.append("2H")
        if self.ranged:
            parts.append("RANGED")
        if self.atk:
            parts.append(f"+{self.atk} ATK")
        if self.defense:
            parts.append(f"+{self.defense} DEF")
        if self.max_hp:
            parts.append(f"+{self.max_hp} Max HP")
        if self.ammo:
            parts.append(f"{self.ammo} arrows")
        return ", ".join(parts) if parts else self.kind.capitalize()


POTION_SPEC = ItemSpec(
    "potion", "Healing Potion", POTION, 20, "!", min_floor=1
)
ARROW_SPEC = ItemSpec(
    "arrows", "Quiver of Arrows", AMMO, 10, "/", min_floor=1, ammo=5
)

CATALOG: tuple[ItemSpec, ...] = (
    POTION_SPEC,
    ARROW_SPEC,
    ItemSpec("elixir_hp", "Elixir of Vigor", ELIXIR, 45, "!", max_hp=5, min_floor=2),
    ItemSpec(
        "dagger", "Dagger", WEAPON, 30, ")",
        min_floor=1, damage=(1, 3), speed=1.5, crit=0.20,
    ),
    ItemSpec(
        "shortsword", "Short Sword", WEAPON, 55, ")",
        min_floor=2, damage=(2, 4), speed=1.2, crit=0.10,
    ),
    ItemSpec(
        "sword", "Sword", WEAPON, 85, ")",
        min_floor=3, damage=(3, 6), speed=1.0, crit=0.08,
    ),
    ItemSpec(
        "mace", "Mace", WEAPON, 120, ")",
        min_floor=4, damage=(4, 7), speed=0.9, crit=0.05, armor_pen=2,
    ),
    ItemSpec(
        "spear", "Spear", WEAPON, 110, ")",
        min_floor=4, damage=(3, 5), speed=1.0, crit=0.08, reach=2,
    ),
    ItemSpec(
        "bow", "Bow", WEAPON, 100, ")",
        min_floor=5, damage=(2, 5), speed=1.0, crit=0.10,
        ranged=True, ammo_key="arrows",
    ),
    ItemSpec(
        "axe", "War Axe", WEAPON, 150, ")",
        min_floor=6, damage=(5, 9), speed=0.75, crit=0.05, two_handed=True,
    ),
    ItemSpec(
        "staff", "Staff", WEAPON, 130, ")",
        min_floor=6, damage=(1, 4), speed=1.0, crit=0.05, armor_pen=4,
    ),
    ItemSpec("leather", "Leather Armor", ARMOR, 25, "[", defense=1, min_floor=1),
    ItemSpec("chain", "Chain Mail", ARMOR, 65, "[", defense=3, min_floor=3),
    ItemSpec("plate", "Plate Armor", ARMOR, 130, "[", defense=5, min_floor=6),
)

BY_KEY: dict[str, ItemSpec] = {spec.key: spec for spec in CATALOG}
WEAPONS: tuple[ItemSpec, ...] = tuple(
    spec for spec in CATALOG if spec.kind == WEAPON
)
ARMORS: tuple[ItemSpec, ...] = tuple(
    spec for spec in CATALOG if spec.kind == ARMOR
)


def sell_price(spec: ItemSpec) -> int:
    """Gold the shop pays for an item.

    Generated gacha gear resells for its fixed salvage value, which keeps the
    gacha from becoming a gold loop.
    """
    if spec.generated:
        return salvage_value(spec)
    return max(1, spec.price // 2)


def salvage_value(spec: ItemSpec) -> int:
    """Fixed salvage payout for a generated item."""
    return RARITY_SALVAGE.get(spec.rarity, RARITY_SALVAGE[COMMON])


def pick_rarity(
    rng: random.Random,
    minimum: str | None = None,
) -> str:
    """Weighted rarity roll, optionally restricted to ``minimum`` and above."""
    start = RARITIES.index(minimum) if minimum is not None else 0
    choices = RARITIES[start:]
    total = sum(RARITY_WEIGHTS[rarity] for rarity in choices)
    roll = rng.random() * total
    upto = 0.0
    for rarity in choices:
        upto += RARITY_WEIGHTS[rarity]
        if roll < upto:
            return rarity
    return choices[-1]


def make_generated(
    base: ItemSpec,
    rarity: str,
    rng: random.Random,
) -> ItemSpec:
    """Build a rolled item from an archetype, rarity multiplier, and affixes."""
    mult = RARITY_MULT[rarity]
    damage = base.damage
    if damage is not None:
        low = max(1, round(damage[0] * mult))
        high = max(low, round(damage[1] * mult))
        damage = (low, high)

    defense = round(base.defense * mult)
    price = max(1, round(base.price * mult))
    speed = base.speed
    crit = base.crit
    armor_pen = base.armor_pen
    heal_on_hit = base.heal_on_hit

    low_count, high_count = RARITY_AFFIXES[rarity]
    count = rng.randint(low_count, high_count)
    if base.damage is None:
        # Only Guardian has a meaningful effect on armor.
        affix_pool: tuple[str, ...] = ("Guardian",)
    else:
        affix_pool = AFFIXES
    affixes = tuple(rng.sample(affix_pool, min(count, len(affix_pool))))
    for affix in affixes:
        if affix == "Sharp" and damage is not None:
            damage = (damage[0] + 1, damage[1] + 2)
        elif affix == "Swift":
            speed += 0.15
        elif affix == "Vampiric":
            heal_on_hit += 1
        elif affix == "Flaming" and damage is not None:
            damage = (damage[0] + 1, damage[1] + 2)
        elif affix == "Guardian":
            defense += 1
        elif affix == "Lucky":
            crit += 0.08

    if affixes:
        name = f"{' '.join(affixes)} {base.name}"
    else:
        name = base.name

    return replace(
        base,
        key=f"gen_{base.key}_{rarity}_{rng.randrange(1_000_000)}",
        name=name,
        price=price,
        damage=damage,
        defense=defense,
        speed=round(speed, 2),
        crit=round(crit, 2),
        armor_pen=armor_pen,
        heal_on_hit=heal_on_hit,
        rarity=rarity,
        affixes=affixes,
        generated=True,
    )


def roll_generated(
    rng: random.Random,
    floor: int,
    minimum_rarity: str | None = None,
) -> ItemSpec:
    """Roll one gacha item: 80% weapon, 20% armor."""
    eligible_weapons = [spec for spec in WEAPONS if spec.min_floor <= floor]
    eligible_armors = [spec for spec in ARMORS if spec.min_floor <= floor]
    if not eligible_weapons:
        eligible_weapons = list(WEAPONS)
    if not eligible_armors:
        eligible_armors = list(ARMORS)

    if rng.random() < 0.80:
        base = rng.choice(eligible_weapons)
    else:
        base = rng.choice(eligible_armors)

    rarity = pick_rarity(rng, minimum_rarity)
    return make_generated(base, rarity, rng)


def compare(equipped: ItemSpec | None, candidate: ItemSpec) -> str:
    """Human-readable stat delta between equipped and candidate gear."""
    if candidate.kind not in (WEAPON, ARMOR):
        return ""

    parts: list[str] = []
    if candidate.damage is not None:
        if equipped is None or equipped.damage is None:
            parts.append(
                f"DMG {candidate.damage[0]}-{candidate.damage[1]}"
            )
        else:
            d_low = candidate.damage[0] - equipped.damage[0]
            d_high = candidate.damage[1] - equipped.damage[1]
            parts.append(f"DMG {d_low:+d}..{d_high:+d}")
            if candidate.speed != equipped.speed:
                parts.append(f"SPD {candidate.speed - equipped.speed:+g}")
            crit_delta = round((candidate.crit - equipped.crit) * 100)
            if crit_delta:
                parts.append(f"CRIT {crit_delta:+d}%")
            pen_delta = candidate.armor_pen - equipped.armor_pen
            if pen_delta:
                parts.append(f"PEN {pen_delta:+d}")
            reach_delta = candidate.reach - equipped.reach
            if reach_delta:
                parts.append(f"REACH {reach_delta:+d}")
    defense_delta = candidate.defense - (
        equipped.defense if equipped is not None else 0
    )
    if defense_delta:
        parts.append(f"DEF {defense_delta:+d}")

    if not parts:
        return "Stats are similar to what you have."
    return ", ".join(parts)
