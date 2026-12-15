import math

import pygame

from client import art
from client.automap import AutoMap
from client.records import Run
from client.camera import Camera
from game.config import (
    FIRE_SOURCE_LIGHT, MONSTER_RADIUS, NIGHT_AMBIENT, SHOP_RANGE, PLAYER_RADIUS, TILE, TORCH_GUST_LIMIT,
    TORCH_RADIUS, VISION_PEEK, VISION_RADIUS, VISION_RAYS, WEAPON_RANGE, WOOD_CARRY_MAX,
)
from game.entities import Player
from game.maze import Maze
from game.vision import sight_polygon
from game.world import World

PLAYER_COLORS = [(80, 160, 255), (255, 120, 80)]
PUSH = (120, 190, 255)
STUNNED = (230, 210, 90)
MONSTER = (150, 40, 55)
MONSTER_CHASING = (220, 40, 50)
EYES = (255, 60, 40)
NIGHTMARE_LOOK = ((90, 45, 140), (170, 70, 235), (225, 150, 255))  # nightmare monsters: body, chasing, eyes
LIGHT_TINT = (255, 210, 160)

_light_cache: dict[int, pygame.Surface] = {}
_falloff: pygame.Surface | None = None
_font: pygame.font.Font | None = None
_background: tuple[Maze, pygame.Surface] | None = None

TOP_LAYER_H = 160  # px: tall enough for the minimap and the longest HUD
TOP_LAYER_FADED = 60  # 0-255 opacity of the minimap and HUD while you're under them


def draw(
    screen: pygame.Surface, world: World, cam: Camera, time: float, me: int,
    status: tuple[str, str] | None = None, automap: AutoMap | None = None,
) -> None:
    """Draw the world as player `me` sees it. `status` is a (title, subtitle) to show over everything.
    With an automap, the minimap goes in the top-left corner and the HUD beside it."""
    # The world is drawn 1:1 onto a surface the size of the camera's view, then scaled to the window.
    size = (round(cam.view_w), round(cam.view_h))
    view = screen if size == screen.get_size() else pygame.Surface(size)
    _draw_world(view, world, int(cam.x), int(cam.y), time, me, xray=automap.easy if automap else False)
    if view is not screen:
        pygame.transform.smoothscale(view, screen.get_size(), screen)
    # The minimap and the info panel each get their own layer, which fades only when you're under that one
    mini_layer = pygame.Surface((screen.get_width(), TOP_LAYER_H), pygame.SRCALPHA)
    hud_layer = pygame.Surface((screen.get_width(), TOP_LAYER_H), pygame.SRCALPHA)
    mini = automap.draw_mini(mini_layer, world, me) if automap else pygame.Rect(2, 2, 0, 0)
    hud = _draw_hud(hud_layer, world, me, mini.right + 6 if automap else 2)
    for layer, rect in ((mini_layer, mini), (hud_layer, hud)):
        if _under(world.players[me], cam, screen, rect):
            layer.set_alpha(TOP_LAYER_FADED)
        screen.blit(layer, (0, 0))
    if status:
        _draw_banner(screen, *status)


def _under(p: Player, cam: Camera, screen: pygame.Surface, rect: pygame.Rect) -> bool:
    """Is any part of this player's body behind this screen rectangle?"""
    scale = screen.get_width() / cam.view_w
    r = PLAYER_RADIUS * scale
    body = pygame.Rect(0, 0, 2 * r, 2 * r)
    body.center = ((p.x - cam.x) * scale, (p.y - cam.y) * scale)
    return rect.w > 0 and body.colliderect(rect)


