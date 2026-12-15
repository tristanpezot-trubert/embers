"""Logic self-checks, no window needed. Run: python -m tests.test_world"""

import math
import random

from client.camera import Camera
from game.actions import PlayerAction
from client.sound import events, snapshot
from game.ai import can_see, push_path
from game.entities import Monster, Player
from game.vision import ray_length, seen_tiles, sight_polygon
from game.clock import DayNightClock
from game.config import (
    DAY_LENGTH, FIRE_EMBERS_BELOW, FIRE_MAX_DROP, FIRE_START_FUEL, FIRE_START_MAX, FIRE_WEAK_BELOW,
    RESPAWN_WOOD, NIGHT_LENGTH, NIGHT_MAX, GOLD_PILE, RESPAWN_GRACE, SOLO_LIVES, SHOP_PRICES, WOOD_CARRY_MAX, KEYS_NEEDED, MONSTERS_FIRST_NIGHT, MONSTERS_PER_NIGHT, MONSTER_SPAWN_MIN_CAMP, MONSTER_SPAWN_MIN_PLAYER,
    MONSTER_ZONE_RADIUS, MAP_H, MAP_ITEMS, MAP_KEY_SPACING, MAP_MOVING_WALLS, MAP_W, NIGHT_GROWTH, PLAYER_RADIUS, PLAYER_SPEED, SCREEN_H, SCREEN_W, STARVING_SPEED_MULT, TILE,
    VISION_RADIUS, VISION_RAYS, FIRE_SOURCE_BOOST, PUSH_TILES, STUN_TIME, WEAPON_RANGE, TORCH_GUST_LIMIT, WEAPON_CHARGES, WOOD_RESPAWN,
)
from game.fire import Campfire, FireState
from game.mapgen import generate
from game.maze import Maze, tile_center, tile_of
from game.world import World


def test_generated_maps() -> None:
    for seed in range(25):
        rows = generate(random.Random(seed))
        assert len(rows) == MAP_H and all(len(r) == MAP_W for r in rows)
        maze = Maze(rows)
        camp = maze.find("C")[0]
        dist = maze.distances(camp)
        floor = {(x, y) for y in range(maze.h) for x in range(maze.w) if not maze.is_wall(x, y)}
        assert set(dist) == floor, f"seed {seed}: unreachable tiles"
        assert all(maze.is_wall(x, y) for x in range(maze.w) for y in (0, maze.h - 1))  # closed border
        assert all(maze.is_wall(x, y) for y in range(maze.h) for x in (0, maze.w - 1))
        far = max(dist.values())
        (exit_tile,) = maze.find("E")
        assert dist[exit_tile] >= 0.75 * far and len(maze.neighbours(*exit_tile)) == 1  # hidden in a far dead end
        keys = maze.find("K")
        assert len(keys) == KEYS_NEEDED and all(dist[k] >= 0.4 * far for k in keys)
        spread = keys + [exit_tile]
        assert min(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a in spread for b in spread if a != b) >= MAP_KEY_SPACING // 2
        for ch, count in MAP_ITEMS.items():
            assert len(maze.find(ch)) == count, (seed, ch)
        assert len(maze.find("D")) >= MAP_MOVING_WALLS // 2 and maze.find("1") and maze.find("2")
        (merchant,) = maze.find("$")
        assert dist[merchant] <= 4  # in the camp room
    assert generate(random.Random(7)) == generate(random.Random(7)) != generate(random.Random(8))


OPEN = ["#######", "#C....#", "#.....#", "#..1..#", "#.....#", "#######"]


def test_walls_stop_player() -> None:
    w = World(["######", "#C.1.#", "######"])
    for _ in range(300):  # 5 s of pushing right and up
        w.update(1 / 60, {0: PlayerAction(dx=1, dy=-1)})
    p = w.players[0]
    assert p.x == 5 * TILE - PLAYER_RADIUS, p.x  # flush with the right wall
    assert p.y == TILE + PLAYER_RADIUS, p.y  # flush with the top wall
    assert not w.maze.blocked(p.x, p.y, PLAYER_RADIUS)


def test_diagonal_not_faster() -> None:
    w = World(OPEN)
    x0, y0 = w.players[0].x, w.players[0].y
    w.update(0.01, {0: PlayerAction(dx=1, dy=1)})
    moved = ((w.players[0].x - x0) ** 2 + (w.players[0].y - y0) ** 2) ** 0.5
    w2 = World(OPEN)
    w2.update(0.01, {0: PlayerAction(dx=1)})
    assert abs(moved - (w2.players[0].x - x0)) < 1e-9


def test_clock_nights_get_longer() -> None:
    c = DayNightClock()
    assert c.update(DAY_LENGTH) and c.night_index == 1
    first = c.length
    assert not c.update(first)  # dawn
    assert c.update(DAY_LENGTH) and c.night_index == 2
    assert c.length == first + NIGHT_GROWTH


