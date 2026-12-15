"""Your best run, saved on this PC: one per kind of game (solo or co-op, and the mode)."""

import json
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

from game.world import MODES, World

BEST_FILE = Path.home() / ".embers" / "best.json"
BOARD_FILE = Path.home() / ".embers" / "speedrun.json"
FIRST_BOARD = {"solo": [("Noe", 464.6, "easy"), ("seritan", 1100.0, "easy")], "co-op": []}  # times from before the board was saved


@dataclass
class Run:
    won: bool
    nights: int
    time: float
    gold: int
    caught: int
    keys: int

    @classmethod
    def of(cls, world: World) -> "Run":
        s = world.stats
        return cls(world.won, s.nights, round(s.time, 1), s.gold, s.caught, world.keys)

    def beats(self, other: "Run") -> bool:
        """Escaping beats not escaping; then the fastest escape, or the most nights survived."""
        if self.won != other.won:
            return self.won
        if self.won:
            return self.time < other.time
        return (self.nights, self.keys, self.time) > (other.nights, other.keys, other.time)


def board_of(players: int, mode: str = "easy", day: date | None = None) -> str:
    """"solo" or "co-op" (every mode, told apart per entry), or one board per day for the daily maze."""
    if mode == "daily":
        # shortcut: a run that crosses midnight lands on the next day's board; fine unless that matters online
        return f"daily {(day or date.today()).isoformat()}"
    return "solo" if players == 1 else "co-op"


def kind(players: int, mode: str) -> str:
    return board_of(players, mode) if mode == "daily" else f"{board_of(players)} {mode}"


def submit(run: Run, key: str, path: Path = BEST_FILE) -> tuple[Run, bool]:
    """Record a finished run. Returns (the best run for this kind of game, whether this one is it now)."""
    records = _load(path)
    best = records.get(key)
    if best is not None and not run.beats(best):
        return best, False
    records[key] = run
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({k: asdict(r) for k, r in records.items()}, indent=2))
    except OSError:
        pass  # can't save (read-only home?): still show it as a best for this session
    return run, True


def _load(path: Path) -> dict[str, Run]:
    """A missing or damaged file just means no records yet."""
    try:
        raw = json.loads(path.read_text())
        runs = {str(k): Run(**v) for k, v in raw.items()}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}
    return {k: r for k, r in runs.items() if _valid(r)}


def _valid(r: Run) -> bool:
    """A hand-edited file mustn't crash the end screen."""
    numbers = (r.nights, r.time, r.gold, r.caught, r.keys)
    return isinstance(r.won, bool) and all(isinstance(n, (int, float)) and not isinstance(n, bool) for n in numbers)


def leaderboard(board: str, path: Path = BOARD_FILE) -> list[tuple[str, float, str]]:
    """Every named escape on one board as (name, time, mode), fastest first. Missing or damaged: FIRST_BOARD."""
    try:
        entries = [(str(e[0]), float(e[1]), _mode(e[2:])) for e in _load_boards(path).get(board, [])]
    except (ValueError, TypeError, AttributeError, IndexError, KeyError):
        entries = list(FIRST_BOARD.get(board, []))
    return sorted(entries, key=lambda entry: entry[1])


def _mode(rest: list) -> str:
    """Older saves: no third value (easy), then True/False for hard."""
    if rest and rest[0] in MODES:
        return rest[0]
    return "hard" if rest and rest[0] is True else "easy"


def _load_boards(path: Path) -> dict:
    """The whole board file; missing or damaged: FIRST_BOARD."""
    try:
        boards = json.loads(path.read_text())
    except (OSError, ValueError):
        boards = None
    return boards if isinstance(boards, dict) else {b: list(e) for b, e in FIRST_BOARD.items()}


def add_time(board: str, name: str, time: float, mode: str, path: Path = BOARD_FILE) -> None:
    """One entry per name and mode on a board (case ignored): a slower run than your best in that mode is dropped."""
    boards = {b: leaderboard(b, path) for b in set(_load_boards(path)) | set(FIRST_BOARD)}  # keep every board, past days too
    boards.setdefault(board, [])
    same = lambda e: e[0].lower() == name.lower() and e[2] == mode  # noqa: E731
    mine = [e for e in boards[board] if same(e)]
    if mine and mine[0][1] <= time:
        return
    others = [e for e in boards[board] if not same(e)]
    boards[board] = sorted(others + [(name, time, mode)], key=lambda entry: entry[1])
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(boards))
    except OSError:
        pass  # can't save: same as best.json
