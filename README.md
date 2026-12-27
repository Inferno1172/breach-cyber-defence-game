# BREACH — Multiplayer Cyber Defence Game

BREACH is a real-time multiplayer cyber-defence simulation set in a research lab. Players defend or disrupt critical infrastructure while completing cybersecurity learning challenges, balancing teamwork, strategy and technical knowledge.

**Technologies:** Python, Pygame, asyncio, WebSockets, OpenAI API

**Competition:** BuildingBloCS 2026

**Achievement:** CSIT Track Winner

## Features

- Three infrastructure systems: Data Center (Python fundamentals), Network Core (binary exploitation) and Power Grid (reverse engineering).
- Players select a unique specialty; the server assigns one attacker and the remaining defenders. Difficulty is selected by lobby vote.
- Correct defender answers restore health; attackers earn attack points to spend on in-game blackout, false alert and malware injection abilities.
- An authoritative server manages movement, collisions, health, scoring, cooldowns and match outcomes. Rounds default to 200 seconds.
- Randomised local questions, optional adaptive AI questions, explanations, an in-game cheatsheet and a post-round performance report.

## Getting started

From the repository root, install dependencies:

```bash
cd breach_mvp
python -m pip install -r requirements.txt
```

Start the server in one terminal:

```bash
python server.py
```

Open three additional terminals in `breach_mvp/` and run the following in each to join the same local game:

```bash
python client.py localhost
```

Enter a name, choose a specialty using `1`–`3`, press `Space` when ready, and vote for difficulty with `1`–`3`.

| Control | Action |
| --- | --- |
| WASD / arrow keys | Move |
| E | Interact with a nearby system |
| X, then 1–3 | Choose an attacker ability |
| R | Reset after the round |

For LAN multiplayer, use `python client.py <host-ip>` on each other device, replacing `<host-ip>` with the host computer's local IPv4 address. The server listens on TCP port 8765; allow it on the local network firewall if needed.

### Optional AI challenges

Create `breach_mvp/.env` (excluded by `.gitignore`):

```dotenv
OPENAI_API_KEY=your_api_key
OPENAI_MODEL=gpt-4.1-mini
```

Restart the server to enable adaptive challenges. Without a key or a ready AI question, the game uses local randomly generated questions. Never commit your API key.

## Repository structure

- `breach_mvp/server.py` — authoritative game server and AI integration.
- `breach_mvp/client.py` — Pygame rendering, input and network client.
- `breach_mvp/challenges.py`, `game_rules.py`, `protocol.py`, `config.py` — question bank, gameplay rules, shared protocol and configuration.
- `breach_mvp/assets/` — game sprites.
- `tests/` — challenge and game-rule unit tests.
- [`Breach.pdf`](Breach.pdf) — project document.

Run the unit tests from the repository root:

```bash
python -m unittest discover -s tests
```
