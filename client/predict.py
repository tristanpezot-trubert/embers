"""Hiding the network delay, on the client only.

Predictor: your own character moves the moment you press a key (same movement code as the server),
then gets nudged toward where the server says it is. Smoother: your friend and the monsters glide
between server updates instead of jumping."""

import math
from collections import deque
from dataclasses import replace

from game.actions import PlayerAction
from game.config import MAX_DT, NET_CORRECTION, NET_SMOOTH_TIME, NET_SNAP_DIST, NET_TICK, PLAYER_RADIUS
from game.world import World

STEP = 1 / NET_TICK  # one input = one server tick of movement
HISTORY = 600  # inputs remembered while waiting for the server (10 s: a paused solo game stops answering)


class Predictor:
    def __init__(self) -> None:
        self.time = 0.0  # frame time not yet turned into steps
        self.presses = PlayerAction()  # presses waiting for the next step, so a frame without one loses nothing
        self.seq = 0  # number of the last input we made
        self.pos: tuple[float, float] | None = None  # where we've moved ourselves to
        self.history: deque[tuple[int, float, float]] = deque(maxlen=HISTORY)  # (seq, x, y) after each input
        self.acked = 0  # newest input the server has confirmed

    def reconcile(self, world: World, me: int, ack: int) -> None:
        """Call right after a snapshot was applied (our player now holds the server's position).
        `ack` is the newest of our inputs that position includes."""
        p = world.players[me]
        server = (p.x, p.y)
        if self.pos is None or p.downed:
            self._snap(server)
        elif ack > self.acked:  # news: compare the server with what we predicted at that same input
            while self.history and self.history[0][0] < ack:
                self.history.popleft()
            if self.history and self.history[0][0] == ack:
                _, hx, hy = self.history.popleft()
                ex, ey = server[0] - hx, server[1] - hy
                if math.hypot(ex, ey) > NET_SNAP_DIST:  # respawn, teleport, a push: we were really wrong
                    self._snap(server)
                else:  # small drift: fix a share now, the rest at the next updates (all of it once it's tiny)
                    share = 1.0 if math.hypot(ex, ey) < 0.1 else NET_CORRECTION
                    # through the walls' collision, like a step: a correction must never push us into a wall
                    nx, ny = world.maze.move(*self.pos, PLAYER_RADIUS, ex * share, ey * share)
                    sx, sy = nx - self.pos[0], ny - self.pos[1]
                    self.pos = (nx, ny)
                    self.history = deque(((s, x + sx, y + sy) for s, x, y in self.history), maxlen=HISTORY)
        self.acked = max(self.acked, ack)
        p.x, p.y = self.pos

    def frame(self, world: World, me: int, action: PlayerAction, dt: float) -> list[tuple[PlayerAction, int]]:
        """Turn this frame into 1/60 s steps (the server's tick), move ourselves through them now, and
        return them with their numbers, to send. Usually one step; none or two when frames are uneven."""
        self.presses = replace(
            self.presses, interact=self.presses.interact or action.interact, use=self.presses.use or action.use,
            drop=self.presses.drop or action.drop, buy=action.buy or self.presses.buy,
        )
        self.time = min(self.time + dt, MAX_DT)  # a frozen window doesn't come back with a burst of steps
        out = []
        while self.time >= STEP:
            self.time -= STEP
            a = replace(action, interact=self.presses.interact, use=self.presses.use, drop=self.presses.drop, buy=self.presses.buy)
            self.presses = PlayerAction()
            out.append((a, self.move(world, me, a, STEP)))
        return out

    def move(self, world: World, me: int, action: PlayerAction, dt: float) -> int:
        """Move ourselves now by one step. Returns the number to send it with."""
        p = world.players[me]
        if not (p.downed or world.game_over or world.won):
            world.move_player(p, action, dt)
            self.pos = (p.x, p.y)
        self.seq += 1
        self.history.append((self.seq, p.x, p.y))
        return self.seq

    def _snap(self, pos: tuple[float, float]) -> None:
        self.pos = pos
        self.history.clear()


class Smoother:
    """Draws the other players and the monsters a few hundredths of a second behind, gliding."""

    def __init__(self) -> None:
        self.shown: dict[tuple[str, int], tuple[float, float]] = {}

    def update(self, world: World, me: int, dt: float) -> None:
        """Call after each snapshot is applied: moves the others from the server's positions to the drawn ones."""
        k = 1 - math.exp(-dt / NET_SMOOTH_TIME)
        things = [(("p", p.id), p) for p in world.players if p.id != me]
        things += [(("m", i), m) for i, m in enumerate(world.monsters)]  # monsters keep their order all night
        shown = {}
        for key, obj in things:
            old = self.shown.get(key)
            if old and math.dist(old, (obj.x, obj.y)) <= NET_SNAP_DIST:
                obj.x, obj.y = old[0] + (obj.x - old[0]) * k, old[1] + (obj.y - old[1]) * k
            shown[key] = (obj.x, obj.y)
        self.shown = shown
