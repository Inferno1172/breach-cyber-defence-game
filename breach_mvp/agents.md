# BREACH Agent Guide

## Purpose
This file is active project memory for `breach_mvp`.
Every coding prompt must treat this document as current context.
Every meaningful project change must update this file in the same turn.
Keep this file strictly between 250 and 300 lines.
Prefer replacing stale guidance over appending.
Do not let this become a noisy changelog.
Do not store secrets, local-only credentials, or personal notes here.

## Current Project Shape
BREACH is a real-time multiplayer cybersecurity social deduction MVP.
The client is a Pygame UI and input loop.
The server is authoritative and runs on asyncio WebSockets.
The server validates movement, tasks, kills, revives, sabotage, flags, and game end.
Clients send requests and render public state.
The default server port is `8765`.
The local test target is three players.
The main files are `client.py`, `server.py`, `config.py`, and `challenges.py`.
`README.md` is the public setup and controls reference.

## Game Design Pillars
Clarity beats mystery in core mechanics.
Tension comes from constraints, not confusing rules.
Players should see why a choice worked or failed.
Every action should have a readable cost, risk, or cooldown.
Cybersecurity flavor should support play, not bury it.
Social deduction should create suspicion through action windows.
Crewmate progress should feel cooperative and fragile.
Impostor pressure should be disruptive without becoming arbitrary.
Ghost play should keep eliminated players meaningfully involved.
Failures should teach the player what changed.

## Core Loop
Players enter a name and choose a cybersecurity specialty.
Players ready up in the lobby.
The group votes for easy, medium, or hard difficulty.
The server randomly resolves tied difficulty votes.
The server assigns one impostor when the round starts.
Crewmates solve terminal tasks for flag fragments.
The Exit Gate/Core Server accepts the final flag.
Impostors kill, sabotage tasks, and slow information flow.
Ghosts may attempt tasks but do not advance team progress.
Recovery tasks can grant revive beacons.
The round ends by flag success, no living crewmates, timeout, or full breach.

## Roles And States
Specialties are player-chosen: Python Engineer, Cryptographer, Network Analyst.
Social roles are server-assigned: crewmate or impostor.
Life states include lobby, alive, ghost, angel, and ghost_crewmate.
Do not confuse `role`, `specialty`, `social_role`, and `life_state`.
Specialty controls task hints and player color.
Social role controls impostor abilities and crewmate progress.
Life state controls movement, voting, task contribution, and revive behavior.
Alive crewmates are the only players who recover standard task fragments.
Only living crewmates can submit the final flag.
Impostors can revive ghosts into ghost crewmates.

## Server Authority
`server.py` owns authoritative game state.
Do not make the client decide task completion.
Do not make the client decide kills, revives, cooldowns, or win/loss.
Validate every inbound WebSocket message by type and state.
Keep server messages structured as JSON dictionaries.
Use explicit message types.
Keep `public_state()` as the source for renderable shared state.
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
Use modal overlays for task, manual, action, sabotage, and game-over panels.
Avoid letting overlapping panels fight for the same input.

## Input Map
WASD or arrow keys move.
Enter joins, submits text answers, or submits flags.
Space toggles lobby ready.
Number keys choose specialty, vote difficulty, answer MCQs, or choose sabotage targets.
E interacts with tasks, recovery tasks, and the Exit Gate.
F1 opens the cyber handbook unless manual sabotage blocks it.
Tab opens the actions panel.
K requests an impostor kill.
X opens or closes the sabotage menu for impostors.
V requests revive on a nearby ghost.
H requests a ghost or angel task hint.
R resets after game over.
Escape closes the most local open panel first.

## UI Design System
The game UI is restrained, dense, and utilitarian.
Prioritize contrast, scanability, and state clarity.
Use cards only for panels, modals, or repeated entities.
Do not nest cards inside cards.
Keep controls stable in size and position.
Do not let dynamic labels cause layout jumps.
Keep headings compact inside panels.
Avoid marketing-page composition.
Use color as state language first.
Green means progress or active success.
Yellow means warning, available action, or unresolved status.
Red means danger, sabotage, error, death, or breach.
Orange marks recovery and sabotage-adjacent systems.
Do not rely on color alone when text can clarify state.

