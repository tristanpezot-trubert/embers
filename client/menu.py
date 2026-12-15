"""Main menu, join screen and pause overlay. Mouse, or arrows/ZS + Enter."""

import math
from datetime import date

import pygame

from client import art, display, online, records, tutorial
from game.config import SHOP_PRICES
from game.config import NIGHTMARE_CONE
from game.fire import FireState

TEXT = (235, 225, 200)
DIM = (150, 140, 120)
ACCENT = (255, 170, 60)
ERROR = (240, 110, 90)
UP_KEYS = {pygame.K_UP, pygame.K_z}
DOWN_KEYS = {pygame.K_DOWN, pygame.K_s}
OK_KEYS = {pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE}
MENU_MODES = ("easy", "hard", "nightmare", "daily")  # the order the Mode button cycles through
BOARD_LOOK = {  # menu heading and colour of each mode's speedrun boards
    "easy": ("Speedrun", ACCENT), "hard": ("Speedrun: Hard", (230, 40, 30)), "nightmare": ("Speedrun: Nightmare", (190, 180, 230)),
}
HARD_WATCHERS = [(0.08, 0.2, 0.0), (0.9, 0.12, 2.1), (0.16, 0.62, 4.0), (0.3, 0.9, 1.3), (0.72, 0.93, 3.3), (0.95, 0.75, 5.2)]  # (x, y as screen fractions, blink phase)
ADDRESS_CHARS = set("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ.:-")
NAME_CHARS = set("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ _-")


class Buttons:
    """A vertical list of buttons. handle() returns the label chosen this frame, if any."""

    def __init__(self, labels: list[str], compact: bool = False) -> None:
        self.labels = labels
        self.compact = compact  # smaller buttons in two columns, for long lists
        self.selected = 0
        self.rects: list[pygame.Rect] = []

    def handle(self, events: list[pygame.event.Event]) -> str | None:
        for e in events:
            if e.type == pygame.KEYDOWN and e.key in UP_KEYS:
                self.selected = (self.selected - 1) % len(self.labels)
            elif e.type == pygame.KEYDOWN and e.key in DOWN_KEYS:
                self.selected = (self.selected + 1) % len(self.labels)
            elif e.type == pygame.KEYDOWN and e.key in OK_KEYS:
                return self.labels[self.selected]
            elif e.type == pygame.MOUSEMOTION:
                for i, r in enumerate(self.rects):
                    if r.collidepoint(e.pos):
                        self.selected = i
            elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                for i, r in enumerate(self.rects):
                    if r.collidepoint(e.pos):
                        return self.labels[i]
        return None

    def draw(self, screen: pygame.Surface, top: int) -> None:
        font = _font(24 if self.compact else 34)
        cx = screen.get_width() // 2
        rows = (len(self.labels) + 1) // 2 if self.compact else len(self.labels)
        self.rects = []
        for i, label in enumerate(self.labels):
            if self.compact:  # fill the left column, then the right
                rect = pygame.Rect(0, 0, 230, 32)
                rect.center = (cx + (-120 if i < rows else 120), top + (i % rows) * 40)
            else:
                rect = pygame.Rect(0, 0, 280, 46)
                rect.center = (cx, top + i * 58)
            on = i == self.selected
            pygame.draw.rect(screen, (60, 40, 25) if on else (30, 26, 22), rect, border_radius=8)
            pygame.draw.rect(screen, ACCENT if on else (80, 70, 60), rect, 2, border_radius=8)
            img = font.render(label, True, TEXT if on else DIM)
            screen.blit(img, img.get_rect(center=rect.center))
            self.rects.append(rect)


