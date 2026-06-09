Design and develop a game that introduces players to concepts such as Python Basics, Reverse Engineering, Pwn (binary exploitation) or other cyber security domains. Teams are encouraged to balance creativity, gameplay experience, and technical design while building a platform that can be easily expanded with future challenges and stages.

1. choose easy, medium hard
2. select specialisation (python engineer, cryptogropher, reverse engineer,…… etc)
3. scenario introduction + basic tutorial to teach concepts they gna learn/do in tasks (30s)
4. players will go around the map and fix tasks under time pressure

> **Pygame client + Python WebSocket server + shared cyber task state**
> 

Each player runs the Pygame game. A separate server keeps track of player positions, roles, timer, completed tasks, breach meter, and game state.

---

# Refined Multiplayer Concept

## **BREACH: Cyber Response Online**

Players connect to the same cyber-incident simulation as different specialists.

Each player chooses a role:

- Python Engineer
- Cryptographer
- Reverse Engineer
- Network Analyst
- Pwn Specialist

They spawn inside the same map and must coordinate in real time to solve cybersecurity tasks before the breach timer reaches zero.

The game becomes:

> **Among Us-style movement + CTF-style cybersecurity tasks + co-op incident response.**
> 

That is much stronger.

---

# Multiplayer Architecture

## 1. Pygame Client

Each player’s computer runs:

```
Pygame Game Client
```

The client handles:

- drawing the map
- drawing players
- keyboard input
- task UI
- role selection screen
- sending actions to server
- receiving updates from server

The client should **not** be trusted with important game logic.

---

## 2. WebSocket Server

The server handles:

```
Authoritative Game State
```

It stores:

- connected players
- player positions
- selected roles
- timer
- tasks
- task completion status
- breach meter
- win/loss condition

The server broadcasts updates to all players.

---

# Simple System Diagram

```
Player 1 Pygame Client  ─┐
Player 2 Pygame Client  ─┼── WebSocket Server ── Game State
Player 3 Pygame Client  ─┘
```

Example:

1. Player presses `W`
2. Client sends `"move_up"` to server
3. Server updates player position
4. Server broadcasts all player positions
5. Every client redraws the updated map

---

# Tech Stack

Use:

```bash
pip install pygame websockets
```

Optional later:

```bash
pip install asyncio
```

But `asyncio` is already built into Python.

Recommended structure:

```
breach/
│
├── server.py
├── client.py
├── config.py
├── challenges.py
├── assets/
│   ├── player.png
│   ├── map.png
│   └── terminal.png
```

---

# What the Server Should Control

The server should control these things:

```python
players = {
    "player_id": {
        "x": 100,
        "y": 200,
        "role": "Python Engineer",
        "name": "Moiz",
        "ready": True
    }
}
```

```python
tasks = {
    "terminal_1": {
        "domain": "Python",
        "completed": False,
        "assigned_role": "Python Engineer"
    }
}
```

```python
game_state = {
    "timer": 300,
    "breach_meter": 0,
    "status": "playing"
}
```

---

# WebSocket Message Types

Keep your networking clean by using message types.

## Client → Server

```json
{
  "type": "join",
  "name": "Moiz"
}
```

```json
{
  "type": "select_role",
  "role": "Cryptographer"
}
```

```json
{
  "type": "move",
  "dx": 0,
  "dy": -5
}
```

```json
{
  "type": "interact",
  "terminal_id": "terminal_1"
}
```

```json
{
  "type": "submit_answer",
  "terminal_id": "terminal_1",
  "answer": "=="
}
```

---

## Server → Client

```json
{
  "type": "state_update",
  "players": {},
  "tasks": {},
  "timer": 285,
  "breach_meter": 20
}
```

```json
{
  "type": "task_result",
  "correct": true,
  "terminal_id": "terminal_1"
}
```

```json
{
  "type": "game_over",
  "result": "win"
}
```

---

# Refined Game Flow

## 1. Host Server

One laptop runs:

```bash
python server.py
```

Other players connect using the host IP.

Example:

```
ws://192.168.1.25:8765
```

---

## 2. Players Join Lobby

Each player enters:

- name
- role
- ready status

Lobby screen shows:

```
Moiz        Python Engineer       Ready
Kendrick    Cryptographer         Ready
Rudy        Network Analyst       Not Ready
```

Game starts when everyone is ready.

---

## 3. Mission Briefing

Short 20–30 second intro:

> “A simulated company network is under attack. Your team must restore critical systems before the breach spreads. Each specialist has unique skills. Split up, communicate, and solve the cyber tasks before time runs out.”
> 

---

## 4. Main Game

Players move around the map and interact with terminals.

Example terminals:

| Terminal | Domain | Role |
| --- | --- | --- |
| Dev Console | Python basics | Python Engineer |
| Crypto Vault | Cryptography | Cryptographer |
| Malware Lab | Reverse Engineering | Reverse Engineer |
| Firewall Panel | Network logs | Network Analyst |
| Core Server | Final mixed task | Everyone |

