"""Placeholder art drawn from simple shapes. Every function draws at screen coordinates (x, y)."""

import math
import random

import pygame

from game.config import TILE
from game.fire import FireState
from game.maze import Maze

FLOOR = (40, 36, 30)
STONE = 64  # base grey of wall bricks
GOLD = (250, 205, 70)
GOLD_DARK = (165, 115, 20)

_glow_cache: dict[tuple[int, tuple[int, int, int]], pygame.Surface] = {}


def glow(radius: int, color: tuple[int, int, int]) -> pygame.Surface:
    """Soft round glow, black at the edge: blit with BLEND_RGB_ADD."""
    key = (radius, color)
    if key not in _glow_cache:
        surf = pygame.Surface((radius * 2, radius * 2))
        for r in range(radius, 0, -1):
            k = (1 - r / radius) ** 1.5
            pygame.draw.circle(surf, [int(c * k) for c in color], (radius, radius), r)
        _glow_cache[key] = surf
    return _glow_cache[key]


# ---------------------------------------------------------------- maze

def build_background(maze: Maze) -> pygame.Surface:
    """Floor and fixed walls for the whole map, drawn once."""
    surf = pygame.Surface((maze.w * TILE, maze.h * TILE))
    for ty in range(maze.h):
        for tx in range(maze.w):
            rng = random.Random(tx * 7919 + ty)  # same look every time
            x, y = tx * TILE, ty * TILE
            if maze.rows[ty][tx] == "#":
                _bricks(surf, x, y, ty, rng, (8, 4, -4))
                if maze.char_at(tx, ty + 1) != "#":  # front face gives the wall some height
                    surf.fill((STONE - 34, STONE - 37, STONE - 40), (x, y + TILE - 7, TILE, 7))
                    pygame.draw.line(surf, (STONE - 10, STONE - 13, STONE - 16), (x, y + TILE - 7), (x + TILE - 1, y + TILE - 7))
                if maze.char_at(tx, ty - 1) != "#":
                    pygame.draw.line(surf, (STONE + 30, STONE + 27, STONE + 20), (x, y), (x + TILE - 1, y), 2)
            else:
                _floor(surf, x, y, rng)
                if maze.rows[ty][tx] == "D":  # grooves where a wall can rise at night
                    for gy in (y + 6, y + TILE - 7):
                        pygame.draw.line(surf, (24, 20, 17), (x + 2, gy), (x + TILE - 3, gy), 2)
                    for cx in (x + 4, x + TILE - 5):
                        for cy in (y + 6, y + TILE - 7):
                            pygame.draw.circle(surf, (80, 70, 60), (cx, cy), 2)
    return surf


def _floor(surf: pygame.Surface, x: int, y: int, rng: random.Random) -> None:
    v = rng.randint(-3, 3)
    surf.fill((FLOOR[0] + v, FLOOR[1] + v, FLOOR[2] + v), (x, y, TILE, TILE))
    for _ in range(7):
        d = rng.choice((-9, -6, 6, 9))
        surf.fill((FLOOR[0] + d, FLOOR[1] + d, FLOOR[2] + d), (x + rng.randrange(TILE - 2), y + rng.randrange(TILE - 2), 2, 2))
    if rng.random() < 0.15:  # pebble
        px, py = x + rng.randrange(6, TILE - 6), y + rng.randrange(6, TILE - 6)
        pygame.draw.circle(surf, (62, 58, 52), (px, py), 2)
        pygame.draw.circle(surf, (80, 76, 70), (px - 1, py - 1), 1)


def _bricks(surf: pygame.Surface, x: int, y: int, ty: int, rng: random.Random, tint: tuple[int, int, int]) -> None:
    tile = pygame.Rect(x, y, TILE, TILE)
    mortar = (STONE - 30, STONE - 32, STONE - 34)
    for row in range(4):
        off = 8 if (ty * 4 + row) % 2 else 0  # stagger rows
        for bx in range(-off, TILE, 16):
            brick = pygame.Rect(x + bx, y + row * 8, 16, 8).clip(tile)
            s = STONE + rng.randint(-7, 7)
            surf.fill((s + tint[0], s + tint[1], s + tint[2]), brick)
            pygame.draw.rect(surf, mortar, brick, 1)
            if rng.random() < 0.12:  # crack
                cx = brick.x + rng.randrange(2, max(brick.w - 2, 3))
                pygame.draw.line(surf, mortar, (cx, brick.y + 1), (cx + rng.choice((-2, 2)), brick.bottom - 2))


