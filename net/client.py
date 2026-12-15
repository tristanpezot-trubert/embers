import socket
import threading

from game.actions import PlayerAction
from game.config import NET_MAX_SNAPSHOT, NET_TIMEOUT
from game.world import MODES
from net.protocol import encode, read_message


class Connection:
    """Link to the server. A background thread keeps only the newest snapshot."""

    def __init__(self, host: str, port: int) -> None:
        self.sock = socket.create_connection((host, port), timeout=5)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.file = self.sock.makefile("rb")
        welcome = read_message(self.file)
        if welcome is None or welcome.get("type") == "full":
            raise ConnectionError("the game is full")
        if welcome.get("type") != "welcome":
            raise ConnectionError("not an Embers server")
        self.sock.settimeout(NET_TIMEOUT)  # the server talks 60 times a second, even when paused: silence means it's gone
        self.id: int = int(welcome["id"])
        self.rows: list[str] = [str(r) for r in welcome["map"]]
        self.players: int = int(welcome.get("players", 2))
        self.map_version: int = int(welcome.get("map_version", 0))
        self.mode: str = welcome.get("mode") if welcome.get("mode") in MODES else "easy"  # the host's mode
        self.debug: bool = welcome.get("debug") is True  # we're on the hosting PC: the debug menu works
        self.latest: dict | None = None
        self.alive = True
        threading.Thread(target=self._read_loop, daemon=True).start()

    def _read_loop(self) -> None:
        try:
            while (msg := read_message(self.file, NET_MAX_SNAPSHOT)) is not None:
                if msg.get("type") == "state":
                    self.latest = msg  # one attribute swap: safe to read from the main thread
                elif msg.get("type") == "map":
                    self.rows = [str(r) for r in msg["map"]]  # rows first: the main thread checks the version, then reads rows
                    self.map_version = int(msg["map_version"])
        except Exception:  # timeout, closed, or a message we can't use: either way the link is gone
            pass
        self.alive = False

    @property
    def easy(self) -> bool:
        return self.mode == "easy"

    def send_input(self, a: PlayerAction, seq: int = 0) -> None:
        self._send({
            "type": "input", "seq": seq, "dx": a.dx, "dy": a.dy, "run": a.run,
            "interact": a.interact, "use": a.use, "drop": a.drop, "buy": a.buy,
        })

    def send_debug(self, cmd: str) -> None:
        self._send({"type": "debug", "cmd": cmd})

    def send_pause(self, on: bool) -> None:
        self._send({"type": "pause", "on": on})

    def send_restart(self) -> None:
        self._send({"type": "restart"})

    def _send(self, msg: dict) -> None:
        try:
            self.sock.sendall(encode(msg))
        except OSError:
            self.alive = False

    def close(self) -> None:
        try:
            self.sock.shutdown(socket.SHUT_RDWR)  # also wakes our reader thread
        except OSError:
            pass
        self.sock.close()


def parse_address(text: str, default_port: int) -> tuple[str, int]:
    """'192.168.1.20' or '192.168.1.20:6000' -> (host, port). Raises ValueError."""
    host, sep, port = text.strip().rpartition(":")
    if not sep:
        host, port = port, str(default_port)
    if not host or not port.isdigit() or not 0 < int(port) < 65536:
        raise ValueError(f"not an address: {text!r}")
    return host, int(port)
