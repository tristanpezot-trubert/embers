"""How to play: a few illustrated pages, opened from the main menu. Numbers come from the config,
so the guide stays right when the balancing changes."""

from collections.abc import Callable

import pygame

from client import art, display
from client.render import MONSTER, MONSTER_CHASING, PLAYER_COLORS
from game.config import (
    DAILY_KEYS, FOOD_VALUE, GOLD_PILE, KEYS_NEEDED, MONSTERS_FIRST_NIGHT, PLAYER_RADIUS, MONSTER_RADIUS, RESPAWN_GRACE,
    RESPAWN_WOOD, SHOP_PRICES, SOLO_LIVES, WEAPON_CHARGES, WOOD_CARRY_MAX,
)
from game.fire import FireState

TEXT = (235, 225, 200)
DIM = (150, 140, 120)
ACCENT = (255, 170, 60)
Icon = Callable[[pygame.Surface, float, float, float], None] | None

PAGES: list[tuple[str, list[tuple[Icon, str]]]] = [
    ("The goal", [
        (lambda s, x, y, t: art.campfire(s, x, y, FireState.BRIGHT, 100, t),
         "You're trapped in a maze with a campfire. Keep it burning: it's your only safe place."),
        (lambda s, x, y, t: art.key(s, x, y, t, True),
         f"At night, find the {KEYS_NEEDED} keys. They can only be picked up in the dark."),
        (lambda s, x, y, t: art.exit_door(s, x, y, False, 1, KEYS_NEEDED, t),
         "Then find the hidden exit door. Everyone alive at the open door escapes!"),
        (None, "The maze, the items and the door are different in every game."),
    ]),
    ("Controls", [
        (None, "Move:  Z Q S D  or the arrows             Run:  Shift"),
        (None, "Interact (fire, torch, merchant):  E  or  Right Ctrl"),
        (None, "Use your weapon:  Left click,  A  or  Enter"),
        (None, "Drop 5 gold for your friend:  G             Big map:  M"),
        (None, "Zoom:  mouse wheel  or  + / -             Mute:  N"),
        (None, "Pause:  Esc             Restart after the end:  R             Debug:  F1"),
        (None, "Full screen on/off:  F11"),
    ]),
    ("Day, night and the fire", [
        (lambda s, x, y, t: art.flames(s, x, y + 8, 18, (255, 150, 40), t),
         "Day: explore safely. Night: monsters come out, and each night is longer than the last."),
        (lambda s, x, y, t: art.log_pile(s, x, y),
         f"Carry up to {WOOD_CARRY_MAX} logs. Press E at the fire to feed it and light your torch."),
        (lambda s, x, y, t: art.campfire(s, x, y, FireState.EMBERS, 10, t),
         "The fire burns faster at night, and its maximum drops each night. If it goes out, camp is no longer safe."),
        (lambda s, x, y, t: art.brazier(s, x, y, t),
         "A brazier gives you an ember: bring it to the fire to raise its maximum, or relight it."),
        (None, "Once lit, your torch stays lit (running only makes it flicker). Bring it to a dead fire to relight it."),
    ]),
    ("Items", [
        (lambda s, x, y, t: art.apple(s, x, y), f"Apples: +{int(FOOD_VALUE)} food. When your food runs out, you walk slower."),
        (lambda s, x, y, t: art.gold_pile(s, x, y, t), f"Gold: {GOLD_PILE} per pile. Spend it at the merchant, or drop it (G) for your friend."),
        (lambda s, x, y, t: art.weapon(s, x, y, "stun"), f"Stun club: freezes nearby monsters. {WEAPON_CHARGES} uses."),
        (lambda s, x, y, t: art.weapon(s, x, y, "push"), f"Push shield: shoves nearby monsters away along the corridors. {WEAPON_CHARGES} uses."),
        (lambda s, x, y, t: art.bush(s, x, y), "Bush: stand in it and monsters can't see or catch you."),
    ]),
    ("Monsters", [
        (lambda s, x, y, t: art.monster(s, x, y, MONSTER_RADIUS, MONSTER, t),
         f"They only come out at night: {MONSTERS_FIRST_NIGHT} the first night, more every night. They vanish at dawn."),
        (lambda s, x, y, t: art.monster(s, x, y, MONSTER_RADIUS, MONSTER_CHASING, t),
         "Each one patrols its own zone. If it spots you, it follows you until dawn. A lit torch is seen from further."),
        (lambda s, x, y, t: art.bush(s, x, y), "To lose it: hide in a bush, use a weapon, or run back into the firelight."),
        (lambda s, x, y, t: art.player(s, x, y, PLAYER_RADIUS, PLAYER_COLORS[1], True),
         "Co-op: if you're caught, you're down until your friend walks into you."),
        (lambda s, x, y, t: art.loot_bag(s, x, y),
         f"Solo: {SOLO_LIVES} lives. Caught = back at camp ({int(RESPAWN_GRACE)} s of safety) with {RESPAWN_WOOD}+ logs. "
         "Your keys stay where you fell; you keep everything else."),
    ]),
    ("The merchant and the maps", [
        (lambda s, x, y, t: art.merchant(s, x, y, t), "The merchant is the chest at camp. Stand next to it and press E."),
        (None, f"Mapper {SHOP_PRICES['mapper']} gold: the minimap and the big map (M) remember everything your team has seen."),
        (None, f"Food {SHOP_PRICES['food']} gold (eaten at once).   Log {SHOP_PRICES['log']} gold (for the fire)."),
        (None, "The minimap (top left) always shows where you are and what you see right now."),
    ]),
    ("Tips", [
        (None, "Use the day to stock up on logs and gold, and to scout where the keys are."),
        (None, "Before night falls, feed the fire well: it burns twice as fast in the dark."),
        (None, "Keep a lit torch: it lights your way and can relight the fire. But monsters see it from further."),
        (None, "Spotted? Head for a bush or the fire. Monsters never step into the firelight."),
        (None, "Your best run is saved: check the end screen to see if you beat it!"),
    ]),
]


