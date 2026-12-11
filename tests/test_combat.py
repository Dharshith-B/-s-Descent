import pathlib
import sys
import unittest
from types import SimpleNamespace

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import combat
import entities
import items
import map_gen


class FixedRng:
    def __init__(self, randoms: list[float], ints: list[int]) -> None:
        self.randoms = list(randoms)
        self.ints = list(ints)

    def random(self) -> float:
        return self.randoms.pop(0)

    def randint(self, low: int, high: int) -> int:
        value = self.ints.pop(0)
        return max(low, min(high, value))


def make_enemy(
    hp: int = 100,
    defense: int = 0,
) -> entities.Entity:
    return entities.Entity(
        x=1,
        y=0,
        glyph="r",
        name="Rat",
        hp=hp,
        max_hp=hp,
        atk=2,
        defense=defense,
    )


class CombatTests(unittest.TestCase):
    def setUp(self) -> None:
        self.player = entities.Player.create()

    def test_weapon_damage_range_adds_base_atk(self) -> None:
        self.player.weapon = items.BY_KEY["dagger"]
        enemy = make_enemy()
        rng = FixedRng([0.5, 0.9], [1])
        events = combat.attack(self.player, enemy, rng, player=self.player)
        self.assertEqual(enemy.hp, 100 - 6)
        self.assertIn("6", events[0].text)

    def test_critical_hit_multiplies_damage(self) -> None:
        self.player.weapon = items.BY_KEY["dagger"]
        enemy = make_enemy()
        rng = FixedRng([0.5, 0.0], [1])
        events = combat.attack(self.player, enemy, rng, player=self.player)
        self.assertEqual(enemy.hp, 100 - 9)
        self.assertTrue(events[0].text.startswith("Critical!"))

    def test_armor_penetration_ignores_defense(self) -> None:
        self.player.weapon = items.BY_KEY["mace"]
        enemy = make_enemy(defense=2)
        rng = FixedRng([0.5, 0.9], [4])
        combat.attack(self.player, enemy, rng, player=self.player)
        # 4 (roll) + 5 (atk) - max(0, 2 - 2) = 9
        self.assertEqual(enemy.hp, 100 - 9)

    def test_miss_does_not_roll_damage(self) -> None:
        self.player.weapon = items.BY_KEY["dagger"]
        enemy = make_enemy()
        rng = FixedRng([0.05], [])
        events = combat.attack(self.player, enemy, rng, player=self.player)
        self.assertEqual(enemy.hp, 100)
        self.assertEqual(events[0].kind, "miss")

    def test_fast_weapon_grants_extra_attack(self) -> None:
        self.player.weapon = items.BY_KEY["dagger"]
        enemy = make_enemy(hp=200)
        state = SimpleNamespace(player=self.player, rng=FixedRng(
            [0.5, 0.9, 0.5, 0.9], [1, 1]
        ))
        result = combat.player_attack(state, enemy)
        self.assertTrue(result.consumes_turn)
        hits = [event for event in result.events if event.kind == "hit"]
        self.assertEqual(len(hits), 2)

    def test_slow_weapon_can_skip_a_turn(self) -> None:
        self.player.weapon = items.BY_KEY["axe"]
        self.player.attack_charge = 0.0
        enemy = make_enemy()
        state = SimpleNamespace(player=self.player, rng=FixedRng([], []))
        result = combat.player_attack(state, enemy)
        self.assertTrue(result.consumes_turn)
        self.assertEqual(result.events[0].kind, "info")
        self.assertIn("wind up", result.events[0].text)

    def test_ranged_weapon_requires_ammo(self) -> None:
        self.player.weapon = items.BY_KEY["bow"]
        self.player.arrows = 0
        enemy = make_enemy()
        state = SimpleNamespace(player=self.player, rng=FixedRng([], []))
        result = combat.player_attack(state, enemy)
        self.assertFalse(result.consumes_turn)
        self.assertIn("out of arrows", result.events[0].text)

        self.player.arrows = 1
        self.player.attack_charge = 0.0
        state.rng = FixedRng([0.5, 0.9], [2])
        result = combat.player_attack(state, enemy)
        self.assertTrue(result.consumes_turn)
        self.assertEqual(self.player.arrows, 0)


class ReachTests(unittest.TestCase):
    def _open_line(self, state: entities.GameState) -> tuple[int, int]:
        dungeon = state.dungeon
        for y in range(1, dungeon.height - 1):
            for x in range(1, dungeon.width - 2):
                if all(dungeon.walkable(x + offset, y) for offset in range(3)):
                    return x, y
        self.fail("no open horizontal corridor")

    def test_reach_hits_target_two_tiles_away(self) -> None:
        state = entities.GameState.new(1)
        x, y = self._open_line(state)
        state.player.x, state.player.y = x, y
        state.player.weapon = items.BY_KEY["spear"]
        enemy = make_enemy()
        enemy.x, enemy.y = x + 2, y
        state.enemies = [enemy]
        self.assertIs(
            combat.target_in_line(
                state, 1, 0, 2, require_line_of_sight=False
            ),
            enemy,
        )

    def test_wall_blocks_reach(self) -> None:
        state = entities.GameState.new(1)
        x, y = self._open_line(state)
        state.player.x, state.player.y = x, y
        enemy = make_enemy()
        enemy.x, enemy.y = x + 2, y
        state.enemies = [enemy]
        state.dungeon.set_tile(x + 1, y, map_gen.WALL)
        self.assertIsNone(
            combat.target_in_line(
                state, 1, 0, 2, require_line_of_sight=False
            )
        )

    def test_empty_bow_allows_movement(self) -> None:
        state = entities.GameState.new(1)
        x, y = self._open_line(state)
        state.player.x, state.player.y = x, y
        state.player.weapon = items.BY_KEY["bow"]
        state.player.arrows = 0
        enemy = make_enemy()
        enemy.x, enemy.y = x + 2, y
        state.enemies = [enemy]

        result = combat.player_bump(state, 1, 0)
        self.assertTrue(result.consumes_turn)
        self.assertEqual(state.player.x, x + 1)
        self.assertEqual(state.player.arrows, 0)

    def test_bow_spends_arrow_instead_of_moving(self) -> None:
        state = entities.GameState.new(1)
        x, y = self._open_line(state)
        state.player.x, state.player.y = x, y
        state.player.weapon = items.BY_KEY["bow"]
        state.player.arrows = 1
        state.player.attack_charge = 0.0
        enemy = make_enemy()
        enemy.x, enemy.y = x + 2, y
        state.enemies = [enemy]

        result = combat.player_bump(state, 1, 0)
        self.assertTrue(result.consumes_turn)
        self.assertEqual(state.player.x, x)
        self.assertEqual(state.player.arrows, 0)


if __name__ == "__main__":
    unittest.main()
