# Embers

A top-down survival game, solo or 2-player online co-op: keep the campfire alive in a labyrinth,
collect 3 key pieces at night, and escape. In co-op each player plays on their own PC.

## Install (on both PCs)

```sh
python -m venv .venv            # or: uv venv .venv
.venv/bin/pip install -r requirements.txt
```

## Play

Run `./embers.sh` (or `.venv/bin/python main.py`).

**Solo:** choose **Play solo**. Nobody can revive you, so being caught is game over. Esc really pauses.

**Co-op**, on both PCs:

1. **You:** choose **Host game**. The screen (and window title) shows your address, e.g. `192.168.1.20`.
2. **Your friend:** choose **Join game**, type that address and press Enter.

The game waits until both players are in, and pauses if one leaves (they can rejoin).
**Esc** opens the pause menu (Resume / Leave game / Quit). It doesn't pause the game for your friend.

Shortcuts that skip the menu: `main.py solo`, `main.py host [port]` and `main.py join <address> [port]`. Add `--hard` to `solo` or `host` for hard mode.
Default port is 5555 (type `192.168.1.20:6000` to join another one).
A server without a player: `.venv/bin/python -m net.server [port]`.

- **Same network (Wi-Fi/LAN):** works as is. If your friend can't connect, allow Python
  (or TCP port 5555) through your firewall.
- **Over the internet:** your friend can't reach `192.168...` directly. Either forward TCP port 5555
  on your router to your PC and give them your public IP, or both install a virtual LAN tool such as
  Tailscale or ZeroTier and use the address it gives you.

Checks (no window): `.venv/bin/python -m tests.test_world`, `.venv/bin/python -m tests.test_net`
and `.venv/bin/python -m tests.test_multiplayer` (real servers with honest, broken and hostile clients; about 30 s).

## Online leaderboard (optional)

Without it, speedrun times are saved on each PC only. To share them between friends, once:

1. Make a free project at supabase.com.
2. In its **SQL Editor**, run:

   ```sql
   create table runs (
     id bigint generated always as identity primary key,
     board text not null check (char_length(board) <= 20),
     name text not null check (char_length(name) between 1 and 16),
     time real not null check (time > 5 and time < 36000),
     mode text not null check (mode in ('easy', 'hard', 'nightmare', 'daily')),
     created_at timestamptz not null default now()
   );
   alter table runs enable row level security;
   create policy "anyone can read" on runs for select to anon using (true);
   create policy "anyone can add" on runs for insert to anon with check (true);
   ```

   (Nobody can change or delete a time; you can, from the Supabase dashboard.)
3. In **Project Settings > API**, copy the project URL and the publishable (anon) key into
   `SUPABASE_URL` and `SUPABASE_KEY` at the top of `client/online.py`, and give your friends that file.

The menu then says "online" above the boards. Runs where a debug command was used are never posted.

## Controls

| | Keys |
|---|---|
| Move | Z Q S D or arrows |
| Interact (fire / torch / merchant) | E or Right Ctrl |
| Run | Shift |
| Use weapon | Left click, A or Enter |
| Drop 5 gold (for your friend) | G |
| Big map (needs a mapper) | M |
| Mute / unmute sound | N |
| Debug menu (host only) | F1 |
| Full screen on/off | F11 |
| Zoom | Mouse wheel or + / - |
| Restart after game over | R |
| Pause menu | Esc |

## How to play

The same guide is in the game: **How to play** on the main menu.

Every game is a **new random maze** (61 x 41 tiles): items, keys and the exit door are placed anew.
The **exit door is hidden** in a far dead end; you have to find it.

Collect the **3 key pieces** (golden keys) and get **both players** to the exit door.
Walk over a key to take it. Keys can only be picked up at night (they turn from silver to gold).

Days last 90 s. The first night lasts 60 s, each night after is 15 s longer, up to 90 s.

You only see what is in your line of sight: about 7 tiles around you, and walls block your view, day and night.

- **Fire:** walk over logs to pick them up (max 3). Press interact next to the fire to feed it and light your torch.
  If the fire dies, bring a lit torch back and press interact to relight it.
- **Torch:** once lit, it stays lit for the rest of the game (running only makes it flicker). Monsters spot a lit
  torch from further away. In solo, being caught puts it out.
