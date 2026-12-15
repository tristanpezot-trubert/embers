"""Sound: every effect is synthesised at start-up (no audio files), and played when the
client sees the world change between two frames. Nothing here touches the game logic."""

import math
import random
from array import array

import pygame

from game.config import PLAYER_RADIUS, SOUND_FIRE_RANGE, SOUND_STEP, SOUND_VOLUME
from game.fire import FireState
from game.world import World

RATE = 22050


def snapshot(world: World, me: int) -> dict[str, float | bool]:
    """The few numbers sound cares about, to compare with the next frame."""
    p = world.players[me]
    return {
        "gold": p.gold, "wood": p.wood, "hunger": p.hunger, "keys": world.keys, "lives": p.lives,
        "downed": p.downed, "flash": p.flash > 0, "fuel": world.fire.fuel, "night": world.clock.is_night,
        "chased": any(m.chasing for m in world.monsters), "exit": world.exit_open,
        "won": world.won, "over": world.game_over,
    }


def events(before: dict[str, float | bool], now: dict[str, float | bool]) -> list[str]:
    """Names of the sounds the change from `before` to `now` calls for."""
    up = lambda k: now[k] > before[k]
    turned_on = lambda k: now[k] and not before[k]
    if turned_on("won"):
        return ["win"]
    if turned_on("over"):
        return ["lose"]
    if turned_on("downed") or now["lives"] < before["lives"]:
        return ["caught"]  # on its own: losing your stuff on a respawn isn't a purchase, and the chase is over
    out = []
    if up("gold"):
        out.append("coin")
    elif now["gold"] < before["gold"]:
        out.append("buy")
    if up("wood"):
        out.append("wood")
    if now["hunger"] > before["hunger"] + 5:
        out.append("eat")
    if up("keys"):
        out.append("key")
    if now["fuel"] > before["fuel"] + 5:
        out.append("feed")
    if turned_on("flash"):
        out.append("weapon")
    if turned_on("chased"):
        out.append("spotted")
    if turned_on("night"):
        out.append("nightfall")
    elif before["night"] and not now["night"]:
        out.append("dawn")
    if turned_on("exit"):
        out.append("door")
    return out


class Sounds:
    """Plays the effects. If the PC has no usable audio, every method quietly does nothing."""

    def __init__(self) -> None:
        self.muted = False
        self.ok = False
        self._before: dict[str, float | bool] | None = None
        self._walked = 0.0
        self._last_pos: tuple[float, float] | None = None
        try:
            if pygame.mixer.get_init() and pygame.mixer.get_init()[0] != RATE:
                pygame.mixer.quit()  # pygame.init() picked its own rate: ours is what the sounds are made for
            if not pygame.mixer.get_init():
                pygame.mixer.init(RATE, -16, 1, 512)
            self._channels = pygame.mixer.get_init()[2]
        except pygame.error:
            return
        self.ok = True
        rng = random.Random(7)
        self.effects = {name: self._sound(samples) for name, samples in _synthesise(rng).items()}
        self._crackle = self._sound(_crackle(rng))
        self._crackle_channel = self._crackle.play(loops=-1)
        self._crackle.set_volume(0)

    def _sound(self, samples: list[float]) -> pygame.mixer.Sound:
        pcm = array("h", (int(max(-1.0, min(1.0, s)) * 32000) for s in samples for _ in range(self._channels)))
        return pygame.mixer.Sound(buffer=pcm.tobytes())

    def toggle_mute(self) -> None:
        self.muted = not self.muted

    def update(self, world: World, me: int) -> None:
        """Call once a frame, after the latest snapshot was applied."""
        if not self.ok:
            return
        now = snapshot(world, me)
        if self._before is not None and not self.muted:
            for name in events(self._before, now):
                self.effects[name].set_volume(SOUND_VOLUME)
                self.effects[name].play()
        self._before = now

        p = world.players[me]
        if self._last_pos is not None and not p.downed:  # a soft step every SOUND_STEP px walked
            self._walked += math.dist(self._last_pos, (p.x, p.y))
            if self._walked > PLAYER_RADIUS * 4:  # a respawn jump isn't walking
                self._walked = 0.0
            if self._walked >= SOUND_STEP:
                self._walked -= SOUND_STEP
                if not self.muted:
                    self.effects["step"].set_volume(SOUND_VOLUME * 0.35)
                    self.effects["step"].play()
        self._last_pos = (p.x, p.y)

        near = max(0.0, 1 - math.dist((p.x, p.y), (world.fire.x, world.fire.y)) / SOUND_FIRE_RANGE)
        strength = {FireState.BRIGHT: 1.0, FireState.WEAK: 0.6, FireState.EMBERS: 0.3, FireState.OUT: 0.0}[world.fire.state]
        self._crackle.set_volume(0 if self.muted else SOUND_VOLUME * 0.5 * near * strength)

    def reset(self) -> None:
        """A new game: forget the old state, so nothing plays for the jump."""
        self._before, self._last_pos, self._walked = None, None, 0.0

    def silence(self) -> None:
        """Back to the menu: stop the fire and forget the game."""
        self.reset()
        if self.ok:
            self._crackle.set_volume(0)


