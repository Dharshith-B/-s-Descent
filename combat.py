"""Combat, XP, item use, stairs, and enemy AI."""

from __future__ import annotations

import random
from dataclasses import dataclass, field

import entities
import fov
import map_gen

MISS_CHANCE = 0.10
AGGRO_RADIUS = 8
LEASH_RADIUS = AGGRO_RADIUS + 4
WAIT_HEAL = 1
RANGED_RANGE = 6
CRIT_MULTIPLIER = 1.5
DIRECTIONS = (
    (1, 0),
    (-1, 0),
    (0, 1),
    (0, -1),
    (1, 1),
    (1, -1),
    (-1, 1),
    (-1, -1),
)


@dataclass(frozen=True)
class CombatEvent:
    kind: str
    text: str


@dataclass
class ActionResult:
    events: list[CombatEvent] = field(default_factory=list)
    consumes_turn: bool = False
    new_floor: bool = False
    open_shop: bool = False


def xp_to_next(level: int) -> int:
    return max(1, 20 * level)


def _is_player(entity: entities.Entity) -> bool:
    return entity.glyph == "@"


def _miss_text(attacker: entities.Entity, defender: entities.Entity) -> str:
    if _is_player(attacker):
        return f"You miss {defender.name}."
    return f"{attacker.name} misses you."


def _hit_text(
    attacker: entities.Entity,
    defender: entities.Entity,
    damage: int,
) -> str:
    if _is_player(attacker):
        return f"You hit {defender.name} for {damage}."
    return f"{attacker.name} hits you for {damage}."


def _weapon_for(
    attacker: entities.Entity,
    player: entities.Player | None,
) -> entities.items.ItemSpec | None:
    if player is not None and attacker is player:
        return player.weapon
    return None


def _roll_damage(
    attacker: entities.Entity,
    defender: entities.Entity,
    rng: random.Random,
    weapon: entities.items.ItemSpec | None,
) -> int:
    if weapon is not None and weapon.damage is not None:
        low, high = weapon.damage
        roll = rng.randint(low, high) + attacker.atk
        armor_pen = weapon.armor_pen
    else:
        roll = attacker.atk + rng.randint(-1, 1)
        armor_pen = 0
    raw_damage = roll - max(0, defender.defense - armor_pen)
    return max(1, raw_damage)


def attack(
    attacker: entities.Entity,
    defender: entities.Entity,
    rng: random.Random,
    *,
    player: entities.Player | None = None,
) -> list[CombatEvent]:
    events: list[CombatEvent] = []
    if not attacker.alive or not defender.alive:
        return events

    weapon = _weapon_for(attacker, player)

    if rng.random() < MISS_CHANCE:
        events.append(CombatEvent("miss", _miss_text(attacker, defender)))
        return events

    damage = _roll_damage(attacker, defender, rng, weapon)
    critical = False
    if weapon is not None and weapon.crit > 0 and rng.random() < weapon.crit:
        damage = max(1, int(round(damage * CRIT_MULTIPLIER)))
        critical = True

    defender.take_damage(damage)
    text = _hit_text(attacker, defender, damage)
    if critical:
        text = f"Critical! {text}"
    events.append(CombatEvent("crit" if critical else "hit", text))

    if (
        weapon is not None
        and weapon.heal_on_hit
        and attacker.hp < attacker.max_hp
    ):
        healed = attacker.heal(weapon.heal_on_hit)
        if healed:
            events.append(
                CombatEvent(
                    "heal",
                    f"Your {weapon.name} drinks {healed} HP from the wound.",
                )
            )

    if not defender.alive and not _is_player(defender):
        events.append(CombatEvent("kill", f"{defender.name} dies."))
        if player is not None and attacker is player:
            events.extend(grant_xp(player, defender.xp_reward))

    return events


def player_attack(
    state: entities.GameState,
    enemy: entities.Entity,
) -> ActionResult:
    """Apply the player's speed/crit/ranged rules to one attack action."""
    player = state.player
    weapon = player.weapon

    if weapon is not None and weapon.ranged:
        if player.arrows <= 0:
            return ActionResult(
                [CombatEvent("info", "You are out of arrows.")],
                consumes_turn=False,
            )
        player.arrows -= 1
        events = [CombatEvent("info", "You loose an arrow.")]
    else:
        events = []

    speed = weapon.speed if weapon is not None else 1.0
    player.attack_charge += max(0.1, speed)
    strikes = int(player.attack_charge + 1e-9)
    if strikes <= 0:
        label = weapon.name if weapon is not None else "fists"
        return ActionResult(
            events + [CombatEvent("info", f"You wind up the {label}.")],
            consumes_turn=True,
        )

    player.attack_charge -= strikes
    for _ in range(strikes):
        if not enemy.alive:
            break
        events.extend(attack(player, enemy, state.rng, player=player))
    return ActionResult(events, consumes_turn=True)


