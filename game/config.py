"""All balancing and tuning values. Tweak here, nowhere else."""

# Display
SCREEN_W = 960
SCREEN_H = 640
FPS = 60
MAX_DT = 0.05  # seconds; caps a frame spike so movement never tunnels through walls
CAMERA_SMOOTH = 4.0  # higher = camera zoom reacts faster
ZOOM_MIN = 0.5  # player zoom limits (x1 = normal), mouse wheel or +/-
ZOOM_MAX = 2.0
ZOOM_STEP = 1.15  # per wheel notch / key press

# World
TILE = 32  # pixels per maze tile

# Player
PLAYER_RADIUS = 10  # half-size of the collision box, pixels
PLAYER_SPEED = 130.0  # pixels per second
REVIVE_RANGE = 24.0  # px between centres: touching a downed partner revives them
PICKUP_RANGE = 18.0  # pixels between centres to grab an item
INTERACT_RANGE = 40.0  # pixels from the fire to feed it

# Day / night (seconds)
DAY_LENGTH = 90.0
NIGHT_LENGTH = 60.0  # first night
NIGHT_GROWTH = 15.0  # each following night is this much longer
NIGHT_MAX = 90.0  # ...but no night is longer than this
TWILIGHT = 8.0  # fade at the end of each phase

# Campfire (fuel is in "seconds of daytime burning")
FIRE_START_FUEL = 100.0
FIRE_START_MAX = 120.0
FIRE_BURN_DAY = 0.4  # fuel per second: an untended fire just makes it through the first night
FIRE_BURN_NIGHT = 1.0
FIRE_MAX_DROP = 12.0  # max fuel lost at each nightfall
FIRE_MAX_FLOOR = 40.0  # max fuel never drops below this
FIRE_WEAK_BELOW = 60.0  # fuel thresholds for the fire states
FIRE_EMBERS_BELOW = 25.0
FIRE_RADIUS_MIN = 30.0  # light radius (px) at fuel just above 0
FIRE_RADIUS_PER_FUEL = 2.0  # extra px of radius per unit of fuel

# Wood
WOOD_FUEL = 25.0  # fuel added per log
WOOD_CARRY_MAX = 3
WOOD_RESPAWN = 45.0  # seconds before a picked spot regrows

# Lighting (render only)
NIGHT_AMBIENT = 12  # 0-255 brightness of unlit areas at full night

# Monster
MONSTER_RADIUS = 11
MONSTER_CHASE_SPEED = 120.0  # pixels per second; a bit slower than players
MONSTER_WANDER_SPEED = 60.0

# Running and torch
RUN_MULT = 1.5  # speed multiplier while running
TORCH_RADIUS = 90.0  # light radius, px
TORCH_GUST_LIMIT = 2.0  # seconds of running for the strongest flicker (a lit torch never goes out)
TORCH_GUST_RECOVER = 1.0  # gust seconds recovered per second of not running
FIRE_RELIGHT_FUEL = 30.0  # fuel a dead fire gets back from a torch

# Hunger (100 = full)
HUNGER_MAX = 100.0
HUNGER_RATE = 0.5  # per second
FOOD_VALUE = 40.0
FOOD_RESPAWN = 25.0  # fast enough to feed two players
STARVING_SPEED_MULT = 0.6  # speed multiplier at 0 hunger

# Keys and exit
KEYS_NEEDED = 3
NIGHTMARE_KEYS = 4
DAILY_KEYS = 2
EXIT_RANGE = 28.0  # px from the exit centre that counts as "at the exit"

# Weapons (stun or push, never kill). You carry one at a time.
WEAPON_CHARGES = 3  # uses per weapon picked up
WEAPON_RANGE = 70.0  # px; every monster this close is hit
STUN_TIME = 4.0  # seconds

# Fire sources: rare, light your torch and give an ember that raises the fire's max
FIRE_SOURCE_BOOST = 25.0  # max fuel regained per ember brought to camp
FIRE_MAX_CAP = 120.0  # embers can't push the max above this
FIRE_SOURCE_RESPAWN = 240.0  # seconds
FIRE_SOURCE_LIGHT = 50.0  # light radius, px

# Moving walls (night only)
WALL_SHIFT_PERIOD = 20.0  # seconds between shifts
WALL_CLOSE_CHANCE = 0.5  # chance each moving wall tries to close at a shift
PUSH_TILES = 4  # how far (in corridor tiles) a push shoves monsters
PUSH_SPEED = 400.0  # px per second while being shoved
PUSH_STUN = 0.5  # seconds dazed after landing

