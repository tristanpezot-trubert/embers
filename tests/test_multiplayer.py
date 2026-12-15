"""Multiplayer under stress: real servers, real sockets, well-behaved and badly-behaved clients.
Run: python -m tests.test_multiplayer"""

import json
import math
import random
import socket
import subprocess
import sys
import threading
import time

import net.client
from game.actions import PlayerAction
from client.predict import Predictor, Smoother
from game.config import GOLD_DROP, NET_STEP_BUDGET, NET_STEP_QUEUE, PLAYER_SPEED, RUN_MULT, SHOP_PRICES
from game.entities import Drop
from game.maze import tile_center
from game.world import World
from net.client import Connection
from net.protocol import apply, encode, snapshot
from net.server import Server, _Client, step_world


def wait_for(cond, timeout: float = 3.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def game(players: int = 2) -> tuple[Server, list[Connection]]:
    server = Server(port=0, players=players)
    server.start()
    conns = [Connection("127.0.0.1", server.port) for _ in range(players)]
    return server, conns


def end(server: Server, conns: list[Connection]) -> None:
    for c in conns:
        c.close()
    server.stop()


def keep_sending(conns: list[Connection], seconds: float, action: PlayerAction = PlayerAction()) -> None:
    """Act like real clients: one input per frame."""
    stop = time.monotonic() + seconds
    while time.monotonic() < stop:
        for c in conns:
            c.send_input(action)
        time.sleep(1 / 60)


def raw_client(port: int) -> tuple[socket.socket, dict]:
    """A bare socket that has received the welcome: free to misbehave."""
    s = socket.create_connection(("127.0.0.1", port), timeout=5)
    f = s.makefile("rb")
    return s, json.loads(f.readline())


# ---------------------------------------------------------------- joining and leaving

def test_third_player_is_turned_away_and_a_leaver_can_come_back() -> None:
    server, (a, b) = game()
    assert (a.id, b.id) == (0, 1)
    try:
        Connection("127.0.0.1", server.port)
        raise AssertionError("a third player got in")
    except ConnectionError:
        pass
    b.close()
    assert wait_for(lambda: 1 not in server.clients)
    with server.lock:
        server.world.players[1].gold = 33  # what they had when they left
    b2 = Connection("127.0.0.1", server.port)
    assert b2.id == 1 and b2.rows == server.world.maze.rows
    assert wait_for(lambda: b2.latest is not None and b2.latest["players"][1]["gold"] == 33)  # same character back
    end(server, [a, b2])


def test_the_game_waits_for_everyone() -> None:
    server = Server(port=0)
    server.start()
    a = Connection("127.0.0.1", server.port)
    keep_sending([a], 0.4)
    assert server.world.stats.time == 0 and a.latest["waiting"]  # alone: nothing moves
    b = Connection("127.0.0.1", server.port)
    keep_sending([a, b], 0.4)
    assert server.world.stats.time > 0.2 and not a.latest["waiting"]
    b.close()
    assert wait_for(lambda: a.latest["waiting"])
    frozen = server.world.stats.time
    keep_sending([a], 0.3)
    assert server.world.stats.time == frozen  # paused again while the friend is gone
    end(server, [a])


def test_many_connections_coming_and_going_leave_nothing_behind() -> None:
    server = Server(port=0)
    server.start()
    threads_before = threading.active_count()
    for _ in range(30):
        Connection("127.0.0.1", server.port).close()
    assert wait_for(lambda: not server.clients)
    assert wait_for(lambda: threading.active_count() <= threads_before + 1)  # every reader thread ended
    a, b = Connection("127.0.0.1", server.port), Connection("127.0.0.1", server.port)
    assert (a.id, b.id) == (0, 1)
    end(server, [a, b])


def test_hosting_on_a_port_already_in_use_fails_cleanly() -> None:
    server = Server(port=0)
    try:
        Server(port=server.port)
        raise AssertionError("two servers on one port")
    except OSError:
        pass
    server.stop()


def test_dedicated_server_keeps_running() -> None:
    with socket.socket() as s:  # find a free port
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen([sys.executable, "-m", "net.server", str(port)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        time.sleep(1.5)
        assert proc.poll() is None, "the dedicated server quit on its own"
        a = Connection("127.0.0.1", port)
        assert a.id == 0
        a.close()
    finally:
        proc.terminate()
        proc.wait(5)


# ---------------------------------------------------------------- the game itself, over the network

def test_both_players_see_the_same_world() -> None:
    """After real play (moving, night, monsters, drops, walls), each client's copy re-encodes to exactly
    what the server sent: no field is lost or garbled on the way."""
    server, (a, b) = game()
    with server.lock:
        w = server.world
        w.players[0].gold = 20
        w.clock.t = w.clock.length - 0.5  # night falls during the test: monsters, walls
    for i in range(90):
        a.send_input(PlayerAction(dx=1, drop=i == 10))
        b.send_input(PlayerAction(dy=1, run=True))
        time.sleep(1 / 60)
    assert server.world.clock.is_night and server.world.monsters and server.world.drops
    for c in (a, b):
        sent = dict(c.latest)
        mine = World(c.rows, players=c.players)
        apply(mine, sent)
        again = json.loads(encode(snapshot(mine, sent["waiting"]) | {"map_version": sent["map_version"], "acks": sent["acks"]}))
        assert again == sent, {k: (again[k], sent[k]) for k in sent if again.get(k) != sent[k]}
    assert a.latest["players"] == b.latest["players"]  # and both see the same people
    end(server, [a, b])


def test_a_press_counts_once() -> None:
    """One key press is one action, however the network and the tick timings line up."""
    server, (a, b) = game()
    with server.lock:
        w = server.world
        me = w.players[0]
        me.gold = 100
        me.x, me.y = w.merchant  # at the shop
    a.send_input(PlayerAction(drop=True))
    a.send_input(PlayerAction(buy="log"))
    keep_sending([a, b], 0.5)
    assert len(server.world.drops) == 1 and server.world.drops[0].amount == GOLD_DROP
    assert me.wood == 1 and me.gold == 100 - GOLD_DROP - SHOP_PRICES["log"]
    end(server, [a, b])


def test_presses_between_two_ticks_are_not_lost() -> None:
    server, (a, b) = game()
    with server.lock:
        server.world.players[0].gold = 100
    for _ in range(3):  # three presses in a burst, well inside one tick
        a.send_input(PlayerAction(drop=True))
    keep_sending([a, b], 0.3)
    assert len(server.world.drops) == 1  # same spot, same tick: one press registered, nothing duplicated
    end(server, [a, b])


def test_sharing_gold_and_reviving_work_between_two_pcs() -> None:
    server, (a, b) = game()
    with server.lock:
        w = server.world
        p1, p2 = w.players
        p1.gold = 10
        p2.x, p2.y = p1.x + 3 * 32, p1.y  # three tiles away, not touching
    a.send_input(PlayerAction(drop=True))
    keep_sending([a, b], 0.2)
    with server.lock:
        p2.x, p2.y = p1.x, p1.y  # walk onto the coins
    keep_sending([a, b], 0.2)
    assert p2.gold == GOLD_DROP and p1.gold == 10 - GOLD_DROP
    assert wait_for(lambda: a.latest["players"][1]["gold"] == GOLD_DROP)  # and A's screen shows it
    with server.lock:
        p1.downed = True
        p2.x, p2.y = p1.x + 3 * 32, p1.y
    keep_sending([a, b], 0.2)
    assert p1.downed
    with server.lock:
        p2.x, p2.y = p1.x + 10, p1.y
    keep_sending([a, b], 0.2)
    assert not p1.downed
    end(server, [a, b])


def test_restart_only_when_the_game_is_over() -> None:
    server, (a, b) = game()
    a.send_restart()
    keep_sending([a, b], 0.3)
    assert server.map_version == 0  # still playing: refused
    with server.lock:
        for p in server.world.players:
            p.downed = True
    keep_sending([a, b], 0.2)
    b.send_restart()  # the friend can restart too
    assert wait_for(lambda: a.map_version == 1 and b.map_version == 1)
    assert a.rows == b.rows == server.world.maze.rows
    assert wait_for(lambda: a.latest["map_version"] == 1 and not a.latest["game_over"])
    end(server, [a, b])


def test_host_quitting_is_noticed_by_everyone() -> None:
    server, (a, b) = game()
    server.stop()
    assert wait_for(lambda: not a.alive and not b.alive)
    a.close(); b.close()


# ---------------------------------------------------------------- broken and hostile peers

BAD_LINES = [
    b"not json\n",
    b"null\n",
    b"[1, 2, 3]\n",
    b'"just a string"\n',
    b"\xff\xfe\xfa garbage bytes\n",
    b"[" * 30000 + b"]" * 30000 + b"\n",  # deep nesting
    b'{"type": "input", "dx": "fast"}\n',
    b'{"type": "input", "dx": null}\n',
    b'{"type": "input", "dx": 1e999}\n',
    b'{"type": "input", "dx": {"a": 1}}\n',
    b'{"type": "input", "seq": "7"}\n',
    b'{"type": "input", "seq": -1}\n',
    b'{"type": "input", "seq": 1.5}\n',
    b"x" * 70000 + b"\n",  # longer than the limit
]


def test_garbage_from_a_client_frees_its_slot() -> None:
    """Whatever a broken or hostile client sends, it gets disconnected and its seat frees up,
    instead of a crashed thread holding the seat forever."""
    server = Server(port=0)
    server.start()
    a = Connection("127.0.0.1", server.port)
    for line in BAD_LINES:
        s, welcome = raw_client(server.port)
        assert welcome["id"] == 1
        s.sendall(line)
        assert wait_for(lambda: 1 not in server.clients), f"still holding a seat after {line[:40]!r}"
        s.close()
    b = Connection("127.0.0.1", server.port)
    assert b.id == 1 and a.alive  # the honest players never noticed
    end(server, [a, b])


def test_harmless_oddities_are_tolerated() -> None:
    """Valid messages with odd contents are ignored, not punished."""
    server, (a, b) = game()
    for msg in [
        {"type": "dance"}, {"type": ["input"]}, {"type": "debug", "cmd": ["gold"]}, {"type": "debug", "cmd": "god" * 1000},
        {"type": "input", "buy": ["mapper"]}, {"type": "input", "buy": "free stuff"}, {"type": "pause", "on": "yes"},
        {"type": "input", "dx": True, "dy": -7, "run": "yes"},
    ]:
        a.sock.sendall(encode(msg))  # straight down a's real connection
    keep_sending([a, b], 0.3)
    assert a.alive and 0 in server.clients
    assert server.world.players[0].gold == 0 and not server.paused
    end(server, [a, b])


def test_a_client_that_stops_reading_cannot_freeze_the_game() -> None:
    """A frozen or vanished PC stops reading. The server must drop it, not block on it while the
    other player's game freezes."""
    server = Server(port=0)
    server.start()
    a = Connection("127.0.0.1", server.port)
    stuck = socket.socket()
    stuck.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    stuck.connect(("127.0.0.1", server.port))  # never reads a byte after this
    with server.lock:
        server.world.drops = [Drop(float(i), 10.0, 5, owner=-1) for i in range(1200)]  # big snapshots fill buffers fast
        server.world.players[1].x += 1  # keep player 1 off those drops
    times = []
    stop = time.monotonic() + 6
    while time.monotonic() < stop:
        a.send_input(PlayerAction())
        if a.latest:
            times.append(a.latest["stats"]["time"])
        time.sleep(1 / 30)
    assert a.alive
    late = [t for t in times[-30:]]
    assert len(set(late)) > 1 or a.latest["waiting"], "player A's game froze because B stopped reading"
    assert wait_for(lambda: 1 not in server.clients, 3), "the stuck client was never dropped"
    stuck.close()
    end(server, [a])


def test_a_silent_server_is_noticed() -> None:
    """If the host's PC vanishes without closing the connection, the client must say so,
    not show a frozen game forever."""
    listener = socket.create_server(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    held = []

    def fake_host() -> None:
        conn, _ = listener.accept()
        conn.sendall(encode({"type": "welcome", "id": 0, "players": 2, "map": World(seed=1).maze.rows, "map_version": 0}))
        held.append(conn)  # then: silence, connection left open

    threading.Thread(target=fake_host, daemon=True).start()
    old = net.client.NET_TIMEOUT
    net.client.NET_TIMEOUT = 1.0
    try:
        c = Connection("127.0.0.1", port)
        assert wait_for(lambda: not c.alive, 4), "client never noticed the host went silent"
    finally:
        net.client.NET_TIMEOUT = old
    c.close()
    for conn in held:
        conn.close()
    listener.close()


def test_a_broken_host_message_does_not_kill_the_client_silently() -> None:
    listener = socket.create_server(("127.0.0.1", 0))
    port = listener.getsockname()[1]

    def fake_host() -> None:
        conn, _ = listener.accept()
        conn.sendall(encode({"type": "welcome", "id": 0, "players": 2, "map": World(seed=1).maze.rows, "map_version": 0}))
        conn.sendall(encode({"type": "map"}))  # missing its fields
        time.sleep(2)
        conn.close()

    threading.Thread(target=fake_host, daemon=True).start()
    c = Connection("127.0.0.1", port)
    assert wait_for(lambda: not c.alive, 2), "the reader thread crashed but the game still says connected"
    c.close()
    listener.close()


def test_large_snapshots_still_reach_the_client() -> None:
    """Lots of gold dropped around the maze makes big snapshots: the client must still read them."""
    server, (a, b) = game()
    with server.lock:
        server.world.drops = [Drop(float(i % 900), float(i // 900), 5, owner=-1, wood=1, weapon="push", charges=3) for i in range(3000)]
    keep_sending([a, b], 0.5)
    assert a.alive and b.alive, "a big snapshot disconnected the clients"
    assert wait_for(lambda: len(a.latest["drops"]) == 3000)
    end(server, [a, b])



# ---------------------------------------------------------------- hiding the delay

def lag_game(frames: int, script, up: int = 6, down: int = 6, jitter: int = 0, teleport_at: int = -1):
    """A server and one client joined by a pretend network: inputs take `up` frames to arrive, snapshots
    `down` (plus up to `jitter` more; never out of order, like TCP). Returns, per frame,
    (what the client shows, what the server has)."""
    rng = random.Random(1)
    server = World(seed=1, players=1)
    client = World(server.maze.rows, players=1)
    predictor = Predictor()
    seat = _Client(None, 0)  # the server's real bookkeeping for this player
    to_server: list[tuple[int, int, PlayerAction]] = []
    to_client: list[tuple[int, dict]] = []
    latest, log = None, []
    for f in range(frames):
        while to_client and to_client[0][0] <= f:  # client frame
            latest = to_client.pop(0)[1]
        if latest:
            apply(client, latest)
            predictor.reconcile(client, 0, latest["acks"][0])
        for step, seq in predictor.frame(client, 0, script(f) if latest else PlayerAction(), 1 / 60):
            arrive = max(f + up + rng.randint(0, jitter), to_server[-1][0] if to_server else 0)
            to_server.append((arrive, seq, step))
        while to_server and to_server[0][0] <= f:  # server tick
            _, seq, step = to_server.pop(0)
            seat.take(step, seq)
        step_world(server, {0: seat.consume()}, 1 / 60)
        if f == teleport_at:
            server.players[0].x, server.players[0].y = server.spawns[0][0], server.spawns[0][1] + 5 * 32
        state = json.loads(encode(snapshot(server, False) | {"acks": [seat.applied]}))
        arrive = max(f + down + rng.randint(0, jitter), to_client[-1][0] if to_client else 0)
        to_client.append((arrive, state))
        c, sv = client.players[0], server.players[0]
        log.append(((c.x, c.y), (sv.x, sv.y)))
    return log


def walk(f: int) -> PlayerAction:
    """Right, then down-left, then right, then stand still (bumping into the camp's walls on the way)."""
    if 20 <= f < 80:
        return PlayerAction(dx=1)
    if 80 <= f < 140:
        return PlayerAction(dx=-1, dy=1, run=True)
    if 140 <= f < 200:
        return PlayerAction(dx=1)
    return PlayerAction()


def test_you_move_the_moment_you_press_even_with_lag() -> None:
    log = lag_game(320, walk, up=9, down=9, jitter=3)  # ~150 ms each way, uneven
    (cx0, _), (sx0, _) = log[19]
    (cx1, _), (sx1, _) = log[20]
    assert cx1 > cx0 and sx1 == sx0  # we moved on the very first frame; the server hasn't heard yet
    fastest = PLAYER_SPEED * RUN_MULT / 60 * 1.42 + 2  # diagonal run, plus the small corrections
    steps = [math.dist(log[i][0], log[i + 1][0]) for i in range(len(log) - 1)]
    assert max(steps) < fastest, f"jumped {max(steps):.1f} px in one frame (rubber-banding)"
    assert math.dist(*log[-1]) < 0.5  # standing still, we end exactly where the server has us



def test_no_rubber_banding_on_random_walks_into_walls() -> None:
    """Random runs and turns that keep hitting walls, through heavy, uneven lag: never a jump bigger
    than one normal step, and we always end exactly where the server has us."""
    for seed in range(3):
        rng = random.Random(seed)
        plan = [PlayerAction(dx=rng.choice((-1, 0, 1)), dy=rng.choice((-1, 0, 1)), run=rng.random() < 0.3) for _ in range(40)]
        for up, down, jitter in [(9, 9, 4), (15, 15, 8)]:  # 150 and 250 ms each way
            log = lag_game(720, lambda f: plan[f // 15] if f < 600 else PlayerAction(), up, down, jitter)
            step = max(math.dist(log[i][0], log[i + 1][0]) for i in range(len(log) - 1))
            assert step <= PLAYER_SPEED * RUN_MULT / 60 + 0.05, f"walk {seed}, lag {up}/{down}: jumped {step:.2f} px"
            assert math.dist(*log[-1]) < 0.01


def test_flooding_steps_cannot_make_you_faster() -> None:
    """A hacked client sending far more steps than frames still moves at most real time
    (plus the half second of catch-up a lag spike is allowed)."""
    seat = _Client(None, 0)
    for i in range(1, 1001):
        seat.take(PlayerAction(dx=1, run=True), i)
    used = sum(len(seat.consume()) for _ in range(60))  # one second of ticks
    assert used <= 60 + NET_STEP_BUDGET and len(seat.steps) <= NET_STEP_QUEUE

def test_a_server_teleport_snaps_you_there() -> None:
    log = lag_game(200, lambda f: PlayerAction(), up=6, down=6, teleport_at=100)  # e.g. a respawn
    assert math.dist(*log[100 + 6 + 3]) < 0.5  # as soon as the news arrives, no slow slide across the map


def test_without_lag_prediction_changes_nothing() -> None:
    log = lag_game(260, walk, up=0, down=0)
    assert max(math.dist(c, s) for c, s in log) < 4  # solo / LAN: you are where the server says


def test_others_glide_between_bursty_updates() -> None:
    w = World(seed=1)
    smoother = Smoother()
    friend = w.players[1]
    raw_x = friend.x
    shown = []
    for f in range(120):
        if f % 6 == 0:  # an update every 6 frames: the raw position jumps 12 px each time
            raw_x += 12
        friend.x = raw_x
        smoother.update(w, 0, 1 / 60)
        shown.append(friend.x)
    steps = [b - a for a, b in zip(shown, shown[1:])]
    assert max(steps) < 6 and min(steps) >= 0  # smaller, steadier steps, never backwards
    assert raw_x - shown[-1] < 12  # and it keeps up
    friend.x = raw_x + 500  # a respawn far away
    smoother.update(w, 0, 1 / 60)
    assert friend.x == raw_x + 500  # snaps instead of sliding across the maze


def test_server_reports_which_input_it_used() -> None:
    server, (a, b) = game()
    a.send_input(PlayerAction(dx=1), seq=41)
    b.send_input(PlayerAction(), seq=7)
    keep_sending([], 0)
    assert wait_for(lambda: a.latest is not None and a.latest["acks"] == [41, 7])
    end(server, [a, b])


if __name__ == "__main__":
    failed = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            try:
                fn()
                print("ok  ", name)
            except Exception as e:  # report every failure, not just the first
                failed += 1
                print("FAIL", name, "->", type(e).__name__, str(e)[:200])
    sys.exit(1 if failed else 0)
