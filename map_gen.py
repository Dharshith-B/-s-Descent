"""Procedural dungeon generation for the terminal roguelike.

The map is a grid of single-character glyphs.  Entity and item placement is
handled by :mod:`entities`; this module only guarantees a connected set of
rooms, corridors, and one staircase.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

WALL = "#"
FLOOR = "."
STAIRS = ">"

DEFAULT_WIDTH = 80
DEFAULT_HEIGHT = 30

Coord = tuple[int, int]


@dataclass(frozen=True)
class Tile:
    glyph: str
    walkable: bool
    transparent: bool


TILES: dict[str, Tile] = {
    WALL: Tile(WALL, False, False),
    FLOOR: Tile(FLOOR, True, True),
    STAIRS: Tile(STAIRS, True, True),
}


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    w: int
    h: int

    @property
    def center(self) -> Coord:
        return (self.x + self.w // 2, self.y + self.h // 2)

    def cells(self) -> list[Coord]:
        return [
            (x, y)
            for y in range(self.y, self.y + self.h)
            for x in range(self.x, self.x + self.w)
        ]

    def intersects(self, other: "Rect", pad: int = 1) -> bool:
        return not (
            self.x + self.w + pad <= other.x
            or other.x + other.w + pad <= self.x
            or self.y + self.h + pad <= other.y
            or other.y + other.h + pad <= self.y
        )

    def contains(self, x: int, y: int) -> bool:
        return self.x <= x < self.x + self.w and self.y <= y < self.y + self.h


@dataclass
class Dungeon:
    width: int
    height: int
    tiles: list[list[str]]
    explored: list[list[bool]]
    rooms: list[Rect]
    start: Coord
    stairs: Coord
    shopkeeper: Coord | None = None

    def in_bounds(self, x: int, y: int) -> bool:
        return 0 <= x < self.width and 0 <= y < self.height

    def glyph(self, x: int, y: int) -> str:
        if not self.in_bounds(x, y):
            return WALL
        return self.tiles[y][x]

    def walkable(self, x: int, y: int) -> bool:
        if not self.in_bounds(x, y):
            return False
        return TILES.get(self.tiles[y][x], TILES[WALL]).walkable

    def opaque(self, x: int, y: int) -> bool:
        if not self.in_bounds(x, y):
            return True
        return not TILES.get(self.tiles[y][x], TILES[WALL]).transparent

    def set_tile(self, x: int, y: int, glyph: str) -> None:
        if self.in_bounds(x, y):
            self.tiles[y][x] = glyph


def _blank_dungeon(width: int, height: int) -> Dungeon:
    return Dungeon(
        width=width,
        height=height,
        tiles=[[WALL for _ in range(width)] for _ in range(height)],
        explored=[[False for _ in range(width)] for _ in range(height)],
        rooms=[],
        start=(1, 1),
        stairs=(1, 1),
    )


def carve_room(dungeon: Dungeon, room: Rect) -> None:
    for x, y in room.cells():
        dungeon.set_tile(x, y, FLOOR)


def _carve_h(dungeon: Dungeon, x0: int, x1: int, y: int) -> None:
    for x in range(min(x0, x1), max(x0, x1) + 1):
        dungeon.set_tile(x, y, FLOOR)


def _carve_v(dungeon: Dungeon, y0: int, y1: int, x: int) -> None:
    for y in range(min(y0, y1), max(y0, y1) + 1):
        dungeon.set_tile(x, y, FLOOR)


def carve_corridor(
    dungeon: Dungeon,
    a: Coord,
    b: Coord,
    rng: random.Random,
) -> None:
    """Carve an L-shaped corridor between two points."""
    ax, ay = a
    bx, by = b
    if rng.random() < 0.5:
        _carve_h(dungeon, ax, bx, ay)
        _carve_v(dungeon, ay, by, bx)
    else:
        _carve_v(dungeon, ay, by, ax)
        _carve_h(dungeon, ax, bx, by)


def _try_add_room(
    dungeon: Dungeon,
    rng: random.Random,
    room_w: int,
    room_h: int,
) -> Rect | None:
    max_x = dungeon.width - room_w - 2
    max_y = dungeon.height - room_h - 2
    if max_x < 1 or max_y < 1:
        return None
    for _ in range(120):
        x = rng.randint(1, max_x)
        y = rng.randint(1, max_y)
        room = Rect(x, y, room_w, room_h)
        if any(room.intersects(other, pad=1) for other in dungeon.rooms):
            continue
        carve_room(dungeon, room)
        if dungeon.rooms:
            carve_corridor(dungeon, dungeon.rooms[-1].center, room.center, rng)
        dungeon.rooms.append(room)
        return room
    return None


def _fallback_rooms(dungeon: Dungeon) -> None:
    """Guarantee at least two rooms even if random placement was unlucky."""
    if not dungeon.rooms:
        room = Rect(1, 1, min(12, dungeon.width - 4), min(7, dungeon.height - 4))
        carve_room(dungeon, room)
        dungeon.rooms.append(room)

    if len(dungeon.rooms) >= 2:
        return

    room_w = min(8, dungeon.width - 4)
    room_h = min(5, dungeon.height - 4)
    candidates = [
        Rect(dungeon.width - room_w - 2, dungeon.height - room_h - 2, room_w, room_h),
        Rect(dungeon.width - room_w - 2, 1, room_w, room_h),
        Rect(1, dungeon.height - room_h - 2, room_w, room_h),
    ]
    for room in candidates:
        if any(room.intersects(other, pad=1) for other in dungeon.rooms):
            continue
        carve_room(dungeon, room)
        carve_corridor(dungeon, dungeon.rooms[-1].center, room.center, random.Random(0))
        dungeon.rooms.append(room)
        return


def generate(
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
    floor: int = 1,
    rng: random.Random | None = None,
) -> Dungeon:
    """Generate one connected dungeon floor with rooms, corridors and stairs."""
    rng = rng or random.Random()
    width = max(30, int(width))
    height = max(16, int(height))
    dungeon = _blank_dungeon(width, height)

    target_rooms = min(8 + max(1, floor) * 2, 18)
    for _ in range(400):
        if len(dungeon.rooms) >= target_rooms:
            break
        room_w = rng.randint(4, min(10, width - 4))
        room_h = rng.randint(3, min(7, height - 4))
        _try_add_room(dungeon, rng, room_w, room_h)

    _fallback_rooms(dungeon)

    start = dungeon.rooms[0].center
    stairs_room = max(
        dungeon.rooms,
        key=lambda r: abs(r.center[0] - start[0]) + abs(r.center[1] - start[1]),
    )
    stairs = stairs_room.center

    if stairs == start:
        candidate = random_floor_tile(
            dungeon,
            rng,
            min_distance_from=start,
            min_distance=5,
        )
        if candidate is not None:
            stairs = candidate

    dungeon.start = start
    dungeon.stairs = stairs
    dungeon.set_tile(*stairs, STAIRS)

    shopkeeper: Coord | None = None
    if floor >= 3 and floor % 3 == 0:
        candidates = [
            room
            for room in dungeon.rooms
            if room.center not in (start, stairs)
        ]
        if candidates:
            shopkeeper = rng.choice(candidates).center
    dungeon.shopkeeper = shopkeeper
    return dungeon


def random_floor_tile(
    dungeon: Dungeon,
    rng: random.Random,
    *,
    exclude: set[Coord] | None = None,
    min_distance_from: Coord | None = None,
    min_distance: int = 0,
) -> Coord | None:
    """Return a random walkable, non-stair tile matching the constraints."""
    candidates: list[Coord] = []
    for y in range(1, dungeon.height - 1):
        for x in range(1, dungeon.width - 1):
            if not dungeon.walkable(x, y):
                continue
            if dungeon.glyph(x, y) == STAIRS:
                continue
            if exclude is not None and (x, y) in exclude:
                continue
            if min_distance_from is not None:
                distance = max(
                    abs(x - min_distance_from[0]),
                    abs(y - min_distance_from[1]),
                )
                if distance < min_distance:
                    continue
            candidates.append((x, y))
    if not candidates:
        return None
    return rng.choice(candidates)
