"""The window. The game always draws at SCREEN_W x SCREEN_H; pygame's SCALED mode stretches that to
the window or the whole monitor (keeping its shape), so layouts and mouse clicks never change."""

import pygame

from game.config import SCREEN_H, SCREEN_W

FULLSCREEN_KEYS = {pygame.K_F11}


def open_window() -> pygame.Surface:
    return pygame.display.set_mode((SCREEN_W, SCREEN_H), pygame.SCALED)


def events() -> list[pygame.event.Event]:
    """pygame.event.get(), with F11 (full screen on/off) handled here for every screen of the game."""
    got = pygame.event.get()
    if any(e.type == pygame.KEYDOWN and e.key in FULLSCREEN_KEYS for e in got):
        toggle_fullscreen()
    return got


def toggle_fullscreen() -> None:
    try:
        pygame.display.toggle_fullscreen()
    except pygame.error:
        pass  # no screen that can do it (e.g. some remote desktops): stay windowed