def target_in_line(
    state: entities.GameState,
    dx: int,
    dy: int,
    max_range: int,
    *,
    require_line_of_sight: bool,
) -> entities.Entity | None:
    """First enemy along a straight direction, blocked by walls/corners."""
    player = state.player
    for step in range(1, max_range + 1):
        x = player.x + dx * step
        y = player.y + dy * step
        if not state.dungeon.in_bounds(x, y):
            return None
        enemy = state.entity_at(x, y, include_player=False)
        if enemy is not None:
            if require_line_of_sight:
                if not fov.has_line_of_sight(
                    state.dungeon,
                    (player.x, player.y),
                    (x, y),
                ):
                    return None
            return enemy
        if require_line_of_sight:
            if state.dungeon.opaque(x, y):
                return None
        elif not state.dungeon.walkable(x, y):
            return None
    return None


def grant_xp(
    player: entities.Player,
    amount: int,
) -> list[CombatEvent]:
    events: list[CombatEvent] = []
    player.xp += max(0, int(amount))

    while player.xp >= xp_to_next(player.level):
        player.xp -= xp_to_next(player.level)
        player.level += 1
        player.max_hp += 5
        player.hp = player.max_hp
        player.atk += 1
        if player.level % 2 == 0:
            player.defense += 1
        events.append(
            CombatEvent(
                "level",
                f"You reach level {player.level}! HP restored to "
                f"{player.max_hp}.",
            )
        )

    return events