def _draw_world(screen: pygame.Surface, world: World, ox: int, oy: int, time: float, me: int, xray: bool) -> None:
    """xray (easy mode): monsters show through walls and darkness."""
    global _background
    if _background is None or _background[0] is not world.maze:  # new game: redraw the static maze
        _background = (world.maze, art.build_background(world.maze))
    screen.fill((0, 0, 0))
    screen.blit(_background[1], (-ox, -oy))
    for tx, ty in world.maze.closed:
        art.moving_wall(screen, tx * TILE - ox, ty * TILE - oy, tx, ty)

    if world.exit:
        art.exit_door(screen, world.exit[0] - ox, world.exit[1] - oy, world.exit_open, world.keys, world.keys_needed, time)

    for item in world.items:
        if not item.present:
            continue
        x, y = item.x - ox, item.y - oy
        if item.kind == "wood":
            art.log_pile(screen, x, y)
        elif item.kind == "food":
            art.apple(screen, x, y)
        elif item.kind in ("stun", "push"):
            art.weapon(screen, x, y, item.kind)
        elif item.kind == "ember":
            art.brazier(screen, x, y, time)
        elif item.kind == "gold":
            art.gold_pile(screen, x, y, time)
        else:
            art.key(screen, x, y, time, world.clock.is_night)

    for d in world.drops:
        if d.keys:
            art.key(screen, d.x - ox, d.y - oy, time, True)
        elif d.lost:
            art.loot_bag(screen, d.x - ox, d.y - oy)
        else:
            art.gold_pile(screen, d.x - ox, d.y - oy, time)
    if world.merchant:
        mx, my = world.merchant[0] - ox, world.merchant[1] - oy
        art.merchant(screen, mx, my, time)
        me_p = world.players[me]
        if math.dist((me_p.x, me_p.y), world.merchant) <= SHOP_RANGE:
            hint = hud_font().render("E: trade", True, (255, 230, 160))
            screen.blit(hint, hint.get_rect(center=(mx, my - 32)))
    art.campfire(screen, world.fire.x - ox, world.fire.y - oy, world.fire.state, world.fire.fuel, time)

    for p in world.players:
        x, y = p.x - ox, p.y - oy
        if p.grace > 0 and int(time * 8) % 2:  # just respawned: blink while monsters can't touch you
            continue
        art.player(screen, x, y, PLAYER_RADIUS, PLAYER_COLORS[p.id], p.downed)
        if p.torch:
            pygame.draw.line(screen, (110, 70, 35), (x + 7, y + 2), (x + 9, y - 6), 2)
            art.flames(screen, x + 9, y - 7, 6, (255, 150, 40), time + p.id)
        if p.ember:
            pygame.draw.circle(screen, (255, 110, 30), (x - 8, y - 6), 3)

    for tx, ty in world.maze.find("H"):  # drawn over players, so hiding players are covered
        art.bush(screen, (tx + 0.5) * TILE - ox, (ty + 0.5) * TILE - oy)
    for p in world.players:
        if p.hidden:  # outline so the player still knows where they are
            pygame.draw.circle(screen, PLAYER_COLORS[p.id], (p.x - ox, p.y - oy), PLAYER_RADIUS, 2)

    if not xray:
        _draw_monster_bodies(screen, world, ox, oy, time)  # under the darkness: only their eyes glow
    _draw_darkness(screen, world, ox, oy, time)

    # Drawn after the darkness, so they show through it
    for item in world.items:
        if item.kind == "key" and item.present:
            art.key_shine(screen, item.x - ox, item.y - oy, time, world.clock.is_night)
    for d in world.drops:
        if d.lost:  # your lost keys: findable in the dark
            pulse = 0.5 + 0.5 * math.sin(time * 3)
            pygame.draw.circle(screen, (255, 240, 200), (d.x - ox, d.y - oy), 13 + 2 * pulse, 1)
    if not xray:
        _draw_monster_eyes(screen, world, ox, oy)  # glow in the dark, but the sight mask still hides them behind walls
    for p in world.players:  # weapon blast ring
        if p.flash > 0:
            ring = PUSH if p.weapon == "push" else STUNNED
            pygame.draw.circle(screen, ring, (p.x - ox, p.y - oy), WEAPON_RANGE, 2)

    _draw_vision(screen, world.players[me], world, ox, oy)

    if xray:  # on top of the darkness and the sight mask: visible even behind walls
        _draw_monster_bodies(screen, world, ox, oy, time)
        _draw_monster_eyes(screen, world, ox, oy)


def _draw_monster_bodies(screen: pygame.Surface, world: World, ox: int, oy: int, time: float) -> None:
    body, chasing, _ = NIGHTMARE_LOOK if world.mode == "nightmare" else (MONSTER, MONSTER_CHASING, EYES)
    for m in world.monsters:
        color = STUNNED if m.stun > 0 else chasing if m.chasing else body
        art.monster(screen, m.x - ox, m.y - oy, MONSTER_RADIUS, color, time)


