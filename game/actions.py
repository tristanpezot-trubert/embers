from dataclasses import dataclass


@dataclass(frozen=True)
class PlayerAction:
    """What one player wants to do this tick. Input-agnostic so it can come over a network later."""

    dx: float = 0.0  # -1..1
    dy: float = 0.0  # -1..1
    interact: bool = False  # pressed this tick (not held)
    run: bool = False
    use: bool = False  # use weapon, pressed this tick
    drop: bool = False  # drop some gold, pressed this tick
    buy: str = ""  # shop item bought this tick ("" = nothing)
