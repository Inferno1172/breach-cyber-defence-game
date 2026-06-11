# BREACH Agent Guide

## Purpose
This file is active project memory for `breach_mvp`.
Every coding prompt must treat this document as current context.
Every meaningful project change must update this file in the same turn.
Keep this file strictly between 250 and 300 lines.
Prefer replacing stale guidance over appending.
Do not store secrets, local-only credentials, or personal notes here.

## Current Project Shape
BREACH is a real-time multiplayer Cyber Defense Lab Simulator MVP.
It is no longer presented as a social deduction game.
The client is a Pygame UI and input loop.
The server is authoritative and runs on asyncio WebSockets.
The server validates movement, tasks, system health, abilities, cooldowns, and game end.
Clients send requests and render public state.
The default server port is `8765`.
The local test target is three players.
The main files are `client.py`, `server.py`, `config.py`, `challenges.py`, `game_rules.py`, and `protocol.py`.
`README.md` is the public setup and controls reference.

## Game Design Pillars
Clarity beats mystery in core mechanics.
Tension comes from constraints, not confusing rules.
Players should see why a choice worked or failed.
Every action should have a readable cost, risk, or cooldown.
Cybersecurity flavor should support play, not bury it.
The hackathon demo loop should be fast to explain.
Defender progress should feel cooperative and visible.
Attacker pressure should come from E challenges and X abilities.

## Core Loop
Players enter a name and choose a cybersecurity specialty.
Players ready up in the lobby.
The group votes for easy, medium, or hard difficulty.
The server randomly resolves tied difficulty votes.
The server assigns one attacker when the round starts.
Defenders press E at systems to solve challenges and restore health.
Attackers press E at systems to solve challenges and earn Attack Points.
Attackers press X to spend Attack Points on abilities.
Rounds use a 200-second timer; at time 0, the server compares final lab health against the starting baseline.
Defenders win if the lab net recovered or held; attackers win if it has net damage.
The demo client intentionally exposes only the simple E and X action loop.
Do not add extra combat or social-deduction actions to the demo surface.
Pressure pads and the Core Server were removed as unused visual clutter.
Nearby E interactables should be indicated with a yellow outline instead of floating prompt text.
After pressing E, the client should show a loading overlay while waiting for AI or local challenge generation.
If no cached AI question is ready, the server should return an instant local challenge and prepare an OpenAI challenge in the background.
Data Center questions focus on Python Basics.
Network Core questions rotate through netcat, recvuntil, p64/packing, overflows, bounds checks, canaries, NX/DEP, ASLR, ROP, format strings, and safe input handling.
Power Grid questions focus on Reverse Engineering.
Each system should have both Defender repair/defense questions and Attacker offense questions.

## Roles And States
Specialties are player-chosen: Python Engineer, Cryptographer, Network Analyst.
Each specialty is unique in the lobby; the server rejects duplicate specialty selection.
Python Engineer maps to the Data Center.
Cryptographer maps to the Network Core.
Network Analyst maps to the Power Grid.
Visible roles are Defender and Attacker.
Wire role values are isolated in `protocol.py` for networking compatibility.
Life state stays internal and should not be shown under player names.
Do not confuse `role`, `specialty`, `social_role`, and `life_state`.
Specialty controls bonus text, matching challenge bonuses, and player color.
Social role controls whether E repairs health or earns Attack Points.
Life state controls movement and task eligibility.
Living defenders are the only players who repair systems.
Living attackers are the only players who earn and spend Attack Points.

## Server Authority
`server.py` owns authoritative game state.
Do not make the client decide task completion.
Do not make the client decide health, Attack Points, cooldowns, ability effects, or win/loss.
Validate every inbound WebSocket message by type and state.
Keep server messages structured as JSON dictionaries.
Use explicit message types.
Keep `public_state(viewer_id)` as the source for renderable shared state.
Use per-viewer serialization for hidden role information.
Serialize countdowns as remaining seconds for the client.
Use helper functions for distance, range checks, collisions, and eligibility.
Do not trust client-provided target ids without range and role validation.
Do not mutate task state before all relevant validation passes.

## Client Responsibilities
`client.py` owns rendering, input, local panels, and outgoing requests.
Keep the client responsive at 60 FPS.
Do not block the Pygame loop on network work.
Network send and receive stay in `NetworkClient`.
Inbound messages flow through `network.incoming`.
Outbound requests flow through `network.send`.
Client state mirrors server state from `state_update`.
The client may show optimistic UI notices, but not authoritative outcomes.
Use `notice`, `notice_color`, and `notice_until` for short feedback.
Use floating impact feedback and system reaction pulses for repairs, Attack Points, malware damage, and forced critical states.
Role reveal starts with a dedicated `ASSIGNING ROLES / PREPARING MISSION` GlitchIntro layer, fades to black, eases in the role card for a cinematic hold, then fades into active play.
After role reveal, show a short objective banner that explains the player's immediate goal.
The server gives the round timer a small role-reveal grace so players do not lose match time during the cinematic.
Game-over screens use EndScreenAnimation: confetti for the local winning team and red glitch corruption for the local losing team.
Avoid letting overlapping panels fight for the same input.

