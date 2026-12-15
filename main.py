"""Embers. Start with the menu:  python main.py
Or skip it:  python main.py solo  |  python main.py host [port]  |  python main.py join <address> [port]"""

import math
import sys
from dataclasses import replace

import pygame

from client import display, menu, online, records, render
from client.camera import Camera
from client.automap import AutoMap
from client.input import INTERACT, read_action
from client.predict import Predictor, Smoother
from client.sound import Sounds
from game.actions import PlayerAction
from game.maze import tile_of
from game.config import FPS, MAX_DT, NET_PORT, SCREEN_H, SCREEN_W, SHOP_RANGE
from game.world import MODES, World
from net.client import Connection, parse_address
from net.protocol import apply
from net.server import Server, lan_ip

ZOOM_IN_KEYS = {pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS}
ZOOM_OUT_KEYS = {pygame.K_MINUS, pygame.K_KP_MINUS}
USAGE = "usage: python main.py  |  python main.py solo  |  python main.py host [port]  |  python main.py join <address> [port]\n(add --hard or --nightmare to solo or host, or --daily to solo, for that mode)"


def main() -> None:
    choice = _from_command_line(sys.argv[1:])
    mode = "easy"
    pygame.init()
    sounds = Sounds()
    screen = display.open_window()
    pygame.display.set_caption("Embers")
    clock = pygame.time.Clock()
    message = ""
    while True:
        if choice is None:
            choice = menu.main_menu(screen, clock, message, mode)
            if choice is None:
                break
        how, address, mode = choice
        choice, message = None, ""
        server = None
        try:
            if how == "solo":  # a private one-player server, reachable only from this PC
                server = Server(0, players=1, bind="127.0.0.1", mode=mode)
                server.start()
                host, port, invite = "127.0.0.1", server.port, ""
            elif how == "host":
                port = int(address) if address else NET_PORT
                server = Server(port, mode=mode)  # background threads; we join it like any other player
                server.start()
                host, invite = "127.0.0.1", lan_ip() + (f":{port}" if port != NET_PORT else "")
            else:
                host, port = parse_address(address, NET_PORT)
                invite = ""
            menu.show_message(screen, f"Connecting to {host}:{port}...")
            conn = Connection(host, port)
        except (OSError, ConnectionError, ValueError) as e:
            message = f"Could not start: {e}"
            if server:
                server.stop()
            continue
        quit_game = run(screen, clock, conn, invite, sounds, solo=how == "solo")
        sounds.silence()
        conn.close()
        if server:
            server.stop()
        if quit_game:
            break
    pygame.quit()


def _from_command_line(args: list[str]) -> tuple[str, str, str] | None:
    """("solo", "", mode) / ("host", port or "", mode) / ("join", "address[:port]", mode), or None for the menu."""
    flags = [a for a in args if a.startswith("--")]
    args = [a for a in args if not a.startswith("--")]
    mode = flags[0][2:] if len(flags) == 1 else "easy"
    if not args:
        return None
    if len(flags) > 1 or mode not in MODES or (mode == "daily" and args != ["solo"]):
        sys.exit(USAGE)
    if args == ["solo"]:
        return "solo", "", mode
    if args and args[0] == "host" and len(args) <= 2 and all(a.isdigit() for a in args[1:]):
        return "host", "".join(args[1:]), mode
    if args and args[0] == "join" and len(args) in (2, 3):
        return "join", ":".join(args[1:]), mode
    sys.exit(USAGE)


