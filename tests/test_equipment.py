import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import entities
import items


class EquipmentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.player = entities.Player.create()

    def test_equip_and_unequip_are_exact(self) -> None:
        base_atk = self.player.atk
        base_def = self.player.defense
        weapon = items.ItemSpec(
            "test_guardian",
            "Test Guardian",
            items.WEAPON,
            100,
            damage=(2, 4),
            defense=1,
            generated=True,
            rarity=items.RARE,
        )
        armor = items.BY_KEY["chain"]

        self.player.inventory.extend([weapon, armor])
        self.player.equip(self.player.inventory.pop(0))
        self.player.equip(self.player.inventory.pop(0))
        self.assertEqual(self.player.atk, base_atk + weapon.atk)
        self.assertEqual(
            self.player.defense,
            base_def + weapon.defense + armor.defense,
        )

        self.player.unequip_weapon()
        self.player.unequip_armor()
        self.assertEqual(self.player.atk, base_atk)
        self.assertEqual(self.player.defense, base_def)

    def test_two_handed_weapon_stows_armor(self) -> None:
        base_def = self.player.defense
        armor = items.BY_KEY["leather"]
        axe = items.BY_KEY["axe"]
        self.player.inventory.extend([armor, axe])

        self.player.equip(self.player.inventory.pop(0))
        self.assertIs(self.player.armor, armor)
        self.player.equip(self.player.inventory.pop(0))
        self.assertIs(self.player.weapon, axe)
        self.assertIsNone(self.player.armor)
        self.assertIn(armor, self.player.inventory)
        self.assertEqual(self.player.defense, base_def)

        # Equipping armor again stows the two-handed weapon.
        self.player.use_inventory_item(0)
        self.assertIsNone(self.player.weapon)
        self.assertIs(self.player.armor, armor)
        self.assertIn(axe, self.player.inventory)

    def test_use_inventory_item_equips_gear(self) -> None:
        self.player.inventory.append(items.BY_KEY["sword"])
        message = self.player.use_inventory_item(0)
        self.assertIn("wield", message)
        self.assertEqual(self.player.weapon.key, "sword")
        self.assertEqual(self.player.inventory, [])


if __name__ == "__main__":
    unittest.main()
