"""Curses front-end for the terminal roguelike."""

from __future__ import annotations

import curses
import pathlib
import sys
import traceback

import combat
import entities
import fov
import gacha
import items
import map_gen
import scores
import shop

MIN_ROWS = 24
MIN_COLS = 80
SIDEBAR_W = 20
LOG_H = 4
VIEW_RADIUS = 7

PAIR_WALL = 1
PAIR_FLOOR = 2
PAIR_STAIRS = 3
PAIR_PLAYER = 4
PAIR_ENEMY = 5
PAIR_ITEM = 6
PAIR_TEXT = 7
PAIR_HP_GOOD = 8
PAIR_HP_WARN = 9
PAIR_HP_CRIT = 10
PAIR_SHOP = 11
PAIR_RARITY_COMMON = 12
PAIR_RARITY_UNCOMMON = 13
PAIR_RARITY_RARE = 14
PAIR_RARITY_EPIC = 15
PAIR_RARITY_LEGENDARY = 16

MOVES: dict[int, tuple[int, int]] = {
    curses.KEY_UP: (0, -1),
    curses.KEY_DOWN: (0, 1),
    curses.KEY_LEFT: (-1, 0),
    curses.KEY_RIGHT: (1, 0),
}


def _usage() -> str:
    return (
        "Usage: python3 main.py [--seed N] [--scores]\n"
        "  --seed N   Start with a reproducible dungeon seed\n"
        "  --scores   Print the high-score table and exit\n"
        "  --help     Show this help"
    )


def parse_args(argv: list[str]) -> tuple[int | None, bool]:
    seed: int | None = None
    show_scores = False
    index = 0

    while index < len(argv):
        argument = argv[index]
        if argument in ("-h", "--help"):
            print(_usage())
            raise SystemExit(0)
        if argument == "--scores":
            show_scores = True
        elif argument == "--seed":
            index += 1
            if index >= len(argv):
                print("--seed requires a number", file=sys.stderr)
                raise SystemExit(2)
            try:
                seed = int(argv[index])
            except ValueError:
                print("--seed requires an integer", file=sys.stderr)
                raise SystemExit(2)
        elif argument.startswith("--seed="):
            try:
                seed = int(argument.split("=", 1)[1])
            except ValueError:
                print("--seed requires an integer", file=sys.stderr)
                raise SystemExit(2)
        else:
            print(f"Unknown argument: {argument}", file=sys.stderr)
            print(_usage(), file=sys.stderr)
            raise SystemExit(2)
        index += 1

    return seed, show_scores


def _color(pair: int, *, bold: bool = False, dim: bool = False) -> int:
    try:
        attribute = curses.color_pair(pair)
    except curses.error:
        attribute = 0
    if bold:
        attribute |= curses.A_BOLD
    if dim:
        attribute |= curses.A_DIM
    return attribute


def _spec_attribute(spec: items.ItemSpec) -> int:
    if not spec.generated:
        return _color(PAIR_ITEM, bold=True)
    pairs = {
        items.COMMON: PAIR_RARITY_COMMON,
        items.UNCOMMON: PAIR_RARITY_UNCOMMON,
        items.RARE: PAIR_RARITY_RARE,
        items.EPIC: PAIR_RARITY_EPIC,
        items.LEGENDARY: PAIR_RARITY_LEGENDARY,
    }
    bold = spec.rarity in (items.RARE, items.EPIC, items.LEGENDARY)
    return _color(pairs.get(spec.rarity, PAIR_ITEM), bold=bold)


def _shop_attribute(state: entities.GameState) -> int:
    kind = state.shop.kind if state.shop is not None else shop.GENERAL
    pairs = {
        shop.BLACKSMITH: PAIR_HP_CRIT,
        shop.APOTHECARY: PAIR_HP_GOOD,
        shop.GENERAL: PAIR_STAIRS,
    }
    return _color(pairs.get(kind, PAIR_SHOP), bold=True)


def init_colors() -> None:
    if not curses.has_colors():
        return
    try:
        curses.start_color()
    except curses.error:
        return

    try:
        curses.use_default_colors()
        background = -1
    except curses.error:
        background = curses.COLOR_BLACK

    pairs = {
        PAIR_WALL: (curses.COLOR_WHITE, background),
        PAIR_FLOOR: (curses.COLOR_WHITE, background),
        PAIR_STAIRS: (curses.COLOR_YELLOW, background),
        PAIR_PLAYER: (curses.COLOR_CYAN, background),
        PAIR_ENEMY: (curses.COLOR_RED, background),
        PAIR_ITEM: (curses.COLOR_MAGENTA, background),
        PAIR_TEXT: (curses.COLOR_WHITE, background),
        PAIR_HP_GOOD: (curses.COLOR_GREEN, background),
        PAIR_HP_WARN: (curses.COLOR_YELLOW, background),
        PAIR_HP_CRIT: (curses.COLOR_RED, background),
        PAIR_SHOP: (curses.COLOR_GREEN, background),
        PAIR_RARITY_COMMON: (curses.COLOR_WHITE, background),
        PAIR_RARITY_UNCOMMON: (curses.COLOR_GREEN, background),
        PAIR_RARITY_RARE: (curses.COLOR_CYAN, background),
        PAIR_RARITY_EPIC: (curses.COLOR_MAGENTA, background),
        PAIR_RARITY_LEGENDARY: (curses.COLOR_YELLOW, background),
    }
    for number, (foreground, background_color) in pairs.items():
        try:
            curses.init_pair(number, foreground, background_color)
        except curses.error:
            pass


