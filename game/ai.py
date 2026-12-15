"""Monster decisions. Monsters walk tile centre to tile centre, so they never need wall collision."""

import math
import random

from game.config import MONSTER_RADIUS, MONSTER_SIGHT, MONSTER_SIGHT_TORCH, MONSTER_WAIT, MONSTER_ZONE_RADIUS
from game.entities import Monster, Player
from game.fire import Campfire, FireState
from game.maze import Maze, tile_center, tile_of
from game.vision import ray_length


def push_path(maze: Maze, start: tuple[int, int], away_from: tuple[int, int], steps: int) -> list[tuple[int, int]]:
    """Tiles a shoved monster slides through: from start, up to `steps` tiles along the corridors,
    ending on the tile furthest (by walking distance) from away_from."""
    far = maze.distances(away_from)
    parent: dict[tuple[int, int], tuple[int, int] | None] = {start: None}
    frontier = [start]
    for _ in range(steps):
        nxt = []
        for t in frontier:
            for n in maze.neighbours(*t):
                if n not in parent:
                    parent[n] = t
                    nxt.append(n)
        frontier = nxt
    tile: tuple[int, int] | None = max(parent, key=lambda t: far.get(t, -1))
    path = []
    while tile is not None:
        path.append(tile)
        tile = parent[tile]
    return path[::-1]


def untouchable(p: Player) -> bool:
    """Hidden, already down, or just respawned: monsters can neither catch nor hunt this player."""
    return p.hidden or p.downed or p.grace > 0 or p.god


def can_see(m: Monster, p: Player, maze: Maze) -> bool:
    """A monster spots a player who isn't hiding, is close enough (further with a lit torch)
    and has no wall in between."""
    if untouchable(p):
        return False
    d = math.hypot(p.x - m.x, p.y - m.y)
    if d > (MONSTER_SIGHT_TORCH if p.torch else MONSTER_SIGHT):
        return False
    return d < 1 or ray_length(maze, m.x, m.y, math.atan2(p.y - m.y, p.x - m.x), d) >= d


def choose_target(m: Monster, maze: Maze, fire: Campfire, players: list[Player], rng: random.Random) -> tuple[int, int]:
    """Pick the next tile for a monster standing on a tile centre."""
    here = tile_of(m.x, m.y)
    fire_out = fire.state is FireState.OUT
    lit = lambda t: not fire_out and math.dist(tile_center(*t), (fire.x, fire.y)) < fire.light_radius + MONSTER_RADIUS

    if m.prey is not None and untouchable(players[m.prey]):
        m.prey = None  # lost them: back to patrolling
    if m.prey is None:
        # A monster only hunts someone it has spotted itself (a dead fire just means camp isn't safe any more)
        targets = [p for p in players if can_see(m, p, maze)]
        if targets:
            m.prey = min(targets, key=lambda p: math.hypot(p.x - m.x, p.y - m.y)).id
    m.chasing = m.prey is not None

    if lit(here):  # caught in the light (the fire grew or was relit): get out before anything else
        return max(maze.neighbours(*here) + [here], key=lambda t: math.dist(tile_center(*t), (fire.x, fire.y)))

    if m.chasing:
        prey = players[m.prey]
        step = maze.next_step(here, tile_of(prey.x, prey.y))
        if step and not lit(step):
            return step
        if step:  # the firelight keeps it out: wait at the edge
            m.wait = MONSTER_WAIT
            return here

    options = [t for t in maze.neighbours(*here) if not lit(t)]
    if not options:
        return here
    if m.zone and _tiles_apart(here, m.zone) > MONSTER_ZONE_RADIUS:  # walk back to its zone
        step = maze.next_step(here, m.zone)
        if step and not lit(step):
            return step
    inside = [t for t in options if not m.zone or _tiles_apart(t, m.zone) <= MONSTER_ZONE_RADIUS] or options
    forward = [t for t in inside if t != m.prev]  # no U-turns unless at a dead end
    return rng.choice(forward or inside)


def _tiles_apart(a: tuple[int, int], b: tuple[int, int]) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])
