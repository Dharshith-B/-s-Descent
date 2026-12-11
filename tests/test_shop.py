import pathlib
import random
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import entities
import items
import shop


class ShopStockTests(unittest.TestCase):
    def test_stock_is_deterministic(self) -> None:
        first = shop.roll_stock(9, random.Random(1234))
        second = shop.roll_stock(9, random.Random(1234))
        self.assertEqual(
            [(o.spec.key, o.price, o.stock) for o in first.offers],
            [(o.spec.key, o.price, o.stock) for o in second.offers],
        )
        self.assertEqual(first.kind, second.kind)

    def test_stock_respects_floor_tiers(self) -> None:
        for floor in (3, 6, 9, 12):
            stock = shop.roll_stock(floor, random.Random(floor))
            for offer in stock.offers:
                self.assertLessEqual(offer.spec.min_floor, floor)

    def test_deep_floors_avoid_starter_weapons(self) -> None:
        stock = shop.roll_stock(12, random.Random(12))
        weapon_keys = {
            offer.spec.key
            for offer in stock.offers
            if offer.spec.kind == items.WEAPON
        }
        self.assertNotIn("dagger", weapon_keys)
        self.assertNotIn("shortsword", weapon_keys)

    def test_shop_types_stock_their_category(self) -> None:
        for floor in (3, 6, 9):
            stock = shop.roll_stock(floor, random.Random(floor))
            kinds = {offer.spec.kind for offer in stock.offers}
            if stock.kind == shop.BLACKSMITH:
                self.assertTrue(kinds <= {items.WEAPON, items.ARMOR, items.AMMO})
            elif stock.kind == shop.APOTHECARY:
                self.assertTrue(kinds <= {items.POTION, items.ELIXIR})
            else:
                self.assertTrue(
                    kinds <= {
                        items.WEAPON,
                        items.ARMOR,
                        items.ELIXIR,
                        items.POTION,
                        items.AMMO,
                    }
                )


class ShopTransactionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.player = entities.Player.create()
        self.player.gold = 1000
        self.stock = shop.roll_stock(3, random.Random(1))

    def _first_gear(self) -> tuple[int, shop.ShopOffer]:
        for index, offer in enumerate(self.stock.offers):
            if offer.spec.kind in (items.WEAPON, items.ARMOR):
                return index, offer
        self.fail("no gear in shop stock")

    def test_buy_then_sell_is_never_profitable(self) -> None:
        before = self.player.gold
        index, offer = self._first_gear()
        shop.buy(self.stock, index, self.player)
        inventory_index = self.player.inventory.index(offer.spec)
        shop.sell_inventory(self.player, inventory_index, self.stock)
        self.assertLessEqual(self.player.gold, before)
        self.assertEqual(self.player.gold_earned, 0)

    def test_buyback_returns_exact_item_and_price(self) -> None:
        spec = items.BY_KEY["leather"]
        self.player.inventory.append(spec)
        shop.sell_inventory(self.player, 0, self.stock)
        self.assertEqual(len(self.stock.buyback), 1)
        price = self.stock.buyback[0].price
        self.player.gold = 1000
        shop.buy_buyback(self.stock, 0, self.player)
        self.assertEqual(self.player.gold, 1000 - price)
        self.assertIn(spec, self.player.inventory)
        self.assertEqual(self.player.gold_earned, 0)

    def test_potion_quantity_and_restock(self) -> None:
        self.stock = shop.Shop(
            offers=[shop.ShopOffer(items.POTION_SPEC, 20, stock=3)]
        )
        shop.buy(self.stock, 0, self.player, quantity=2)
        self.assertEqual(self.player.potions, 3)
        self.assertEqual(self.player.gold, 960)
        self.assertEqual(self.stock.offers[0].stock, 1)
        shop.restock(self.stock)
        self.assertEqual(self.stock.offers[0].stock, 3)
        self.assertTrue(self.stock.restocked)
        self.assertIn("nothing more", shop.restock(self.stock))

    def test_cannot_buy_without_gold(self) -> None:
        self.player.gold = 0
        index, _ = self._first_gear()
        message = shop.buy(self.stock, index, self.player)
        self.assertIn("need", message)
        self.assertEqual(self.player.inventory, [])

    def test_selling_potion_creates_buyback(self) -> None:
        self.player.potions = 2
        shop.sell_potion(self.player, self.stock)
        self.assertEqual(len(self.stock.buyback), 1)
        self.assertEqual(self.stock.buyback[0].price, 10)
        self.assertEqual(self.stock.buyback[0].stock, 1)
        self.assertEqual(self.player.gold_earned, 0)


if __name__ == "__main__":
    unittest.main()
