import pathlib
import random
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import entities
import map_gen
import scores


class ScoreTests(unittest.TestCase):
    def test_score_uses_earned_gold_not_wallet(self) -> None:
        player = entities.Player.create()
        player.floor = 4
        player.level = 3
        player.xp = 5
        player.gold_earned = 11
        player.gold = 9999
        expected = 11 * 5 + 4 * 100 + 3 * 50 + 5 * 2
        self.assertEqual(scores.final_score(player, 10), expected)

        player.gold = 0
        self.assertEqual(scores.final_score(player, 10), expected)


class MapShopTests(unittest.TestCase):
    def test_shopkeeper_only_on_shop_floors(self) -> None:
        for floor in (1, 2, 4, 5):
            dungeon = map_gen.generate(80, 30, floor, random.Random(floor))
            self.assertIsNone(dungeon.shopkeeper)
        for floor in (3, 6, 9):
            dungeon = map_gen.generate(80, 30, floor, random.Random(floor))
            self.assertIsNotNone(dungeon.shopkeeper)


if __name__ == "__main__":
    unittest.main()