def main_menu(
    screen: pygame.Surface, clock: pygame.time.Clock, message: str = "", mode: str = "easy"
) -> tuple[str, str, str] | None:
    """Returns ("solo", "", mode), ("host", "", mode) or ("join", address, mode), or None to quit.
    `mode` is the mode for games you start; when you join, the host's mode applies."""
    buttons = Buttons(["Play solo", "Host game", "Join game", "", "How to play", "Quit"])
    daily = records.board_of(1, "daily")
    boards = {b: records.leaderboard(b) for b in (*records.FIRST_BOARD, daily)}
    shared: dict[str, list] = {}  # the online boards, once they arrive: shown with this PC's own times
    online.fetch_in_background(list(boards), shared)
    while True:
        buttons.labels[3] = f"Mode: {mode.capitalize()}"
        clock.tick(60)
        events = display.events()
        if any(e.type == pygame.QUIT for e in events):
            return None
        if any(e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE for e in events):
            return None
        choice = buttons.handle(events)
        if choice == "Play solo":
            return "solo", "", mode
        if choice == "Host game" and mode == "daily":
            message = "The daily maze is solo only: choose Play solo, or another mode to host."
        elif choice == "Host game":
            return "host", "", mode
        if choice == "Join game":
            address = ask_text(
                screen, clock, "Your friend's address  (port optional, e.g. 192.168.1.20:5555)",
                "Enter to connect, Esc to go back", ADDRESS_CHARS, 64,
            )
            if address:
                return "join", address, mode
        if choice and choice.startswith("Mode"):
            mode = MENU_MODES[(MENU_MODES.index(mode) + 1) % len(MENU_MODES)]
            message = ""
        if choice == "How to play" and mode == "nightmare":
            message = "No help in the dark. Find out for yourself."
        elif choice == "How to play" and not tutorial.how_to_play(screen, clock, mode):
            return None  # window closed
        if choice == "Quit":
            return None
        if mode == "nightmare":
            _nightmare_backdrop(screen)
        else:
            _backdrop(screen, hard=mode == "hard")
        buttons.draw(screen, 262)
        source = {b: online.best_per_player(shared.get(b, []) + entries) for b, entries in boards.items()}
        if mode == "daily":  # one board: today's
            _speedrun(screen, {"Today": source[daily][:7]}, f"Daily maze {date.today():%b %d}", ACCENT)
        else:  # 3 each: 5 would run into the bottom note
            shown = {b: [e for e in source[b] if e[2] == mode][:3] for b in records.FIRST_BOARD}
            _speedrun(screen, shown, *BOARD_LOOK[mode])
        where = "online" if shared else "waiting for the online boards..." if online.enabled() else "saved on this PC"
        board_note = _font(20).render(where, True, DIM)
        screen.blit(board_note, board_note.get_rect(center=(screen.get_width() - 140, 236)))
        _note(screen, message, ERROR, 592)
        _note(screen, "Mouse, or arrows + Enter.   F11: full screen.   How to play: for the chosen mode.", DIM, 617)
        pygame.display.flip()


