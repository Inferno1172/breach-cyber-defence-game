# BREACH: Insider Threat MVP

A small real-time multiplayer cybersecurity social deduction prototype built
with Pygame, `asyncio`, and WebSockets.

The server remains authoritative: clients only send movement and action
requests. The server validates tasks, kills, revives, sabotage, flag
submissions, collisions, cooldowns, and win/loss state.

## Setup

```powershell
cd breach_mvp
python -m pip install -r requirements.txt
```

## Local 3-Player Test

Run each command in a separate terminal:

```powershell
python server.py
python client.py localhost
python client.py localhost
python client.py localhost
```

Flow:

1. Enter a name.
2. Choose a cybersecurity specialty with `1`, `2`, or `3`.
3. Press `Space` in the lobby when ready.
4. Vote for difficulty with `1` Easy, `2` Medium, or `3` Hard.
5. The server shows vote results, randomly resolves ties, assigns 1 impostor,
   and starts the round.

## Controls

- Move: `WASD` or arrow keys
- Interact with task / recovery task / Exit Gate: `E`
- Actions help: `Tab` or click the Actions button above Manual
- Manual: `F1` or click the bottom-right Manual button
- Impostor kill: `K` when a crewmate is close enough
- Impostor sabotage menu: `X`, then choose an unfinished task with `1-9`
- Revive nearby ghost with beacon: `V`
- Ghost hint near active task: `H`
- Reset after game over: `R`

## Vertical Slice Features

- Player-chosen specialties: Python Engineer, Cryptographer, Network Analyst
- Server-assigned social roles: Crewmate or Impostor
- Killed crewmates become Ghosts
- Ghosts can still attempt tasks, but ghost completions do not recover
  fragments or increase global progress
- Modular MCQ task challenges with categories, difficulty, options, answers,
  explanations, hints, and flag fragments
- Task failures disable that task for 30 seconds
- Completed standard tasks recover flag fragments
- Final flag is submitted at the Core Server / Exit Gate
- Wrong flag submissions add 5 breach
- Impostor can kill living crewmates with a cooldown
- Impostor can sabotage unfinished tasks by raising their difficulty
- Sabotage temporarily disables the in-game manual
- Recovery tasks spawn revive beacons
- Crewmate revive returns a ghost as a living crewmate
- Impostor revive returns a ghost as a ghost crewmate
- In-game handbook is generated from challenge metadata

## LAN Test

Start the server on the host laptop, allow TCP port `8765` through the firewall,
then connect from another computer on the same network:

```powershell
python client.py 192.168.1.25
```

Replace `192.168.1.25` with the host laptop's IPv4 address.
