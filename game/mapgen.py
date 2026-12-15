"""Random maze generator. Same rng seed -> same map."""

import random
from collections import deque

from game.config import (
    KEYS_NEEDED, MAP_H, MAP_ITEMS, MAP_KEY_SPACING, MAP_LOOPS, MAP_MOVING_WALLS, MAP_W,
)

Tile = tuple[int, int]
CAMP_HALF_W, CAMP_HALF_H = 4, 2  # camp room is 9 x 5 tiles


def generate(rng: random.Random, w: int = MAP_W, h: int = MAP_H, keys: int = KEYS_NEEDED) -> list[str]:
    assert w % 2 and h % 2 and w >= 2 * CAMP_HALF_W + 5 and h >= 2 * CAMP_HALF_H + 5, "map size must be odd and big enough"
    grid = [["#"] * w for _ in range(h)]
    _carve_maze(grid, rng)
    _add_loops(grid, rng)

    cx, cy = w // 2 | 1, h // 2 | 1  # odd, so the room lines up with the maze cells
    camp = {(x, y) for y in range(cy - CAMP_HALF_H, cy + CAMP_HALF_H + 1) for x in range(cx - CAMP_HALF_W, cx + CAMP_HALF_W + 1)}
    for x, y in camp:
        grid[y][x] = "."
    grid[cy][cx], grid[cy][cx + 2], grid[cy][cx + 3], grid[cy][cx - 3] = "C", "1", "2", "$"

    dist = _distances(grid, (cx, cy))
    far = max(dist.values())
    dead_ends = [t for t in dist if t not in camp and len(_open_neighbours(grid, *t)) == 1]

    # Exit: hidden in a dead end, in the furthest quarter of the maze
    exit_options = [t for t in dead_ends if dist[t] >= 0.75 * far] or [t for t in dist if dist[t] >= 0.75 * far]
    exit_tile = rng.choice(exit_options)
    grid[exit_tile[1]][exit_tile[0]] = "E"
    placed = [exit_tile]

    # Keys: far from camp, spread out; dead ends first, any far floor if they run out
    far_tiles = [t for t in dead_ends if dist[t] >= 0.4 * far and t != exit_tile]
    far_tiles += [t for t in dist if dist[t] >= 0.4 * far and t not in far_tiles and t != exit_tile and t not in camp]
    spacing = MAP_KEY_SPACING
    while len(placed) < keys + 1:
        options = [t for t in far_tiles if grid[t[1]][t[0]] == "." and all(_manhattan(t, o) >= spacing for o in placed)]
        if not options:
            spacing -= 1  # tiny map: relax the spacing rather than fail
            continue
        t = rng.choice(options)
        grid[t[1]][t[0]] = "K"
        placed.append(t)

    _add_moving_walls(grid, rng, camp)

    free = [t for t in dist if grid[t[1]][t[0]] == "." and t not in camp]
    rng.shuffle(free)
    for ch, count in MAP_ITEMS.items():
        for _ in range(min(count, len(free))):
            x, y = free.pop()
            grid[y][x] = ch
    return ["".join(row) for row in grid]


def _carve_maze(grid: list[list[str]], rng: random.Random) -> None:
    """Perfect maze on the odd cells (iterative backtracker): exactly one path between any two cells."""
    h, w = len(grid), len(grid[0])
    start = (1, 1)
    grid[1][1] = "."
    stack = [start]
    while stack:
        x, y = stack[-1]
        options = [(x + dx, y + dy) for dx, dy in ((2, 0), (-2, 0), (0, 2), (0, -2))
                   if 0 < x + dx < w - 1 and 0 < y + dy < h - 1 and grid[y + dy][x + dx] == "#"]
        if not options:
            stack.pop()
            continue
        nx, ny = rng.choice(options)
        grid[(y + ny) // 2][(x + nx) // 2] = "."
        grid[ny][nx] = "."
        stack.append((nx, ny))


def _add_loops(grid: list[list[str]], rng: random.Random) -> None:
    """Knock out some walls that sit between two corridors, so there is more than one way around."""
    h, w = len(grid), len(grid[0])
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            if grid[y][x] != "#" or rng.random() >= MAP_LOOPS:
                continue
            between_h = grid[y][x - 1] != "#" and grid[y][x + 1] != "#" and grid[y - 1][x] == "#" and grid[y + 1][x] == "#"
            between_v = grid[y - 1][x] != "#" and grid[y + 1][x] != "#" and grid[y][x - 1] == "#" and grid[y][x + 1] == "#"
            if between_h or between_v:
                grid[y][x] = "."


def _add_moving_walls(grid: list[list[str]], rng: random.Random, camp: set[Tile]) -> None:
    """Moving walls go on straight corridor tiles that sit on a loop: shutting one alone never cuts the map."""
    total = sum(row.count(".") + sum(row.count(c) for c in "C12EK$") for row in grid)
    candidates = [
        (x, y) for y, row in enumerate(grid) for x, c in enumerate(row)
        if c == "." and (x, y) not in camp and _is_straight(grid, x, y)
    ]
    rng.shuffle(candidates)
    placed: list[Tile] = []
    for x, y in candidates:
        if len(placed) == MAP_MOVING_WALLS:
            break
        if any(_manhattan((x, y), p) < 5 for p in placed):
            continue
        grid[y][x] = "#"
        still_whole = len(_distances(grid, next(_find(grid, "C")))) == total - 1
        grid[y][x] = "D" if still_whole else "."
        if still_whole:
            placed.append((x, y))


def _is_straight(grid: list[list[str]], x: int, y: int) -> bool:
    n = set(_open_neighbours(grid, x, y))
    return n in ({(x - 1, y), (x + 1, y)}, {(x, y - 1), (x, y + 1)})


def _open_neighbours(grid: list[list[str]], x: int, y: int) -> list[Tile]:
    return [(nx, ny) for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)) if grid[ny][nx] != "#"]


def _distances(grid: list[list[str]], start: Tile) -> dict[Tile, int]:
    dist, todo = {start: 0}, deque([start])
    while todo:
        cur = todo.popleft()
        for n in _open_neighbours(grid, *cur):
            if n not in dist:
                dist[n] = dist[cur] + 1
                todo.append(n)
    return dist


def _find(grid: list[list[str]], ch: str):
    return ((x, y) for y, row in enumerate(grid) for x, c in enumerate(row) if c == ch)


def _manhattan(a: Tile, b: Tile) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])