def moving_wall(surf: pygame.Surface, x: int, y: int, tx: int, ty: int) -> None:
    """A raised moving wall: reddish stone held by iron bands."""
    _bricks(surf, x, y, ty, random.Random(tx * 31 + ty), (40, 8, -6))
    for by in (y + 7, y + TILE - 9):
        surf.fill((45, 42, 44), (x, by, TILE, 3))
        for rx in (x + 4, x + TILE - 5):
            pygame.draw.circle(surf, (120, 115, 110), (rx, by + 1), 1)


# ---------------------------------------------------------------- items

def log_pile(surf: pygame.Surface, x: float, y: float) -> None:
    for dx, dy in ((-5, 3), (5, 3), (0, -3)):
        _log(surf, x + dx, y + dy)


def _log(surf: pygame.Surface, x: float, y: float) -> None:
    pygame.draw.rect(surf, (92, 58, 30), (x - 9, y - 3, 18, 7), border_radius=3)
    pygame.draw.line(surf, (66, 40, 20), (x - 7, y - 1), (x + 4, y - 1))  # bark
    pygame.draw.line(surf, (118, 78, 40), (x - 6, y + 2), (x + 3, y + 2))
    pygame.draw.ellipse(surf, (200, 165, 110), (x + 5, y - 3, 5, 7))  # cut end
    pygame.draw.ellipse(surf, (150, 110, 64), (x + 6, y - 1, 3, 3))  # growth ring


def apple(surf: pygame.Surface, x: float, y: float) -> None:
    pygame.draw.circle(surf, (175, 35, 35), (x, y + 1), 6)
    pygame.draw.circle(surf, (235, 110, 100), (x - 2, y - 1), 2)
    pygame.draw.line(surf, (90, 60, 30), (x, y - 4), (x + 1, y - 8), 2)
    pygame.draw.ellipse(surf, (70, 150, 60), (x + 1, y - 9, 6, 3))


def key(surf: pygame.Surface, x: float, y: float, time: float, active: bool) -> None:
    y += math.sin(time * 3 + x) * 2  # bob
    gold, dark = (GOLD, GOLD_DARK) if active else ((175, 180, 195), (100, 105, 120))
    pygame.draw.circle(surf, gold, (x - 5, y), 5, 3)  # bow
    pygame.draw.line(surf, gold, (x - 1, y), (x + 9, y), 3)  # shaft
    pygame.draw.line(surf, gold, (x + 5, y), (x + 5, y + 4), 2)  # teeth
    pygame.draw.line(surf, gold, (x + 8, y), (x + 8, y + 5), 2)
    pygame.draw.circle(surf, dark, (x - 5, y), 1)


def key_shine(surf: pygame.Surface, x: float, y: float, time: float, active: bool) -> None:
    """Pulsing halo and twinkle, drawn after the darkness so keys stand out from afar."""
    pulse = 0.5 + 0.5 * math.sin(time * 4 + x)
    color = (120, 95, 25) if active else (40, 45, 60)
    r = 26 + int(6 * pulse)
    surf.blit(glow(r, color), (x - r, y - r), special_flags=pygame.BLEND_RGB_ADD)
    s = 3 + 5 * pulse
    star = (255, 245, 180) if active else (200, 210, 235)
    pygame.draw.line(surf, star, (x + 6 - s, y - 8), (x + 6 + s, y - 8))
    pygame.draw.line(surf, star, (x + 6, y - 8 - s), (x + 6, y - 8 + s))


def bush(surf: pygame.Surface, x: float, y: float) -> None:
    for dx, dy, r in ((-7, 3, 9), (7, 4, 9), (0, -5, 10), (0, 5, 9)):
        pygame.draw.circle(surf, (30, 72, 36), (x + dx, y + dy), r)
    for dx, dy, r in ((-6, 0, 5), (5, -4, 5), (2, 5, 4), (-1, -8, 3)):
        pygame.draw.circle(surf, (52, 112, 56), (x + dx, y + dy), r)
    for dx, dy in ((-9, 6), (8, -1), (3, 9)):
        pygame.draw.circle(surf, (150, 40, 60), (x + dx, y + dy), 1)  # berries