def quaff_potion(
    player: entities.Player,
    rng: random.Random,
) -> ActionResult:
    if player.potions <= 0:
        return ActionResult(
            [CombatEvent("info", "You have no potions.")],
            consumes_turn=False,
        )
    if player.hp >= player.max_hp:
        return ActionResult(
            [CombatEvent("info", "You are already at full health.")],
            consumes_turn=False,
        )

    player.potions -= 1
    amount = max(5, player.max_hp // 3) + rng.randint(0, 3)
    healed = player.heal(amount)
    return ActionResult(
        [CombatEvent("heal", f"You drink a potion and recover {healed} HP.")],
        consumes_turn=True,
    )


def _diagonal_ok(
    dungeon: map_gen.Dungeon,
    x: int,
    y: int,
    dx: int,
    dy: int,
) -> bool:
    if dx == 0 or dy == 0:
        return True
    return dungeon.walkable(x + dx, y) and dungeon.walkable(x, y + dy)


def player_bump(
    state: entities.GameState,
    dx: int,
    dy: int,
) -> ActionResult:
    player = state.player
    if dx == 0 and dy == 0:
        healed = player.heal(WAIT_HEAL)
        if healed:
            text = f"You rest and recover {healed} HP."
        else:
            text = "You wait."
        return ActionResult(
            [CombatEvent("heal", text)],
            consumes_turn=True,
        )

    nx = player.x + dx
    ny = player.y + dy
    if state.dungeon.shopkeeper == (nx, ny):
        return ActionResult(
            [CombatEvent("shop", "You step up to the shop counter.")],
            consumes_turn=False,
            open_shop=True,
        )

    enemy = state.entity_at(nx, ny, include_player=False)

    if enemy is not None:
        if not _diagonal_ok(state.dungeon, player.x, player.y, dx, dy):
            return ActionResult(
                [CombatEvent("info", "The corner blocks your attack.")],
                consumes_turn=False,
            )
        return player_attack(state, enemy)

    if not state.dungeon.walkable(nx, ny):
        return ActionResult(
            [CombatEvent("info", "You bump the wall.")],
            consumes_turn=False,
        )

    if not _diagonal_ok(state.dungeon, player.x, player.y, dx, dy):
        return ActionResult(
            [CombatEvent("info", "You cannot move diagonally through a corner.")],
            consumes_turn=False,
        )

    weapon = player.weapon
    can_scan = weapon is not None and (weapon.ranged or weapon.reach > 1)
    if can_scan and not (weapon.ranged and player.arrows <= 0):
        max_range = RANGED_RANGE if weapon.ranged else weapon.reach
        target = target_in_line(
            state,
            dx,
            dy,
            max_range,
            require_line_of_sight=weapon.ranged,
        )
        if target is not None:
            return player_attack(state, target)

    player.x = nx
    player.y = ny
    events: list[CombatEvent] = []

    while True:
        item = state.item_at(player.x, player.y)
        if item is None:
            break
        if item.kind == "potion":
            player.potions += item.value
            events.append(CombatEvent("info", "You pick up a potion."))
        elif item.kind == "gold":
            player.gold += item.value
            player.gold_earned += item.value
            events.append(
                CombatEvent("gold", f"You pick up {item.value} gold.")
            )
        else:
            events.append(CombatEvent("info", "You pick up an item."))
        state.remove_item(item)

    return ActionResult(events, consumes_turn=True)


def descend(state: entities.GameState) -> ActionResult:
    player = state.player
    if state.dungeon.glyph(player.x, player.y) != map_gen.STAIRS:
        return ActionResult(
            [CombatEvent("info", "There are no stairs here.")],
            consumes_turn=False,
        )

    messages = state.advance_floor()
    events = [CombatEvent("stairs", message) for message in messages]
    return ActionResult(events, consumes_turn=True, new_floor=True)


def _can_enter(
    state: entities.GameState,
    enemy: entities.Entity,
    x: int,
    y: int,
) -> bool:
    if not state.dungeon.walkable(x, y):
        return False
    if (x, y) == state.dungeon.shopkeeper:
        return False
    if state.player.x == x and state.player.y == y:
        return False
    for other in state.enemies:
        if other is not enemy and other.alive and other.x == x and other.y == y:
            return False
    return True


def _path_field(
    state: entities.GameState,
    max_depth: int,
) -> dict[map_gen.Coord, int]:
    """BFS distance field from the player, limited to ``max_depth`` steps."""
    start = (state.player.x, state.player.y)
    distances: dict[map_gen.Coord, int] = {start: 0}
    queue: list[map_gen.Coord] = [start]
    index = 0

    while index < len(queue):
        x, y = queue[index]
        index += 1
        depth = distances[(x, y)]
        if depth >= max_depth:
            continue

        for step_x, step_y in DIRECTIONS:
            if not _diagonal_ok(state.dungeon, x, y, step_x, step_y):
                continue
            nx = x + step_x
            ny = y + step_y
            if not state.dungeon.walkable(nx, ny):
                continue
            if (nx, ny) in distances:
                continue
            distances[(nx, ny)] = depth + 1
            queue.append((nx, ny))

    return distances


def _step_along_field(
    state: entities.GameState,
    enemy: entities.Entity,
    distances: dict[map_gen.Coord, int],
) -> None:
    current = distances.get((enemy.x, enemy.y))
    if current is None:
        return

    choices: list[tuple[int, int, int]] = []
    for step_x, step_y in DIRECTIONS:
        nx = enemy.x + step_x
        ny = enemy.y + step_y
        distance = distances.get((nx, ny))
        if distance is None or distance >= current:
            continue
        if not _diagonal_ok(state.dungeon, enemy.x, enemy.y, step_x, step_y):
            continue
        if _can_enter(state, enemy, nx, ny):
            choices.append((distance, step_x, step_y))

    if choices:
        choices.sort(key=lambda choice: choice[0])
        _, step_x, step_y = choices[0]
        enemy.x += step_x
        enemy.y += step_y


def enemy_turn(state: entities.GameState) -> list[CombatEvent]:
    events: list[CombatEvent] = []
    player = state.player
    distances: dict[map_gen.Coord, int] | None = None

    for enemy in list(state.enemies):
        if not enemy.alive or not player.alive:
            continue

        dx = player.x - enemy.x
        dy = player.y - enemy.y
        distance = max(abs(dx), abs(dy))

        if distance == 1:
            if _diagonal_ok(
                state.dungeon,
                enemy.x,
                enemy.y,
                dx,
                dy,
            ):
                events.extend(attack(enemy, player, state.rng))
            continue

        if (
            not enemy.aggro
            and distance <= AGGRO_RADIUS
            and fov.has_line_of_sight(
                state.dungeon,
                (enemy.x, enemy.y),
                (player.x, player.y),
            )
        ):
            enemy.aggro = True

        if not enemy.aggro:
            continue

        if distance > LEASH_RADIUS:
            enemy.aggro = False
            continue

        if distances is None:
            distances = _path_field(state, LEASH_RADIUS)

        if (enemy.x, enemy.y) not in distances:
            # The enemy is within straight-line range but behind a wall that
            # makes the walking path too long.  Let it lose interest.
            enemy.aggro = False
            continue

        _step_along_field(state, enemy, distances)

    state.enemies = [enemy for enemy in state.enemies if enemy.alive]

    if not player.alive:
        events.append(
            CombatEvent("death", f"You die on floor {state.floor}.")
        )

    return events
