"""Wire format: one JSON object per line over TCP. Never pickle: a peer could run code on us."""

import json
import math
from dataclasses import asdict, fields
from typing import BinaryIO

from game.actions import PlayerAction
from game.config import NET_MAX_MESSAGE, SHOP_PRICES
from game.entities import Drop, Monster, Player, Stats
from game.world import World

PLAYER_FIELDS = [f.name for f in fields(Player)]
MONSTER_FIELDS = ["x", "y", "chasing", "stun", "pushed"]  # all the client needs to draw one


def encode(msg: dict) -> bytes:
    return (json.dumps(msg, separators=(",", ":")) + "\n").encode()


def read_message(f: BinaryIO, limit: int = NET_MAX_MESSAGE) -> dict | None:
    """Next message, or None when the peer closed the connection. Raises ValueError on garbage."""
    line = f.readline(limit + 1)
    if not line:
        return None
    if len(line) > limit or not line.endswith(b"\n"):
        raise ValueError("message too long")
    msg = json.loads(line)
    if not isinstance(msg, dict):
        raise ValueError("message is not an object")
    return msg


def action_from(msg: dict) -> PlayerAction:
    """Untrusted input message -> action. Raises ValueError/TypeError on bad values."""
    def axis(key: str) -> float:
        v = float(msg.get(key, 0.0))
        if not math.isfinite(v):
            raise ValueError(f"bad {key}")
        return min(max(v, -1.0), 1.0)

    buy = msg.get("buy", "")
    return PlayerAction(
        dx=axis("dx"), dy=axis("dy"),
        run=msg.get("run") is True, interact=msg.get("interact") is True, use=msg.get("use") is True,
        drop=msg.get("drop") is True, buy=buy if isinstance(buy, str) and buy in SHOP_PRICES else "",
    )


def seq_from(msg: dict) -> int:
    """An input's sequence number (0 if it has none). Raises ValueError if it isn't a sane one."""
    seq = msg.get("seq", 0)
    if type(seq) is not int or not 0 <= seq < 2**53:
        raise ValueError("bad seq")
    return seq


def snapshot(world: World, waiting: bool) -> dict:
    """Everything a client needs to draw the world. Static things (map, item positions) are not sent."""
    r = lambda v: round(v, 2) if isinstance(v, float) else v
    return {
        "type": "state",
        "players": [{k: r(v) for k, v in asdict(p).items()} for p in world.players],
        "monsters": [{k: r(getattr(m, k)) for k in MONSTER_FIELDS} for m in world.monsters],
        "items": [item.present for item in world.items],
        "fire": [r(world.fire.fuel), r(world.fire.max_fuel)],
        "clock": [world.clock.is_night, world.clock.night_index, r(world.clock.t)],
        "keys": world.keys,
        "stats": asdict(world.stats),
        "drops": [[r(d.x), r(d.y), d.amount, d.wood, d.weapon, d.charges, d.ember, d.keys] for d in world.drops],
        "closed": sorted(world.maze.closed),
        "game_over": world.game_over,
        "won": world.won,
        "waiting": waiting,
    }


def apply(world: World, s: dict) -> None:
    """Overwrite a client's copy of the world with a server snapshot."""
    for p, d in zip(world.players, s["players"]):
        for k in PLAYER_FIELDS:
            setattr(p, k, d[k])
    world.monsters = [Monster(**{k: d[k] for k in MONSTER_FIELDS}) for d in s["monsters"]]  # they come and go
    for item, present in zip(world.items, s["items"]):
        item.respawn = 0.0 if present else 1.0
    world.fire.fuel, world.fire.max_fuel = s["fire"]
    world.clock.is_night, world.clock.night_index, world.clock.t = s["clock"]
    world.keys = s["keys"]
    world.stats = Stats(**s["stats"])
    world.drops = [  # owner only matters on the server
        Drop(x, y, amount, owner=-1, wood=wood, weapon=weapon, charges=charges, ember=ember, keys=keys)
        for x, y, amount, wood, weapon, charges, ember, keys in s["drops"]
    ]
    world.maze.closed = {(x, y) for x, y in s["closed"]}
    world.game_over, world.won = s["game_over"], s["won"]
