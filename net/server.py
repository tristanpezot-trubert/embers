"""Authoritative game server: owns the World, reads inputs, broadcasts snapshots.
Run on its own with: python -m net.server [port]"""

import queue
from collections import deque
from dataclasses import replace
import socket
import sys
import threading
import time

from game.actions import PlayerAction
from game.config import NET_PORT, NET_SEND_BACKLOG, NET_STEP_BUDGET, NET_STEP_QUEUE, NET_TICK
from game.world import daily_seed, DEBUG_COMMANDS, World
from net.protocol import action_from, encode, read_message, seq_from, snapshot


class _Client:
    def __init__(self, conn: socket.socket, player_id: int, local: bool = False) -> None:
        self.conn = conn
        self.id = player_id
        self.local = local  # on the hosting PC: allowed to use the debug menu
        self.map_version = 0  # which map this client has
        # Each input is one 1/60 s step of movement, applied exactly once and in order, like the client
        # already did it on its side (that's what lets it move without waiting for us)
        self.steps: deque[tuple[int, PlayerAction]] = deque(maxlen=NET_STEP_QUEUE)
        self.budget = 0  # steps it may still catch up on: grows by one a tick, so never faster than real time
        # Presses are kept until a tick uses them, so none is lost between network and tick timing
        self.interact = False
        self.use = False
        self.drop = False
        self.buy = ""
        self.applied = 0  # number of the newest step the world has used: sent back so the client can correct itself
        # Each client has its own sender, so one that stops reading can't block the game for the others
        self.outbox: queue.Queue[bytes | None] = queue.Queue(maxsize=NET_SEND_BACKLOG)

    def close(self) -> None:
        _shut(self.conn)
        try:
            self.outbox.put_nowait(None)  # wakes the sender so it can end
        except queue.Full:
            pass  # it's stuck sending, and the shut socket makes that fail: it ends anyway

    def take(self, a: PlayerAction, seq: int) -> None:
        self.steps.append((seq, a))
        self.interact |= a.interact
        self.use |= a.use
        self.drop |= a.drop
        self.buy = a.buy or self.buy

    def consume(self) -> list[PlayerAction]:
        """This tick's steps, oldest first: usually one, none if nothing arrived, several to catch up
        after a lag spike. The last one carries the presses. Never empty."""
        self.budget = min(self.budget + 1, NET_STEP_BUDGET)
        moves = []
        while self.steps and self.budget >= 1:
            self.applied, a = self.steps.popleft()
            self.budget -= 1
            moves.append(a)
        last = moves.pop() if moves else PlayerAction()  # nothing arrived: stand still
        moves.append(replace(last, interact=self.interact, use=self.use, drop=self.drop, buy=self.buy))
        self.interact = self.use = self.drop = False
        self.buy = ""
        return moves

    def idle(self) -> None:
        """The game isn't running (waiting or paused): nothing queued should play out later."""
        self.steps.clear()


