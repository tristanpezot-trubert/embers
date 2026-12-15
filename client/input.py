import pygame

from game.actions import PlayerAction

# Either hand works: ZQSD (AZERTY keys, as keycodes follow the layout) or the arrows.
UP, DOWN, LEFT, RIGHT = (pygame.K_z, pygame.K_UP), (pygame.K_s, pygame.K_DOWN), (pygame.K_q, pygame.K_LEFT), (pygame.K_d, pygame.K_RIGHT)
INTERACT = (pygame.K_e, pygame.K_RCTRL)
RUN = (pygame.K_LSHIFT, pygame.K_RSHIFT)
USE = (pygame.K_a, pygame.K_RETURN)
DROP = (pygame.K_g,)


def read_action(events: list[pygame.event.Event]) -> PlayerAction:
    keys = pygame.key.get_pressed()
    pressed = {e.key for e in events if e.type == pygame.KEYDOWN}
    held = lambda group: any(keys[k] for k in group)
    return PlayerAction(
        dx=held(RIGHT) - held(LEFT), dy=held(DOWN) - held(UP), run=held(RUN),
        interact=any(k in pressed for k in INTERACT),
        use=any(k in pressed for k in USE) or any(e.type == pygame.MOUSEBUTTONDOWN and e.button == 1 for e in events),
        drop=any(k in pressed for k in DROP),
    )
