import math
import random
from datetime import date

from game.actions import PlayerAction
from game.ai import untouchable, choose_target, push_path
from game.clock import DayNightClock
from game.config import (
    DROP_OWNER_DELAY, FIRE_MAX_CAP, RESPAWN_GRACE, RESPAWN_WOOD, SOLO_LIVES, EXIT_RANGE, FIRE_SOURCE_RESPAWN, GOLD_DROP, GOLD_PILE, GOLD_RESPAWN, SHOP_PRICES, SHOP_RANGE, FOOD_RESPAWN, FOOD_VALUE, HUNGER_MAX, HUNGER_RATE, INTERACT_RANGE,
    KEYS_NEEDED, NIGHTMARE_KEYS, NIGHTMARE_LIVES, DAILY_KEYS, DAILY_MAP, MAP_H, MAP_W, NIGHTMARE_SPEED, MONSTERS_FIRST_NIGHT, MONSTERS_MAX, MONSTERS_PER_NIGHT, MONSTER_SPAWN_MIN_CAMP,
    MONSTER_SPAWN_MIN_PLAYER, MONSTER_ZONE_SPACING, MONSTER_CHASE_SPEED, MONSTER_RADIUS, MONSTER_WANDER_SPEED, PICKUP_RANGE, PLAYER_RADIUS,
    PLAYER_SPEED, PUSH_SPEED, PUSH_STUN, PUSH_TILES, REVIVE_RANGE, RUN_MULT, STARVING_SPEED_MULT, STUN_TIME, TILE,
    TORCH_GUST_LIMIT, TORCH_GUST_RECOVER, VISION_RADIUS, WALL_CLOSE_CHANCE, WALL_SHIFT_PERIOD, WEAPON_CHARGES, WEAPON_RANGE,
    WOOD_CARRY_MAX, WOOD_RESPAWN,
)
from game.entities import Drop, Item, Monster, Player, Stats
from game.fire import Campfire
from game.mapgen import generate
from game.maze import Maze, tile_center, tile_of
from game.vision import in_sight

# Cheats for testing. The server only accepts them from the PC that hosts the game.
DEBUG_COMMANDS = ("god", "gold", "fire", "night", "day", "keys", "weapon", "mapper", "heal", "exit", "camp", "no_monsters")

ITEM_TILES = {"w": "wood", "f": "food", "K": "key", "x": "stun", "p": "push", "S": "ember", "g": "gold"}
WEAPON_FLASH = 0.3  # seconds a weapon use stays visible
MODES = ("easy", "hard", "nightmare", "daily")  # daily: today's maze for everyone, solo, no monsters, keys and exit only


def daily_seed(day: date | None = None) -> int:
    """The same number on every PC for the same day, so everyone gets the same daily maze."""
    return int((day or date.today()).strftime("%Y%m%d"))


