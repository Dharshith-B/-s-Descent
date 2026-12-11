# AGENTS.md

Terminal roguelike in Python, stdlib only (no third-party dependencies, no packaging, no CI). Developed on Python 3.13; run from the repo root.

## Run & verify

- `python3 main.py` — game (needs a real TTY, at least 80x24).
- `python3 main.py --seed 7` — reproducible dungeon; `--scores` prints the table and exits.
- `python3 -m unittest discover -s tests` — full suite (stdlib `unittest`; pytest can also collect it).
- `python3 -m py_compile *.py tests/*.py` — syntax check.
- Modules use flat imports (`import combat`), so they only resolve when run from this directory. External test scripts need `sys.path.insert(0, "<repo>")`.
- Headless verification: call `entities.GameState.new(seed)`/`combat.*` directly, or drive `main.handle_key`. Curses UI needs a pty (e.g. `pexpect` with `dimensions=(40,120)`) or the fake window in `tests/test_ui.py`.

## Architecture

- `main.py` — curses front-end, CLI args, all screens (shop BUY/SELL/GACHA, inventory, gacha reveal), main loop; `handle_key` maps keys to `combat.ActionResult`.
- `entities.py` — `GameState` (dungeon, player, enemies, items, visible, log, rng, shop, `gacha_rng`, `gacha_state`), `Player` (inventory, equipment, arrows, speed charge), enemy specs, floor spawns, `advance_floor`.
- `combat.py` — attacks with weapon damage/speed/crit/pen/reach/ranged, XP, potions, bump movement, descend, enemy AI, wait-heal.
- `map_gen.py` — room/corridor generation, `(x, y)` coords, tiles indexed `tiles[y][x]`, shopkeeper placement.
- `fov.py`, `items.py` (catalog, rarity/affix generation, comparisons), `shop.py` (typed stock, buy/sell/buyback/restock), `gacha.py` (rolls, pity, salvage), `scores.py` (JSON persistence).

Turn flow: key -> `ActionResult`; the loop advances `turn`, recomputes FOV, and runs enemies only when `consumes_turn` is set. Keep non-turn actions (menus, shop open) at `consumes_turn=False`.

## Non-obvious constraints

- **Two RNGs**: `state.rng` drives map generation, spawns, shop stock, combat, and item drops. Changing the number/order of calls changes seeded layouts. Gacha uses the separate `state.gacha_rng` (seeded from the run seed) so pulls cannot alter dungeon layout or shop stock.
- **Equipment mutates totals**: `Player.atk`/`defense` already include gear and level-ups. Equip/unequip must add/remove only the item delta — there is no separate base stat to recompute from. Weapons can carry both `damage` and `defense` (Guardian affix); unequipping a weapon must remove both.
- **Weapon damage**: `ItemSpec.damage` is a rolled range added to `Player.atk`; `atk` is base power. Enemy attacks use `atk + randint(-1, 1)`. Speed is tracked by `Player.attack_charge` (`>= 1` strikes); ranged weapons spend `Player.arrows` once per attack action.
- **Two-handed gear**: equipping a two-handed weapon stows armor, and equipping armor stows a two-handed weapon. Keep both deltas reversible.
- **`gold` vs `gold_earned`**: `gold` is spendable. `gold_earned` increments only on floor gold pickups and is what `scores.final_score` uses. Never change `gold_earned` in buy/sell/buyback/gacha/salvage.
- **Shops**: floors satisfy `floor >= 3 and floor % 3 == 0`. The keeper is a room center, excluded from spawns and blocked in enemy pathing. `state.shop` is rolled on floor entry and stored on `GameState`, not on the map tile. Types cycle blacksmith → apothecary → general by floor tier; buyback/salvage prices must never let a buy→sell loop profit.
- **Gacha economics**: generated items resell for their fixed salvage value (`items.sell_price`), not half their nominal price. Keep expected salvage below roll cost when changing weights/values.
- **Curses**: use `main._safe_addstr`/`_safe_addch`; raw `addstr`/`addch` raises `curses.error` on the bottom-right cell. Every screen must handle terminals below 80x24 (draw "too small" and return).
- **Keys**: arrows move; `.` waits (heals `WAIT_HEAL`); `d` descends; `q` potion; `i` inventory; `?` help; `Q` quit. `d` also closes the shop/inventory screens — don't reuse it inside menus. In the shop, Left/Right (or Tab) cycle BUY/SELL/GACHA and `r` restocks consumables once.
- **Player detection** in `combat` is `glyph == "@"`, so fake players in tests need that glyph.
- **Writable state files**: `~/.roguelike_scores.json` and `~/.roguelike_crash.log`. `scores.load_scores`/`add_score` accept `path=`; pass a temp path in tests instead of touching real scores.

## Headless UI testing gotchas

- `curses` exposes no `ACS_*` constants without `initscr()`, so fake windows must stub them (see `tests/test_ui.py`).
- A fake window needs `getmaxyx`, `erase`, `addch`, `addnstr`, `refresh`, `getch`; `main` calls all of them.
- In a real pty, curses enables application cursor keys, so send arrow keys as `\x1bOC`/`\x1bOD`, not `\x1b[C`/`\x1b[D`.

Design rationale and the original phase plan: `/home/dharshith/.opencode/plan/shop-weapons-gacha.md` (implemented; keep for context).