def test_fire_burns_faster_at_night_and_max_drops() -> None:
    f = Campfire(0, 0)
    f.burn(1.0, is_night=False)
    day_loss = FIRE_START_FUEL - f.fuel
    before = f.fuel
    f.burn(1.0, is_night=True)
    assert before - f.fuel > day_loss
    f.on_nightfall()
    assert f.max_fuel == FIRE_START_MAX - FIRE_MAX_DROP
    for _ in range(20):
        f.add_wood()
    assert f.fuel == f.max_fuel


def test_fire_states_and_dead_fire_refuses_wood() -> None:
    f = Campfire(0, 0)
    assert f.state is FireState.BRIGHT
    f.fuel = FIRE_WEAK_BELOW - 1
    assert f.state is FireState.WEAK
    f.fuel = FIRE_EMBERS_BELOW - 1
    assert f.state is FireState.EMBERS
    f.burn(1000, is_night=True)
    assert f.state is FireState.OUT and f.light_radius == 0
    assert not f.add_wood() and f.fuel == 0


def test_pick_up_wood_and_feed_fire() -> None:
    w = World(["#####", "#C1w#", "#####"])
    w.fire.fuel = 10
    for _ in range(60):  # walk right onto the log
        w.update(1 / 60, {0: PlayerAction(dx=1)})
    assert w.players[0].wood == 1 and not w.items[0].present
    w.update(1 / 60, {0: PlayerAction(interact=True)})
    assert w.players[0].wood == 1  # too far from the fire
    for _ in range(60):  # walk back to the fire
        w.update(1 / 60, {0: PlayerAction(dx=-1)})
    w.update(1 / 60, {0: PlayerAction(interact=True)})
    assert w.players[0].wood == 0 and w.fire.fuel > 10
    w.update(WOOD_RESPAWN, {})
    assert w.items[0].present


def test_next_step_follows_corridor() -> None:
    maze = Maze(["#####", "#...#", "#.#.#", "#...#", "#####"])
    assert maze.next_step((1, 1), (3, 3)) in {(2, 1), (1, 2)}
    assert maze.next_step((1, 1), (1, 1)) is None


CORRIDOR = ["############", "#C1.......M#", "############"]


def run(w: World, seconds: float, action: PlayerAction = PlayerAction()) -> None:
    for _ in range(int(seconds * 60)):
        w.update(1 / 60, {0: action})


def test_a_monster_that_spots_you_catches_you_when_the_fire_is_out() -> None:
    w = World(CORRIDOR, seed=1)
    w.fire.fuel = 0
    run(w, 10)
    assert w.players[0].downed and w.game_over


def test_monster_keeps_out_of_firelight() -> None:
    w = World(CORRIDOR, seed=1)
    w.fire.fuel = w.fire.max_fuel
    m = w.monsters[0]
    for _ in range(20 * 60):
        w.update(1 / 60, {})
        assert math.dist((m.x, m.y), (w.fire.x, w.fire.y)) >= w.fire.light_radius - TILE  # never deep inside
    assert not w.players[0].downed


def test_hidden_player_is_safe() -> None:
    w = World(["##########", "#C1H....M#", "##########"], seed=1)
    w.fire.fuel = 0
    run(w, 0.25, PlayerAction(dx=1))  # one tile right, onto the hiding spot
    assert w.players[0].hidden
    run(w, 20)
    assert not w.players[0].downed and not w.monsters[0].chasing


def test_two_players_spawn_on_real_map() -> None:
    assert [p.id for p in World().players] == [0, 1]


DUO = ["########", "#C12...#", "########"]


def test_touching_a_downed_partner_revives_instantly() -> None:
    w = World(DUO)
    p1, p2 = w.players
    p1.downed = True
    w.update(1 / 60, {})
    assert p1.downed  # one tile apart is not touching
    for _ in range(6):  # P2 walks ~13 px closer
        w.update(1 / 60, {1: PlayerAction(dx=-1)})
    assert not p1.downed and not w.game_over


def test_game_over_only_when_everyone_down() -> None:
    w = World(DUO)
    w.players[0].downed = True
    w.update(1 / 60, {})
    assert not w.game_over
    w.players[1].downed = True
    w.update(1 / 60, {})
    assert w.game_over