class World:
    """The whole game state. Only update() changes it; no pygame in here."""

    def __init__(self, rows: list[str] | None = None, seed: int | None = None, players: int = 2, mode: str = "easy") -> None:
        """rows=None generates a new random maze (the server); clients pass the server's rows."""
        self.mode = mode
        self.daily = mode == "daily"
        self.rng = random.Random(seed)  # all game randomness goes through this, so a seed replays a game
        self.keys_needed = {"nightmare": NIGHTMARE_KEYS, "daily": DAILY_KEYS}.get(mode, KEYS_NEEDED)
        size = DAILY_MAP if self.daily else (MAP_W, MAP_H)
        self.maze = Maze(rows if rows is not None else generate(self.rng, *size, keys=self.keys_needed))
        spawns = [self.maze.find(ch) for ch in "12"[:players]]
        self.start_lives = 0 if players != 1 else NIGHTMARE_LIVES if mode == "nightmare" else SOLO_LIVES
        lives = self.start_lives
        self.players = [Player(i, *tile_center(*s[0]), lives=lives) for i, s in enumerate(spawns) if s]
        self.spawns = [tile_center(*s[0]) for s in spawns if s]
        self.fire = Campfire(*tile_center(*self.maze.find("C")[0]))
        self.clock = DayNightClock()
        self.items = [Item(kind, *tile_center(*t)) for ch, kind in ITEM_TILES.items() for t in self.maze.find(ch)]
        if self.daily:  # a pure route race: only the keys count
            self.items = [i for i in self.items if i.kind == "key"]
            for p in self.players:
                p.mapper = True  # no merchant to buy it from, and remembering the maze is the point
        # Real maps have no 'M': monsters come at night. Hand-made test maps can still place one.
        self.monsters = [Monster(*tile_center(*t), zone=t) for t in self.maze.find("M")]
        exits = self.maze.find("E")
        self.exit = tile_center(*exits[0]) if exits else None
        self.camp = tile_of(self.fire.x, self.fire.y)
        self.wall_timer = 0.0  # seconds to the next moving-wall shift (night only)
        merchant = self.maze.find("$")
        self.merchant = tile_center(*merchant[0]) if merchant and not self.daily else None
        self.drops: list[Drop] = []
        self.stats = Stats()
        self.keys = 0
        self.game_over = False
        self.won = False
        self.cheated = False  # a debug command was used: the time doesn't go on the speedrun board

    @property
    def exit_open(self) -> bool:
        return self.keys >= self.keys_needed

    def update(self, dt: float, actions: dict[int, PlayerAction]) -> None:
        if self.game_over or self.won:
            return
        self.stats.time += dt
        was_night = self.clock.is_night
        if not self.daily and self.clock.update(dt):  # the daily maze stays in daylight: no night, no monsters
            self.fire.on_nightfall()
            self.wall_timer = 0.0  # walls shift as soon as night falls
            self._spawn_monsters()
        if was_night and not self.clock.is_night:
            self.maze.closed.clear()  # dawn: every moving wall opens (opening can never trap anyone)
            self.monsters.clear()  # and the monsters are gone
            self.stats.nights += 1
        if not self.daily:
            self.fire.burn(dt, self.clock.is_night)
        if self.clock.is_night:
            self.wall_timer -= dt
            if self.wall_timer <= 0:
                self._shift_walls()
                self.wall_timer = WALL_SHIFT_PERIOD

        for item in self.items:
            item.respawn = max(item.respawn - dt, 0.0)
        for d in self.drops:
            d.age += dt

        for p in self.players:
            if not self.daily:
                p.hunger = max(p.hunger - HUNGER_RATE * dt, 0.0)
            p.flash = max(p.flash - dt, 0.0)
            p.grace = max(p.grace - dt, 0.0)
            if p.downed:
                continue
            a = actions.get(p.id, PlayerAction())
            running = self.move_player(p, a, dt)
            self._burn_torch(p, running, dt)
            p.hidden = self.maze.char_at(*tile_of(p.x, p.y)) == "H"  # a bush hides you, lit torch or not
            self._pick_up(p)
            if a.interact and _dist(p.x, p.y, self.fire.x, self.fire.y) <= INTERACT_RANGE:
                self._use_fire(p)
            if a.use and p.charges > 0:
                self._use_weapon(p)
            if a.drop and p.gold > 0:
                amount = min(GOLD_DROP, p.gold)
                p.gold -= amount
                self.drops.append(Drop(p.x, p.y, amount, owner=p.id))
            if a.buy and self.merchant and _dist(p.x, p.y, *self.merchant) <= SHOP_RANGE:
                self._buy(p, a.buy)

        for p in self.players:  # touching a downed partner gets them back up at once
            if p.downed and any(not o.downed and _dist(p.x, p.y, o.x, o.y) <= REVIVE_RANGE for o in self.players):
                p.downed = False

        for m in self.monsters:
            self._move_monster(m, dt)
            for p in self.players:
                if m.stun <= 0 and not m.pushed and not untouchable(p) and _dist(p.x, p.y, m.x, m.y) < PLAYER_RADIUS + MONSTER_RADIUS:
                    self._caught(p)

        downed = [p.downed for p in self.players]
        self.game_over = all(downed) or (self.mode == "nightmare" and any(downed))  # nightmare: one catch and it's over, co-op too
        self.won = self.exit_open and self.exit is not None and all(
            not p.downed and _dist(p.x, p.y, *self.exit) <= EXIT_RANGE for p in self.players
        )

    def _use_fire(self, p: Player) -> None:
        """Interact at the campfire: relight it from a torch or ember, add the ember, feed it one log,
        then light the torch from it."""
        if p.torch or p.ember:
            self.fire.relight()
        if p.ember:
            self.fire.raise_max()
            p.ember = False
        if p.wood and self.fire.add_wood():
            p.wood -= 1
        if self.fire.fuel > 0:
            p.torch, p.gust = True, 0.0

    def _use_weapon(self, p: Player) -> None:
        p.charges -= 1
        p.flash = WEAPON_FLASH
        for m in self.monsters:
            if _dist(p.x, p.y, m.x, m.y) > WEAPON_RANGE:
                continue
            m.chasing = False
            if p.weapon == "stun":
                m.stun = STUN_TIME
            else:  # push: slide back along the corridors, starting from the tile it is on
                m.knockback = push_path(self.maze, tile_of(m.x, m.y), tile_of(p.x, p.y), PUSH_TILES)
                m.target, m.pushed, m.stun = None, True, 0.0

    def _shift_walls(self) -> None:
        """Re-roll which moving walls are shut. A wall only closes if it is empty and the camp can
        still reach every player, every key left and the exit."""
        self.maze.closed.clear()
        candidates = self.maze.find("D")
        self.rng.shuffle(candidates)
        for t in candidates:
            if self.rng.random() >= WALL_CLOSE_CHANCE or self._occupied(t):
                continue
            self.maze.closed.add(t)
            if not self._essentials_reachable():
                self.maze.closed.discard(t)

    def _occupied(self, t: tuple[int, int]) -> bool:
        cx, cy = tile_center(*t)
        near = lambda x, y, r: abs(x - cx) < TILE / 2 + r and abs(y - cy) < TILE / 2 + r
        return any(near(p.x, p.y, PLAYER_RADIUS) for p in self.players) or any(
            near(m.x, m.y, MONSTER_RADIUS) or m.target == t or t in m.knockback for m in self.monsters
        )

    def _essentials_reachable(self) -> bool:
        reach = self.maze.distances(self.camp)
        needed = [tile_of(p.x, p.y) for p in self.players]
        needed += [tile_of(i.x, i.y) for i in self.items if i.kind == "key" and i.present]
        if self.exit:
            needed.append(tile_of(*self.exit))
        return all(t in reach for t in needed)

    def _burn_torch(self, p: Player, running: bool, dt: float) -> None:
        """A lit torch never goes out; running only makes it flicker (gust)."""
        if p.torch:
            p.gust = min(p.gust + dt, TORCH_GUST_LIMIT) if running else max(p.gust - TORCH_GUST_RECOVER * dt, 0.0)

    def move_player(self, p: Player, a: PlayerAction, dt: float) -> bool:
        """Move a player; returns True if they actually ran this tick. Clients call this too,
        to move their own character at once instead of waiting for the server."""
        length = math.hypot(a.dx, a.dy)
        if not length:
            return False
        speed = PLAYER_SPEED * (RUN_MULT if a.run else 1.0) * (STARVING_SPEED_MULT if p.hunger <= 0 else 1.0)
        step = speed * dt / max(length, 1.0)  # diagonals aren't faster
        p.facing = math.atan2(a.dy, a.dx)
        p.x, p.y = self.maze.move(p.x, p.y, PLAYER_RADIUS, a.dx * step, a.dy * step)
        return a.run

    def _spawn_monsters(self) -> None:
        """Nightfall: monsters appear far from camp and from the players, each with its own zone to patrol."""
        n = self.clock.night_index
        count = min(MONSTERS_FIRST_NIGHT + MONSTERS_PER_NIGHT * (n - 1), MONSTERS_MAX)
        from_camp = self.maze.distances(self.camp)
        players = [tile_of(p.x, p.y) for p in self.players]
        far = lambda t, others, gap: all(abs(t[0] - o[0]) + abs(t[1] - o[1]) >= gap for o in others)
        spots = [t for t, d in from_camp.items() if d >= MONSTER_SPAWN_MIN_CAMP and far(t, players, MONSTER_SPAWN_MIN_PLAYER)]
        self.rng.shuffle(spots)
        zones: list[tuple[int, int]] = []
        spacing = MONSTER_ZONE_SPACING
        while len(zones) < count and spots and spacing > 0:
            for t in spots:
                if len(zones) < count and t not in zones and far(t, zones, spacing):
                    zones.append(t)
            spacing //= 2  # not enough room: let zones sit closer
        self.monsters += [Monster(*tile_center(*z), zone=z) for z in zones]

    def _move_monster(self, m: Monster, dt: float) -> None:
        if m.stun > 0:
            m.stun = max(m.stun - dt, 0.0)
            return
        if m.wait > 0:
            m.wait = max(m.wait - dt, 0.0)
            return
        if self.mode == "nightmare" and not m.pushed and self._watched(m):  # frozen while anyone looks at it
            return
        if m.target is None:
            if m.knockback:
                m.target = m.knockback.pop(0)
            elif m.pushed:  # landed: dazed for a moment
                m.pushed, m.stun = False, PUSH_STUN
                return
            else:
                m.target = choose_target(m, self.maze, self.fire, self.players, self.rng)
            m.prev = tile_of(m.x, m.y)  # the tile being left, checked at the next decision
        tx, ty = tile_center(*m.target)
        speed = PUSH_SPEED if m.pushed else MONSTER_CHASE_SPEED if m.chasing else MONSTER_WANDER_SPEED
        if self.mode == "nightmare" and not m.pushed:
            speed *= NIGHTMARE_SPEED
        step = speed * dt
        d = _dist(m.x, m.y, tx, ty)
        if d <= step:  # arrived: snap to the centre and decide again next tick
            m.x, m.y, m.target = tx, ty, None
        else:
            m.x += (tx - m.x) / d * step
            m.y += (ty - m.y) / d * step

    def _watched(self, m: Monster) -> bool:
        return any(not p.downed and in_sight(self.maze, p.x, p.y, p.facing, m.x, m.y, VISION_RADIUS) for p in self.players)

    def debug(self, pid: int, cmd: str) -> None:
        p = self.players[pid]
        self.cheated = True
        if cmd == "god":
            p.god = not p.god
        elif cmd == "gold":
            p.gold += 100
        elif cmd == "fire":
            self.fire.max_fuel = max(self.fire.max_fuel, FIRE_MAX_CAP)
            self.fire.fuel = self.fire.max_fuel
        elif cmd in ("night", "day") and self.clock.is_night == (cmd == "day"):
            self.clock.t = self.clock.length - 0.001  # the next update crosses over, with everything that comes with it
        elif cmd == "keys":
            self.keys = self.keys_needed
        elif cmd == "weapon":  # stun, then push, then stun...
            p.weapon = "push" if p.weapon == "stun" and p.charges else "stun"
            p.charges = WEAPON_CHARGES
        elif cmd == "mapper":
            p.mapper = True
        elif cmd == "heal":
            p.hunger, p.downed = HUNGER_MAX, False
            p.lives = max(p.lives, self.start_lives)
        elif cmd == "exit" and self.exit:
            p.x, p.y = self.exit
        elif cmd == "camp":
            p.x, p.y = self.spawns[pid]
        elif cmd == "no_monsters":
            self.monsters.clear()

    def _caught(self, p: Player) -> None:
        """Co-op: you're down until your friend reaches you. Solo: you lose a life and the keys you'd
        found (they stay where you fell), keep everything else, and wake up at camp with some logs."""
        self.stats.caught += 1
        if p.lives <= 1:
            p.lives, p.downed = 0, True
            return
        p.lives -= 1
        if self.keys:
            self.drops.append(Drop(p.x, p.y, 0, owner=-1, keys=self.keys))
            self.keys = 0
        p.wood = max(p.wood, min(RESPAWN_WOOD, WOOD_CARRY_MAX))
        p.x, p.y = self.spawns[p.id]
        p.grace = RESPAWN_GRACE

    def _buy(self, p: Player, item: str) -> None:
        """The server checks everything here, so a modified client can't cheat."""
        price = SHOP_PRICES.get(item)
        if price is None or p.gold < price:
            return
        if item == "mapper" and not any(o.mapper for o in self.players):  # one map for the whole team
            p.mapper = True
        elif item == "food" and p.hunger < HUNGER_MAX:
            p.hunger = min(p.hunger + FOOD_VALUE, HUNGER_MAX)
        elif item == "log" and p.wood < WOOD_CARRY_MAX:
            p.wood += 1
        else:
            return  # nothing to gain: don't take the money
        p.gold -= price

    def _pick_up(self, p: Player) -> None:
        for d in list(self.drops):
            if _dist(p.x, p.y, d.x, d.y) > PICKUP_RANGE or (d.owner == p.id and d.age < DROP_OWNER_DELAY):
                continue
            p.gold, d.amount = p.gold + d.amount, 0
            take = min(d.wood, WOOD_CARRY_MAX - p.wood)  # what doesn't fit stays in the bag
            p.wood, d.wood = p.wood + take, d.wood - take
            if d.charges and p.charges == 0:
                p.weapon, p.charges, d.charges = d.weapon, d.charges, 0
            if d.ember and not p.ember:
                p.ember, d.ember = True, False
            self.keys, d.keys = self.keys + d.keys, 0  # your lost keys: take them back, day or night
            if d.empty:
                self.drops.remove(d)
        for item in self.items:
            if not item.present or _dist(p.x, p.y, item.x, item.y) > PICKUP_RANGE:
                continue
            if item.kind == "wood" and p.wood < WOOD_CARRY_MAX:
                p.wood += 1
                item.respawn = WOOD_RESPAWN
            elif item.kind == "food" and p.hunger < HUNGER_MAX:
                p.hunger = min(p.hunger + FOOD_VALUE, HUNGER_MAX)
                item.respawn = FOOD_RESPAWN
            elif item.kind == "key" and (self.clock.is_night or self.daily):  # the daily maze never gets dark
                self.keys += 1
                item.respawn = math.inf  # gone for good
            elif item.kind in ("stun", "push") and p.charges == 0:  # one weapon at a time
                p.weapon, p.charges = item.kind, WEAPON_CHARGES
                item.respawn = math.inf
            elif item.kind == "ember" and not p.ember:
                p.ember = True
                p.torch, p.gust = True, 0.0  # a fire source also lights your torch
                item.respawn = FIRE_SOURCE_RESPAWN
            elif item.kind == "gold":
                p.gold += GOLD_PILE
                self.stats.gold += GOLD_PILE
                item.respawn = GOLD_RESPAWN


def _dist(ax: float, ay: float, bx: float, by: float) -> float:
    return math.hypot(ax - bx, ay - by)