CONTROLS = PAGES[1]

EASY_PAGES = PAGES[:1] + [
    ("Easy mode", [
        (None, "Camp and the merchant always show on the minimap and the big map, even before you've seen them."),
        (lambda s, x, y, t: art.monster(s, x, y, MONSTER_RADIUS, MONSTER, t), "Monsters show through walls and darkness: you see them coming."),
        (None, "Want more? Switch the Mode button to Hard."),
    ]),
] + PAGES[1:]

HARD_PAGES = [
    ("Hard mode", [
        (lambda s, x, y, t: art.monster(s, x, y, MONSTER_RADIUS, MONSTER_CHASING, t),
         "Same game as Easy, without the help: monsters no longer show through walls. Watch for their eyes in the dark."),
        (lambda s, x, y, t: art.merchant(s, x, y, t), "Camp and the merchant only appear on the maps once someone has seen them."),
        (None, "Hard runs get their own speedrun board, and a little demon next to your time."),
        (None, "New to Embers? The pages after this one explain the whole game."),
    ]),
] + PAGES

DAILY_PAGES = [
    ("The daily maze", [
        (lambda s, x, y, t: art.key(s, x, y, t, False), f"Today's maze is the same for everyone. It's small: find the {DAILY_KEYS} keys, then the exit door."),
        (lambda s, x, y, t: art.exit_door(s, x, y, True, DAILY_KEYS, DAILY_KEYS, t), "It's a pure race: no monsters, no night, no hunger, no fire to feed."),
        (None, "Solo only. The big map (M) remembers everywhere you've been: use it to plan your route."),
        (None, "Each day has its own board. Your best time of the day counts; a new maze comes at midnight."),
    ]),
    CONTROLS,
    ("Tips", [
        (None, "Keys can be picked up any time here: no waiting for night."),
        (None, "Hold Shift the whole way: running costs nothing here."),
        (None, "Lost a race? Press R at the end for the same maze again: you already know the way now."),
    ]),
]

