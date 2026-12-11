"""Shop stock generation and buy/sell transactions."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import items

if TYPE_CHECKING:
    import entities

BLACKSMITH = "blacksmith"
APOTHECARY = "apothecary"
GENERAL = "general"
SHOP_TYPES: tuple[str, ...] = (BLACKSMITH, APOTHECARY, GENERAL)
SHOP_TITLES: dict[str, str] = {
    BLACKSMITH: "BLACKSMITH",
    APOTHECARY: "APOTHECARY",
    GENERAL: "GENERAL STORE",
}


@dataclass
class ShopOffer:
    spec: items.ItemSpec
    price: int
    stock: int = 1
    starting_stock: int = 0

    def __post_init__(self) -> None:
        if self.starting_stock == 0:
            self.starting_stock = self.stock


@dataclass
class Shop:
    offers: list[ShopOffer] = field(default_factory=list)
    buyback: list[ShopOffer] = field(default_factory=list)
    kind: str = GENERAL
    restocked: bool = False

    @property
    def title(self) -> str:
        return SHOP_TITLES.get(self.kind, "SHOP")


def shop_price(spec: items.ItemSpec, floor: int) -> int:
    """Gear prices creep up with depth; consumables keep their catalog price."""
    if spec.kind in (items.WEAPON, items.ARMOR):
        factor = 1.0 + 0.06 * max(0, floor - 1)
        return max(1, round(spec.price * factor))
    return spec.price


def _shop_kind(floor: int) -> str:
    """Cycle shop types so every third floor offers a different flavour."""
    tier = max(1, floor // 3)
    return SHOP_TYPES[(tier - 1) % len(SHOP_TYPES)]


def _tier_pool(pool: list[items.ItemSpec], floor: int) -> list[items.ItemSpec]:
    """Prefer deeper-floor gear; fall back to the highest tier available."""
    if not pool:
        return pool
    threshold = max(1, floor - 4)
    deep = [spec for spec in pool if spec.min_floor >= threshold]
    if deep:
        return deep
    highest = max(spec.min_floor for spec in pool)
    return [spec for spec in pool if spec.min_floor >= max(1, highest - 1)]


def _pick(
    pool: list[items.ItemSpec],
    count: int,
    floor: int,
    rng: random.Random,
    chosen: list[items.ItemSpec],
) -> list[items.ItemSpec]:
    candidates = [
        spec
        for spec in _tier_pool(pool, floor)
        if all(spec.key != existing.key for existing in chosen)
    ]
    rng.shuffle(candidates)
    return candidates[:count]


def roll_stock(floor: int, rng: random.Random) -> Shop:
    """Build deterministic, floor-appropriate stock for one shop."""
    available = [spec for spec in items.CATALOG if spec.min_floor <= floor]
    weapons = [spec for spec in available if spec.kind == items.WEAPON]
    armors = [spec for spec in available if spec.kind == items.ARMOR]
    elixirs = [spec for spec in available if spec.kind == items.ELIXIR]

    kind = _shop_kind(floor)
    picks: list[items.ItemSpec] = []

    if kind == BLACKSMITH:
        picks.extend(_pick(weapons, 2, floor, rng, picks))
        picks.extend(_pick(armors, 2, floor, rng, picks))
    elif kind == APOTHECARY:
        picks.extend(_pick(elixirs, 2, floor, rng, picks))
    else:
        picks.extend(_pick(weapons, 1, floor, rng, picks))
        picks.extend(_pick(armors, 1, floor, rng, picks))
        picks.extend(_pick(elixirs, 1, floor, rng, picks))

    offers: list[ShopOffer] = []
    if kind in (APOTHECARY, GENERAL):
        offers.append(
            ShopOffer(
                items.POTION_SPEC,
                items.POTION_SPEC.price,
                stock=4 if kind == APOTHECARY else 2,
            )
        )
    if kind in (BLACKSMITH, GENERAL):
        offers.append(ShopOffer(items.ARROW_SPEC, items.ARROW_SPEC.price, stock=3))

    for spec in picks:
        offers.append(
            ShopOffer(spec, shop_price(spec, floor), stock=1)
        )

    return Shop(offers=offers, kind=kind)


def _cost(offer: ShopOffer, quantity: int) -> int:
    return offer.price * quantity


def _grant(
    player: "entities.Player",
    spec: items.ItemSpec,
    quantity: int,
) -> None:
    if spec.kind == items.POTION:
        player.potions += quantity
    elif spec.kind == items.AMMO:
        player.arrows += spec.ammo * quantity
    else:
        player.inventory.append(spec)


def buy(
    shop: Shop,
    index: int,
    player: "entities.Player",
    quantity: int = 1,
) -> str:
    if not 0 <= index < len(shop.offers):
        return "Nothing to buy."
    offer = shop.offers[index]
    if offer.stock <= 0:
        return f"The {offer.spec.name} is sold out."

    if offer.spec.kind not in (items.POTION, items.AMMO):
        quantity = 1
    quantity = max(1, min(quantity, offer.stock))
    total = _cost(offer, quantity)
    if player.gold < total:
        return f"You need {total} gold for the {offer.spec.name}."

    player.gold -= total
    offer.stock -= quantity
    _grant(player, offer.spec, quantity)
    if quantity == 1:
        return f"You buy the {offer.spec.name} for {total} gold."
    return f"You buy {quantity}x {offer.spec.name} for {total} gold."


def buy_buyback(
    shop: Shop,
    index: int,
    player: "entities.Player",
    quantity: int = 1,
) -> str:
    if not 0 <= index < len(shop.buyback):
        return "Nothing to buy back."
    offer = shop.buyback[index]

    if offer.spec.kind not in (items.POTION, items.AMMO):
        quantity = 1
    quantity = max(1, min(quantity, offer.stock))
    total = _cost(offer, quantity)
    if player.gold < total:
        return f"You need {total} gold to buy that back."

    player.gold -= total
    offer.stock -= quantity
    _grant(player, offer.spec, quantity)
    if offer.stock <= 0:
        shop.buyback.pop(index)
    if quantity == 1:
        return f"You buy back the {offer.spec.name} for {total} gold."
    return f"You buy back {quantity}x {offer.spec.name} for {total} gold."


def _record_buyback(
    shop: Shop | None,
    spec: items.ItemSpec,
    price: int,
    quantity: int = 1,
) -> None:
    if shop is None:
        return
    for offer in shop.buyback:
        if offer.spec is spec and offer.price == price:
            offer.stock += quantity
            return
    shop.buyback.append(ShopOffer(spec, price, stock=quantity))


def sell_potion(
    player: "entities.Player",
    shop: Shop | None = None,
) -> str:
    if player.potions <= 0:
        return "You have no potions to sell."
    player.potions -= 1
    price = items.sell_price(items.POTION_SPEC)
    player.gold += price
    _record_buyback(shop, items.POTION_SPEC, price)
    return f"You sell a Healing Potion for {price} gold."


def sell_inventory(
    player: "entities.Player",
    index: int,
    shop: Shop | None = None,
) -> str:
    if not 0 <= index < len(player.inventory):
        return "Nothing to sell."
    spec = player.inventory.pop(index)
    price = items.sell_price(spec)
    player.gold += price
    _record_buyback(shop, spec, price)
    return f"You sell the {spec.name} for {price} gold."


def restock(shop: Shop) -> str:
    if shop.restocked:
        return "The shopkeeper has nothing more in the back."
    for offer in shop.offers:
        if offer.spec.kind in (items.POTION, items.AMMO):
            offer.stock = offer.starting_stock
    shop.restocked = True
    return "The shopkeeper restocks the shelves."
