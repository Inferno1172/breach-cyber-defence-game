# BREACH Multiplayer MVP

A deliberately small networking proof-of-concept. Multiple Pygame clients connect
to one authoritative WebSocket server, see each other move, and share terminal,
timer, and breach-meter state.

## Setup

Python 3.10 or newer is recommended.

```powershell
cd breach_mvp
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

## Local multiplayer test

Run each command in a separate terminal:

```powershell
# Terminal 1
python server.py

# Terminal 2
python client.py localhost

# Terminal 3
python client.py localhost
```

Enter a name, press Enter, choose a role with `1`, `2`, or `3`, then press
`Space` in the lobby when ready. The server starts the game when at least two
players are connected and every connected player is ready.

Use WASD or the arrow keys to move. Stand near a terminal and press `E`; type an
answer and press Enter to submit it.

The useful smoke test is:

1. Move client one and confirm client two sees it move.
2. Complete a terminal on either client and confirm it turns green on both.
3. Confirm a matching role receives `ROLE BONUS`, an immediate hint, and only a
   5-point breach penalty for a wrong answer.
4. Confirm a non-matching role receives no hint and a 10-point penalty.
5. Put two different players on the two pressure pads at the same time.
6. Complete all three normal terminals and confirm the Core Server unlocks.
7. Enter `SHUTDOWN` at the Core Server and confirm both clients win.
8. Close one client and confirm its player disappears from the other.

## LAN test

Allow TCP port `8765` through the host laptop's firewall, find that laptop's LAN
IP address, and run this on another computer:

```powershell
python client.py 192.168.1.25
```

The server listens on `0.0.0.0:8765`; clients default to
`ws://localhost:8765`.

## MVP protocol

Clients send actions only: `join`, `select_role`, `ready`, `move`, `interact`,
`submit_answer`, and `reset_game`.

The server owns the lobby, player positions, pressure-pad occupancy, unlock
conditions, and all shared task/game state. It validates movement bounds,
terminal distance, answers, role penalties, completed-task status, and the
final win condition, then broadcasts a `state_update` 20 times per second.
Direct events include `welcome`, `task_opened`, `task_result`, `error`, and
`game_over`.

This project intentionally has no accounts, database, matchmaking, external
assets, combat, or broader hackathon game systems.
