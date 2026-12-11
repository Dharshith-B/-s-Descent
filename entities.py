"""Entities, items, and the central game state."""

from __future__ import annotations

import random
from dataclasses import dataclass, field

import gacha
import items
import map_gen
import shop


@dataclass
class Entity:
    x: int
    y: int
    glyph: str
    name: str
    hp: int
    max_hp: int
    atk: int
    defense: int
    xp_reward: int = 0
    alive: bool = True
    aggro: bool = False

    def take_damage(self, amount: int) -> int:
        amount = max(0, int(amount))
        before = self.hp
        self.hp = max(0, self.hp - amount)
        if self.hp == 0:
            self.alive = False
        return before - self.hp

    def heal(self, amount: int) -> int:
        amount = max(0, int(amount))
        before = self.hp
        self.hp = min(self.max_hp, self.hp + amount)
        return self.hp - before


@dataclass
class Player(Entity):
    level: int = 1
    xp: int = 0
    gold: int = 0
    gold_earned: int = 0
    potions: int = 1
    arrows: int = 5
    attack_charge: float = 1.0
    floor: int = 1
    inventory: list[items.ItemSpec] = field(default_factory=list)
    weapon: items.ItemSpec | None = None
    armor: items.ItemSpec | None = None

    @classmethod
    def create(cls) -> "Player":
        return cls(
            x=0,
            y=0,
            glyph="@",
            name="You",
            hp=20,
            max_hp=20,
            atk=5,
            defense=1,
        )

    def equip(self, spec: items.ItemSpec) -> str:
        notes: list[str] = []
        if spec.kind == items.WEAPON:
            if self.weapon is not None:
                old = self.weapon
                self.atk -= old.atk
                self.defense -= old.defense
                self.inventory.append(old)
                notes.append(f"You stow the {old.name}.")
            if spec.two_handed and self.armor is not None:
                old_armor = self.armor
                self.defense -= old_armor.defense
                self.inventory.append(old_armor)
                notes.append(
                    f"You take off the {old_armor.name} to grip the "
                    f"{spec.name} two-handed."
                )
                self.armor = None
            self.weapon = spec
            self.atk += spec.atk
            self.defense += spec.defense
            self.attack_charge = 1.0
            notes.append(f"You wield the {spec.name} ({spec.description}).")
            return " ".join(notes)
        if spec.kind == items.ARMOR:
            if self.weapon is not None and self.weapon.two_handed:
                old_weapon = self.weapon
                self.atk -= old_weapon.atk
                self.defense -= old_weapon.defense
                self.inventory.append(old_weapon)
                notes.append(f"You stow the {old_weapon.name}.")
                self.weapon = None
                self.attack_charge = 1.0
            if self.armor is not None:
                old_armor = self.armor
                self.defense -= old_armor.defense
                self.inventory.append(old_armor)
                notes.append(f"You remove the {old_armor.name}.")
            self.armor = spec
            self.defense += spec.defense
            notes.append(f"You wear the {spec.name} (+{spec.defense} DEF).")
            return " ".join(notes)
        return f"You can't equip the {spec.name}."

    def unequip_weapon(self) -> str | None:
        if self.weapon is None:
            return None
        spec = self.weapon
        self.atk -= spec.atk
        self.defense -= spec.defense
        self.weapon = None
        self.attack_charge = 1.0
        self.inventory.append(spec)
        return f"You stow the {spec.name}."

    def unequip_armor(self) -> str | None:
        if self.armor is None:
            return None
        spec = self.armor
        self.defense -= spec.defense
        self.armor = None
        self.inventory.append(spec)
        return f"You remove the {spec.name}."

    def use_inventory_item(self, index: int) -> str:
        if not 0 <= index < len(self.inventory):
            return "You have nothing to use."
        spec = self.inventory[index]
        if spec.kind in (items.WEAPON, items.ARMOR):
            self.inventory.pop(index)
            return self.equip(spec)
        if spec.kind == items.ELIXIR:
            self.inventory.pop(index)
            self.max_hp += spec.max_hp
            self.hp = min(self.max_hp, self.hp + spec.max_hp)
            return (
                f"You drink the {spec.name}. "
                f"Max HP +{spec.max_hp}."
            )
        return f"You can't use the {spec.name}."


@dataclass
class Item:
    x: int
    y: int
    kind: str  # "potion" | "gold"
    value: int = 1

    @property
    def glyph(self) -> str:
        return "!" if self.kind == "potion" else "$"


@dataclass(frozen=True)
class EnemySpec:
    name: str
    glyph: str
    hp: int
    atk: int
    defense: int
    xp: int
    min_floor: int


ENEMY_SPECS: tuple[EnemySpec, ...] = (
    EnemySpec("Rat", "r", 3, 2, 0, 5, 1),
    EnemySpec("Goblin", "g", 6, 3, 0, 10, 2),
    EnemySpec("Orc", "o", 11, 5, 1, 20, 4),
    EnemySpec("Wraith", "W", 16, 7, 2, 35, 6),
)