## Input Map
WASD or arrow keys move.
Enter joins or submits text answers.
Space toggles lobby ready.
Number keys choose specialty, vote difficulty, answer MCQs, or choose ability targets.
E interacts with Data Center, Network Core, and Power Grid.
The Cheatsheet button above Guide opens a scrollable concept reference.
X opens or closes the attacker ability menu for attackers.
R resets after game over and returns joined players to specialty selection.
Escape closes the most local open panel first.
K, V, H, and Tab are not part of the current demo action set.

## UI Design System
Top HUD uses grouped metrics plus a compact bottom objective/action strip.
Use modern sans-serif UI fonts while preserving contrast and scanability.
Use cards only for panels, modals, or repeated entities.
Do not nest cards inside cards.
Keep controls stable in size and position.
Do not let dynamic labels cause layout jumps.
Keep guide and cheatsheet content compact and scanable for new players.
Avoid marketing-page composition.
Use color as state language first.
Green means progress or active success.
Yellow means warning, available action, or unresolved status.
Wrong answers should trigger a brief red flash and shake effect.
Orange marks attacker abilities and warning states.
Sound cues should be lightweight and generated in code so missing audio devices do not break the client.
Do not rely on color alone when text can clarify state.
Current-player overhead name uses a distinct contrast color instead of appending "(YOU)".

## Rendering And Sprites
Engineer sprites live in `assets/sprites/engineer`.
Current client sprite loading uses `idle`, `run`, and `fix` folders.
`load_animation_frames(folder_name, prefix)` skips tiny placeholder frames.
Sprites scale to `SPRITE_HEIGHT`.
Terminal sprites live in `assets/sprites/terminal`.
Normal systems use Data Center, Network Core, and Power Grid sprites.
Terminal sprites and ambient lab props should stay subtle behind gameplay.
Sprite terminals need readable title/status text and dark-map contrast.
`update_player_visuals()` smooths server positions locally.
`draw_player()` selects fix, run, or idle from visual state.
Fix frames exist under `assets/sprites/engineer/fix`.
The server broadcasts player `activity = "fixing"` after valid interactions.
All clients show fix animation for players whose public activity is `fixing`.
The client may optimistically start local fixing while waiting for server state.
The client sends `cancel_interaction` when closing the popup locally.
The server clears activity on submit answer, cancel interaction, or reset.
Do not regress idle and run animation behavior when changing fix behavior.
Do not load or scale images inside the hot render loop.
Use stable sprite anchors such as `midbottom`.
Preserve facing direction when flipping sprites.

## Movement And Collision
Client movement sends clamped deltas at a throttled cadence.
Server movement clamps player positions to configured bounds.
Active players collide with terminal rectangles.
Collision geometry is defined from terminal size and padding in `config.py`.
Do not duplicate collision constants in client code.
Adjust map layout through `config.py`.
Retest movement if terminal size, padding, or map bounds change.

## Tasks And Challenges
`challenges.py` is the source for challenge metadata.
Each normal terminal has easy, medium, and hard challenge variants.
Challenge records include title, category, prompt, options, answers, lesson, explanation, hint, and relevance.
`get_challenge()` normalizes static challenge shape for metadata checks and future content.
`answer_matches()` is the comparison path for answers.
MCQ numeric keys map to answer letters; empty options mean typed short answers.
Local generated questions should be framed as lab tickets, defense checks, restoration tasks, attack simulations, or incident prompts.
Role bonus text depends on player specialty matching challenge role.
Wrong living-player answers trigger a side-specific cooldown.
Repair and attack cooldowns are separate so one side does not lock out the other.
Defender success increases system health.
Attacker success awards Attack Points and may bank bonus malware damage.
Every result should show the correct answer, explanation, and real-world relevance.
Every result should also show a short one-line lesson as the quick memory hook.
Lab Guide covers play rules; Cheatsheet content comes from challenge topic metadata.
Normal repair success is tuned for demo pacing, currently 10 health before specialty bonuses.
The server deliberately forces some one-word terminology prompts with no answer options.
If `OPENAI_API_KEY` exists, the server may generate adaptive questions through the OpenAI Responses API.
The server loads `breach_mvp/.env` before reading `OPENAI_API_KEY` and `OPENAI_MODEL`.
Keep real keys out of git; `.env` should stay ignored.
If no API key exists, generation fails, or no cached AI prompt is ready, the server falls back to local randomized questions immediately.
Learning/adaptation state is lightweight server prompt context, not model training.
Learning/adaptation state powers paginated full-report insights and resets each new game.
OpenAI prompts must include the player side, target system, and domain focus.
When adding a challenge, update metadata rather than hard-coding UI copy.