## Rendering And Sprites
Engineer sprites live in `assets/sprites/engineer`.
Current client sprite loading uses `idle`, `run`, and `fix` folders.
`load_animation_frames(folder_name, prefix)` skips tiny placeholder frames by default.
The fix animation opts into narrow-frame loading so `fix06.png` is included.
Sprites scale to `SPRITE_HEIGHT`.
`update_player_visuals()` smooths server positions locally.
`draw_player()` selects run when moving and idle otherwise.
Circle player rendering remains the fallback for missing sprite frames.
Keep fallback behavior intact when extending sprites.
Fix frames exist under `assets/sprites/engineer/fix`.
The local player fix animation starts on `E` interaction.
The local player fix animation loops while a task popup remains active.
Stop the fix animation when the popup closes, the task succeeds, or an error/game-over arrives.
Do not regress idle and run animation behavior when changing fix behavior.
Do not load or scale images inside the hot render loop.
Use stable sprite anchors such as `midbottom`.
Preserve facing direction when flipping sprites.

## Movement And Collision
Client movement sends clamped deltas at a throttled cadence.
Server movement clamps player positions to configured bounds.
Alive players collide with terminal rectangles.
Ghost-like states can pass through terminal blockers.
Collision geometry is defined from terminal size and padding in `config.py`.
Do not duplicate collision constants in client code.
Adjust map layout through `config.py`.
Retest movement if terminal size, padding, or map bounds change.

## Tasks And Challenges
`challenges.py` is the source for challenge metadata.
Each normal terminal has easy, medium, and hard challenge variants.
Challenge records include title, category, prompt, options, answers, explanation, hint, and fragment.
`get_challenge()` normalizes challenge shape for server use.
`answer_matches()` is the comparison path for answers.
MCQ numeric keys map to answer letters in the client.
Role bonus hints depend on player specialty matching challenge role.
Wrong living-crewmate answers trigger task cooldown and breach increase.
Ghost answers do not increase progress or penalize the team.
Completed living-crewmate tasks award flag fragments.
The in-game handbook is generated from challenge metadata.
When adding a challenge, update metadata rather than hard-coding UI copy.

## Difficulty And Progression
Difficulties are defined in `config.DIFFICULTIES`.
Difficulty voting happens after all lobby players are ready.
Tied votes are resolved randomly by the server.
Standard tasks start at selected difficulty.
Impostor sabotage raises an unfinished task to the next difficulty.
Completed tasks contribute to `global_progress`.
Core unlock depends on collecting all normal task fragments.
The final flag is configured as `FINAL_FLAG`.
Do not expose hidden fragments or the full flag through normal client UI.
Keep public state limited to intended shared information.

## Impostor Systems
Impostors can kill nearby living crewmates.
Kill range and cooldown live in `config.py`.
Killed players become ghosts and leave body markers.
Impostors can sabotage unfinished tasks.
Sabotage increases task difficulty and temporarily disables the manual.
Sabotage cooldown and manual disable duration live in `config.py`.
The sabotage menu should list only unfinished tasks.
Completed tasks cannot be sabotaged.
Do not allow impostor abilities outside active playing state.
Server validation must reject invalid targets and cooldown violations.

## Ghost And Recovery Systems
Recovery tasks spawn on a timer from `RECOVERY_INTERVAL_SECONDS`.
Recovery task location and label live in `RECOVERY_TASK`.
A correct recovery answer grants a revive beacon.
A player can hold at most one active revive beacon.
Revive range lives in `REVIVE_RANGE`.
Crewmate revive returns a ghost as alive crewmate.
Impostor revive returns a ghost as ghost_crewmate.
Ghost and angel hints use `ANGEL_HINT_RANGE`.
Hint requests should reveal only nearby active task hints.
Keep eliminated players useful without letting ghosts win tasks alone.

## Meetings
Meeting helpers exist in `server.py`.
Current message handlers return errors for `call_meeting` and `meeting_vote`.
Treat meetings as disabled in this build unless explicitly re-enabled.
If re-enabling meetings, update client controls, server handlers, and README together.
Living voters are defined by `living_voters()`.
Movement during meetings is restricted for alive players.
Do not leave half-enabled meeting UI or protocol paths.

## Configuration Ownership
`config.py` owns tuning constants and map geometry.
Use config constants instead of magic numbers for shared rules.
Do not change balance values in client-only rendering code.
Update README when changing setup, controls, player count, or run flow.
Update challenge metadata when changing task content.
Update this guide when changing state names, protocol messages, or mechanics.
Keep server and client imports aligned with config changes.

## Protocol Notes
Important inbound client messages include `state_update`, `task_opened`, `task_result`, `hint`, `error`, and `game_over`.
Important outbound messages include `join`, `select_role`, `ready`, `difficulty_vote`, `move`, and `interact`.
Other outbound messages include `submit_answer`, `submit_flag`, `kill`, `sabotage_task`, `revive`, `angel_hint`, and `reset_game`.
Task popups use `kind` values such as `task`, `recovery`, and `flag`.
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
The guide remains within 250-300 lines.
The guide matches current client and server mechanics.
README impact was considered.
No secrets were added.
No unrelated files were intentionally modified.