class Server:
    def __init__(self, port: int = NET_PORT, players: int = 2, bind: str = "", mode: str = "easy") -> None:
        """bind="" listens on every network (LAN games); "127.0.0.1" only on this PC (solo)."""
        self.mode = mode  # the host's mode: every player gets it in the welcome
        self.lock = threading.Lock()  # guards world, clients and paused
        self.players = players
        self.world = self._new_world()
        self.map_version = 0  # goes up with every new map (restart)
        self.paused = False  # only a solo game can be paused: nobody else is waiting on it
        self.clients: dict[int, _Client] = {}
        self.sock = socket.create_server((bind, port))
        self.port = self.sock.getsockname()[1]
        self.running = True

    def _new_world(self) -> World:
        """A brand new random maze, or today's maze in daily mode."""
        seed = daily_seed() if self.mode == "daily" else None
        return World(seed=seed, players=self.players, mode=self.mode)

    def stop(self) -> None:
        """Close everything; the background threads end on their own."""
        self.running = False
        _shut(self.sock)  # wakes the thread blocked in accept()
        with self.lock:
            clients = list(self.clients.values())
            self.clients.clear()
        for c in clients:
            c.close()

    def start(self) -> None:
        threading.Thread(target=self._accept_loop, daemon=True).start()
        threading.Thread(target=self._tick_loop, daemon=True).start()

    def _accept_loop(self) -> None:
        while True:
            try:
                conn, addr = self.sock.accept()
            except OSError:  # server socket closed
                return
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            with self.lock:
                free = [p.id for p in self.world.players if p.id not in self.clients]
                try:
                    if not free:
                        conn.sendall(encode({"type": "full"}))
                        conn.close()
                        continue
                    # Welcome goes out before the client is registered, so it always arrives before any state
                    conn.sendall(encode({
                        "type": "welcome", "id": free[0], "players": self.players,
                        "map": self.world.maze.rows, "map_version": self.map_version, "mode": self.mode,
                        "debug": _is_local(addr[0]),
                    }))
                except OSError:
                    conn.close()
                    continue
                client = _Client(conn, free[0], local=_is_local(addr[0]))
                client.map_version = self.map_version
                self.clients[client.id] = client
            threading.Thread(target=self._read_loop, args=(client,), daemon=True).start()
            threading.Thread(target=self._send_loop, args=(client,), daemon=True).start()

    def _read_loop(self, c: _Client) -> None:
        try:
            f = c.conn.makefile("rb")
            while (msg := read_message(f)) is not None:
                with self.lock:
                    if msg.get("type") == "input":
                        c.take(action_from(msg), seq_from(msg))
                    elif msg.get("type") == "restart" and (self.world.game_over or self.world.won):
                        self.world = self._new_world()
                        self.map_version += 1
                    elif msg.get("type") == "debug" and c.local and msg.get("cmd") in DEBUG_COMMANDS:
                        self.world.debug(c.id, msg["cmd"])
                    elif msg.get("type") == "pause" and self.players == 1:
                        self.paused = msg.get("on") is True
        except Exception:  # dropped, or sent anything we can't use: either way they're out
            pass
        self._drop(c)

    def _send_loop(self, c: _Client) -> None:
        try:
            while (data := c.outbox.get()) is not None:
                c.conn.sendall(data)
        except OSError:
            pass
        self._drop(c)

    def _drop(self, c: _Client) -> None:
        with self.lock:
            if self.clients.get(c.id) is c:
                del self.clients[c.id]
        c.close()

    def _tick_loop(self) -> None:
        dt = 1 / NET_TICK
        next_tick = time.monotonic()
        while self.running:
            with self.lock:
                waiting = len(self.clients) < len(self.world.players)
                if not waiting and not self.paused:  # the game only runs with everyone connected
                    step_world(self.world, {pid: c.consume() for pid, c in self.clients.items()}, dt)
                else:
                    for c in self.clients.values():
                        c.idle()
                acks = [self.clients[p.id].applied if p.id in self.clients else 0 for p in self.world.players]
                data = encode(snapshot(self.world, waiting) | {"map_version": self.map_version, "acks": acks})
                rows, version = self.world.maze.rows, self.map_version
                clients = list(self.clients.values())
            for c in clients:
                try:  # queued in order, so a new map always lands before the state that uses it
                    if c.map_version != version:
                        c.outbox.put_nowait(encode({"type": "map", "map": rows, "map_version": version}))
                        c.map_version = version
                    c.outbox.put_nowait(data)
                except queue.Full:  # a second of updates it hasn't taken: frozen or gone
                    self._drop(c)
            next_tick += dt
            time.sleep(max(0.0, next_tick - time.monotonic()))


def step_world(world: World, moves: dict[int, list[PlayerAction]], dt: float) -> None:
    """One server tick. Extra steps (catching up after lag) move their player first; the last goes
    through the normal update with everything else."""
    for pid, steps in moves.items():
        p = world.players[pid]
        for a in steps[:-1]:
            if not (p.downed or world.game_over or world.won):
                world.move_player(p, a, dt)
    world.update(dt, {pid: steps[-1] for pid, steps in moves.items()})


def _shut(sock: socket.socket) -> None:
    # On Linux, close() alone does not wake a thread blocked on the socket; shutdown() does
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    sock.close()


def _is_local(ip: str) -> bool:
    """Connections from this very PC: the host (or solo player), never a friend on the network."""
    return ip in ("127.0.0.1", "::1") or ip.startswith("::ffff:127.")


def lan_ip() -> str:
    """This machine's address on the local network (no packet is actually sent)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


if __name__ == "__main__":
    server = Server(int(sys.argv[1]) if len(sys.argv) > 1 else NET_PORT)
    server.start()
    print(f"Embers server on {lan_ip()}:{server.port}  (Ctrl+C to stop)")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
