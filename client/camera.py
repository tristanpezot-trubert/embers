from game.config import CAMERA_SMOOTH, TILE, ZOOM_MAX, ZOOM_MIN, ZOOM_STEP
from game.world import World


class Camera:
    """Follows one player. x, y is the top-left of the view in world pixels;
    the view covers screen size / zoom world pixels."""

    def __init__(self, screen_w: int, screen_h: int) -> None:
        self.screen_w = screen_w
        self.screen_h = screen_h
        self.zoom = 1.0
        self.user_zoom = 1.0  # what the player asked for; zoom eases towards it
        self.x = 0.0
        self.y = 0.0

    @property
    def view_w(self) -> float:
        return self.screen_w / self.zoom

    @property
    def view_h(self) -> float:
        return self.screen_h / self.zoom

    def zoom_by(self, notches: int) -> None:
        self.user_zoom = min(max(self.user_zoom * ZOOM_STEP ** notches, ZOOM_MIN), ZOOM_MAX)

    def update(self, world: World, dt: float, me: int) -> None:
        map_w, map_h = world.maze.w * TILE, world.maze.h * TILE
        fit_map = min(self.screen_w / map_w, self.screen_h / map_h)  # never show more than the whole map
        target = max(self.user_zoom, fit_map)
        self.zoom += (target - self.zoom) * min(dt * CAMERA_SMOOTH, 1.0)
        p = world.players[me]
        self.x = _clamp(p.x - self.view_w / 2, map_w - self.view_w)
        self.y = _clamp(p.y - self.view_h / 2, map_h - self.view_h)


def _clamp(v: float, hi: float) -> float:
    # Map smaller than the view: centre it instead
    return hi / 2 if hi < 0 else min(max(v, 0.0), hi)