---

# How to Make Multiplayer Actually Matter

Do not just show multiple players walking around.

Add **team mechanics**.

## 1. Role-Locked Terminals

Some tasks are easier or only solvable by certain roles.

Example:

```
Crypto terminal requires Cryptographer.
Python terminal requires Python Engineer.
```

This forces teamwork.

---

## 2. Simultaneous Unlocks

Two players must stand near different panels at the same time.

Example:

```
Firewall override requires 2 players at Panel A and Panel B.
```

This is easy to code and feels very multiplayer.

---

## 3. Shared Global Timer

All players are under the same countdown.

This creates pressure.

---

## 4. Shared Breach Meter

Wrong answers increase breach.

Correct answers reduce breach.

Example:

```
Correct answer: -15 breach
Wrong answer: +10 breach
```

---

## 5. Final Team Challenge

The final server only unlocks after enough tasks are completed.

The final task combines multiple roles.

Example:

```
Python Engineer fixes code.
Cryptographer decodes key.
Network Analyst identifies attacker IP.
Reverse Engineer finds passcode logic.
```

Then they submit the final shutdown code together.

---

# MVP Multiplayer Scope

For a hackathon, build this first:

## Must Build

- WebSocket server
- Pygame client connects to server
- 2–4 players visible on same map
- role selection
- synchronized player movement
- task terminals
- answer submission
- shared timer
- shared task completion
- win/lose screen

## Do Not Build Yet

- online matchmaking
- accounts/login
- chat system
- huge map
- complex collision
- real binary exploitation
- database
- public cloud deployment

For judging, LAN multiplayer is enough.

---

# Recommended Implementation Plan

## Phase 1: Basic Networking

Goal:

> Multiple Pygame clients can connect and see each other move.
> 

Build:

- `server.py`
- `client.py`
- player IDs
- position updates
- state broadcast

---

## Phase 2: Lobby + Roles

Goal:

> Players can choose roles before game starts.
> 

Build:

- lobby screen
- role selection
- ready button
- start game when all ready

---

## Phase 3: Map + Terminals

Goal:

> Players can walk to terminals and interact.
> 

Build:

- simple top-down map
- terminal rectangles
- collision/interact detection
- task popup

---

## Phase 4: Cyber Challenges

Goal:

> Players solve tasks and update shared game state.
> 

Build challenge data like:

```python
CHALLENGES = {
    "terminal_python_1": {
        "title": "Broken Login",
        "role": "Python Engineer",
        "question": "Which operator checks equality in Python?",
        "answer": "==",
        "hint": "Assignment uses one equals."
    },
    "terminal_crypto_1": {
        "title": "Firewall Cipher",
        "role": "Cryptographer",
        "question": "Decode Caesar shift -3: KHOOR",
        "answer": "HELLO",
        "hint": "Move each letter 3 steps back."
    }
}
```

---

## Phase 5: Polish

Add:

- breach meter
- sound effects
- task completion animations
- mission briefing
- results screen
- role icons
- small minimap maybe

---

# Best Pitch for Judges

Use this:

> **BREACH** is a real-time multiplayer cybersecurity training game built with Pygame and WebSockets. Players connect to a shared incident-response simulation and choose specialist roles such as Python Engineer, Cryptographer, Reverse Engineer, or Network Analyst. Together, they move through a compromised network facility, solve role-based cybersecurity challenges, and coordinate under time pressure to stop the breach. The game uses a modular challenge system, allowing future Python, reverse engineering, pwn, cryptography, and network security stages to be added easily.
> 

---

# Why This Is Strong

This directly hits the hackathon statement:

## Introduces cyber concepts

Yes:

- Python basics
- crypto
- reverse engineering
- pwn concepts
- network logs

## Creativity

Yes:

- multiplayer cyber incident response
- role-based co-op
- map-based task solving

## Gameplay experience

Yes:

- timer
- pressure
- teamwork
- roles
- win/loss states

## Technical design

Yes:

- Pygame client
- WebSocket server
- authoritative game state
- modular challenge engine

## Expandability

Yes:

- add new tasks by adding challenge objects
- add new roles
- add new maps
- add new stages

---

# One Important Warning

Do **not** make every movement go through the server at super high speed like a professional shooter.

For your game, simple networking is enough:

- Client sends movement input maybe 10–20 times per second
- Server updates positions
- Server broadcasts state 10–20 times per second

This is fine for a top-down co-op game.

---

# Final Refined Version

Your game should be:

## **BREACH: Cyber Response Online**

A multiplayer Pygame cyber-defence game where 2–4 players connect through a WebSocket server, choose cybersecurity roles, and work together to stop a simulated breach. Players move around a shared map, interact with terminals, and solve role-based cybersecurity challenges under time pressure. Each completed task repairs part of the network, while wrong answers increase the breach meter. The game is designed as an expandable challenge engine, so new domains like Python, cryptography, reverse engineering, pwn, and network forensics can be added as future stages.