def weapon(surf: pygame.Surface, x: float, y: float, kind: str) -> None:
    if kind == "push":  # round shield
        pygame.draw.circle(surf, (60, 100, 160), (x, y), 9)
        pygame.draw.circle(surf, (150, 200, 250), (x, y), 9, 2)
        pygame.draw.circle(surf, (200, 210, 220), (x, y), 3)
    else:  # studded club
        pygame.draw.line(surf, (110, 70, 35), (x - 7, y + 7), (x + 2, y - 2), 4)
        pygame.draw.circle(surf, (150, 150, 160), (x + 4, y - 4), 6)
        for dx, dy in ((0, -9), (9, -4), (6, 2), (-1, -3)):
            pygame.draw.circle(surf, (210, 210, 220), (x + dx, y + dy), 1)


def brazier(surf: pygame.Surface, x: float, y: float, time: float) -> None:
    """A fire source."""
    for lx in (-6, 0, 6):
        pygame.draw.line(surf, (60, 55, 55), (x + lx, y + 3), (x + lx * 1.4, y + 11), 2)
    pygame.draw.polygon(surf, (85, 80, 80), [(x - 10, y - 2), (x + 10, y - 2), (x + 6, y + 5), (x - 6, y + 5)])
    flames(surf, x, y - 3, 9, (255, 120, 30), time)


# ---------------------------------------------------------------- fire and flames

def flames(surf: pygame.Surface, x: float, y: float, height: float, outer: tuple[int, int, int], time: float) -> None:
    for i, dx in enumerate((-4, 4, 0)):
        h = height * (0.75 + 0.25 * math.sin(time * 9 + i * 2.1))
        w = 4 if dx else 5
        pygame.draw.polygon(surf, outer, [(x + dx, y - h), (x + dx + w, y), (x + dx, y + 3), (x + dx - w, y)])
    h = height * 0.55
    pygame.draw.polygon(surf, (255, 235, 150), [(x, y - h), (x + 3, y), (x, y + 2), (x - 3, y)])


def campfire(surf: pygame.Surface, x: float, y: float, state: FireState, fuel: float, time: float) -> None:
    for i in range(9):  # stone ring
        a = i / 9 * math.tau
        pygame.draw.circle(surf, (105, 100, 95), (x + math.cos(a) * 13, y + math.sin(a) * 11), 3)
    pygame.draw.line(surf, (70, 45, 25), (x - 8, y + 5), (x + 8, y - 3), 4)
    pygame.draw.line(surf, (70, 45, 25), (x - 8, y - 3), (x + 8, y + 5), 4)
    if state is FireState.OUT:
        for i in range(3):  # smoke
            t = (time * 0.6 + i / 3) % 1
            pygame.draw.circle(surf, (90, 90, 90), (x + math.sin(t * 6 + i) * 3, y - 4 - t * 18), 2 + t * 3, 1)
        return
    if state is FireState.EMBERS:
        for dx, dy in ((-4, 1), (3, -1), (0, 3), (5, 3)):
            r = 2 if math.sin(time * 5 + dx) > 0 else 1
            pygame.draw.circle(surf, (230, 80, 30), (x + dx, y + dy), r)
        return
    outer = (255, 150, 40) if state is FireState.BRIGHT else (225, 100, 30)
    flames(surf, x, y, 8 + 10 * min(fuel / 100, 1.0), outer, time)


def exit_door(surf: pygame.Surface, x: float, y: float, is_open: bool, keys: int, needed: int, time: float) -> None:
    pygame.draw.rect(surf, (70, 55, 40), (x - 14, y - 15, 28, 30), border_top_left_radius=12, border_top_right_radius=12)
    inner = pygame.Rect(x - 10, y - 11, 20, 26)
    if is_open:
        g = 140 + int(60 * math.sin(time * 3))
        pygame.draw.rect(surf, (20, g, 70), inner, border_top_left_radius=9, border_top_right_radius=9)
    else:
        pygame.draw.rect(surf, (110, 75, 45), inner, border_top_left_radius=9, border_top_right_radius=9)
        for px in (x - 4, x + 3):
            pygame.draw.line(surf, (80, 52, 30), (px, y - 10), (px, y + 14))
        pygame.draw.circle(surf, (150, 150, 155), (x, y), 4, 2)  # padlock shackle
        pygame.draw.rect(surf, (170, 170, 175), (x - 4, y, 8, 6))
    for i in range(needed):  # one slot per key piece
        sx = x + (i - (needed - 1) / 2) * 8
        pygame.draw.circle(surf, GOLD if i < keys else (40, 35, 30), (sx, y - 20), 3)