# Vision (line of sight, day and night)
VISION_RADIUS = 7 * TILE  # how far a player can see, px
VISION_RAYS = 240  # more = smoother edges, slower
VISION_PEEK = 20.0  # px a sight line goes into a wall, so its face shows (keep below TILE)
NIGHTMARE_CONE = 0.5  # radians each side of where you face (about 30 degrees): in nightmare you only see that way
NIGHTMARE_NEAR = 1.5 * TILE  # ...and this close all around you
NIGHTMARE_SPEED = 1.4  # nightmare monsters move this much faster (they only move while nobody looks)

# Network
NET_PORT = 5555
NET_TICK = 60  # server simulation and broadcast rate, per second
NET_MAX_MESSAGE = 65536  # bytes; longer lines from a client are refused
NET_MAX_SNAPSHOT = 1 << 20  # bytes; the limit for what the server sends (snapshots grow with dropped items)
NET_TIMEOUT = 5.0  # seconds without a word from the server before the client calls it lost
NET_SEND_BACKLOG = 60  # snapshots queued for one client (1 s) before it counts as frozen and is dropped

# Map generation (a new random maze every game)
MAP_W = 61  # tiles; odd numbers
MAP_H = 41
DAILY_MAP = (31, 21)  # the daily maze: half as wide and half as tall, for a quick race
MAP_LOOPS = 0.12  # share of inner walls knocked out to make loops
MAP_ITEMS = {"w": 26, "f": 16, "H": 18, "x": 4, "p": 3, "S": 3, "g": 30}  # wood, food, bushes, stun, push, fire sources, gold
MAP_MOVING_WALLS = 20
MAP_KEY_SPACING = 14  # min tiles (walking straight) between key pieces and the exit

# Night monsters (none by day)
MONSTERS_FIRST_NIGHT = 3
MONSTERS_PER_NIGHT = 1  # extra monsters each following night
MONSTERS_MAX = 8
MONSTER_ZONE_RADIUS = 6  # tiles around its spawn point that a monster patrols
MONSTER_ZONE_SPACING = 12  # min tiles between two zones
MONSTER_SPAWN_MIN_CAMP = 14  # min walking tiles from camp to a spawn point
MONSTER_SPAWN_MIN_PLAYER = 10  # min tiles from any player to a spawn point
MONSTER_SIGHT = 5 * TILE  # px a monster spots you from (needs a clear line of sight)
MONSTER_SIGHT_TORCH = 8 * TILE  # ... if your torch is lit
MONSTER_WAIT = 0.25  # seconds a monster held back by the firelight waits before looking again

# Gold and the camp merchant
GOLD_PILE = 5  # gold per pile on the floor
GOLD_RESPAWN = 180.0  # seconds before a taken pile is back
GOLD_DROP = 5  # gold dropped per press, to share with your friend
DROP_OWNER_DELAY = 1.5  # seconds before you can pick your own drop back up
SHOP_RANGE = 40.0  # px from the merchant to trade
SHOP_PRICES = {"mapper": 40, "food": 8, "log": 6}

# Solo lives
SOLO_LIVES = 3  # a catch costs a life; you're back at camp and your stuff waits where you fell
NIGHTMARE_LIVES = 1  # solo nightmare: the first catch ends the run
RESPAWN_GRACE = 3.0  # seconds after respawning when monsters can't catch or chase you

# Minimap (top left)
MINIMAP_TILE = 3  # px per maze tile

# Sound (client only)
SOUND_VOLUME = 0.6  # 0..1
SOUND_STEP = 40.0  # px walked per footstep
SOUND_FIRE_RANGE = 400.0  # px: the crackle fades to nothing this far from the fire
NET_SMOOTH_TIME = 0.06  # s: how far behind your friend and the monsters are drawn, to glide between updates
NET_SNAP_DIST = 64.0  # px: further than this from where the server says, and we jump straight there
NET_CORRECTION = 0.25  # share of a prediction error fixed per server update (small errors fade invisibly)
NET_STEP_QUEUE = 30  # movement steps queued per player (0.5 s); beyond that the oldest are dropped
NET_STEP_BUDGET = 30  # most steps a player can catch up on in one tick after a lag spike (never more than real time)
RESPAWN_WOOD = 2  # solo: after a catch you wake at camp with at least this many logs
