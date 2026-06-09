# BREACH: Cyber Lab Defense MVP

A small real-time multiplayer Cyber Defense Lab Simulator built with Pygame,
`asyncio`, and WebSockets.

The server remains authoritative: clients only send movement and action
requests. The server validates repairs, attacks, ability effects, system
health, collisions, cooldowns, and win/loss state.

The facility is a cybersecurity research lab. Defenders repair systems,
recover infrastructure, and restore the lab to 100%. The attacker disrupts
systems, launches cyber attacks, and tries to reduce system integrity to 0%.

The three infrastructure systems are:

- Data Center: Python Basics
- Network Core: Pwn / binary exploitation
- Power Grid: Reverse Engineering

Each system has server-owned health from 0-100. Defender challenge successes
increase system health by 10 by default. Attacker challenge successes award
Attack Points, which are spent on abilities that disrupt or damage systems.
Defenders receive defense/repair questions for the selected system; attackers
receive attack/offense questions for that same system.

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

Optional adaptive AI questions:

```powershell
notepad .env
python server.py
```

Create `breach_mvp/.env` if it does not exist, then put your real key in
`OPENAI_API_KEY`. If no API key is set, the server uses local randomized
questions instead.

Flow:

1. Enter a name.
2. Choose a cybersecurity specialty with `1`, `2`, or `3`.
3. Press `Space` in the lobby when ready.
4. Vote for difficulty with `1` Easy, `2` Medium, or `3` Hard.
5. The server shows vote results, randomly resolves ties, assigns 1 attacker,
   and starts the round.

## Controls

- Move: `WASD` or arrow keys
- Repair or attack nearby system: `E`
- Manual: `F1` or click the bottom-right Manual button
- Attacker abilities: `X`, then spend Attack Points with `1-3`
- Reset after game over: `R`

## Vertical Slice Features

- Player-chosen specialties: Python Engineer, Cryptographer, Network Analyst.
  Each specialty can be selected by only one player per lobby.
- Server-assigned social roles: Defender or Attacker
- Modular MCQ repair challenges with categories, difficulty, options, answers,
  explanations, hints, and learning notes
- Questions are generated fresh per opened task. With `OPENAI_API_KEY`, the
  server asks the model for adaptive questions based on recent misses; without
  a key, it uses local randomized variants.
- Question domains match the hackathon brief:
  - Data Center: Python Basics for secure automation and Python attack mistakes
  - Network Core: Pwn / binary exploitation for service hardening and exploit tooling
  - Power Grid: Reverse Engineering for firmware/control-flow repair and bypass tracing
- After each challenge, players see the correct answer, explanation, and
  real-world cybersecurity relevance
- Repair and attack cooldowns are tracked separately, so the other side can
  immediately contest the same system
- Defenders win when Data Center, Network Core, and Power Grid all reach 100%
- Attackers win when Data Center, Network Core, and Power Grid all reach 0%
- Attacker challenges award Attack Points instead of direct damage
- Attacker can spend Attack Points on BLACKOUT, FALSE_ALERT, and
  MALWARE_INJECTION
- Specialties add +5 on matching challenges:
  - Python Engineer: programming repair or attack bonus
  - Cryptographer: pwn repair or attack bonus
  - Network Analyst: reverse-engineering repair or attack bonus
- In-game manual explains the current lab status, core loop, and attacker
  abilities

Compatibility note: the internal JSON protocol still uses legacy values such
as `crewmate`, `impostor`, `crewmate_win`, and `impostor_win`. These wire values
are intentionally unchanged for networking compatibility.

## Attacker Abilities

- BLACKOUT costs 1 Attack Point and darkens one defender screen for 5 seconds.
- FALSE_ALERT costs 2 Attack Points and forces a healthy system into critical health.
- MALWARE_INJECTION costs 3 Attack Points and reduces a chosen system by 15 health.

The server owns Attack Point balances, ability cooldowns, target selection,
system health changes, and active effects. Clients only render the effects the
server sends.

Matching attacker challenge bonuses are banked as extra malware damage and are
spent on the next MALWARE_INJECTION.

## LAN Test

Start the server on the host laptop, allow TCP port `8765` through the firewall,
then connect from another computer on the same network:

```powershell
python client.py 192.168.1.25
```

Replace `192.168.1.25` with the host laptop's IPv4 address.