# ---------------------------------------------------------------- characters

def player(surf: pygame.Surface, x: float, y: float, r: int, color: tuple[int, int, int], downed: bool) -> None:
    pygame.draw.ellipse(surf, (20, 18, 15), (x - r, y + r - 4, 2 * r, 7))  # shadow
    if downed:
        pygame.draw.ellipse(surf, (95, 95, 95), (x - r - 2, y - r + 4, 2 * r + 4, 2 * r - 6))
        for ex in (-4, 4):
            pygame.draw.line(surf, (40, 40, 40), (x + ex - 2, y - 2), (x + ex + 2, y + 2), 2)
            pygame.draw.line(surf, (40, 40, 40), (x + ex - 2, y + 2), (x + ex + 2, y - 2), 2)
        return
    dark = [c // 2 for c in color]
    pygame.draw.circle(surf, dark, (x, y), r)
    pygame.draw.circle(surf, color, (x, y - 1), r - 2)
    pygame.draw.circle(surf, [min(c + 70, 255) for c in color], (x - 3, y - 4), 3)  # highlight


def monster(surf: pygame.Surface, x: float, y: float, r: int, color: tuple[int, int, int], time: float) -> None:
    pts = []
    for i in range(14):
        a = i / 14 * math.tau + time * 0.8
        rr = r + (4 if i % 2 else 0) + math.sin(time * 6 + i) * 1.5
        pts.append((x + math.cos(a) * rr, y + math.sin(a) * rr))
    pygame.draw.polygon(surf, [c // 3 for c in color], pts)
    pygame.draw.circle(surf, color, (x, y), r - 3)


# ---------------------------------------------------------------- gold and the merchant

def gold_pile(surf: pygame.Surface, x: float, y: float, time: float) -> None:
    for dx, dy in ((-4, 3), (4, 3), (0, -1)):
        pygame.draw.ellipse(surf, GOLD_DARK, (x + dx - 5, y + dy - 2, 10, 6))
        pygame.draw.ellipse(surf, GOLD, (x + dx - 5, y + dy - 3, 10, 5))
    if math.sin(time * 2.5 + x * 0.1) > 0.85:  # occasional glint
        pygame.draw.line(surf, (255, 255, 220), (x + 2, y - 6), (x + 2, y), 1)
        pygame.draw.line(surf, (255, 255, 220), (x - 1, y - 3), (x + 5, y - 3), 1)


def merchant(surf: pygame.Surface, x: float, y: float, time: float) -> None:
    """A trader's chest with a lantern on top."""
    pygame.draw.ellipse(surf, (20, 18, 15), (x - 14, y + 6, 28, 8))  # shadow
    pygame.draw.rect(surf, (105, 65, 35), (x - 13, y - 6, 26, 16), border_radius=2)
    pygame.draw.rect(surf, (130, 85, 45), (x - 13, y - 10, 26, 7), border_top_left_radius=5, border_top_right_radius=5)
    for bx in (x - 9, x + 7):  # iron bands
        pygame.draw.line(surf, (60, 55, 55), (bx, y - 10), (bx, y + 9), 2)
    pygame.draw.rect(surf, GOLD, (x - 2, y - 5, 5, 5))  # lock plate
    for cx in (x - 5, x + 1, x + 6):  # coins spilling over the lid
        pygame.draw.ellipse(surf, GOLD, (cx - 3, y - 13, 6, 4))
    flicker = 1 + 0.2 * math.sin(time * 8)
    pygame.draw.line(surf, (70, 60, 50), (x + 10, y - 10), (x + 10, y - 16), 2)
    pygame.draw.circle(surf, (255, 200, 90), (x + 10, y - 19), 3 * flicker)


def loot_bag(surf: pygame.Surface, x: float, y: float) -> None:
    """A tied sack: everything a solo player carried when they were caught."""
    pygame.draw.ellipse(surf, (20, 18, 15), (x - 10, y + 5, 20, 6))  # shadow
    pygame.draw.circle(surf, (150, 120, 80), (x, y + 1), 8)
    pygame.draw.circle(surf, (175, 145, 100), (x - 2, y - 1), 4)  # highlight
    pygame.draw.polygon(surf, (150, 120, 80), [(x - 4, y - 6), (x + 4, y - 6), (x + 2, y - 10), (x - 2, y - 10)])
    pygame.draw.line(surf, (90, 60, 35), (x - 4, y - 6), (x + 4, y - 6), 2)  # the tie