def _safe_addstr(
    window: curses.window,
    y: int,
    x: int,
    text: str,
    attribute: int = 0,
) -> None:
    if not text:
        return
    height, width = window.getmaxyx()
    if y < 0 or y >= height or x >= width:
        return
    if x < 0:
        text = text[-x:]
        x = 0
    max_length = width - x
    if y == height - 1:
        max_length -= 1
    if max_length <= 0 or not text:
        return
    try:
        window.addnstr(y, x, text, max_length, attribute)
    except curses.error:
        pass


def _safe_addch(
    window: curses.window,
    y: int,
    x: int,
    character: str | int,
    attribute: int = 0,
) -> None:
    height, width = window.getmaxyx()
    if y < 0 or y >= height or x < 0 or x >= width:
        return
    try:
        window.addch(y, x, character, attribute)
    except curses.error:
        pass


def camera(
    state: entities.GameState,
    view_w: int,
    view_h: int,
) -> tuple[int, int]:
    map_w = state.dungeon.width
    map_h = state.dungeon.height
    offset_x = min(
        max(0, state.player.x - view_w // 2),
        max(0, map_w - view_w),
    )
    offset_y = min(
        max(0, state.player.y - view_h // 2),
        max(0, map_h - view_h),
    )
    return offset_x, offset_y


def _tile_attribute(glyph: str, *, dim: bool) -> int:
    if glyph == map_gen.WALL:
        return _color(PAIR_WALL, bold=True, dim=dim)
    if glyph == map_gen.STAIRS:
        return _color(PAIR_STAIRS, bold=True, dim=dim)
    return _color(PAIR_FLOOR, dim=dim)


def draw_map(
    stdscr: curses.window,
    state: entities.GameState,
    top: int,
    left: int,
    height: int,
    width: int,
) -> None:
    dungeon = state.dungeon
    visible = state.visible
    offset_x, offset_y = camera(state, width, height)

    for screen_y in range(height):
        map_y = offset_y + screen_y
        for screen_x in range(width):
            map_x = offset_x + screen_x
            if not dungeon.in_bounds(map_x, map_y):
                _safe_addch(stdscr, top + screen_y, left + screen_x, " ")
                continue

            position = (map_x, map_y)
            glyph = dungeon.glyph(map_x, map_y)
            if position in visible:
                _safe_addch(
                    stdscr,
                    top + screen_y,
                    left + screen_x,
                    glyph,
                    _tile_attribute(glyph, dim=False),
                )
            elif dungeon.explored[map_y][map_x]:
                _safe_addch(
                    stdscr,
                    top + screen_y,
                    left + screen_x,
                    glyph,
                    _tile_attribute(glyph, dim=True),
                )
            else:
                _safe_addch(stdscr, top + screen_y, left + screen_x, " ")

    for item in state.items:
        if (item.x, item.y) not in visible:
            continue
        screen_x = item.x - offset_x
        screen_y = item.y - offset_y
        if 0 <= screen_x < width and 0 <= screen_y < height:
            _safe_addch(
                stdscr,
                top + screen_y,
                left + screen_x,
                item.glyph,
                _color(PAIR_ITEM, bold=True),
            )

    for enemy in state.enemies:
        if not enemy.alive or (enemy.x, enemy.y) not in visible:
            continue
        screen_x = enemy.x - offset_x
        screen_y = enemy.y - offset_y
        if 0 <= screen_x < width and 0 <= screen_y < height:
            _safe_addch(
                stdscr,
                top + screen_y,
                left + screen_x,
                enemy.glyph,
                _color(PAIR_ENEMY, bold=True),
            )

    keeper = state.dungeon.shopkeeper
    if keeper is not None and keeper in visible:
        screen_x = keeper[0] - offset_x
        screen_y = keeper[1] - offset_y
        if 0 <= screen_x < width and 0 <= screen_y < height:
            _safe_addch(
                stdscr,
                top + screen_y,
                left + screen_x,
                "S",
                _shop_attribute(state),
            )

    player_x = state.player.x - offset_x
    player_y = state.player.y - offset_y
    if 0 <= player_x < width and 0 <= player_y < height:
        _safe_addch(
            stdscr,
            top + player_y,
            left + player_x,
            state.player.glyph,
            _color(PAIR_PLAYER, bold=True),
        )


def draw_sidebar(
    stdscr: curses.window,
    state: entities.GameState,
    top: int,
    left: int,
    height: int,
) -> None:
    player = state.player
    ratio = player.hp / max(1, player.max_hp)
    bar_width = 12
    filled = max(0, min(bar_width, round(bar_width * ratio)))
    bar = "[" + "#" * filled + "-" * (bar_width - filled) + "]"
    if ratio > 0.50:
        hp_pair = PAIR_HP_GOOD
    elif ratio > 0.25:
        hp_pair = PAIR_HP_WARN
    else:
        hp_pair = PAIR_HP_CRIT

    next_xp = combat.xp_to_next(player.level)
    weapon_name = player.weapon.name if player.weapon is not None else "fists"
    armor_name = player.armor.name if player.armor is not None else "none"
    lines: list[tuple[str, int]] = [
        ("ROGUELIKE", _color(PAIR_TEXT, bold=True)),
        ("", 0),
        (f"Floor {state.floor}", _color(PAIR_TEXT)),
        (f"Turn {state.turn}", _color(PAIR_TEXT)),
        ("", 0),
        (f"HP {bar}", _color(hp_pair, bold=True)),
        (f"   {player.hp}/{player.max_hp}", _color(PAIR_TEXT)),
        (f"Level {player.level}", _color(PAIR_TEXT)),
        (f"XP {player.xp}/{next_xp}", _color(PAIR_TEXT)),
        (f"ATK {player.atk}  DEF {player.defense}", _color(PAIR_TEXT)),
        (f"W {weapon_name}", _color(PAIR_ITEM, dim=True)),
        (f"A {armor_name}", _color(PAIR_ITEM, dim=True)),
        ("", 0),
        (f"Gold {player.gold}", _color(PAIR_STAIRS)),
        (f"Earned {player.gold_earned}", _color(PAIR_TEXT, dim=True)),
        (f"Potions {player.potions}", _color(PAIR_ITEM)),
        (f"Arrows {player.arrows}", _color(PAIR_ITEM)),
        ("", 0),
        ("Q quit  ? help", _color(PAIR_TEXT, dim=True)),
    ]

    for y in range(height):
        _safe_addch(
            stdscr,
            top + y,
            left,
            curses.ACS_VLINE,
            _color(PAIR_WALL, dim=True),
        )

    inner_width = max(1, SIDEBAR_W - 2)
    for index, (text, attribute) in enumerate(lines):
        if index >= height:
            break
        _safe_addstr(
            stdscr,
            top + index,
            left + 2,
            text[:inner_width],
            attribute,
        )


def draw_log(
    stdscr: curses.window,
    state: entities.GameState,
    top: int,
    height: int,
    width: int,
) -> None:
    messages = state.log[-height:]
    offset = height - len(messages)
    for index, message in enumerate(messages):
        attribute = _color(PAIR_TEXT)
        if "die" in message.lower():
            attribute = _color(PAIR_HP_CRIT, bold=True)
        _safe_addstr(
            stdscr,
            top + offset + index,
            0,
            " " + message,
            attribute,
        )


def draw(stdscr: curses.window, state: entities.GameState) -> None:
    stdscr.erase()
    rows, cols = stdscr.getmaxyx()

    if rows < MIN_ROWS or cols < MIN_COLS:
        message = (
            f"Terminal {cols}x{rows} is too small. "
            f"Need at least {MIN_COLS}x{MIN_ROWS}."
        )
        _safe_addstr(
            stdscr,
            rows // 2,
            max(0, (cols - len(message)) // 2),
            message,
            _color(PAIR_HP_CRIT, bold=True),
        )
        stdscr.refresh()
        return

    view_width = cols - SIDEBAR_W
    view_height = rows - LOG_H

    draw_map(stdscr, state, 0, 0, view_height, view_width)
    draw_sidebar(stdscr, state, 0, view_width, view_height)
    draw_log(stdscr, state, view_height, LOG_H, cols)
    stdscr.refresh()


def handle_key(
    stdscr: curses.window,
    state: entities.GameState,
    key: int,
) -> combat.ActionResult:
    if key == ord("Q"):
        state.running = False
        return combat.ActionResult()
    if key == curses.KEY_RESIZE:
        return combat.ActionResult()
    if key == ord("?"):
        show_help(stdscr)
        return combat.ActionResult()
    if key == ord("i"):
        show_inventory(stdscr, state)
        return combat.ActionResult()
    if key == ord("q"):
        return combat.quaff_potion(state.player, state.rng)
    if key == ord("d"):
        return combat.descend(state)
    if key == ord("."):
        return combat.player_bump(state, 0, 0)
    if key in MOVES:
        dx, dy = MOVES[key]
        return combat.player_bump(state, dx, dy)
    return combat.ActionResult()


def _draw_box(
    stdscr: curses.window,
    title: str,
    lines: list[str],
    footer: str,
) -> None:
    stdscr.erase()
    rows, cols = stdscr.getmaxyx()

    if rows < MIN_ROWS or cols < MIN_COLS:
        message = (
            f"Terminal {cols}x{rows} is too small. "
            f"Need at least {MIN_COLS}x{MIN_ROWS}."
        )
        _safe_addstr(
            stdscr,
            rows // 2,
            max(0, (cols - len(message)) // 2),
            message,
            _color(PAIR_HP_CRIT, bold=True),
        )
        stdscr.refresh()
        return

    visible_lines = lines[: max(1, rows - 6)]
    longest = max(
        [len(title), len(footer)] + [len(line) for line in visible_lines]
    )
    box_width = min(max(40, longest + 4), cols - 2)
    box_height = min(len(visible_lines) + 3, rows - 2)
    start_y = max(0, (rows - box_height) // 2)
    start_x = max(0, (cols - box_width) // 2)

    for y in range(box_height):
        for x in range(box_width):
            _safe_addch(stdscr, start_y + y, start_x + x, " ")

    # Borders use ASCI-safe ACS characters and are tolerant of tiny terminals.
    _safe_addch(stdscr, start_y, start_x, curses.ACS_ULCORNER)
    _safe_addch(stdscr, start_y, start_x + box_width - 1, curses.ACS_URCORNER)
    _safe_addch(
        stdscr, start_y + box_height - 1, start_x, curses.ACS_LLCORNER
    )
    _safe_addch(
        stdscr,
        start_y + box_height - 1,
        start_x + box_width - 1,
        curses.ACS_LRCORNER,
    )
    for x in range(1, box_width - 1):
        _safe_addch(stdscr, start_y, start_x + x, curses.ACS_HLINE)
        _safe_addch(
            stdscr,
            start_y + box_height - 1,
            start_x + x,
            curses.ACS_HLINE,
        )
    for y in range(1, box_height - 1):
        _safe_addch(stdscr, start_y + y, start_x, curses.ACS_VLINE)
        _safe_addch(
            stdscr,
            start_y + y,
            start_x + box_width - 1,
            curses.ACS_VLINE,
        )

    title_text = f" {title} "
    _safe_addstr(
        stdscr,
        start_y,
        start_x + max(1, (box_width - len(title_text)) // 2),
        title_text,
        _color(PAIR_TEXT, bold=True),
    )

    for index, line in enumerate(visible_lines):
        _safe_addstr(
            stdscr,
            start_y + 1 + index,
            start_x + 2,
            line,
            _color(PAIR_TEXT),
        )

    _safe_addstr(
        stdscr,
        start_y + box_height - 2,
        start_x + 2,
        footer,
        _color(PAIR_TEXT, dim=True),
    )
    stdscr.refresh()


def show_help(stdscr: curses.window) -> None:
    lines = [
        "Move: arrow keys",
        f"Wait/rest: . (+{combat.WAIT_HEAL} HP)",
        "Quaff potion: q",
        "Descend stairs: d",
        "Inventory: i (use/equip)",
        "Shop: walk into S (buy/sell/gacha)",
        "Ranged weapons consume arrows.",
        "Quit: Q",
        "",
        "Bump into an enemy to attack.",
    ]
    while True:
        _draw_box(
            stdscr,
            "HOW TO PLAY",
            lines,
            "Press any key to return",
        )
        key = stdscr.getch()
        if key == curses.KEY_RESIZE:
            continue
        return


def _draw_menu(
    stdscr: curses.window,
    title: str,
    header: list[tuple[str, int]],
    entries: list[tuple[str, int]],
    selected: int,
    footer: str,
) -> None:
    """Centered menu box with one highlighted entry row."""
    stdscr.erase()
    rows, cols = stdscr.getmaxyx()

    if rows < MIN_ROWS or cols < MIN_COLS:
        message = (
            f"Terminal {cols}x{rows} is too small. "
            f"Need at least {MIN_COLS}x{MIN_ROWS}."
        )
        _safe_addstr(
            stdscr,
            rows // 2,
            max(0, (cols - len(message)) // 2),
            message,
            _color(PAIR_HP_CRIT, bold=True),
        )
        stdscr.refresh()
        return

    body: list[tuple[str, int]] = list(header) + [("", 0)] + list(entries)
    selected_line = len(header) + 1 + selected

    longest = max([len(title), len(footer)] + [len(text) for text, _ in body])
    box_width = min(max(46, longest + 4), cols - 2)
    box_height = min(len(body) + 3, rows - 2)
    start_y = max(0, (rows - box_height) // 2)
    start_x = max(0, (cols - box_width) // 2)

    for y in range(box_height):
        for x in range(box_width):
            _safe_addch(stdscr, start_y + y, start_x + x, " ")

    _safe_addch(stdscr, start_y, start_x, curses.ACS_ULCORNER)
    _safe_addch(stdscr, start_y, start_x + box_width - 1, curses.ACS_URCORNER)
    _safe_addch(
        stdscr, start_y + box_height - 1, start_x, curses.ACS_LLCORNER
    )
    _safe_addch(
        stdscr,
        start_y + box_height - 1,
        start_x + box_width - 1,
        curses.ACS_LRCORNER,
    )
    for x in range(1, box_width - 1):
        _safe_addch(stdscr, start_y, start_x + x, curses.ACS_HLINE)
        _safe_addch(
            stdscr,
            start_y + box_height - 1,
            start_x + x,
            curses.ACS_HLINE,
        )
    for y in range(1, box_height - 1):
        _safe_addch(stdscr, start_y + y, start_x, curses.ACS_VLINE)
        _safe_addch(
            stdscr,
            start_y + y,
            start_x + box_width - 1,
            curses.ACS_VLINE,
        )

    title_text = f" {title} "
    _safe_addstr(
        stdscr,
        start_y,
        start_x + max(1, (box_width - len(title_text)) // 2),
        title_text,
        _color(PAIR_TEXT, bold=True),
    )

    visible_rows = max(1, box_height - 3)
    scroll = 0
    if selected >= 0 and selected_line >= visible_rows:
        scroll = selected_line - visible_rows + 1

    for offset, index in enumerate(
        range(scroll, min(len(body), scroll + visible_rows))
    ):
        text, attribute = body[index]
        if (
            selected >= 0
            and index == selected_line
            and entries
        ):
            attribute |= curses.A_REVERSE
        _safe_addstr(
            stdscr,
            start_y + 1 + offset,
            start_x + 2,
            text[: box_width - 4],
            attribute,
        )

    _safe_addstr(
        stdscr,
        start_y + box_height - 2,
        start_x + 2,
        footer[: box_width - 4],
        _color(PAIR_TEXT, dim=True),
    )
    stdscr.refresh()


def show_inventory(
    stdscr: curses.window,
    state: entities.GameState,
) -> None:
    selected = 0
    while True:
        player = state.player
        header = [
            (
                f"Gold {player.gold}   Potions {player.potions}   "
                f"Arrows {player.arrows}",
                _color(PAIR_TEXT),
            ),
            (
                f"ATK {player.atk}   DEF {player.defense}",
                _color(PAIR_TEXT),
            ),
        ]
        entries: list[tuple[str, int]] = []
        actions: list[tuple[str, int]] = []

        if player.weapon is not None:
            entries.append(
                (
                    f"[Equipped] {player.weapon.name} "
                    f"({player.weapon.description})",
                    _color(PAIR_HP_GOOD),
                )
            )
            actions.append(("weapon", -1))
        if player.armor is not None:
            entries.append(
                (
                    f"[Equipped] {player.armor.name} "
                    f"({player.armor.description})",
                    _color(PAIR_HP_GOOD),
                )
            )
            actions.append(("armor", -1))
        for index, spec in enumerate(player.inventory):
            entries.append(
                (
                    f"{spec.name} - {spec.description}",
                    _spec_attribute(spec),
                )
            )
            actions.append(("item", index))
        if not entries:
            entries.append(
                ("Your pack is empty.", _color(PAIR_TEXT, dim=True))
            )
            actions.append(("none", -1))

        selected = max(0, min(selected, len(entries) - 1))
        _draw_menu(
            stdscr,
            "INVENTORY",
            header,
            entries,
            selected,
            "Enter use/equip   Esc close",
        )

        key = stdscr.getch()
        if key == curses.KEY_RESIZE:
            continue
        if key in (27, ord("i"), ord("d")):
            return
        if key == curses.KEY_UP:
            selected = max(0, selected - 1)
        elif key == curses.KEY_DOWN:
            selected = min(len(entries) - 1, selected + 1)
        elif key in (10, 13, curses.KEY_ENTER):
            kind, index = actions[selected]
            if kind == "weapon":
                message = player.unequip_weapon()
            elif kind == "armor":
                message = player.unequip_armor()
            elif kind == "item":
                message = player.use_inventory_item(index)
            else:
                message = None
            if message:
                state.message(message)


def _tab_line(tab: str) -> str:
    labels = (("buy", "BUY"), ("sell", "SELL"), ("gacha", "GACHA"))
    return "   ".join(
        f"[{label}]" if key == tab else label for key, label in labels
    )


def _confirm(
    stdscr: curses.window,
    prompt: str,
    cost: int = 0,
) -> bool:
    lines = [prompt]
    if cost:
        lines.append(f"Cost: {cost} gold")
    while True:
        _draw_box(
            stdscr,
            "CONFIRM",
            lines,
            "Enter/y confirm   Esc/n cancel",
        )
        key = stdscr.getch()
        if key == curses.KEY_RESIZE:
            continue
        if key in (10, 13, curses.KEY_ENTER, ord("y"), ord("Y")):
            return True
        if key in (27, ord("n"), ord("N")):
            return False


def _prompt_quantity(
    stdscr: curses.window,
    name: str,
    unit_price: int,
    maximum: int,
) -> int:
    quantity = 1
    while True:
        lines = [
            f"{name}: {unit_price} gold each.",
            f"Quantity: {quantity}   Total: {quantity * unit_price} gold",
        ]
        _draw_box(
            stdscr,
            "QUANTITY",
            lines,
            "Up/Down adjust   Enter confirm   Esc cancel",
        )
        key = stdscr.getch()
        if key == curses.KEY_RESIZE:
            continue
        if key == curses.KEY_UP:
            quantity = min(maximum, quantity + 1)
        elif key == curses.KEY_DOWN:
            quantity = max(1, quantity - 1)
        elif ord("1") <= key <= ord("9"):
            quantity = max(1, min(maximum, key - ord("0")))
        elif key in (10, 13, curses.KEY_ENTER):
            return quantity
        elif key == 27:
            return 0


def _show_gacha_results(
    stdscr: curses.window,
    results: list[gacha.GachaResult],
) -> None:
    header = [
        (
            f"{len(results)} pull{'s' if len(results) != 1 else ''}",
            _color(PAIR_TEXT, bold=True),
        )
    ]
    entries = [
        (
            f"{result.rarity.title():<10} {result.spec.name} - "
            f"{result.spec.description}",
            _spec_attribute(result.spec),
        )
        for result in results
    ]
    _draw_menu(
        stdscr,
        "GACHA RESULTS",
        header,
        entries,
        -1,
        "Press any key to continue",
    )
    while True:
        key = stdscr.getch()
        if key == curses.KEY_RESIZE:
            continue
        return


def _equipped_for(
    player: entities.Player,
    candidate: items.ItemSpec,
) -> items.ItemSpec | None:
    if candidate.kind == items.WEAPON:
        return player.weapon
    if candidate.kind == items.ARMOR:
        return player.armor
    return None


def show_shop(
    stdscr: curses.window,
    state: entities.GameState,
) -> None:
    shop_obj = state.shop
    if shop_obj is None:
        return

    tab = "buy"
    selected = 0
    while True:
        player = state.player
        header: list[tuple[str, int]] = [
            (
                f"{shop_obj.title}   Gold {player.gold}",
                _color(PAIR_STAIRS, bold=True),
            ),
            (
                f"Potions {player.potions}   Arrows {player.arrows}   "
                f"ATK {player.atk}   DEF {player.defense}",
                _color(PAIR_TEXT),
            ),
            (_tab_line(tab), _color(PAIR_TEXT, bold=True)),
        ]
        entries: list[tuple[str, int]] = []
        actions: list[tuple[str, int]] = []

        if tab == "buy":
            for index, offer in enumerate(shop_obj.offers):
                sold_out = offer.stock <= 0
                label = f"{offer.spec.name} - {offer.price}g"
                if offer.spec.kind in (items.POTION, items.AMMO):
                    label += f"  x{offer.stock}"
                    if offer.spec.kind == items.AMMO:
                        label += f"  (+{offer.spec.ammo} arrows each)"
                else:
                    label += f"  ({offer.spec.description})"
                if sold_out:
                    label += "  [sold out]"
                entries.append(
                    (
                        label,
                        _color(PAIR_TEXT, dim=True)
                        if sold_out
                        else _spec_attribute(offer.spec),
                    )
                )
                actions.append(("buy", index))

            if shop_obj.buyback:
                entries.append(
                    ("-- Buyback --", _color(PAIR_TEXT, dim=True))
                )
                actions.append(("none", -1))
                for index, offer in enumerate(shop_obj.buyback):
                    label = f"Buyback: {offer.spec.name} - {offer.price}g"
                    if offer.spec.kind in (items.POTION, items.AMMO):
                        label += f"  x{offer.stock}"
                    entries.append((label, _spec_attribute(offer.spec)))
                    actions.append(("buyback", index))

            if not entries:
                entries.append(
                    ("The shelves are empty.", _color(PAIR_TEXT, dim=True))
                )
                actions.append(("none", -1))

        elif tab == "sell":
            if player.potions > 0:
                price = items.sell_price(items.POTION_SPEC)
                entries.append(
                    (
                        f"Healing Potion - {price}g  x{player.potions}",
                        _color(PAIR_ITEM),
                    )
                )
                actions.append(("potion", -1))
            for index, spec in enumerate(player.inventory):
                price = items.sell_price(spec)
                entries.append(
                    (f"{spec.name} - {price}g", _spec_attribute(spec))
                )
                actions.append(("item", index))
            if not entries:
                entries.append(
                    ("Nothing to sell.", _color(PAIR_TEXT, dim=True))
                )
                actions.append(("none", -1))

        else:
            pity = state.gacha_state.pity_text()
            header.append((pity, _color(PAIR_RARITY_EPIC)))
            header.append(
                (
                    f"Single {gacha.single_cost(state.floor)}g   "
                    f"10-pull {gacha.batch_cost(state.floor)}g "
                    f"(Rare+ guaranteed)",
                    _color(PAIR_TEXT, dim=True),
                )
            )
            entries.append(
                (
                    f"Roll once - {gacha.single_cost(state.floor)}g",
                    _color(PAIR_RARITY_UNCOMMON, bold=True),
                )
            )
            actions.append(("roll_single", -1))
            entries.append(
                (
                    f"Roll 10 - {gacha.batch_cost(state.floor)}g "
                    f"(Rare+ guaranteed)",
                    _color(PAIR_RARITY_RARE, bold=True),
                )
            )
            actions.append(("roll_batch", -1))
            generated = [
                (index, spec)
                for index, spec in enumerate(player.inventory)
                if spec.generated
            ]
            if generated:
                entries.append(
                    ("-- Salvage gacha gear --", _color(PAIR_TEXT, dim=True))
                )
                actions.append(("none", -1))
                for index, spec in generated:
                    entries.append(
                        (
                            f"Salvage {spec.name} - "
                            f"{items.salvage_value(spec)}g",
                            _spec_attribute(spec),
                        )
                    )
                    actions.append(("salvage", index))

        selected = max(0, min(selected, len(entries) - 1))

        if tab == "buy":
            kind, index = actions[selected]
            candidate: items.ItemSpec | None = None
            if kind == "buy":
                candidate = shop_obj.offers[index].spec
            elif kind == "buyback":
                candidate = shop_obj.buyback[index].spec
            if candidate is not None and candidate.kind in (
                items.WEAPON,
                items.ARMOR,
            ):
                equipped = _equipped_for(player, candidate)
                comparison = items.compare(equipped, candidate)
                if comparison:
                    header.append(
                        (comparison, _color(PAIR_TEXT, dim=True))
                    )

        footer = "Enter select   Left/Right tab   Esc leave"
        if tab == "buy" and not shop_obj.restocked:
            footer = "Enter buy   r restock   Left/Right tab   Esc leave"
        _draw_menu(
            stdscr,
            shop_obj.title,
            header,
            entries,
            selected,
            footer,
        )

        key = stdscr.getch()
        if key == curses.KEY_RESIZE:
            continue
        if key in (27, ord("d")):
            return
        tabs = ("buy", "sell", "gacha")
        if key in (curses.KEY_RIGHT, 9):
            tab = tabs[(tabs.index(tab) + 1) % len(tabs)]
            selected = 0
            continue
        if key == curses.KEY_LEFT:
            tab = tabs[(tabs.index(tab) - 1) % len(tabs)]
            selected = 0
            continue
        if key == curses.KEY_UP:
            selected = max(0, selected - 1)
            continue
        if key == curses.KEY_DOWN:
            selected = min(len(entries) - 1, selected + 1)
            continue
        if key == ord("r") and tab == "buy":
            state.message(shop.restock(shop_obj))
            continue
        if key not in (10, 13, curses.KEY_ENTER):
            continue

        kind, index = actions[selected]
        message: str | None = None

        if kind == "buy":
            offer = shop_obj.offers[index]
            quantity = 1
            if offer.spec.kind in (items.POTION, items.AMMO):
                if offer.stock > 1:
                    quantity = _prompt_quantity(
                        stdscr,
                        offer.spec.name,
                        offer.price,
                        offer.stock,
                    )
                    if quantity == 0:
                        continue
            if not _confirm(
                stdscr,
                f"Buy {offer.spec.name}?",
                offer.price * quantity,
            ):
                continue
            message = shop.buy(shop_obj, index, player, quantity)

        elif kind == "buyback":
            offer = shop_obj.buyback[index]
            quantity = 1
            if offer.spec.kind in (items.POTION, items.AMMO):
                if offer.stock > 1:
                    quantity = _prompt_quantity(
                        stdscr,
                        offer.spec.name,
                        offer.price,
                        offer.stock,
                    )
                    if quantity == 0:
                        continue
            if not _confirm(
                stdscr,
                f"Buy back {offer.spec.name}?",
                offer.price * quantity,
            ):
                continue
            message = shop.buy_buyback(shop_obj, index, player, quantity)

        elif kind == "potion":
            if _confirm(stdscr, "Sell a Healing Potion?"):
                message = shop.sell_potion(player, shop_obj)

        elif kind == "item":
            spec = player.inventory[index]
            if _confirm(stdscr, f"Sell the {spec.name}?"):
                message = shop.sell_inventory(player, index, shop_obj)

        elif kind == "roll_single":
            cost = gacha.single_cost(state.floor)
            if player.gold < cost:
                message = f"You need {cost} gold to roll."
            elif _confirm(stdscr, "Roll the gacha once?", cost):
                player.gold -= cost
                result = gacha.roll(
                    state.gacha_rng,
                    state.floor,
                    state.gacha_state,
                )
                player.inventory.append(result.spec)
                message = (
                    f"You rolled a {result.rarity} {result.spec.name}."
                )
                state.message(message)
                _show_gacha_results(stdscr, [result])
                selected = 0
                continue

        elif kind == "roll_batch":
            cost = gacha.batch_cost(state.floor)
            if player.gold < cost:
                message = f"You need {cost} gold for a 10-pull."
            elif _confirm(stdscr, "Roll the gacha ten times?", cost):
                player.gold -= cost
                results = gacha.roll_batch(
                    state.gacha_rng,
                    state.floor,
                    state.gacha_state,
                )
                player.inventory.extend(result.spec for result in results)
                best = max(
                    results,
                    key=lambda result: items.RARITIES.index(result.rarity),
                )
                message = (
                    f"You rolled {len(results)} items; best was a "
                    f"{best.rarity} {best.spec.name}."
                )
                state.message(message)
                _show_gacha_results(stdscr, results)
                selected = 0
                continue

        elif kind == "salvage":
            message = gacha.salvage(player, index)

        if message:
            state.message(message)


def show_scores_screen(
    stdscr: curses.window,
    entries: list[scores.ScoreEntry],
    header: str = "HIGH SCORES",
) -> None:
    lines = scores.format_scores(entries)
    while True:
        _draw_box(
            stdscr,
            header,
            lines,
            "Press any key to exit",
        )
        key = stdscr.getch()
        if key == curses.KEY_RESIZE:
            continue
        return


def prompt_name(
    stdscr: curses.window,
    default: str = "Adventurer",
    max_len: int = 12,
) -> str:
    characters: list[str] = []

    while True:
        typed = "".join(characters)
        lines = [
            "You made the leaderboard!",
            "",
            "Enter your name:",
            f"{typed}_",
        ]
        _draw_box(
            stdscr,
            "NEW HIGH SCORE",
            lines,
            "ENTER accept   ESC use default",
        )
        key = stdscr.getch()

        if key == curses.KEY_RESIZE:
            continue
        if key in (10, 13, curses.KEY_ENTER):
            break
        if key == 27:
            return default
        if key in (8, 127, curses.KEY_BACKSPACE):
            if characters:
                characters.pop()
        elif 32 <= key < 127 and len(characters) < max_len:
            characters.append(chr(key))

    name = "".join(characters).strip()
    return (name or default)[:max_len]


def finalize_score(
    stdscr: curses.window,
    state: entities.GameState,
) -> None:
    player = state.player
    score = scores.final_score(player, state.turn)
    entries = scores.load_scores()
    saved = True

    if scores.is_high_score(score, entries):
        name = prompt_name(stdscr)
        entry = scores.ScoreEntry(
            name=name,
            score=score,
            floor=player.floor,
            level=player.level,
            gold=player.gold_earned,
            turns=state.turn,
        )
        entries, saved = scores.add_score(entry)

    header = f"You died on floor {player.floor} - score {score}"
    if not saved:
        header += " (score save failed)"
    show_scores_screen(stdscr, entries, header=header)


def run_game(stdscr: curses.window, seed: int | None = None) -> None:
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    stdscr.keypad(True)

    try:
        init_colors()
        state = entities.GameState.new(seed)
        state.visible = fov.compute_fov(
            state.dungeon,
            (state.player.x, state.player.y),
            VIEW_RADIUS,
        )
        fov.mark_explored(state.dungeon, state.visible)

        while state.running:
            draw(stdscr, state)
            key = stdscr.getch()
            result = handle_key(stdscr, state, key)

            for event in result.events:
                state.message(event.text)

            if result.open_shop:
                show_shop(stdscr, state)

            if result.consumes_turn:
                state.turn += 1
                state.visible = fov.compute_fov(
                    state.dungeon,
                    (state.player.x, state.player.y),
                    VIEW_RADIUS,
                )
                fov.mark_explored(state.dungeon, state.visible)

                if not result.new_floor:
                    for event in combat.enemy_turn(state):
                        state.message(event.text)

                if not state.player.alive:
                    state.running = False

        draw(stdscr, state)
        if not state.player.alive:
            finalize_score(stdscr, state)
    finally:
        try:
            curses.curs_set(1)
        except curses.error:
            pass
        try:
            stdscr.keypad(False)
        except curses.error:
            pass


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    seed, only_scores = parse_args(arguments)

    if only_scores:
        print("\n".join(scores.format_scores(scores.load_scores())))
        return 0

    try:
        curses.wrapper(run_game, seed)
    except KeyboardInterrupt:
        return 130
    except Exception:
        try:
            crash_path = pathlib.Path.home() / ".roguelike_crash.log"
            crash_path.write_text(traceback.format_exc(), encoding="utf-8")
        except Exception:
            pass
        raise

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
