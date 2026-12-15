"""The minimap (top left, always on) and the team's map (M, needs a mapper).

The minimap shows where you are and what you see right now. With a mapper, both maps also
keep everything the team has seen so far."""

import pygame

from game.config import MINIMAP_TILE, TILE, VISION_RADIUS
from game.maze import tile_of
from game.vision import seen_tiles
from game.world import World

MAP_RAYS = 120  # coarser than the on-screen sight: plenty for marking whole tiles
ITEM_COLORS = {
    "wood": (150, 100, 50), "food": (200, 50, 50), "gold": (250, 205, 70), "key": (255, 90, 220),
    "stun": (200, 200, 210), "push": (120, 180, 255), "ember": (255, 120, 30), "bag": (255, 255, 255),
}
LEGEND = [
    ("key", "keys"), ("gold", "gold"), ("food", "food"), ("wood", "wood"), ("ember", "fire source"),
    ("stun", "weapon"), ("bag", "your lost keys"),
]
PLAYER_DOTS = [(80, 160, 255), (255, 120, 80)]
MINI_POS = (8, 8)


def team_has_mapper(world: World) -> bool:
    return any(p.mapper for p in world.players)


def _paint(surf: pygame.Surface, world: World, tiles: set[tuple[int, int]], s: float, ox: float, oy: float) -> None:
    """Paint `tiles` (s px each, from ox, oy) and the items on them. Lost-stuff bags show everywhere:
    you know where you fell."""
    maze = world.maze
    for tx, ty in tiles:
        if (tx, ty) in maze.closed:
            color = (120, 60, 50)
        elif maze.is_wall(tx, ty):
            color = (95, 90, 82)
        else:
            color = (45, 40, 34)
        pygame.draw.rect(surf, color, (ox + tx * s, oy + ty * s, s + 1, s + 1))
    r = max(s * 0.35, 1.5)
    dot = lambda t: (ox + (t[0] + 0.5) * s, oy + (t[1] + 0.5) * s)
    for item in world.items:
        t = tile_of(item.x, item.y)
        if item.present and t in tiles:
            pygame.draw.circle(surf, ITEM_COLORS[item.kind], dot(t), r)
    for d in world.drops:
        t = tile_of(d.x, d.y)
        if d.lost:
            pygame.draw.circle(surf, ITEM_COLORS["bag"], dot(t), max(r * 1.4, 2.5), 1)
        elif t in tiles:
            pygame.draw.circle(surf, ITEM_COLORS["gold"], dot(t), r)


def _landmarks(world: World) -> list[tuple[float, float, tuple[int, int, int], str, bool]]:
    """(x, y, colour, label, label above?): camp is labelled below, since the merchant sits next to it."""
    marks = [(world.fire.x, world.fire.y, (255, 140, 40), "camp", False)]
    if world.merchant:
        marks.append((*world.merchant, (200, 150, 255), "merchant", True))
    if world.exit:
        marks.append((*world.exit, (90, 230, 110), "EXIT", True))
    return marks