@dataclass
class GameState:
    dungeon: map_gen.Dungeon
    player: Player
    enemies: list[Entity]
    items: list[Item]
    visible: set[map_gen.Coord]
    log: list[str]
    floor: int
    turn: int
    running: bool
    rng: random.Random
    shop: shop.Shop | None = None
    gacha_rng: random.Random = field(default_factory=random.Random)
    gacha_state: gacha.GachaState = field(default_factory=gacha.GachaState)

    @classmethod
    def new(cls, seed: int | None = None) -> "GameState":
        rng = random.Random(seed)
        gacha_seed = (
            random.SystemRandom().randrange(2**63)
            if seed is None
            else seed ^ 0x5EEDC0DE
        )
        dungeon = map_gen.generate(
            map_gen.DEFAULT_WIDTH,
            map_gen.DEFAULT_HEIGHT,
            1,
            rng,
        )
        player = Player.create()
        player.x, player.y = dungeon.start
        player.floor = 1
        enemies, items = spawn_floor(
            dungeon,
            1,
            rng,
            player_start=dungeon.start,
        )
        return cls(
            dungeon=dungeon,
            player=player,
            enemies=enemies,
            items=items,
            visible=set(),
            log=["You enter the dungeon."],
            floor=1,
            turn=0,
            running=True,
            rng=rng,
            shop=shop.roll_stock(1, rng) if dungeon.shopkeeper else None,
            gacha_rng=random.Random(gacha_seed),
        )

    def message(self, text: str) -> None:
        self.log.append(text)
        if len(self.log) > 4:
            del self.log[:-4]

    def entity_at(
        self,
        x: int,
        y: int,
        *,
        include_player: bool = True,
    ) -> Entity | None:
        if include_player and self.player.alive:
            if self.player.x == x and self.player.y == y:
                return self.player
        for enemy in self.enemies:
            if enemy.alive and enemy.x == x and enemy.y == y:
                return enemy
        return None

    def item_at(self, x: int, y: int) -> Item | None:
        for item in self.items:
            if item.x == x and item.y == y:
                return item
        return None

    def remove_item(self, item: Item) -> None:
        self.items = [existing for existing in self.items if existing is not item]

    def advance_floor(self) -> list[str]:
        width = self.dungeon.width
        height = self.dungeon.height
        self.floor += 1
        self.dungeon = map_gen.generate(width, height, self.floor, self.rng)
        self.player.x, self.player.y = self.dungeon.start
        self.player.floor = self.floor
        self.enemies, self.items = spawn_floor(
            self.dungeon,
            self.floor,
            self.rng,
            player_start=self.dungeon.start,
        )
        self.shop = (
            shop.roll_stock(self.floor, self.rng)
            if self.dungeon.shopkeeper
            else None
        )
        self.visible.clear()
        return [f"You descend to floor {self.floor}."]


def make_enemy(
    spec: EnemySpec,
    x: int,
    y: int,
    floor: int,
    rng: random.Random,
) -> Entity:
    hp = spec.hp + (floor - 1) // 2
    atk = spec.atk + (floor - 1) // 3
    return Entity(
        x=x,
        y=y,
        glyph=spec.glyph,
        name=spec.name,
        hp=hp,
        max_hp=hp,
        atk=atk,
        defense=spec.defense,
        xp_reward=spec.xp,
    )


def spawn_floor(
    dungeon: map_gen.Dungeon,
    floor: int,
    rng: random.Random,
    *,
    player_start: map_gen.Coord,
) -> tuple[list[Entity], list[Item]]:
    enemies: list[Entity] = []
    items: list[Item] = []
    occupied: set[map_gen.Coord] = {player_start, dungeon.stairs}
    if dungeon.shopkeeper is not None:
        occupied.add(dungeon.shopkeeper)

    available_specs = [spec for spec in ENEMY_SPECS if spec.min_floor <= floor]
    if not available_specs:
        available_specs = [ENEMY_SPECS[0]]

    enemy_count = min(14, 4 + floor)
    for _ in range(enemy_count):
        position = map_gen.random_floor_tile(
            dungeon,
            rng,
            exclude=occupied,
            min_distance_from=player_start,
            min_distance=8,
        )
        if position is None:
            break
        spec = rng.choice(available_specs)
        enemies.append(make_enemy(spec, position[0], position[1], floor, rng))
        occupied.add(position)

    potion_count = min(6, max(2, 2 + floor // 2))
    for _ in range(potion_count):
        position = map_gen.random_floor_tile(dungeon, rng, exclude=occupied)
        if position is None:
            break
        items.append(Item(position[0], position[1], "potion", 1))
        occupied.add(position)

    gold_count = 3 + floor // 2
    for _ in range(gold_count):
        position = map_gen.random_floor_tile(dungeon, rng, exclude=occupied)
        if position is None:
            break
        value = rng.randint(3, 8) * max(1, floor)
        items.append(Item(position[0], position[1], "gold", value))
        occupied.add(position)

    return enemies, items