## Difficulty And Progression
Difficulties are defined in `config.DIFFICULTIES`.
Difficulty voting happens after all lobby players are ready.
Tied votes are resolved randomly by the server.
Standard tasks start at selected difficulty.
Each infrastructure system starts with server-owned health.
System health drives `global_progress` and the timed score summary.
Do not use removed flag collection, Core Server, or core unlock mechanics as the current demo win condition.
Keep public state limited to intended shared information.

## Attacker Ability System
Attackers press E at systems to complete attack challenges.
Attack challenge success awards Attack Points.
Attack Points are spent from the X ability menu.
BLACKOUT costs 1 point and freezes/darkens a defender screen for 10 seconds.
FALSE_ALERT costs 2 points and forces a healthy system to critical health.
MALWARE_INJECTION costs 3 points and damages a chosen system.
Matching attacker specialty bonuses bank extra malware damage.
Do not allow attacker abilities outside active playing state.
Server validation must reject invalid targets, missing points, and cooldown violations.

## Removed Systems
Direct defender elimination, recovery beacons, body markers, meetings, angel hints, final-flag flow, pressure pads, and the Core Server are removed from the current demo implementation.
Do not re-add K, V, H, Tab, body markers, meetings, revive prompts, or final-flag prompts unless the demo scope changes.
If one of these systems returns, treat it as a new feature and add server validation, client UI, guide copy, and tests together.

## Configuration Ownership
`config.py` owns tuning constants and map geometry.
Use config constants instead of magic numbers for shared rules.
Do not change balance values in client-only rendering code.
Update README when changing setup, controls, player count, or run flow.
Update challenge metadata when changing task content.
Update this guide when changing state names, protocol messages, or mechanics.
Keep server and client imports aligned with config changes.

## Protocol Notes
Important server-to-client messages include `state_update`, `task_opened`, `task_result`, `error`, and `game_over`.
Important client-to-server messages include `join`, `select_role`, `ready`, `difficulty_vote`, `move`, and `interact`.
Other active client-to-server messages include `submit_answer`, `use_ability`, `cancel_interaction`, and `reset_game`.
Keep protocol changes backward-consistent within the current client and server.
If adding a message type, update both endpoint handling and UI feedback.
If changing a payload shape, update render code and serialization together.

## File Rules For Every Prompt
Read relevant files before editing when tooling is available.
Keep edits scoped to the prompt.
Do not reformat unrelated code.
Do not rename public fields without checking all call sites.
Do not remove user changes unless explicitly asked.
Do not overwrite generated or local files blindly.
Use existing project patterns before creating abstractions.
Place new files in the nearest appropriate module.
Do not commit `__pycache__` or generated noise.
When touching docs, keep them accurate to behavior.

## Mandatory Agent Workflow
Before changing code, inspect local context.
State the intended edit briefly before making it.
Use patch-style edits for manual file changes.
Track files touched in the current turn.
After meaningful code changes, update this file if context changed.
If context did not change, verify this file remains accurate.
If a new convention appears, record it here.
If a convention is removed, revise or delete stale guidance.
If this file exceeds 300 lines, compress before finishing.
If this file drops below 250 lines, add useful project guidance.
Never add filler only to satisfy line count.

## Testing Standards
Run `python -m py_compile` on edited Python files at minimum.
For server logic, prefer focused function-level checks where possible.
For sprite changes, verify Pygame can load expected frames.
For protocol changes, test at least one local server-client flow when feasible.
Report tests that could not be run.
Do not claim runtime behavior was verified unless it was.
Avoid brittle timing tests.
Test cooldown, invalid input, and range failure paths when changing rules.

## Error Handling
Player-facing errors should be short and actionable.
Developer-facing logs should preserve useful context.
Keep original exception context where it matters.
Do not swallow malformed network messages silently.
Validate external input at WebSocket boundaries.
Avoid retry loops without limits.
Clean up sockets and client state on disconnect.

## Security And Privacy
Never commit secrets, tokens, keys, or credentials.
Do not log secrets.
Treat network input as untrusted.
Do not shell out with unsanitized values.
Keep dependencies minimal and justified.
Do not add telemetry without explicit request.
Do not store absolute local paths in committed code.

## Git And Change Hygiene
Check worktree status when available before broad edits.
Assume unrecognized changes belong to the user.
Do not reset, checkout, or clean files without explicit approval.
Keep commits focused if asked to commit.
Mention touched files in final summaries.
Mention checks that ran.
Mention checks that could not run.

## Completion Checklist
Relevant files were inspected.
The requested change was implemented.
The guide matches current client and server mechanics.
No secrets were added.
No unrelated files were intentionally modified.
