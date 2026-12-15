from game.config import DAY_LENGTH, NIGHT_GROWTH, NIGHT_LENGTH, NIGHT_MAX, TWILIGHT


class DayNightClock:
    def __init__(self) -> None:
        self.is_night = False
        self.night_index = 0  # 1 during the first night, 2 during the second...
        self.t = 0.0  # seconds into the current phase

    @property
    def length(self) -> float:
        if not self.is_night:
            return DAY_LENGTH
        return min(NIGHT_LENGTH + NIGHT_GROWTH * (self.night_index - 1), NIGHT_MAX)

    @property
    def time_left(self) -> float:
        return self.length - self.t

    def update(self, dt: float) -> bool:
        """Advance time. Returns True on the tick night falls."""
        self.t += dt
        if self.t < self.length:
            return False
        self.t -= self.length
        self.is_night = not self.is_night
        if self.is_night:
            self.night_index += 1
        return self.is_night

    def light(self) -> float:
        """Ambient daylight, 1 = full day, 0 = full night, with twilight fades."""
        fade = min(self.time_left / TWILIGHT, 1.0)
        return fade if not self.is_night else 1.0 - fade
