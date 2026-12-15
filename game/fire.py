from enum import Enum

from game.config import (
    FIRE_BURN_DAY, FIRE_BURN_NIGHT, FIRE_EMBERS_BELOW, FIRE_MAX_DROP, FIRE_MAX_FLOOR, FIRE_RELIGHT_FUEL,
    FIRE_MAX_CAP, FIRE_RADIUS_MIN, FIRE_SOURCE_BOOST, FIRE_RADIUS_PER_FUEL, FIRE_START_FUEL, FIRE_START_MAX, FIRE_WEAK_BELOW, WOOD_FUEL,
)


class FireState(Enum):
    BRIGHT = "bright"
    WEAK = "weak"
    EMBERS = "embers"
    OUT = "out"


class Campfire:
    def __init__(self, x: float, y: float) -> None:
        self.x = x
        self.y = y
        self.fuel = FIRE_START_FUEL
        self.max_fuel = FIRE_START_MAX

    def burn(self, dt: float, is_night: bool) -> None:
        self.fuel = max(self.fuel - dt * (FIRE_BURN_NIGHT if is_night else FIRE_BURN_DAY), 0.0)

    def add_wood(self) -> bool:
        """Feed one log. A dead fire can't be fed; it needs relight() first."""
        if self.fuel <= 0:
            return False
        self.fuel = min(self.fuel + WOOD_FUEL, self.max_fuel)
        return True

    def relight(self) -> bool:
        """Bring a dead fire back with a torch flame."""
        if self.fuel > 0:
            return False
        self.fuel = min(FIRE_RELIGHT_FUEL, self.max_fuel)
        return True

    def raise_max(self) -> None:
        self.max_fuel = min(self.max_fuel + FIRE_SOURCE_BOOST, FIRE_MAX_CAP)

    def on_nightfall(self) -> None:
        self.max_fuel = max(self.max_fuel - FIRE_MAX_DROP, FIRE_MAX_FLOOR)
        self.fuel = min(self.fuel, self.max_fuel)

    @property
    def state(self) -> FireState:
        if self.fuel <= 0:
            return FireState.OUT
        if self.fuel < FIRE_EMBERS_BELOW:
            return FireState.EMBERS
        if self.fuel < FIRE_WEAK_BELOW:
            return FireState.WEAK
        return FireState.BRIGHT

    @property
    def light_radius(self) -> float:
        return FIRE_RADIUS_MIN + self.fuel * FIRE_RADIUS_PER_FUEL if self.fuel > 0 else 0.0