GUIDES = {"easy": EASY_PAGES, "hard": HARD_PAGES, "daily": DAILY_PAGES}  # nightmare has none, on purpose


def how_to_play(screen: pygame.Surface, clock: pygame.time.Clock, mode: str = "easy") -> bool:
    """Show the guide for this mode until the player goes back. Returns False if they closed the window."""
    PAGES = GUIDES[mode]  # noqa: N806
    page = 0
    font, title_font = pygame.font.Font(None, 26), pygame.font.Font(None, 56)
    prev_r = next_r = back_r = pygame.Rect(0, 0, 0, 0)
    while True:
        clock.tick(60)
        for e in display.events():
            if e.type == pygame.QUIT:
                return False
            if e.type == pygame.KEYDOWN:
                if e.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
                    return True
                if e.key in (pygame.K_LEFT, pygame.K_q):
                    page = max(page - 1, 0)
                elif e.key in (pygame.K_RIGHT, pygame.K_d, pygame.K_RETURN, pygame.K_SPACE):
                    if page == len(PAGES) - 1 and e.key in (pygame.K_RETURN, pygame.K_SPACE):
                        return True  # Enter on the last page: done
                    page = min(page + 1, len(PAGES) - 1)
            if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                if back_r.collidepoint(e.pos):
                    return True
                if prev_r.collidepoint(e.pos):
                    page = max(page - 1, 0)
                elif next_r.collidepoint(e.pos):
                    page = min(page + 1, len(PAGES) - 1)

        time = pygame.time.get_ticks() / 1000
        w, h = screen.get_size()
        screen.fill((14, 12, 10))
        title, rows = PAGES[page]
        img = title_font.render(title, True, ACCENT)
        screen.blit(img, img.get_rect(center=(w // 2, 70)))
        y = 150
        for icon, text in rows:
            x = 150 if icon else 90
            lines = _wrap(font, text, w - x - 60)
            if icon:
                icon(screen, 110, y + (len(lines) - 1) * 11, time)  # centred on the text
            for i, line in enumerate(lines):
                screen.blit(font.render(line, True, TEXT), (x, y - 9 + i * 22))
            y += (len(lines) - 1) * 22 + (66 if icon else 48)

        for i in range(len(PAGES)):  # which page we're on
            pos = (w // 2 + (i - (len(PAGES) - 1) / 2) * 22, h - 70)
            pygame.draw.circle(screen, ACCENT if i == page else DIM, pos, 5 if i == page else 4, 0 if i == page else 1)
        prev_r = _link(screen, font, "< Previous", (90, h - 70), page > 0)
        next_r = _link(screen, font, "Next >", (w - 90, h - 70), page < len(PAGES) - 1)
        back_r = _link(screen, font, "Back to the menu  (Esc)", (w // 2, h - 30), True)
        pygame.display.flip()


def _link(screen: pygame.Surface, font: pygame.font.Font, text: str, center: tuple[int, int], on: bool) -> pygame.Rect:
    """A clickable piece of text; greyed out (and not clickable) when off."""
    img = font.render(text, True, ACCENT if on else (60, 55, 50))
    rect = img.get_rect(center=center)
    screen.blit(img, rect)
    return rect.inflate(16, 10) if on else pygame.Rect(0, 0, 0, 0)


def _wrap(font: pygame.font.Font, text: str, width: int) -> list[str]:
    """Split text into lines that fit `width` px."""
    lines = [""]
    for word in text.split(" "):
        candidate = f"{lines[-1]} {word}".strip()
        if font.size(candidate)[0] <= width or not lines[-1]:
            lines[-1] = candidate
        else:
            lines.append(word)
    return lines