# ---------------------------------------------------------------- synthesis

def _tone(freq: float, dur: float, decay: float = 6.0, slide: float = 0.0, harmonics: int = 1) -> list[float]:
    """A plucked tone that fades out; `slide` bends the pitch by that many Hz over the note."""
    out, phase = [], 0.0
    for i in range(int(RATE * dur)):
        t = i / RATE
        phase += 2 * math.pi * (freq + slide * t / dur) / RATE
        wave = sum(math.sin(phase * h) / h for h in range(1, harmonics + 1))
        out.append(wave * math.exp(-decay * t) * min(1.0, t * 400))  # tiny attack: no click
    return out


def _noise(rng: random.Random, dur: float, decay: float = 20.0, smooth: float = 0.5) -> list[float]:
    """A burst of noise; higher `smooth` sounds duller."""
    out, last = [], 0.0
    for i in range(int(RATE * dur)):
        last = last * smooth + rng.uniform(-1, 1) * (1 - smooth)
        out.append(last * math.exp(-decay * i / RATE))
    return out


def _mix(*parts: tuple[float, list[float]]) -> list[float]:
    """Overlay (start time in s, samples) pieces."""
    length = max(int(start * RATE) + len(s) for start, s in parts)
    out = [0.0] * length
    for start, samples in parts:
        o = int(start * RATE)
        for i, v in enumerate(samples):
            out[o + i] += v
    return out


def _gain(samples: list[float], g: float) -> list[float]:
    return [v * g for v in samples]


def _synthesise(rng: random.Random) -> dict[str, list[float]]:
    return {
        "coin": _mix((0, _gain(_tone(1320, 0.12, 25), 0.4)), (0.06, _gain(_tone(1760, 0.25, 14), 0.4))),
        "buy": _mix((0, _gain(_tone(880, 0.1, 25), 0.4)), (0.07, _gain(_tone(660, 0.2, 18), 0.4))),
        "wood": _mix((0, _gain(_noise(rng, 0.12, 35, 0.8), 0.9)), (0, _gain(_tone(140, 0.12, 30), 0.6))),
        "eat": _mix(*((i * 0.09, _gain(_noise(rng, 0.06, 50, 0.3), 0.5)) for i in range(3))),
        "key": _mix(*((i * 0.08, _gain(_tone(f, 0.5, 6, harmonics=2), 0.25)) for i, f in enumerate((880, 1109, 1319)))),
        "feed": _gain(_noise(rng, 0.6, 5, 0.9), 1.6),
        "weapon": _mix((0, _gain(_noise(rng, 0.25, 12, 0.6), 0.8)), (0, _gain(_tone(300, 0.25, 10, slide=-200), 0.4))),
        "spotted": _mix((0, _gain(_tone(220, 0.5, 4, slide=-60, harmonics=4), 0.35)), (0.12, _gain(_tone(233, 0.5, 4, slide=-60, harmonics=4), 0.3))),
        "caught": _gain(_tone(160, 0.7, 4, slide=-100, harmonics=5), 0.5),
        "nightfall": _mix((0, _gain(_tone(110, 2.0, 1.5, harmonics=3), 0.4)), (0, _gain(_tone(165, 2.0, 1.8), 0.2))),
        "dawn": _mix(*((i * 0.15, _gain(_tone(f, 0.9, 3, harmonics=2), 0.25)) for i, f in enumerate((523, 659, 784)))),
        "door": _mix((0, _gain(_tone(90, 0.9, 2, slide=40, harmonics=6), 0.35)), (0.6, _gain(_noise(rng, 0.3, 12, 0.85), 1.2))),
        "win": _mix(*((i * 0.16, _gain(_tone(f, 0.8, 3, harmonics=2), 0.25)) for i, f in enumerate((523, 659, 784, 1047)))),
        "lose": _mix(*((i * 0.3, _gain(_tone(f, 0.9, 2.5, harmonics=3), 0.3)) for i, f in enumerate((392, 330, 262)))),
        "step": _gain(_noise(rng, 0.05, 60, 0.85), 1.5),
    }


def _crackle(rng: random.Random) -> list[float]:
    """Two seconds of fire to loop: a low rumble with random pops."""
    out = _gain(_noise(rng, 2.0, 0, 0.97), 1.5)
    for _ in range(45):
        start = rng.randrange(len(out) - 800)
        for i, v in enumerate(_noise(rng, 0.03, 150, 0.2)):
            out[start + i] += v * rng.uniform(0.3, 0.9)
    return out