def run(
    screen: pygame.Surface, clock: pygame.time.Clock, conn: Connection, invite: str, sounds: Sounds, solo: bool
) -> bool:
    """Play until the player leaves. Returns True to quit the program, False to go back to the menu."""
    pygame.display.set_caption("Embers" + (f"  -  hosting on {invite}" if invite else ""))
    world = World(conn.rows, players=conn.players, mode=conn.mode)  # our copy, overwritten by every server snapshot
    world_version = conn.map_version
    cam = Camera(SCREEN_W, SCREEN_H)
    automap = AutoMap(conn.easy)
    predictor, smoother = Predictor(), Smoother()  # hide the network delay
    kind = records.kind(conn.players, conn.mode)
    result: tuple[records.Run, bool] | None = None  # (best run, is it this one?) once the game ends
    pause = menu.Buttons(["Resume", "Full screen", "Leave game", "Quit"])
    shop = menu.Buttons([])
    debug = menu.Buttons(list(menu.DEBUG_BUTTONS), compact=True)
    debug_open = False
    paused = shop_open = map_open = False
    bought = ""  # chosen in the shop last frame, sent with this frame's input

    while True:
        dt = min(clock.tick(FPS) / 1000, MAX_DT)
        events = display.events()
        me = world.players[conn.id]
        near_merchant = world.merchant is not None and math.dist((me.x, me.y), world.merchant) <= SHOP_RANGE
        opened_shop = False
        for event in events:
            if event.type == pygame.QUIT:
                return True
            if event.type != pygame.KEYDOWN:
                if event.type == pygame.MOUSEWHEEL and not (paused or shop_open):
                    cam.zoom_by(event.y)
                continue
            if event.key == pygame.K_F1 and not paused:
                debug_open, shop_open, map_open = not debug_open, False, False
                continue
            if event.key == pygame.K_ESCAPE:
                if shop_open or map_open or debug_open:  # Esc closes what's open before it pauses
                    shop_open = map_open = debug_open = False
                    continue
                paused = not paused
                pause.selected = 0
                if solo:
                    conn.send_pause(paused)
            if paused or debug_open:
                continue
            if event.key in INTERACT and (shop_open or near_merchant):
                shop_open, opened_shop = not shop_open, True
                shop.selected = 0
            elif shop_open:
                continue
            elif event.key == pygame.K_n:
                sounds.toggle_mute()
            elif event.key == pygame.K_m:
                map_open = not map_open
            elif event.key == pygame.K_r and (world.game_over or world.won):
                conn.send_restart()
            elif event.key in ZOOM_IN_KEYS:
                cam.zoom_by(1)
            elif event.key in ZOOM_OUT_KEYS:
                cam.zoom_by(-1)
        shop_open = shop_open and near_merchant and not me.downed  # walked off or knocked down: stall closes

        # Online, pausing only stops your character: the game itself can't pause for your friend
        if paused or shop_open or debug_open:
            action = PlayerAction(buy=bought)
        else:
            action = read_action(events)
            if opened_shop:  # that E was for the merchant, not the fire
                action = replace(action, interact=False)

        if conn.map_version != world_version:  # restarted: the server made a new maze
            world_version = conn.map_version
            world = World(conn.rows, players=conn.players, mode=conn.mode)
            automap = AutoMap(conn.easy)
            predictor, smoother = Predictor(), Smoother()
            sounds.reset()
            result = None
        snap = conn.latest
        playing = bool(snap) and snap["map_version"] == world_version and not snap["waiting"] and conn.alive
        if snap and snap["map_version"] == world_version:
            apply(world, snap)
            predictor.reconcile(world, conn.id, snap.get("acks", [0] * conn.players)[conn.id])
            smoother.update(world, conn.id, dt)
            sounds.update(world, conn.id)
        # Move ourselves now (the server agrees a moment later); while the game waits, nobody moves
        for step, seq in predictor.frame(world, conn.id, action if playing else PlayerAction(), dt):
            conn.send_input(step, seq)
        bought = ""
        automap.update(world, conn.id)
        if (world.game_over or world.won) and result is None:  # just ended: record it once
            result = records.submit(records.Run.of(world), kind)
            if world.won and not world.cheated:
                time = round(world.stats.time, 1)
                name = menu.ask_text(
                    screen, clock, f"You escaped in {int(time) // 60}:{int(time) % 60:02d}!  Your name for the speedrun board:",
                    "Enter to save, Esc to skip", menu.NAME_CHARS, 16,
                )
                if name and name.strip():
                    board = records.board_of(conn.players, conn.mode)
                    records.add_time(board, name.strip(), time, conn.mode)
                    online.post(board, name.strip(), time, conn.mode)

        status = None
        if not conn.alive:
            status = ("Disconnected", "The other side closed the game. Esc for the menu.")
        elif snap is None:
            status = ("Connecting...", "")
        elif snap["waiting"]:
            status = ("Waiting for your friend...", f"They choose Join game and type:  {invite}" if invite else "")
        cam.update(world, dt, conn.id)
        render.draw(screen, world, cam, pygame.time.get_ticks() / 1000, conn.id, status, automap)
        if result and not status:
            render.draw_end(screen, world, *result, kind)
        if map_open:
            automap.draw(screen, world, render.hud_font())
        if debug_open:
            me = world.players[conn.id]
            info = [
                f"FPS {clock.get_fps():.0f}   tile {tile_of(me.x, me.y)}   monsters {len(world.monsters)}"
                f"   chasing {sum(m.chasing for m in world.monsters)}",
                f"God mode {'ON' if me.god else 'off'}   fire {world.fire.fuel:.0f}/{world.fire.max_fuel:.0f}"
                f"   night {world.clock.night_index}   {world.clock.time_left:.0f}s left",
            ]
            cmd = menu.debug_menu(screen, debug, events, info, conn.debug)
            if cmd == "close":
                debug_open = False
            elif cmd == "reveal":
                automap.seen |= {(x, y) for y in range(world.maze.h) for x in range(world.maze.w)}
                world.cheated = True
            elif cmd:
                conn.send_debug(cmd)
                world.cheated = True  # our copy: the server's world isn't sent back whole
        if shop_open:
            me = world.players[conn.id]
            choice = menu.shop_menu(screen, shop, events, me.gold, any(p.mapper for p in world.players))
            if choice == "close":
                shop_open = False
            elif choice:
                bought = choice
        if paused:
            note = "" if solo else "The game keeps running for your friend"
            choice = menu.pause_menu(screen, pause, events, note)
            if choice == "Resume":
                paused = False
                if solo:
                    conn.send_pause(False)
            elif choice == "Full screen":
                display.toggle_fullscreen()
            elif choice == "Leave game":
                pygame.display.set_caption("Embers")
                return False
            elif choice == "Quit":
                return True
        pygame.display.flip()


if __name__ == "__main__":
    main()
