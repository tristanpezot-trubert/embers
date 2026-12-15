"""Network checks: protocol, input validation, and a real server with two clients on localhost.
Run: python -m tests.test_net"""

import io
import json
import socket
import threading
import time

from game.actions import PlayerAction
from game.config import NET_MAX_MESSAGE
from game.entities import Drop, Monster
from game.world import World
from net.client import Connection, parse_address
from net.protocol import action_from, apply, encode, read_message, snapshot
from net.server import Server


def wait_for(cond, timeout: float = 3.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_snapshot_round_trip() -> None:
    server_world = World(seed=1)
    p = server_world.players[1]
    p.x, p.y, p.wood, p.torch, p.weapon, p.charges, p.downed = 123.4, 300.0, 2, True, "push", 2, True
    server_world.items[3].respawn = 10
    server_world.maze.closed = {(13, 3)}
    server_world.monsters = [Monster(100.0, 200.0, chasing=True, stun=1.5), Monster(50.0, 60.0)]
    server_world.stats.caught, server_world.stats.gold = 2, 35
    server_world.drops = [Drop(40.0, 50.0, 7, owner=0, wood=2, weapon="push", charges=1, ember=True)]
    server_world.keys, server_world.fire.fuel = 2, 42.0
    server_world.clock.update(100)  # into the night
    msg = json.loads(encode(snapshot(server_world, waiting=False)))  # through real JSON

    client_world = World()
    apply(client_world, msg)
    q = client_world.players[1]
    assert (q.x, q.y, q.wood, q.torch, q.weapon, q.charges, q.downed) == (123.4, 300.0, 2, True, "push", 2, True)
    assert not client_world.items[3].present and client_world.items[2].present
    assert client_world.maze.closed == {(13, 3)}
    (bag,) = client_world.drops
    assert (client_world.stats.caught, client_world.stats.gold) == (2, 35)
    assert (bag.x, bag.amount, bag.wood, bag.weapon, bag.charges, bag.ember) == (40.0, 7, 2, "push", 1, True)
    assert [(m.x, m.y, m.chasing, m.stun) for m in client_world.monsters] == [(100.0, 200.0, True, 1.5), (50.0, 60.0, False, 0.0)]
    assert client_world.keys == 2 and client_world.fire.fuel == 42.0 and client_world.clock.is_night


def test_bad_input_is_refused_or_clamped() -> None:
    assert action_from({"dx": 5, "dy": -9}) == PlayerAction(dx=1.0, dy=-1.0)
    assert action_from({"run": "yes", "use": 1}) == PlayerAction()  # only a real true counts
    assert action_from({"buy": "mapper", "drop": True}) == PlayerAction(buy="mapper", drop=True)
    assert action_from({"buy": "free-gold"}).buy == "" and action_from({"buy": ["mapper"]}).buy == ""
    for bad in ({"dx": "NaN"}, {"dx": "inf"}, {"dy": [1]}, {"dx": "left"}):
        try:
            action_from(bad)
        except (ValueError, TypeError):
            continue
        raise AssertionError(f"accepted {bad}")


def test_oversized_or_broken_messages_are_refused() -> None:
    for raw in (b"x" * (NET_MAX_MESSAGE + 10) + b"\n", b"[1,2]\n", b"{not json\n"):
        try:
            read_message(io.BytesIO(raw))
        except ValueError:
            continue
        raise AssertionError(f"accepted {raw[:20]!r}")
    assert read_message(io.BytesIO(b"")) is None  # clean close


def test_two_clients_play_through_a_real_server() -> None:
    server = Server(port=0)  # any free port
    server.start()
    a = Connection("127.0.0.1", server.port)
    assert wait_for(lambda: a.latest is not None and a.latest["waiting"])  # alone: game paused
    b = Connection("127.0.0.1", server.port)
    assert {a.id, b.id} == {0, 1}
    assert wait_for(lambda: b.latest is not None and not b.latest["waiting"])

    # A third player is turned away
    extra = socket.create_connection(("127.0.0.1", server.port))
    assert json.loads(extra.makefile("rb").readline())["type"] == "full"
    extra.close()

    # A walks right; B sees it happen
    x0 = b.latest["players"][a.id]["x"]
    end = time.monotonic() + 0.5
    while time.monotonic() < end:
        a.send_input(PlayerAction(dx=1))
        time.sleep(1 / 60)
    assert wait_for(lambda: b.latest["players"][a.id]["x"] > x0 + 20)

    # Garbage from B gets B dropped, and the game pauses for A
    b.sock.sendall(b'{"type":"input","dx":"NaN"}\n')
    assert wait_for(lambda: not b.alive)
    assert wait_for(lambda: a.latest["waiting"])

    # Someone can take the free slot again
    c = Connection("127.0.0.1", server.port)
    assert c.id == b.id
    assert wait_for(lambda: not a.latest["waiting"])
    for conn in (a, c):
        conn.close()
    server.sock.close()


def test_stopped_server_frees_its_port_and_drops_clients() -> None:
    server = Server(port=0)
    server.start()
    port = server.port
    a = Connection("127.0.0.1", port)
    assert a.easy  # easy is the default mode
    server.stop()
    assert wait_for(lambda: not a.alive)  # the client notices
    again = Server(port=port, mode="hard")  # host again right away on the same port, in hard mode
    again.start()
    b = Connection("127.0.0.1", port)
    assert b.id == 0 and b.mode == "hard"  # the joiner gets the host's mode
    b.close()
    again.stop()


def test_parse_address() -> None:
    assert parse_address("192.168.1.20", 5555) == ("192.168.1.20", 5555)
    assert parse_address(" 192.168.1.20:6000 ", 5555) == ("192.168.1.20", 6000)
    assert parse_address("my-pc.local:7000", 5555) == ("my-pc.local", 7000)
    for bad in ("", ":", "1.2.3.4:", "1.2.3.4:abc", "1.2.3.4:70000", ":5555"):
        try:
            parse_address(bad, 5555)
        except ValueError:
            continue
        raise AssertionError(f"accepted {bad!r}")


def test_solo_server_runs_alone_and_really_pauses() -> None:
    server = Server(port=0, players=1, bind="127.0.0.1")
    server.start()
    a = Connection("127.0.0.1", server.port)
    assert a.players == 1
    assert wait_for(lambda: a.latest is not None and not a.latest["waiting"] and len(a.latest["players"]) == 1)
    extra = socket.create_connection(("127.0.0.1", server.port))
    assert json.loads(extra.makefile("rb").readline())["type"] == "full"
    extra.close()

    a.send_pause(True)
    time.sleep(0.2)
    t = a.latest["clock"][2]
    time.sleep(0.3)
    assert a.latest["clock"][2] == t  # time stands still
    a.send_pause(False)
    assert wait_for(lambda: a.latest["clock"][2] > t)
    a.close()
    server.stop()


def test_pause_is_ignored_in_a_two_player_game() -> None:
    server = Server(port=0)
    server.start()
    a, b = Connection("127.0.0.1", server.port), Connection("127.0.0.1", server.port)
    assert wait_for(lambda: a.latest is not None and not a.latest["waiting"])
    a.send_pause(True)
    time.sleep(0.2)
    t = a.latest["clock"][2]
    assert wait_for(lambda: a.latest["clock"][2] > t)  # still running for the friend
    a.close()
    b.close()
    server.stop()


def test_restart_sends_a_new_maze_to_everyone() -> None:
    server = Server(port=0)
    server.start()
    a, b = Connection("127.0.0.1", server.port), Connection("127.0.0.1", server.port)
    assert a.rows == b.rows
    old = a.rows
    assert wait_for(lambda: a.latest is not None and not a.latest["waiting"])
    a.send_restart()  # ignored: the game isn't over
    time.sleep(0.2)
    assert a.map_version == 0
    with server.lock:
        server.world.game_over = True
    a.send_restart()
    assert wait_for(lambda: a.map_version == 1 and b.map_version == 1)
    assert a.rows == b.rows != old
    assert wait_for(lambda: a.latest["map_version"] == 1 and not a.latest["game_over"])
    a.close()
    b.close()
    server.stop()


def test_debug_only_from_the_hosting_pc() -> None:
    server = Server(port=0)
    server.start()
    a, b = Connection("127.0.0.1", server.port), Connection("127.0.0.1", server.port)
    assert a.debug and b.debug  # both on this PC
    with server.lock:
        server.clients[1].local = False  # pretend b is a friend on another PC
    a.send_debug("gold")
    b.send_debug("gold")
    a.send_debug("delete-everything")  # unknown commands are ignored
    a.send_input(PlayerAction())
    assert wait_for(lambda: server.world.players[0].gold == 100)
    time.sleep(0.2)
    assert server.world.players[1].gold == 0  # the friend's cheat was refused
    a.close(); b.close()
    server.stop()


def test_online_board_reads_posts_and_survives_a_dead_server() -> None:
    import json
    import time
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from urllib.parse import parse_qs, urlparse
    from client import online
    rows = [
        {"name": "Zoe", "time": 300.0, "mode": "hard"}, {"name": "zoe", "time": 250.0, "mode": "hard"},
        {"name": "Zoe", "time": 200.0, "mode": "easy"}, {"name": "Bad", "time": 1.0, "mode": "cheat"},
    ]
    posted = []

    class Stub(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            assert parse_qs(urlparse(self.path).query)["board"] == ["eq.solo"]
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(rows).encode())

        def do_POST(self) -> None:
            posted.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(201)
            self.end_headers()

        def log_message(self, *args) -> None:
            pass

    stub = HTTPServer(("127.0.0.1", 0), Stub)
    threading.Thread(target=stub.serve_forever, daemon=True).start()
    online.SUPABASE_URL, online.SUPABASE_KEY = f"http://127.0.0.1:{stub.server_port}", "test"
    try:
        assert online.fetch(["solo"]) == {"solo": [("Zoe", 200.0, "easy"), ("zoe", 250.0, "hard")]}  # best per name and mode
        online.post("solo", "Ann", 99.5, "nightmare")
        for _ in range(50):
            if posted:
                break
            time.sleep(0.05)
        assert posted == [{"board": "solo", "name": "Ann", "time": 99.5, "mode": "nightmare"}]
        stub.shutdown()
        stub.server_close()
        assert online.fetch(["solo"]) == {}  # server gone: nothing, no crash
    finally:
        online.SUPABASE_URL = online.SUPABASE_KEY = ""


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
