import math
from collections import deque

from game.config import TILE

# Map legend: '#' wall, '.' floor, '1' '2' player spawns, 'C' campfire, 'w' wood, 'f' food, 'H' hiding spot,
# 'M' monster (test maps only: real monsters spawn at night), 'K' key piece, 'E' exit, 'x' stun weapon, 'p' push weapon, 'S' fire source,
# 'D' moving wall (open by day), 'g' gold, '$' merchant. Maps come from game/mapgen.py.


OVERLAP_SLACK = 0.01  # px: more than the 0.005 px snapshots round positions by


class Maze:
    def __init__(self, rows: list[str]) -> None:
        assert rows and all(len(r) == len(rows[0]) for r in rows), "maze rows must all be the same width"
        self.rows = rows
        self.w = len(rows[0])
        self.h = len(rows)
        self.closed: set[tuple[int, int]] = set()  # moving walls ('D') currently shut

    def is_wall(self, tx: int, ty: int) -> bool:
        if not (0 <= tx < self.w and 0 <= ty < self.h):
            return True
        return self.rows[ty][tx] == "#" or (tx, ty) in self.closed

    def char_at(self, tx: int, ty: int) -> str:
        return self.rows[ty][tx] if 0 <= tx < self.w and 0 <= ty < self.h else "#"

    def neighbours(self, tx: int, ty: int) -> list[tuple[int, int]]:
        return [n for n in ((tx + 1, ty), (tx - 1, ty), (tx, ty + 1), (tx, ty - 1)) if not self.is_wall(*n)]

    def distances(self, start: tuple[int, int]) -> dict[tuple[int, int], int]:
        """Steps from start to every reachable tile (BFS)."""
        dist, todo = {start: 0}, deque([start])
        while todo:
            cur = todo.popleft()
            for n in self.neighbours(*cur):
                if n not in dist:
                    dist[n] = dist[cur] + 1
                    todo.append(n)
        return dist

    def next_step(self, start: tuple[int, int], goal: tuple[int, int]) -> tuple[int, int] | None:
        """First tile on a shortest path from start to goal (BFS), or None if unreachable / already there."""
        came_from: dict[tuple[int, int], tuple[int, int]] = {start: start}
        todo = deque([start])
        while todo:
            cur = todo.popleft()
            if cur == goal:
                while came_from[cur] != start:
                    cur = came_from[cur]
                return None if cur == start else cur
            for n in self.neighbours(*cur):
                if n not in came_from:
                    came_from[n] = cur
                    todo.append(n)
        return None

    def find(self, ch: str) -> list[tuple[int, int]]:
        return [(x, y) for y, row in enumerate(self.rows) for x, c in enumerate(row) if c == ch]

    def blocked(self, x: float, y: float, r: float) -> bool:
        """True if the square box of half-size r centred on (x, y) overlaps a wall. Touching isn't overlapping,
        and neither is a hundredth of a pixel: rounding must never make server and client disagree."""
        x0, x1 = math.floor((x - r + OVERLAP_SLACK) / TILE), math.floor((x + r - OVERLAP_SLACK) / TILE)
        y0, y1 = math.floor((y - r + OVERLAP_SLACK) / TILE), math.floor((y + r - OVERLAP_SLACK) / TILE)
        return any(self.is_wall(tx, ty) for ty in range(y0, y1 + 1) for tx in range(x0, x1 + 1))

    def move(self, x: float, y: float, r: float, dx: float, dy: float) -> tuple[float, float]:
        """Move a box by (dx, dy), one axis at a time, stopping flush against walls.
        Assumes |dx|, |dy| < TILE (guaranteed by MAX_DT)."""
        if dx:
            nx = x + dx
            if self.blocked(nx, y, r):
                nx = math.floor((nx + r) / TILE) * TILE - r if dx > 0 else (math.floor((nx - r) / TILE) + 1) * TILE + r
            x = nx
        if dy:
            ny = y + dy
            if self.blocked(x, ny, r):
                ny = math.floor((ny + r) / TILE) * TILE - r if dy > 0 else (math.floor((ny - r) / TILE) + 1) * TILE + r
            y = ny
        return x, y


def tile_of(x: float, y: float) -> tuple[int, int]:
    return int(x // TILE), int(y // TILE)


def tile_center(tx: int, ty: int) -> tuple[float, float]:
    return (tx + 0.5) * TILE, (ty + 0.5) * TILE
