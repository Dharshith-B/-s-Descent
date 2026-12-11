"""Field of view using recursive shadowcasting."""

from __future__ import annotations

import map_gen

Coord = tuple[int, int]
RADIUS = 7

# (xx, xy, yx, yy) multipliers for the eight octants.
_MULT = (
    (1, 0, 0, -1),
    (0, 1, -1, 0),
    (0, -1, -1, 0),
    (-1, 0, 0, -1),
    (-1, 0, 0, 1),
    (0, -1, 1, 0),
    (0, 1, 1, 0),
    (1, 0, 0, 1),
)


def compute_fov(
    dungeon: map_gen.Dungeon,
    origin: Coord,
    radius: int = RADIUS,
) -> set[Coord]:
    """Return every map coordinate currently visible from ``origin``."""
    visible: set[Coord] = set()
    ox, oy = origin
    if not dungeon.in_bounds(ox, oy):
        return visible

    visible.add(origin)
    if radius <= 0:
        return visible

    for xx, xy, yx, yy in _MULT:
        _cast_light(
            dungeon,
            ox,
            oy,
            1,
            1.0,
            0.0,
            radius,
            xx,
            xy,
            yx,
            yy,
            visible,
        )
    return visible


def _cast_light(
    dungeon: map_gen.Dungeon,
    cx: int,
    cy: int,
    row: int,
    start: float,
    end: float,
    radius: int,
    xx: int,
    xy: int,
    yx: int,
    yy: int,
    visible: set[Coord],
) -> None:
    if start < end:
        return

    radius_sq = radius * radius
    for j in range(row, radius + 1):
        dx = -j - 1
        dy = -j
        blocked = False
        new_start = start

        while dx <= 0:
            dx += 1
            x = cx + dx * xx + dy * xy
            y = cy + dx * yx + dy * yy

            left_slope = (dx - 0.5) / (dy + 0.5)
            right_slope = (dx + 0.5) / (dy - 0.5)

            if start < right_slope:
                continue
            if end > left_slope:
                break

            if dungeon.in_bounds(x, y) and dx * dx + dy * dy <= radius_sq:
                visible.add((x, y))

            if blocked:
                if dungeon.opaque(x, y):
                    new_start = right_slope
                    continue
                blocked = False
                start = new_start
            elif dungeon.opaque(x, y) and j < radius:
                blocked = True
                _cast_light(
                    dungeon,
                    cx,
                    cy,
                    j + 1,
                    start,
                    left_slope,
                    radius,
                    xx,
                    xy,
                    yx,
                    yy,
                    visible,
                )
                new_start = right_slope

        if blocked:
            break


def mark_explored(
    dungeon: map_gen.Dungeon,
    visible: set[Coord],
) -> None:
    """Permanently mark every currently visible cell as explored."""
    for x, y in visible:
        if dungeon.in_bounds(x, y):
            dungeon.explored[y][x] = True


def has_line_of_sight(
    dungeon: map_gen.Dungeon,
    a: Coord,
    b: Coord,
) -> bool:
    """Bresenham line of sight; the endpoint's opacity is ignored."""
    if not dungeon.in_bounds(*a) or not dungeon.in_bounds(*b):
        return False
    x0, y0 = a
    x1, y1 = b
    dx = abs(x1 - x0)
    dy = -abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx + dy
    x, y = x0, y0

    while (x, y) != (x1, y1):
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x += sx
        if e2 <= dx:
            err += dx
            y += sy
        if (x, y) == (x1, y1):
            break
        if dungeon.opaque(x, y):
            return False
    return True
