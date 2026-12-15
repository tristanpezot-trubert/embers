"""Line of sight: what a player can see from where they stand. Pure maths, no pygame."""

import math
from collections.abc import Iterator

from game.config import NIGHTMARE_CONE, NIGHTMARE_NEAR, TILE
from game.maze import Maze


def _walk(maze: Maze, x: float, y: float, angle: float, max_dist: float) -> Iterator[tuple[float, tuple[int, int]]]:
    """Yield (distance, tile) for each tile a ray enters, stopping after the first wall or at max_dist.
    Steps one tile boundary at a time (DDA), so it never skips a thin wall."""
    dx, dy = math.cos(angle), math.sin(angle)
    tx, ty = int(x // TILE), int(y // TILE)
    step_x, step_y = (1 if dx > 0 else -1), (1 if dy > 0 else -1)
    next_x = ((tx + (step_x > 0)) * TILE - x) / dx if dx else math.inf  # distance to the next vertical line
    next_y = ((ty + (step_y > 0)) * TILE - y) / dy if dy else math.inf
    delta_x = TILE / abs(dx) if dx else math.inf
    delta_y = TILE / abs(dy) if dy else math.inf
    while True:
        if next_x < next_y:
            dist, next_x, tx = next_x, next_x + delta_x, tx + step_x
        else:
            dist, next_y, ty = next_y, next_y + delta_y, ty + step_y
        if dist >= max_dist:
            return
        yield dist, (tx, ty)
        if maze.is_wall(tx, ty):
            return


def ray_length(maze: Maze, x: float, y: float, angle: float, max_dist: float) -> float:
    """Distance from (x, y) along `angle` to the first wall, or max_dist."""
    for dist, tile in _walk(maze, x, y, angle, max_dist):
        if maze.is_wall(*tile):
            return dist
    return max_dist


def sight_reach(angle: float, facing: float | None, radius: float) -> float:
    """How far you see along `angle`. facing=None: all around. Nightmare: far only in the cone you face."""
    if facing is None:
        return radius
    off = abs((angle - facing + math.pi) % math.tau - math.pi)
    return radius if off <= NIGHTMARE_CONE else min(NIGHTMARE_NEAR, radius)


def in_sight(maze: Maze, x: float, y: float, facing: float | None, tx: float, ty: float, radius: float) -> bool:
    """Can someone at (x, y) see the point (tx, ty)? Same rule as the sight polygon."""
    d = math.hypot(tx - x, ty - y)
    a = math.atan2(ty - y, tx - x)
    return d <= sight_reach(a, facing, radius) and ray_length(maze, x, y, a, d) >= d


def seen_tiles(maze: Maze, x: float, y: float, radius: float, rays: int, facing: float | None = None) -> set[tuple[int, int]]:
    """Every tile in sight from (x, y), including the faces of the walls that block it."""
    seen = {(int(x // TILE), int(y // TILE))}
    for i in range(rays):
        a = i / rays * math.tau
        seen.update(tile for _, tile in _walk(maze, x, y, a, sight_reach(a, facing, radius)))
    return seen


def sight_polygon(
    maze: Maze, x: float, y: float, radius: float, rays: int, peek: float, facing: float | None = None
) -> list[tuple[float, float]]:
    """Outline of the area visible from (x, y). Rays that hit a wall go `peek` px into it,
    so the wall's face is visible too. With `facing` (nightmare), only a cone sees far."""
    points = []
    for i in range(rays):
        a = i / rays * math.tau
        reach = sight_reach(a, facing, radius)
        d = ray_length(maze, x, y, a, reach)
        if d < reach:
            d += peek
        points.append((x + math.cos(a) * d, y + math.sin(a) * d))
    return points
