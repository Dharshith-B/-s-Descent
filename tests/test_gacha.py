import pathlib
import random
import sys
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import entities
import gacha
import items


class GachaTests(unittest.TestCase):
    def test_rarity_distribution_matches_weights(self) -> None:
        rng = random.Random(5)
        counts = {rarity: 0 for rarity in items.RARITIES}
        samples = 20000
        for _ in range(samples):
            counts[items.pick_rarity(rng)] += 1

        expected = {
            rarity: items.RARITY_WEIGHTS[rarity] / 100
            for rarity in items.RARITIES
        }
        for rarity, share in expected.items():
            self.assertAlmostEqual(
                counts[rarity] / samples,
                share,
                delta=0.015,
                msg=rarity,
            )

    def test_rare_pity_forces_rare_and_resets(self) -> None:
        state = gacha.GachaState(rare_pity=gacha.RARE_PITY)
        result = gacha.roll(random.Random(1), 3, state)
        self.assertGreaterEqual(
            items.RARITIES.index(result.rarity),
            items.RARITIES.index(items.RARE),
        )
        self.assertEqual(state.rare_pity, 0)

    def test_epic_pity_forces_epic_and_resets(self) -> None:
        state = gacha.GachaState(epic_pity=gacha.EPIC_PITY)
        result = gacha.roll(random.Random(1), 3, state)
        self.assertGreaterEqual(
            items.RARITIES.index(result.rarity),
            items.RARITIES.index(items.EPIC),
        )
        self.assertEqual(state.epic_pity, 0)

    def test_batch_guarantees_at_least_one_rare(self) -> None:
        def always_common(rng, floor, minimum_rarity=None):
            rarity = minimum_rarity or items.COMMON
            return items.ItemSpec(
                f"test_{rarity}",
                "Test Item",
                items.WEAPON,
                1,
                generated=True,
                rarity=rarity,
            )

        state = gacha.GachaState()
        with mock.patch.object(
            items, "roll_generated", side_effect=always_common
        ):
            results = gacha.roll_batch(random.Random(1), 3, state)

        self.assertEqual(len(results), gacha.BATCH_SIZE)
        self.assertGreaterEqual(
            items.RARITIES.index(results[-1].rarity),
            items.RARITIES.index(items.RARE),
        )

    def test_rolls_cannot_be_farmed_for_gold(self) -> None:
        state = gacha.GachaState()
        rng = random.Random(77)
        rolls = 500
        salvage = sum(
            items.salvage_value(gacha.roll(rng, 3, state).spec)
            for _ in range(rolls)
        )
        cost = rolls * gacha.single_cost(3)
        self.assertLess(salvage, cost)

    def test_generated_resale_is_salvage_value(self) -> None:
        rng = random.Random(1)
        for _ in range(100):
            spec = items.roll_generated(rng, 10)
            self.assertEqual(
                items.sell_price(spec),
                items.salvage_value(spec),
            )

    def test_salvage_spends_no_score_gold(self) -> None:
        player = entities.Player.create()
        player.gold = 10
        player.gold_earned = 42
        spec = items.roll_generated(random.Random(2), 5)
        player.inventory.append(spec)
        gacha.salvage(player, 0)
        self.assertEqual(player.gold_earned, 42)
        self.assertEqual(player.gold, 10 + items.salvage_value(spec))
        self.assertEqual(player.inventory, [])

    def test_pulls_do_not_change_dungeon_layout(self) -> None:
        control = entities.GameState.new(99)
        pulled = entities.GameState.new(99)
        for _ in range(20):
            gacha.roll(pulled.gacha_rng, 5, pulled.gacha_state)

        control.advance_floor()
        pulled.advance_floor()
        self.assertEqual(control.dungeon.tiles, pulled.dungeon.tiles)
        self.assertEqual(control.dungeon.start, pulled.dungeon.start)
        self.assertEqual(control.dungeon.stairs, pulled.dungeon.stairs)


if __name__ == "__main__":
    unittest.main()