def _draw_monster_eyes(screen: pygame.Surface, world: World, ox: int, oy: int) -> None:
    eyes = NIGHTMARE_LOOK[2] if world.mode == "nightmare" else EYES
    for m in world.monsters:
        for ex in (-4, 4):
            pygame.draw.circle(screen, STUNNED if m.stun > 0 else eyes, (m.x - ox + ex, m.y - oy - 3), 2)


def _draw_vision(screen: pygame.Surface, p: Player, world: World, ox: int, oy: int) -> None:
    """Black out everything this player has no line of sight to. Last, so nothing glows through it."""
    global _falloff
    r = int(VISION_RADIUS + VISION_PEEK)
    if _falloff is None:  # white, fading to black over the outer quarter
        _falloff = pygame.Surface((2 * r, 2 * r))
        for rr in range(r, 0, -1):
            v = int(255 * min(1.0, (1 - rr / r) / 0.25))
            pygame.draw.circle(_falloff, (v, v, v), (r, r), rr)
    seen = pygame.Surface(screen.get_size())  # black
    sight = pygame.Surface((2 * r, 2 * r))
    facing = p.facing if world.mode == "nightmare" else None
    poly = sight_polygon(world.maze, p.x, p.y, VISION_RADIUS, VISION_RAYS, VISION_PEEK, facing)
    pygame.draw.polygon(sight, (255, 255, 255), [(x - p.x + r, y - p.y + r) for x, y in poly])
    sight.blit(_falloff, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
    seen.blit(sight, (p.x - ox - r, p.y - oy - r))
    screen.blit(seen, (0, 0), special_flags=pygame.BLEND_RGB_MULT)


def _light(radius: int) -> pygame.Surface:
    """Radial gradient, bright centre fading to black. Cached per radius."""
    if radius not in _light_cache:
        surf = pygame.Surface((radius * 2, radius * 2))
        for r in range(radius, 0, -2):
            k = (1 - r / radius) ** 0.6
            pygame.draw.circle(surf, [int(c * k) for c in LIGHT_TINT], (radius, radius), r)
        _light_cache[radius] = surf
    return _light_cache[radius]


def _draw_darkness(screen: pygame.Surface, world: World, ox: int, oy: int, time: float) -> None:
    level = int(NIGHT_AMBIENT + (255 - NIGHT_AMBIENT) * world.clock.light())
    if level >= 255:
        return
    mask = pygame.Surface(screen.get_size())
    mask.fill((level, level, level))
    # (x, y, radius, flicker strength). Flicker is cosmetic, so it lives here, not in the game logic.
    lights = [(world.fire.x, world.fire.y, world.fire.light_radius, 0.04)]
    lights += [(i.x, i.y, FIRE_SOURCE_LIGHT, 0.08) for i in world.items if i.kind == "ember" and i.present]
    lights += [(p.x, p.y, TORCH_RADIUS, 0.04 + 0.3 * p.gust / TORCH_GUST_LIMIT) for p in world.players if p.torch]
    for i, (x, y, radius, flicker) in enumerate(lights):
        if radius <= 0:
            continue
        wobble = 0.6 * math.sin(time * 11 + i * 2) + 0.4 * math.sin(time * 23 + i * 5)
        r = max(int(radius * (1 + flicker * wobble)) // 4 * 4, 4)  # rounded to 4 px to keep the cache small
        mask.blit(_light(r), (x - ox - r, y - oy - r), special_flags=pygame.BLEND_RGB_MAX)
    screen.blit(mask, (0, 0), special_flags=pygame.BLEND_RGB_MULT)


def hud_font() -> pygame.font.Font:
    global _font
    _font = _font or pygame.font.Font(None, 26)
    return _font


def _draw_hud(screen: pygame.Surface, world: World, me: int, x: int) -> pygame.Rect:
    """Draw the info panel at `x` and return the rectangle it covers."""
    hud_font()
    c = world.clock
    phase = f"Night {c.night_index}" if c.is_night else f"Day {c.night_index + 1}"
    if world.daily:  # nothing to manage: just the clock and the keys
        lines = [f"Daily maze  -  {_clock(world.stats.time)}", f"Keys: {world.keys}/{world.keys_needed}" + ("  - exit OPEN" if world.exit_open else "")]
        return _hud_panel(screen, lines, x)
    lines = [
        f"{phase}  -  {int(c.time_left)}s left",
        f"Fire: {world.fire.state.value}  ({int(world.fire.fuel)}/{int(world.fire.max_fuel)})",
        f"Keys: {world.keys}/{world.keys_needed}" + ("  - exit OPEN" if world.exit_open else ""),
    ]
    for p in world.players:
        torch = "torch" if p.torch else "no torch"
        status = "  DOWN" if p.downed else "  STARVING" if p.hunger <= 0 else ""
        extra = (f"  {p.weapon} x{p.charges}" if p.charges else "") + ("  EMBER" if p.ember else "")
        who = "You   " if p.id == me else "Friend"
        extra += "  MAPPER" if p.mapper else ""
        extra += f"  lives {p.lives}" if len(world.players) == 1 else ""
        lines.append(f"{who}  gold {p.gold}  food {int(p.hunger)}  wood {p.wood}/{WOOD_CARRY_MAX}  {torch}{extra}{status}")
    return _hud_panel(screen, lines, x)


def _hud_panel(screen: pygame.Surface, lines: list[str], x: int) -> pygame.Rect:
    panel = pygame.Surface((max(_font.size(t)[0] for t in lines) + 20, len(lines) * 22 + 12), pygame.SRCALPHA)
    panel.fill((0, 0, 0, 120))
    rect = screen.blit(panel, (x, 2))
    for i, text in enumerate(lines):
        screen.blit(_font.render(text, True, (235, 225, 200)), (x + 8, 10 + i * 22))
    return rect


def _draw_banner(screen: pygame.Surface, title: str, subtitle: str) -> None:
    shade = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
    shade.fill((0, 0, 0, 160))
    screen.blit(shade, (0, 0))
    big = pygame.font.Font(None, 56)
    for text, font, dy in ((title, big, -20), (subtitle, _font, 30)):
        img = font.render(text, True, (235, 225, 200))
        screen.blit(img, img.get_rect(center=(screen.get_width() // 2, screen.get_height() // 2 + dy)))


def draw_end(screen: pygame.Surface, world: World, best: Run, new_best: bool, kind: str) -> None:
    """The end screen: this run's stats and your best for this kind of game."""
    shade = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
    shade.fill((0, 0, 0, 170))
    screen.blit(shade, (0, 0))
    cx = screen.get_width() // 2
    big = pygame.font.Font(None, 72)
    title = big.render("ESCAPED!" if world.won else "GAME OVER", True, (120, 230, 140) if world.won else (240, 110, 90))
    screen.blit(title, title.get_rect(center=(cx, 150)))
    s = world.stats
    rows = [
        ("Time", _clock(s.time)), ("Nights survived", str(s.nights)), ("Keys found", f"{world.keys}/{world.keys_needed}"),
        ("Gold collected", str(s.gold)), ("Times caught", str(s.caught)),
    ]
    if world.daily:
        rows = [rows[0], rows[2]]  # no nights, gold or monsters in the daily maze
    font = hud_font()
    for i, (label, value) in enumerate(rows):
        y = 220 + i * 30
        screen.blit(font.render(label, True, (190, 180, 160)), (cx - 170, y))
        v = font.render(value, True, (245, 235, 210))
        screen.blit(v, (cx + 170 - v.get_width(), y))
    if new_best:
        line, color = "NEW BEST!", (255, 200, 80)
    elif best.won:
        line, color = f"Best ({kind}): escaped in {_clock(best.time)}", (200, 190, 170)
    else:
        line, color = f"Best ({kind}): {best.nights} nights, {best.keys} keys", (200, 190, 170)
    img = font.render(line, True, color)
    screen.blit(img, img.get_rect(center=(cx, 400)))
    hint = font.render("R: play again    Esc: menu", True, (160, 150, 135))
    screen.blit(hint, hint.get_rect(center=(cx, 450)))


def _clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"