class AutoMap:
    """Remembers what the team has seen (shown only with a mapper) and what you see right now."""

    def __init__(self, easy: bool = True) -> None:
        self.easy = easy  # easy mode: the camp and the merchant always show
        self.seen: set[tuple[int, int]] = set()  # the team's memory
        self.now: set[tuple[int, int]] = set()  # what you see this moment
        self._frame = 0
        self._mini: pygame.Surface | None = None

    def update(self, world: World, me: int) -> None:
        self._frame += 1
        if self._frame % 4:  # 15 times a second is plenty
            return
        for p in world.players:  # we get the friend's position anyway, so we see what they see without asking the server
            tiles = seen_tiles(world.maze, p.x, p.y, VISION_RADIUS, MAP_RAYS, p.facing if world.mode == "nightmare" else None)
            self.seen |= tiles
            if p.id == me:
                self.now = tiles
        self._mini = None  # repaint on the next draw

    def draw_mini(self, screen: pygame.Surface, world: World, me: int) -> pygame.Rect:
        """Draw the minimap in the top-left corner and return the rectangle it covers."""
        s = MINIMAP_TILE
        if self._mini is None:  # tiles change 15 times a second: paint them once per change, not every frame
            self._mini = pygame.Surface((world.maze.w * s, world.maze.h * s))
            self._mini.fill((10, 9, 8))
            if team_has_mapper(world):
                _paint(self._mini, world, self.seen, s, 0, 0)
                dim = pygame.Surface(self._mini.get_size(), pygame.SRCALPHA)
                dim.fill((0, 0, 0, 110))  # remembered: darker than what you see now
                self._mini.blit(dim, (0, 0))
            _paint(self._mini, world, self.now, s, 0, 0)
        rect = screen.blit(self._mini, MINI_POS)
        shown = self.now | (self.seen if team_has_mapper(world) else set())
        for (x, y, color, label, _) in _landmarks(world):
            t = tile_of(x, y)
            if t in shown or (self.easy and label != "EXIT"):
                pygame.draw.rect(screen, color, (rect.x + t[0] * s - 1, rect.y + t[1] * s - 1, s + 2, s + 2))
        for p in world.players:  # dots move every frame, so they go on top of the cached tiles
            if p.id == me or team_has_mapper(world) or tile_of(p.x, p.y) in self.now:
                pos = (rect.x + p.x / TILE * s, rect.y + p.y / TILE * s)
                pygame.draw.circle(screen, (255, 255, 255), pos, 3)
                pygame.draw.circle(screen, PLAYER_DOTS[p.id], pos, 2)
        frame = rect.inflate(4, 4)
        pygame.draw.rect(screen, (120, 110, 95), frame, 1)
        return frame

    def draw(self, screen: pygame.Surface, world: World, font: pygame.font.Font) -> None:
        """The full-screen map (M)."""
        shade = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
        shade.fill((8, 7, 6, 235))
        screen.blit(shade, (0, 0))
        title = font.render("Map  -  M or Esc to close", True, (235, 225, 200))
        screen.blit(title, title.get_rect(center=(screen.get_width() // 2, 22)))
        if not team_has_mapper(world):
            msg = font.render("Your team needs a mapper. Buy one from the merchant at camp.", True, (240, 150, 110))
            screen.blit(msg, msg.get_rect(center=(screen.get_width() // 2, screen.get_height() // 2)))
            return

        maze = world.maze
        s = min((screen.get_width() - 40) / maze.w, (screen.get_height() - 90) / maze.h)  # px per tile
        ox = (screen.get_width() - s * maze.w) / 2
        oy = 45 + (screen.get_height() - 90 - s * maze.h) / 2
        cell = lambda tx, ty: pygame.Rect(ox + tx * s, oy + ty * s, s + 1, s + 1)
        dot = lambda tx, ty: (ox + (tx + 0.5) * s, oy + (ty + 0.5) * s)
        _paint(screen, world, self.seen, s, ox, oy)

        for x, y, color, label, above in _landmarks(world):
            t = tile_of(x, y)
            if t in self.seen or (self.easy and label != "EXIT"):
                pygame.draw.rect(screen, color, cell(*t).inflate(s * 0.4, s * 0.4))
                img = font.render(label, True, color)
                r = cell(*t)
                screen.blit(img, img.get_rect(midbottom=(r.centerx, r.top - 3)) if above else img.get_rect(midtop=(r.centerx, r.bottom + 3)))
        for p in world.players:
            pygame.draw.circle(screen, (255, 255, 255), dot(*tile_of(p.x, p.y)), max(s * 0.6, 4))
            pygame.draw.circle(screen, PLAYER_DOTS[p.id], dot(*tile_of(p.x, p.y)), max(s * 0.45, 3))

        x = 20
        for kind, label in LEGEND:  # legend along the bottom
            pygame.draw.circle(screen, ITEM_COLORS[kind], (x + 5, screen.get_height() - 18), 5)
            img = font.render(label, True, (200, 190, 170))
            screen.blit(img, (x + 14, screen.get_height() - 27))
            x += img.get_width() + 30