- **Bushes:** stand in one and monsters can't see or catch you, even with your torch lit.
- **Food:** apples. Walking over one eats it. If your food hits 0, you move slower.
- **Weapons** never kill, and you carry one at a time (you can't pick up another until yours is empty).
  Each gives 3 uses and hits every monster within reach. They never come back.
  - **Stun** (grey club): freezes monsters for 4 s.
  - **Push** (blue shield): shoves monsters 4 tiles back along the corridors, away from you.
- **Fire sources** (glowing braziers): walking over one lights your torch and gives you an ember.
  Bring it to the fire and press interact to raise the fire's maximum again. The ember also relights a dead fire.
- **Moving walls** (grooved floor tiles; reddish bricks when shut): at night they shift every 20 s, but they never cut the camp off
  from a player, a key or the exit. At dawn they all open.

**Gold** (coin piles, 30 in the maze, they come back after 3 minutes): walk over it to collect 5.
Press G to drop 5 at your feet for your friend: they can pick it up at once, you only after a moment.

**The merchant** (the chest by the campfire): stand next to it and press E to trade.
- **Mapper (40):** the minimap and the big map (M) keep everything you and your friend have seen so far,
  with the items, keys, the door and both players. One mapper serves the whole team, and it remembers what you saw before buying it.
- **Food (8):** eaten on the spot. **Log (6):** goes in your arms, for the fire.

**Minimap** (top left): where you are in the maze and what you can see right now. Without a mapper it forgets
a place as soon as you look away. With one, what you've seen stays on it (dimmer than what you see now).
When you walk under the minimap or the info panel, they fade so you can see your character.

**Easy / Hard mode** (main menu button, or `--hard` after `solo` / `host`): in easy mode the camp and the
merchant always show on the minimap and the big map. In hard mode they only show once you've seen them.
Easy mode also shows monsters through walls. In hard mode you only see them in your line of sight
(their red eyes glow in the dark). When you join a friend, their mode applies.

**Monsters** (red eyes) only come out at night: 3 on the first night, one more each night after.
Each patrols its own zone of the maze. If one spots you (5 tiles, 8 if your torch is lit, never through
walls) it follows you until dawn. Hide in a bush to make it lose you, or use a weapon.
They won't step into the campfire's light. If the fire goes out, they'll walk right into camp, but still only
the ones that spot you come for you.
At dawn they vanish. A monster's touch downs you: your partner revives you by walking into you.
If everyone is down, it's game over.

**Debug menu (F1):** cheats for testing: god mode, +100 gold, fill the fire, skip to night or day, all keys,
a weapon, the mapper, heal, teleport to the exit or camp, clear monsters, reveal the map. It also shows the FPS,
your tile and the monster count. The server only accepts it from the PC hosting the game, so in co-op your
friend can't use it. (Reveal the map fills the map's memory: you still need a mapper to see it.)

**End screen:** when the game ends you see the time played, nights survived, keys found, gold collected and
how many times you were caught, with your best run for this kind of game (solo or co-op, easy or hard).
Best runs are saved in `~/.embers/best.json`: escaping beats everything, then the fastest escape,
otherwise the most nights survived. Delete that file to reset them.

**Speedrun board:** after an escape you type a name (Esc skips) and the time goes on the solo or co-op board shown on
the right of the main menu (top 3 each). Saved in `~/.embers/speedrun.json`; solo starts with Noe 7:44 and seritan 18:20.

**Solo lives:** alone, nobody can revive you, so you get 3 lives. When a monster catches you, you wake up at camp
(blinking: monsters can't touch you for 3 s) with at least 2 logs, and you keep everything you carried, lit torch
included. Only the keys you'd found are lost: they stay where you fell (they glow, and the minimap marks them with
a white ring). Walk over them to take them back, day or night. Losing the third life is game over.


## Layout

- `game/` is the pure game logic, with no pygame. `game/mapgen.py` builds the random mazes. `World.update(dt, actions)` is the only thing that changes state.
- `net/` is the server (owns the only real `World`) and client: JSON lines over TCP.
- `client/` handles input, camera and drawing with pygame. `client/art.py` holds all the shape drawing. `client/automap.py` is the mapper's map. Each PC works out what both players have seen from the snapshots it already gets, so the server doesn't send it.
- `client/predict.py` hides network lag: your character moves the instant you press a key (the client runs the
  same movement code as the server, one 1/60 s step per input, and quietly corrects itself to what the server
  says), and your friend and the monsters glide between updates instead of jumping.
- `client/tutorial.py` is the How to play guide from the main menu. `client/sound.py` makes every sound effect in code at start-up (no audio files) and plays them when it sees the world change.
- `game/config.py` holds every balancing value.