def test_camera_follows_its_own_player_and_zooms() -> None:
    w = World()
    p2 = w.players[1]
    p2.x, p2.y = tile_center(20, 12)  # mid-map, so the camera isn't clamped at an edge
    cam = Camera(SCREEN_W, SCREEN_H)
    cam.update(w, 10.0, me=1)  # big dt: snap to target
    assert abs(cam.x + cam.view_w / 2 - p2.x) < 1 and abs(cam.y + cam.view_h / 2 - p2.y) < 1
    cam.zoom_by(3)
    cam.update(w, 10.0, me=1)
    assert cam.zoom > 1.4 and cam.view_w < SCREEN_W
    cam.zoom_by(-50)  # can't zoom out past the whole map
    cam.update(w, 10.0, me=1)
    assert cam.view_w <= w.maze.w * TILE + 1e-6 or cam.view_h <= w.maze.h * TILE + 1e-6


def test_hunger_food_and_starving() -> None:
    w = World(["#######", "#C1f..#", "#######"])
    p = w.players[0]
    p.hunger = 10
    run(w, 0.25, PlayerAction(dx=1))  # onto the food
    assert p.hunger > 40 and not w.items[0].present
    p.hunger = 0
    x0 = p.x
    w.update(0.01, {0: PlayerAction(dx=1)})
    assert abs((p.x - x0) - PLAYER_SPEED * STARVING_SPEED_MULT * 0.01) < 1e-9


def test_torch_lights_and_relights_dead_fire() -> None:
    w = World(DUO)
    p = w.players[0]
    w.update(1 / 60, {0: PlayerAction(interact=True)})
    assert p.torch > 0
    w.fire.fuel = 0
    w.update(1 / 60, {0: PlayerAction(interact=True)})
    assert w.fire.state is not FireState.OUT and p.torch


