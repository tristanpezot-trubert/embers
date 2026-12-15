from dataclasses import dataclass, field

from game.config import HUNGER_MAX


@dataclass
class Player:
    id: int
    x: float  # centre, world pixels
    y: float
    wood: int = 0
    hidden: bool = False  # standing in a hiding spot; set by World each tick
    downed: bool = False
    hunger: float = HUNGER_MAX  # 0 = starving
    torch: bool = False  # lit: once lit it stays lit (only a solo catch puts it out)
    gust: float = 0.0  # seconds of running with a lit torch: the flame flickers harder, but never goes out
    weapon: str = ""  # "stun" or "push": the last weapon held
    charges: int = 0  # uses left; a new weapon can only be picked up at 0
    ember: bool = False  # carrying an ember from a fire source
    flash: float = 0.0  # seconds since a weapon use is still visible (for the client)
    gold: int = 0
    mapper: bool = False  # bought from the merchant: unlocks the map (M)
    lives: int = 0  # solo only: catches left before game over (0 in co-op, where your friend revives you)
    grace: float = 0.0  # seconds of safety just after a respawn
    god: bool = False  # debug: monsters ignore you
    facing: float = 0.0  # radians, the way you last moved (nightmare: where you look)


@dataclass
class Monster:
    x: float
    y: float
    chasing: bool = False
    zone: tuple[int, int] | None = None  # centre tile of the area it patrols
    prey: int | None = None  # id of the player it is chasing (until dawn, or until they hide)
    wait: float = 0.0  # seconds before it decides again (held back by the light)
    stun: float = 0.0  # seconds left stunned
    pushed: bool = False  # sliding back from a push (harmless meanwhile)
    knockback: list[tuple[int, int]] = field(default_factory=list)  # tiles still to slide through
    target: tuple[int, int] | None = None  # tile it is walking to
    prev: tuple[int, int] | None = None  # tile it came from, so wandering doesn't turn back


@dataclass
class Item:
    kind: str  # "wood", "food", "key", "stun", "push", "ember" or "gold"
    x: float
    y: float
    respawn: float = 0.0  # seconds until it is back; 0 = present

    @property
    def present(self) -> bool:
        return self.respawn <= 0


@dataclass
class Drop:
    """Gold a player dropped for their friend, or the keys a solo player lost when caught."""

    x: float
    y: float
    amount: int  # gold
    owner: int  # who dropped it with G: they can't take it back straight away (-1: anyone can)
    age: float = 0.0
    wood: int = 0
    weapon: str = ""
    charges: int = 0
    ember: bool = False
    keys: int = 0

    @property
    def empty(self) -> bool:
        return not (self.amount or self.wood or self.charges or self.ember or self.keys)

    @property
    def lost(self) -> bool:
        """Something lost when caught (shown everywhere on the maps), not just shared gold."""
        return bool(self.wood or self.charges or self.ember or self.keys)


@dataclass
class Stats:
    """Team totals for the end screen."""

    time: float = 0.0  # seconds played
    gold: int = 0  # gold collected from the floor (sharing and getting your bag back don't count)
    caught: int = 0  # times a monster got one of you
    nights: int = 0  # nights survived (dawns reached)