def ask_text(
    screen: pygame.Surface, clock: pygame.time.Clock, prompt: str, hint: str, chars: set[str], limit: int
) -> str | None:
    """A text field, e.g. the host's address. None if cancelled."""
    text = ""
    pygame.key.start_text_input()
    try:
        while True:
            clock.tick(60)
            for e in display.events():
                if e.type == pygame.QUIT:
                    pygame.event.post(pygame.event.Event(pygame.QUIT))  # let the main menu see it too
                    return None
                if e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE:
                    return None
                if e.type == pygame.KEYDOWN and e.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and text:
                    return text
                if e.type == pygame.KEYDOWN and e.key == pygame.K_BACKSPACE:
                    text = text[:-1]
                if e.type == pygame.TEXTINPUT:  # layout-aware typing (AZERTY digits included)
                    text = (text + "".join(c for c in e.text if c in chars))[:limit]
            _backdrop(screen)
            _note(screen, prompt, DIM, 320)
            box = pygame.Rect(0, 0, 420, 50)
            box.center = (screen.get_width() // 2, 370)
            pygame.draw.rect(screen, (30, 26, 22), box, border_radius=8)
            pygame.draw.rect(screen, ACCENT, box, 2, border_radius=8)
            cursor = "|" if pygame.time.get_ticks() // 500 % 2 else ""
            img = _font(34).render(text + cursor, True, TEXT)
            screen.blit(img, img.get_rect(midleft=(box.x + 14, box.centery)))
            _note(screen, hint, DIM, 430)
            pygame.display.flip()
    finally:
        pygame.key.stop_text_input()


def pause_menu(screen: pygame.Surface, buttons: Buttons, events: list[pygame.event.Event], note: str) -> str | None:
    """Draw the pause overlay over the current frame; returns the label chosen, if any."""
    shade = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
    shade.fill((0, 0, 0, 150))
    screen.blit(shade, (0, 0))
    title = _font(56).render("Paused", True, TEXT)
    screen.blit(title, title.get_rect(center=(screen.get_width() // 2, 200)))
    _note(screen, note, DIM, 245)
    choice = buttons.handle(events)
    buttons.draw(screen, 320)
    return choice


DEBUG_BUTTONS = {  # label: command for the server ("reveal" is done here, on this PC)
    "God mode": "god", "+100 gold": "gold", "Fill the fire": "fire", "Skip to night": "night",
    "Skip to day": "day", "All keys": "keys", "Weapon (stun/push)": "weapon", "Get the mapper": "mapper",
    "Heal": "heal", "Go to the exit": "exit", "Go to camp": "camp", "Clear monsters": "no_monsters",
    "Reveal the map": "reveal", "Close": "close",
}


def debug_menu(
    screen: pygame.Surface, buttons: Buttons, events: list[pygame.event.Event], info: list[str], allowed: bool
) -> str | None:
    """The F1 panel over the running game. Returns a DEBUG_BUTTONS command, or None."""
    shade = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
    shade.fill((0, 0, 0, 120))  # light: you still see the game
    screen.blit(shade, (0, 0))
    title = _font(44).render("Debug", True, ACCENT)
    screen.blit(title, title.get_rect(center=(screen.get_width() // 2, 175)))
    for i, line in enumerate(info):
        _note(screen, line, TEXT, 210 + i * 22)
    if not allowed:
        _note(screen, "Debug only works on the PC hosting the game.", ERROR, 330)
        _note(screen, "F1 or Esc to close", DIM, 360)
        return None
    choice = buttons.handle(events)
    buttons.draw(screen, 300)
    _note(screen, "F1 or Esc to close", DIM, 300 + 7 * 40)
    return DEBUG_BUTTONS[choice] if choice else None


def shop_menu(screen: pygame.Surface, buttons: Buttons, events: list[pygame.event.Event], gold: int, has_mapper: bool) -> str | None:
    """The merchant's stall over the current frame. Returns the item bought ("mapper", "food", "log"),
    "close", or None."""
    names = {"mapper": "Mapper", "food": "Food", "log": "Log"}
    buttons.labels = [
        f"{names[item]}  -  owned" if item == "mapper" and has_mapper else f"{names[item]}  -  {price} gold"
        for item, price in SHOP_PRICES.items()
    ] + ["Close"]
    shade = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
    shade.fill((0, 0, 0, 150))
    screen.blit(shade, (0, 0))
    title = _font(56).render("Merchant", True, TEXT)
    screen.blit(title, title.get_rect(center=(screen.get_width() // 2, 170)))
    _note(screen, f"You have {gold} gold", ACCENT, 215)
    _note(screen, "Mapper: shows the map of what you've seen (M).  Food: eaten now.  Log: for the fire.", DIM, 245)
    choice = buttons.handle(events)
    buttons.draw(screen, 300)
    if choice is None:
        return None
    if choice == "Close":
        return "close"
    return list(SHOP_PRICES)[buttons.labels.index(choice)]


def show_message(screen: pygame.Surface, text: str) -> None:
    """One-off frame, e.g. while connecting."""
    _backdrop(screen)
    _note(screen, text, TEXT, 380)
    pygame.display.flip()


def _backdrop(screen: pygame.Surface, hard: bool = False) -> None:
    w, h = screen.get_size()
    t = pygame.time.get_ticks() / 1000
    if not hard:
        screen.fill((12, 10, 9))
        r = 190 + int(10 * math.sin(t * 5))  # breathing glow
        screen.blit(art.glow(r, (110, 55, 15)), (w // 2 - r, 170 - r), special_flags=pygame.BLEND_RGB_ADD)
        art.campfire(screen, w // 2, 190, FireState.BRIGHT, 100, t)
        title = _font(96).render("EMBERS", True, ACCENT)
        screen.blit(title, title.get_rect(center=(w // 2, 100)))
        return
    # Hard: the fire is nearly out, the dark is red, and things are watching
    screen.fill((10, 2, 2))
    r = 150 + int(25 * math.sin(t * 1.3)) + (8 if math.sin(t * 17) > 0.7 else 0)  # slow, sick pulse with a flicker
    screen.blit(art.glow(r, (90, 8, 4)), (w // 2 - r, 170 - r), special_flags=pygame.BLEND_RGB_ADD)
    for x, y, phase in HARD_WATCHERS:  # eyes in the dark, each blinking on its own beat
        if math.sin(t * 0.9 + phase) > -0.85:
            px, py = x * w, y * h + math.sin(t + phase) * 3
            for dx in (-7, 7):
                pygame.draw.circle(screen, (120, 0, 0), (px + dx, py), 5)
                pygame.draw.circle(screen, (255, 40, 20), (px + dx, py), 2)
    art.campfire(screen, w // 2, 190, FireState.EMBERS, 10, t)
    shake = int(2 * math.sin(t * 23)) if math.sin(t * 2) > 0.8 else 0
    title = _font(96).render("EMBERS", True, (200, 25, 20))
    screen.blit(title, title.get_rect(center=(w // 2 + shake, 100)))


_stalkers: list[list[float]] = []  # nightmare menu: [x, y] of each creeping monster
_last_tick = 0


def _nightmare_backdrop(screen: pygame.Surface) -> None:
    """Pitch dark, a beam sweeping from the dead fire, and things that only move while it's off them."""
    global _last_tick
    w, h = screen.get_size()
    now = pygame.time.get_ticks()
    t, dt = now / 1000, min((now - _last_tick) / 1000, 0.1)
    _last_tick = now
    cx, cy = w // 2, 190
    screen.fill((3, 3, 5))
    beam = math.pi / 2 + 1.4 * math.sin(t * 0.45)  # pointing down, swinging slowly left and right
    pts = [(cx, cy)] + [(cx + math.cos(beam + a) * 900, cy + math.sin(beam + a) * 900) for a in (-NIGHTMARE_CONE, 0, NIGHTMARE_CONE)]
    cone = pygame.Surface((w, h))
    pygame.draw.polygon(cone, (38, 36, 48), pts)
    screen.blit(cone, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    if not _stalkers:
        _stalkers.extend([x * w, y * h] for x, y in ((0.05, 0.9), (0.95, 0.85), (0.1, 0.35), (0.9, 0.3), (0.5, 0.98)))
    for s in _stalkers:
        off = abs((math.atan2(s[1] - cy, s[0] - cx) - beam + math.pi) % math.tau - math.pi)
        lit = off <= NIGHTMARE_CONE
        if not lit:  # unseen: creep toward the fire
            d = math.dist(s, (cx, cy))
            s[0] += (cx - s[0]) / d * 40 * dt
            s[1] += (cy - s[1]) / d * 40 * dt
            if d < 90:  # got there: back to a dark corner
                s[0], s[1] = (0.03 if s[0] < cx else 0.97) * w, 0.95 * h
        if lit:
            art.monster(screen, s[0], s[1], 22, (90, 80, 110), t * 0)  # frozen mid-step: no wobble
        for dx in (-6, 6):
            pygame.draw.circle(screen, (230, 230, 255) if lit else (110, 20, 30), (s[0] + dx, s[1] - 4), 3 if lit else 2)
    art.campfire(screen, cx, cy, FireState.OUT, 0, t)
    flicker = 150 + int(60 * math.sin(t * 13) * math.sin(t * 3.1))
    title = _font(96).render("EMBERS", True, (flicker, flicker, flicker + 20))
    screen.blit(title, title.get_rect(center=(w // 2, 100)))
    hint = _font(22).render("don't look away", True, (90, 85, 110))
    screen.blit(hint, hint.get_rect(center=(w // 2, 140)))


def _speedrun(screen: pygame.Surface, boards: dict[str, list[tuple[str, float, str]]], heading: str, color: tuple[int, int, int]) -> None:
    """Fastest escapes in the chosen mode, one board under the other, right of the main menu buttons."""
    x, y = screen.get_width() - 140, 262
    title = _font(34).render(heading, True, color)
    screen.blit(title, title.get_rect(center=(x, y)))
    for board, entries in boards.items():
        y += 38
        head = _font(26).render(board.capitalize(), True, ACCENT)
        screen.blit(head, head.get_rect(center=(x, y)))
        for i, (name, time, mode) in enumerate(entries or [("-", None, "")]):
            y += 28
            if time is None:
                line = "no runs yet"
            elif mode == "daily":  # short races: tenths matter
                tenths = round(time * 10)  # rounded first, so 119.96 s shows 2:00.0, not 1:60.0
                line = f"{i + 1}. {name[:12]}  {tenths // 600}:{tenths % 600 // 10:02d}.{tenths % 10}"
            else:
                line = f"{i + 1}. {name[:12]}  {int(time) // 60}:{int(time) % 60:02d}"
            img = _font(24).render(line, True, TEXT if i == 0 and time is not None else DIM)
            rect = screen.blit(img, img.get_rect(center=(x, y)))
            if i == 0 and time is not None:
                _crown(screen, rect.left - 14, y)
            if mode == "hard":
                _demon(screen, rect.right + 12, y)
        y += 10


def _crown(screen: pygame.Surface, cx: int, cy: int) -> None:
    """Little gold crown for the fastest run (the default font has no emoji)."""
    pygame.draw.polygon(screen, (255, 200, 50), [
        (cx - 8, cy + 5), (cx - 8, cy - 5), (cx - 4, cy), (cx, cy - 7), (cx + 4, cy), (cx + 8, cy - 5), (cx + 8, cy + 5),
    ])


def _demon(screen: pygame.Surface, cx: int, cy: int) -> None:
    """Little red demon head for a run done in hard mode."""
    red = (200, 40, 30)
    pygame.draw.polygon(screen, red, [(cx - 6, cy - 2), (cx - 8, cy - 9), (cx - 2, cy - 5)])  # horns
    pygame.draw.polygon(screen, red, [(cx + 6, cy - 2), (cx + 8, cy - 9), (cx + 2, cy - 5)])
    pygame.draw.circle(screen, red, (cx, cy + 1), 6)
    pygame.draw.circle(screen, (255, 220, 80), (cx - 2, cy), 1)  # eyes
    pygame.draw.circle(screen, (255, 220, 80), (cx + 2, cy), 1)


def _note(screen: pygame.Surface, text: str, color: tuple[int, int, int], y: int) -> None:
    if text:
        img = _font(24).render(text, True, color)
        screen.blit(img, img.get_rect(center=(screen.get_width() // 2, y)))


_fonts: dict[int, pygame.font.Font] = {}


def _font(size: int) -> pygame.font.Font:
    if size not in _fonts:
        _fonts[size] = pygame.font.Font(None, size)
    return _fonts[size]