def test_a_lit_torch_never_goes_out() -> None:
    w = World(["##########", "#C1......#", "#........#", "##########"])
    p = w.players[0]
    p.torch = True
    for i in range(10 * 60):  # ten seconds of running back and forth
        w.update(1 / 60, {0: PlayerAction(dx=1 if (i // 30) % 2 else -1, run=True)})
    assert p.torch and p.gust == TORCH_GUST_LIMIT  # flickering hard, still lit
    run(w, 5, PlayerAction(dx=1))  # walking lets the flame settle
    assert p.torch and p.gust == 0
    run(w, 600)  # ten minutes later
    assert p.torch


def test_bush_hides_even_with_a_lit_torch() -> None:
    w = World(["######", "#C1H.#", "######"])
    run(w, 0.25, PlayerAction(dx=1))
    assert w.players[0].hidden
    w.players[0].torch = 10
    w.update(1 / 60, {})
    assert w.players[0].hidden


def test_keys_only_at_night_then_exit_wins() -> None:
    w = World(["#########", "#C1KKKE2#", "#########"])
    p1, p2 = w.players
    run(w, 1.0, PlayerAction(dx=1))  # walk over all keys by day
    assert w.keys == 0
    p1.x, p1.y = tile_center(2, 1)
    w.clock.update(DAY_LENGTH)  # nightfall
    w.update(1.0, {})  # big step so players don't move
    for _ in range(60):
        w.update(1 / 60, {0: PlayerAction(dx=1)})
    assert w.keys == 3 and w.exit_open
    assert not w.won  # P2 isn't at the exit yet
    for _ in range(30):
        w.update(1 / 60, {1: PlayerAction(dx=-1)})
        if w.won:
            break
    assert w.won


def test_weapon_stuns_monster_and_uses_charges() -> None:
    w = World(["##########", "#C1x.M...#", "##########"], seed=1)
    p, m = w.players[0], w.monsters[0]
    w.fire.fuel = 0  # monster chases
    w.update(1 / 60, {0: PlayerAction(dx=1)})
    run(w, 0.2, PlayerAction(dx=1))  # onto the weapon
    assert p.weapon == "stun" and p.charges == WEAPON_CHARGES
    w.update(1 / 60, {0: PlayerAction(use=True)})
    assert p.charges == WEAPON_CHARGES - 1 and m.stun > 0
    x = m.x
    run(w, STUN_TIME - 0.5)
    assert m.x == x and not p.downed  # frozen and harmless while stunned
    run(w, 3)
    assert p.downed  # it wakes up and gets you


def test_ember_lights_torch_relights_fire_and_raises_max() -> None:
    w = World(["######", "#C1S.#", "######"])
    p = w.players[0]
    w.fire.fuel, w.fire.max_fuel = 0, 60
    run(w, 0.25, PlayerAction(dx=1))
    assert p.ember and p.torch > 0
    p.torch = False  # no torch: the ember alone still relights
    run(w, 0.5, PlayerAction(dx=-1))
    w.update(1 / 60, {0: PlayerAction(interact=True)})
    assert w.fire.state is not FireState.OUT and w.fire.max_fuel == 60 + FIRE_SOURCE_BOOST and not p.ember


def test_moving_walls_never_cut_off_camp_keys_exit_or_players() -> None:
    for seed in range(10):
        w = World(seed=seed)
        w.update(DAY_LENGTH, {})  # nightfall
        assert w.clock.is_night
        keys = [tile_of(i.x, i.y) for i in w.items if i.kind == "key"]
        for shift in range(20):
            # scatter the players to random floor tiles so the check sees many situations
            floor = [(x, y) for y in range(w.maze.h) for x in range(w.maze.w) if not w.maze.is_wall(x, y)]
            for p in w.players:
                p.x, p.y = tile_center(*w.rng.choice(floor))
            w._shift_walls()
            reach = w.maze.distances(w.camp)
            assert all(k in reach for k in keys) and tile_of(*w.exit) in reach
            assert all(tile_of(p.x, p.y) in reach for p in w.players)
            assert not any(w.maze.blocked(p.x, p.y, PLAYER_RADIUS) for p in w.players)
        assert w.maze.closed  # walls really do move
    w.update(w.clock.time_left + 0.01, {})  # through World, so it sees dawn arrive
    assert not w.clock.is_night and not w.maze.closed  # dawn opens them all


def test_push_shoves_monster_back_along_corridor() -> None:
    w = World(["##############", "#C1p...M.....#", "##############"], seed=1)
    p, m = w.players[0], w.monsters[0]
    w.fire.fuel = 0  # monster chases
    run(w, 0.25, PlayerAction(dx=1))  # onto the push weapon
    assert p.weapon == "push" and p.charges == WEAPON_CHARGES
    run(w, 0.4)  # let the monster come close
    assert math.dist((p.x, p.y), (m.x, m.y)) <= WEAPON_RANGE
    start = tile_of(m.x, m.y)
    w.update(1 / 60, {0: PlayerAction(use=True)})
    assert m.pushed and p.charges == WEAPON_CHARGES - 1
    run(w, 0.5)
    assert tile_of(m.x, m.y)[0] - start[0] == PUSH_TILES and not p.downed  # slid 4 tiles away
    assert m.stun > 0 or m.chasing  # dazed, then back on the hunt


def test_push_never_goes_through_walls() -> None:
    maze = Maze(["#######", "#..#..#", "#.##..#", "#.....#", "#######"])
    path = push_path(maze, (1, 1), (2, 1), 4)  # pushed away from the right, but the wall is in the way
    assert path[0] == (1, 1) and len(path) <= 5
    assert all(abs(a[0] - b[0]) + abs(a[1] - b[1]) == 1 for a, b in zip(path, path[1:]))
    assert all(not maze.is_wall(*t) for t in path)


def test_one_weapon_at_a_time() -> None:
    w = World(["#######", "#C1xp.#", "#######"])
    p = w.players[0]
    run(w, 0.6, PlayerAction(dx=1))  # walk over both
    assert p.weapon == "stun" and w.items[-1].present  # the push weapon stays on the floor
    p.charges = 0
    run(w, 0.3, PlayerAction(dx=-1))
    run(w, 0.3, PlayerAction(dx=1))
    assert p.weapon == "push" and p.charges == WEAPON_CHARGES


def test_sight_stops_at_walls() -> None:
    maze = Maze(["#######", "#.....#", "#.###.#", "#.....#", "#######"])
    x, y = tile_center(1, 1)
    assert abs(ray_length(maze, x, y, 0.0, 1000) - (6 * TILE - x)) < 1e-9  # right: wall at column 6
    assert ray_length(maze, x, y, 0.0, 50) == 50  # capped at the radius
    x, y = tile_center(3, 1)
    assert abs(ray_length(maze, x, y, math.pi / 2, 1000) - (2 * TILE - y)) < 1e-9  # down: the ### block


def test_sight_polygon_never_crosses_a_wall() -> None:
    w = World()
    p = w.players[0]
    for x, y in sight_polygon(w.maze, p.x, p.y, VISION_RADIUS, VISION_RAYS, 0.0):
        # walk the line from the player to each point: every sample must be on floor
        for k in range(1, 50):
            sx, sy = p.x + (x - p.x) * k / 50, p.y + (y - p.y) * k / 50
            assert not w.maze.is_wall(*tile_of(sx, sy)), (x, y)


def test_solo_world_has_one_player_and_no_one_to_revive_you() -> None:
    w = World(players=1)
    assert [p.id for p in w.players] == [0]
    w.players[0].downed = True
    w.update(1 / 60, {})
    assert w.game_over


def night(w: World) -> None:
    """Jump the clock to just before nightfall, then let it fall through World.update."""
    w.clock.t = w.clock.length - 0.001
    w.update(1 / 60, {})


def test_monsters_only_come_out_at_night() -> None:
    w = World(seed=3)
    assert not w.monsters
    run(w, 5)
    assert not w.monsters  # daytime: none
    night(w)
    assert w.clock.is_night and len(w.monsters) == MONSTERS_FIRST_NIGHT
    from_camp = w.maze.distances(w.camp)
    for m in w.monsters:
        assert from_camp[m.zone] >= MONSTER_SPAWN_MIN_CAMP
        for p in w.players:
            px, py = tile_of(p.x, p.y)
            assert abs(m.zone[0] - px) + abs(m.zone[1] - py) >= MONSTER_SPAWN_MIN_PLAYER
    w.clock.t = w.clock.length - 0.001
    w.update(1 / 60, {})  # dawn
    assert not w.clock.is_night and not w.monsters
    night(w)
    assert len(w.monsters) == MONSTERS_FIRST_NIGHT + MONSTERS_PER_NIGHT  # one more the second night


def test_patrol_stays_in_zone() -> None:
    w = World(seed=4)
    night(w)
    for _ in range(20 * 60):
        w.update(1 / 60, {})
        for m in w.monsters:
            if not m.chasing:
                assert abs(tile_of(m.x, m.y)[0] - m.zone[0]) + abs(tile_of(m.x, m.y)[1] - m.zone[1]) <= MONSTER_ZONE_RADIUS + 1


HALL = ["###############", "#C1...........#", "###############"]


def test_spotted_means_chased_until_you_hide() -> None:
    w = World(["##################", "#C1..............#", "#####H############", "##################"], seed=1)
    p = w.players[0]
    w.fire.fuel = w.fire.max_fuel = 1  # tiny light: the hallway is dark
    m = Monster(*tile_center(16, 1), zone=(16, 1))
    w.monsters = [m]
    p.x, p.y = tile_center(9, 1)  # 7 tiles away: out of sight range
    run(w, 1)
    assert not m.chasing
    p.torch = 30  # a lit torch is seen from further away
    run(w, 1)
    assert m.chasing and m.prey == 0
    p.torch = 0
    for _ in range(60):  # it follows even when we run out of its sight range
        w.update(1 / 60, {0: PlayerAction(dx=-1, run=True)})
    assert m.chasing
    p.x, p.y = tile_center(5, 2)  # duck into the bush below the hallway
    run(w, 0.6)
    assert p.hidden and not m.chasing


def test_wall_blocks_a_monsters_sight() -> None:
    maze = Maze(["#######", "#.....#", "#.###.#", "#.....#", "#######"])
    m = Monster(*tile_center(3, 1))
    p = Player(0, *tile_center(3, 3))
    assert not can_see(m, p, maze)  # the ### block is between them
    p.x, p.y = tile_center(5, 1)
    assert can_see(m, p, maze)


def test_chasers_stop_at_the_firelight() -> None:
    w = World(HALL, seed=1)
    w.fire.fuel = w.fire.max_fuel
    m = Monster(*tile_center(13, 1), zone=(13, 1), prey=0)
    w.monsters = [m]
    run(w, 10)
    assert not w.players[0].downed
    assert math.dist((m.x, m.y), (w.fire.x, w.fire.y)) >= w.fire.light_radius


def test_gold_can_be_dropped_for_a_friend() -> None:
    w = World(["##########", "#C1g2....#", "##########"])
    p1, p2 = w.players
    run(w, 0.25, PlayerAction(dx=1))  # P1 onto the gold
    assert p1.gold == GOLD_PILE
    w.update(1 / 60, {0: PlayerAction(drop=True)})
    assert p1.gold == 0 and len(w.drops) == 1
    run(w, 0.5)
    assert p1.gold == 0  # P1 is standing on it but can't take it back straight away
    p2.x, p2.y = p1.x, p1.y  # P2 walks over: it's theirs at once
    w.update(1 / 60, {})
    assert p2.gold == GOLD_PILE and not w.drops


def test_merchant_sells_only_what_you_can_use_and_afford() -> None:
    w = World(["#######", "#$12.C#", "#######"])
    p = w.players[0]
    p.gold = SHOP_PRICES["mapper"] + SHOP_PRICES["log"] - 1
    buy = lambda item: w.update(1 / 60, {0: PlayerAction(buy=item)})
    p.x += 3 * TILE
    buy("mapper")
    assert not p.mapper  # too far from the merchant
    p.x -= 3 * TILE
    buy("nothing-like-this")
    buy("mapper")
    assert p.mapper and p.gold == SHOP_PRICES["log"] - 1
    buy("mapper")  # already owned: no second charge
    assert p.gold == SHOP_PRICES["log"] - 1
    friend = w.players[1]
    friend.x, friend.y, friend.gold = p.x, p.y, 100
    w.update(1 / 60, {1: PlayerAction(buy="mapper")})
    assert not friend.mapper and friend.gold == 100  # the team already has one
    buy("log")
    assert p.wood == 0  # one gold short
    p.gold, p.wood = 100, WOOD_CARRY_MAX
    buy("log")
    assert p.gold == 100  # hands full: no sale
    p.hunger = 10
    buy("food")
    assert p.hunger > 10 and p.gold == 100 - SHOP_PRICES["food"]


def test_seen_tiles_stop_at_walls() -> None:
    maze = Maze(["#######", "#.....#", "#.###.#", "#.....#", "#######"])
    seen = seen_tiles(maze, *tile_center(1, 1), 1000, 360)
    assert (5, 1) in seen and (1, 3) in seen and (3, 2) in seen  # down the corridors, plus the wall's face
    assert (3, 3) not in seen  # behind the block


def test_solo_catch_costs_a_life_and_the_keys_only() -> None:
    w = World(["##############", "#C1..........#", "##############"], players=1)
    p = w.players[0]
    assert p.lives == SOLO_LIVES
    w.fire.fuel = w.fire.max_fuel = 1  # no safe light around the hallway
    w.keys = 2
    p.gold, p.wood, p.weapon, p.charges, p.ember, p.torch = 12, 0, "stun", 2, True, True
    death = tile_center(10, 1)
    p.x, p.y = death
    w.monsters = [Monster(*death)]
    w.update(1 / 60, {})
    assert p.lives == SOLO_LIVES - 1 and not p.downed and not w.game_over
    assert (p.x, p.y) == w.spawns[0] and p.grace > 0  # back at camp, safe for a moment
    assert (p.gold, p.weapon, p.charges, p.ember, p.torch) == (12, "stun", 2, True, True)  # everything kept...
    assert p.wood == RESPAWN_WOOD  # ...plus logs to restart the fire
    assert w.keys == 0
    (lost,) = w.drops
    assert (lost.x, lost.y, lost.keys, lost.amount) == (*death, 2, 0)  # the keys wait where you fell

    w.monsters = []
    p.x, p.y = death  # by day too: they're yours
    w.update(1 / 60, {})
    assert w.keys == 2 and not w.drops


def test_respawn_keeps_more_logs_if_you_had_them() -> None:
    w = World(["##############", "#C1..........#", "##############"], players=1)
    p = w.players[0]
    p.wood = WOOD_CARRY_MAX
    w.fire.fuel = w.fire.max_fuel = 1
    p.x += 8 * TILE
    w.monsters = [Monster(p.x, p.y)]
    w.update(1 / 60, {})
    assert p.wood == WOOD_CARRY_MAX and not w.drops  # no keys found yet: nothing left behind


def test_only_monsters_that_see_you_chase_even_with_the_fire_out() -> None:
    maze = ["#################", "#C1.............#", "#.#############.#", "#...............#", "#################"]
    w = World(maze, seed=1)
    w.fire.fuel = 0  # dead fire: camp isn't safe
    p = w.players[0]
    p.x, p.y = tile_center(8, 1)
    near = Monster(*tile_center(12, 1), zone=(12, 1))  # same corridor, 4 tiles: sees us
    far = Monster(*tile_center(8, 3), zone=(8, 3))  # the corridor below, behind the wall: doesn't
    w.monsters = [near, far]
    w.update(1 / 60, {})
    assert near.chasing and near.prey == 0
    assert not far.chasing and far.prey is None


def test_respawn_grace_then_last_life() -> None:
    w = World(["##############", "#C1..........#", "##############"], players=1)
    p = w.players[0]
    w.fire.fuel = 0  # fire out: monsters hunt even at camp
    for lives_left in range(SOLO_LIVES - 1, 0, -1):
        w.monsters = [Monster(p.x, p.y)]
        w.update(1 / 60, {})
        assert p.lives == lives_left and not p.downed
        w.monsters = [Monster(p.x, p.y)]
        run(w, RESPAWN_GRACE - 0.2)
        assert p.lives == lives_left  # the grace period protects
        assert not w.monsters[0].chasing
        run(w, 0.3)
    w.monsters = [Monster(p.x, p.y)]
    w.update(1 / 60, {})
    assert p.lives == 0 and p.downed and w.game_over


def test_coop_has_no_lives() -> None:
    w = World(["##########", "#C1.2....#", "##########"])
    w.fire.fuel = 0
    p = w.players[0]
    assert p.lives == 0
    w.monsters = [Monster(p.x, p.y)]
    w.update(1 / 60, {})
    assert p.downed and not w.drops  # down where you are, your friend revives you


def test_sound_events_follow_the_world() -> None:
    w = World(["##########", "#C1.g.w..#", "##########"])
    before = snapshot(w, 0)
    assert events(before, snapshot(w, 0)) == []  # nothing changed: silence
    run(w, 1.2, PlayerAction(dx=1))  # walk over the gold and the log
    assert events(before, snapshot(w, 0)) == ["coin", "wood"]
    before = snapshot(w, 0)
    w.clock.t = w.clock.length - 0.001
    w.update(1 / 60, {})
    assert "nightfall" in events(before, snapshot(w, 0))


def test_respawn_is_not_a_purchase() -> None:
    w = World(["##############", "#C1..........#", "##############"], players=1)
    p = w.players[0]
    p.gold, p.wood = 10, 2
    p.x += 6 * TILE
    w.fire.fuel = w.fire.max_fuel = 1
    before = snapshot(w, 0)
    w.monsters = [Monster(p.x, p.y)]
    w.update(1 / 60, {})
    assert events(before, snapshot(w, 0)) == ["caught"]  # not "buy": the gold went into the bag


def test_stats_count_the_team_totals() -> None:
    w = World(["##############", "#C1.g........#", "##############"], players=1)
    p = w.players[0]
    run(w, 0.5, PlayerAction(dx=1))  # picks up the gold pile
    p.gold = 0  # spending or sharing it doesn't change what was collected
    w.fire.fuel = w.fire.max_fuel = 1
    w.monsters = [Monster(p.x, p.y)]
    w.update(1 / 60, {})
    w.monsters = []
    w.clock.t = w.clock.length - 0.001
    w.update(1 / 60, {})  # nightfall
    w.clock.t = w.clock.length - 0.001
    w.update(1 / 60, {})  # dawn: one night survived
    assert (w.stats.gold, w.stats.caught, w.stats.nights) == (GOLD_PILE, 1, 1)
    assert 0.5 < w.stats.time < 0.6
    w.game_over = True
    run(w, 1)
    assert w.stats.time < 0.6  # the clock stops when the game ends


def test_best_run_is_kept_per_kind_of_game() -> None:
    import tempfile
    from pathlib import Path
    from client.records import Run, submit
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "best.json"
        lost = Run(won=False, nights=2, time=300.0, gold=40, caught=3, keys=1)
        assert submit(lost, "solo easy", path) == (lost, True)  # first run is the best
        worse = Run(won=False, nights=1, time=500.0, gold=90, caught=0, keys=2)
        assert submit(worse, "solo easy", path) == (lost, False)  # fewer nights: not better
        assert submit(worse, "solo hard", path)[1]  # a different kind of game has its own record
        slow = Run(won=True, nights=4, time=900.0, gold=10, caught=5, keys=3)
        fast = Run(won=True, nights=3, time=700.0, gold=10, caught=0, keys=3)
        assert submit(slow, "solo easy", path) == (slow, True)  # escaping beats anything
        assert submit(fast, "solo easy", path) == (fast, True)  # then faster is better
        assert submit(slow, "solo easy", path) == (fast, False)
        path.write_text('{"solo easy": {"won": "yes", "nights": 9, "time": 1, "gold": 0, "caught": 0, "keys": 0}}')
        assert submit(lost, "solo easy", path) == (lost, True)  # a bad record is ignored, not a crash
        path.write_text("not json at all")
        assert submit(lost, "solo easy", path) == (lost, True)


def test_speedrun_board_starts_seeded_and_stays_sorted() -> None:
    import tempfile
    from pathlib import Path
    from client.records import FIRST_BOARD, add_time, leaderboard
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "speedrun.json"
        assert leaderboard("solo", path) == FIRST_BOARD["solo"]  # no file yet
        add_time("solo", "Zoe", 600.0, "easy", path)
        add_time("co-op", "Duo", 900.0, "hard", path)
        assert [n for n, _, _ in leaderboard("solo", path)] == ["Noe", "Zoe", "seritan"]
        assert leaderboard("co-op", path) == [("Duo", 900.0, "hard")]  # boards don't mix, the mode is kept
        add_time("solo", "zoe", 700.0, "easy", path)  # slower, same name and mode: dropped
        add_time("solo", "Noe", 400.0, "hard", path)  # hard: kept beside Noe's easy run
        add_time("solo", "noe", 450.0, "hard", path)  # slower hard run: dropped
        assert leaderboard("solo", path) == [("Noe", 400.0, "hard"), ("Noe", 464.6, "easy"), ("Zoe", 600.0, "easy"), ("seritan", 1100.0, "easy")]  # one per mode
        add_time("daily 2026-12-14", "Zoe", 90.0, "daily", path)
        add_time("daily 2026-12-15", "Zoe", 95.0, "daily", path)
        assert leaderboard("daily 2026-12-14", path) == [("Zoe", 90.0, "daily")]  # past days are kept
        assert len(leaderboard("solo", path)) == 4  # other boards untouched
        path.write_text('{"solo": [["Old", 500.0], ["Older", 600.0, true]], "co-op": []}')
        assert leaderboard("solo", path) == [("Old", 500.0, "easy"), ("Older", 600.0, "hard")]  # older save formats
        path.write_text("garbage")
        assert leaderboard("solo", path) == FIRST_BOARD["solo"]  # damaged: no crash


def test_daily_maze_is_the_same_for_everyone_and_has_no_monsters() -> None:
    from datetime import date
    from game.config import DAILY_KEYS, DAILY_MAP
    from game.world import daily_seed
    seed = daily_seed(date(2026, 12, 14))
    a, b = World(seed=seed, players=1, mode="daily"), World(seed=seed, players=1, mode="daily")
    assert a.maze.rows == b.maze.rows and a.maze.rows != World(seed=daily_seed(date(2026, 12, 15)), players=1, mode="daily").maze.rows
    assert {i.kind for i in a.items} == {"key"} and a.merchant is None and a.players[0].mapper
    hunger, fuel = a.players[0].hunger, a.fire.fuel
    for _ in range(60 * 400):  # well past the first nightfall
        a.update(1 / 60, {})
    assert not a.clock.is_night and not a.monsters and a.players[0].hunger == hunger and a.fire.fuel == fuel
    assert (a.maze.w, a.maze.h) == DAILY_MAP and sum(row.count("K") for row in a.maze.rows) == DAILY_KEYS == 2
    d = World(["########", "#C1KKE.#", "########"], players=1, mode="daily")
    run(d, 2, PlayerAction(dx=1))  # in daylight: grab the keys and walk out
    assert d.keys == DAILY_KEYS and d.won


def test_nightmare_monsters_move_only_when_nobody_looks() -> None:
    import math
    w = World(CORRIDOR, seed=1, players=1, mode="nightmare")
    w.fire.fuel = 0  # firelight would hold it back anyway
    m, p = w.monsters[0], w.players[0]
    p.facing = 0.0  # looking right at it, down the corridor
    run(w, 2)  # it starts out of sight range, so it can come closer...
    start = (m.x, m.y)
    assert math.dist(start, (p.x, p.y)) <= VISION_RADIUS
    run(w, 2)
    assert (m.x, m.y) == start  # ...but once seen, it stays put
    p.facing = math.pi  # back turned: it comes
    run(w, 2)
    assert (m.x, m.y) != start
    w.update(1 / 60, {0: PlayerAction(dx=1)})  # walking toward it turns you to face it
    assert p.facing == 0.0
    easy = World(CORRIDOR, seed=1, players=1)
    easy.fire.fuel = 0
    easy.players[0].facing = 0.0
    run(easy, 2)
    assert easy.monsters[0].x < start[0]  # other modes: looking does nothing


def test_nightmare_has_an_extra_key_and_one_life() -> None:
    w = World(seed=7, players=1, mode="nightmare")
    assert w.keys_needed == KEYS_NEEDED + 1 and sum(row.count("K") for row in w.maze.rows) == w.keys_needed
    assert w.players[0].lives == 1
    w.keys = KEYS_NEEDED
    assert not w.exit_open  # 3 keys aren't enough here
    w.fire.fuel = 0
    w.monsters = [Monster(w.players[0].x, w.players[0].y)]
    w.update(1 / 60, {})
    assert w.game_over  # first catch ends it
    duo = World(seed=7, players=2, mode="nightmare")
    duo.fire.fuel = 0
    duo.monsters = [Monster(duo.players[0].x, duo.players[0].y)]
    duo.update(1 / 60, {})
    assert duo.game_over and not duo.players[1].downed  # co-op too: one catch ends it for both


def test_debug_commands() -> None:
    w = World(seed=2, players=1)
    p = w.players[0]
    for cmd in ("gold", "keys", "mapper", "god"):
        w.debug(0, cmd)
    assert p.gold == 100 and w.keys == KEYS_NEEDED and p.mapper and p.god
    w.debug(0, "weapon")
    assert (p.weapon, p.charges) == ("stun", WEAPON_CHARGES)
    w.debug(0, "weapon")
    assert p.weapon == "push"
    w.debug(0, "night")
    w.update(1 / 60, {})
    assert w.clock.is_night and w.monsters  # a real nightfall: monsters came out
    w.fire.fuel = 0
    w.monsters = [Monster(p.x, p.y)]
    run(w, 1)
    assert p.lives == SOLO_LIVES  # god mode: they can't catch you
    w.debug(0, "no_monsters")
    w.debug(0, "fire")
    assert not w.monsters and w.fire.fuel == w.fire.max_fuel
    w.debug(0, "exit")
    w.update(1 / 60, {})
    assert w.won  # all keys, at the open door



def test_nights_grow_but_never_past_the_cap() -> None:
    c = DayNightClock()
    lengths = []
    while len(lengths) < 8:
        if c.update(1.0):
            lengths.append(c.length)
    assert lengths[0] == NIGHT_LENGTH and lengths[1] > lengths[0]  # still longer each night at first
    assert max(lengths) == NIGHT_MAX  # but capped


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
