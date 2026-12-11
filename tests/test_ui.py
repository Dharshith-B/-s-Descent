import curses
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
import main
import shop

# curses only fills these in after initscr(); fake windows don't need real ones.
for _name, _glyph in (
    ("ACS_VLINE", "|"),
    ("ACS_HLINE", "-"),
    ("ACS_ULCORNER", "+"),
    ("ACS_URCORNER", "+"),
    ("ACS_LLCORNER", "+"),
    ("ACS_LRCORNER", "+"),
):
    if not hasattr(curses, _name):
        setattr(curses, _name, _glyph)


class FakeWindow:
    def __init__(self, rows: int = 40, cols: int = 120, keys=None) -> None:
        self.rows = rows
        self.cols = cols
        self.keys = list(keys or [27])
        self.cells: dict[tuple[int, int], str] = {}

    def getmaxyx(self):
        return self.rows, self.cols

    def erase(self) -> None:
        self.cells.clear()

    def addnstr(self, y, x, text, n, attribute=0) -> None:
        for offset, character in enumerate(text[: max(0, n)]):
            if 0 <= y < self.rows and 0 <= x + offset < self.cols:
                self.cells[(y, x + offset)] = character

    def addch(self, y, x, character, attribute=0) -> None:
        if isinstance(character, int):
            character = " "
        if 0 <= y < self.rows and 0 <= x < self.cols:
            self.cells[(y, x)] = character

    def refresh(self) -> None:
        pass

    def getch(self) -> int:
        if self.keys:
            return self.keys.pop(0)
        return 27


class RenderingTests(unittest.TestCase):
    def test_main_draw_handles_normal_terminal(self) -> None:
        state = entities.GameState.new(3)
        window = FakeWindow()
        main.draw(window, state)
        self.assertTrue(window.cells)

    def test_main_draw_handles_small_terminal(self) -> None:
        state = entities.GameState.new(3)
        window = FakeWindow(rows=10, cols=20)
        main.draw(window, state)
        text = "".join(window.cells.values())
        self.assertIn("Terminal 20x10", text)

    def test_shop_tabs_are_reachable(self) -> None:
        state = entities.GameState.new(3)
        state.floor = 3
        state.shop = shop.roll_stock(3, random.Random(3))
        window = FakeWindow(
            keys=[
                curses.KEY_RIGHT,
                curses.KEY_RIGHT,
                27,
            ]
        )
        seen: list[str] = []

        def capture(_window, _title, header, entries, selected, footer):
            seen.extend(text for text, _attr in header)

        with mock.patch.object(main, "_draw_menu", side_effect=capture):
            main.show_shop(window, state)

        joined = "\n".join(seen)
        self.assertIn("[BUY]", joined)
        self.assertIn("[SELL]", joined)
        self.assertIn("[GACHA]", joined)

    def test_single_gacha_pull_from_shop(self) -> None:
        state = entities.GameState.new(3)
        state.floor = 3
        state.shop = shop.roll_stock(3, random.Random(3))
        state.player.gold = 1000
        window = FakeWindow(
            keys=[
                curses.KEY_RIGHT,
                curses.KEY_RIGHT,
                curses.KEY_ENTER,
                ord("y"),
                ord(" "),
                27,
            ]
        )

        main.show_shop(window, state)

        self.assertEqual(len(state.player.inventory), 1)
        self.assertTrue(state.player.inventory[0].generated)
        self.assertEqual(
            state.player.gold,
            1000 - gacha.single_cost(3),
        )
        self.assertEqual(state.gacha_state.pulls, 1)


if __name__ == "__main__":
    unittest.main()
