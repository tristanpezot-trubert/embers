"""The shared speedrun boards, on a free Supabase project (see README: Online leaderboard).
Every call can fail (offline, not set up): the boards saved on this PC always work without it."""

import json
import threading
import urllib.parse
import urllib.request

from game.world import MODES

# Fill these in from your Supabase project (Project Settings > API). The publishable key is meant to be
# public: the table only lets people read times and add new ones, never change or delete them.
SUPABASE_URL = "https://whrwzddorjsppcffksjh.supabase.co"
SUPABASE_KEY = "sb_publishable_gl_lsuI0f8oNLMKZ1fbYzw_YK8SX3Te"
TIMEOUT = 5  # seconds


def enabled() -> bool:
    return bool(SUPABASE_URL and SUPABASE_KEY)


def fetch(boards: list[str]) -> dict[str, list[tuple[str, float, str]]]:
    """Each board's best run per player and mode, fastest first. Boards that couldn't be read are left out."""
    result = {}
    for board in boards:
        query = urllib.parse.urlencode({"select": "name,time,mode", "board": f"eq.{board}", "order": "time.asc", "limit": 500})
        try:
            rows = json.loads(_request(f"/rest/v1/runs?{query}"))
            entries = [(str(r["name"])[:16], float(r["time"]), r["mode"]) for r in rows if r.get("mode") in MODES]
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            continue
        result[board] = best_per_player(entries)
    return result


def best_per_player(entries: list[tuple[str, float, str]]) -> list[tuple[str, float, str]]:
    """Keep only each name's fastest run in each mode (case ignored)."""
    best: dict[tuple[str, str], tuple[str, float, str]] = {}
    for e in sorted(entries, key=lambda e: e[1]):
        best.setdefault((e[0].lower(), e[2]), e)
    return list(best.values())


def post(board: str, name: str, time: float, mode: str) -> None:
    """Add a run in the background; a failure only means it stays on this PC."""
    def send() -> None:
        try:
            _request("/rest/v1/runs", {"board": board, "name": name, "time": time, "mode": mode})
        except OSError:
            pass
    if enabled():
        threading.Thread(target=send, daemon=True).start()


def fetch_in_background(boards: list[str], into: dict) -> None:
    """Fill `into` with fetch(boards) when it arrives; the menu shows the local boards until then."""
    if enabled():
        threading.Thread(target=lambda: into.update(fetch(boards)), daemon=True).start()


def _request(path: str, body: dict | None = None) -> bytes:
    headers = {"apikey": SUPABASE_KEY, "Content-Type": "application/json"}
    if SUPABASE_KEY.startswith("eyJ"):  # legacy anon key (a JWT) also goes as the bearer; new sb_publishable_ keys must not
        headers["Authorization"] = f"Bearer {SUPABASE_KEY}"
    req = urllib.request.Request(
        SUPABASE_URL.rstrip("/") + path, data=json.dumps(body).encode() if body is not None else None, headers=headers,
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read()
