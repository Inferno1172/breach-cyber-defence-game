import asyncio
import json
import math
import random
import time
import uuid

from challenges import (
    CHALLENGES,
    RECOVERY_CHALLENGE,
    answer_matches,
    get_challenge,
    next_difficulty,
)
from config import (
    ANGEL_HINT_RANGE,
    BODY_REPORT_RANGE,
    BROADCAST_HZ,
    DIFFICULTIES,
    FINAL_FLAG,
    GAME_DURATION_SECONDS,
    INTERACTION_RANGE,
    KILL_COOLDOWN_SECONDS,
    KILL_RANGE,
    MANUAL_DISABLE_SECONDS,
    MAX_X,
    MAX_Y,
    MEETING_BUTTON,
    MEETING_DURATION_SECONDS,
    MIN_PLAYERS,
    MIN_X,
    MIN_Y,
    NORMAL_TERMINALS,
    PLAYER_RADIUS,
    RECOVERY_INTERVAL_SECONDS,
    RECOVERY_TASK,
    REVIVE_RANGE,
    SABOTAGE_COOLDOWN_SECONDS,
    SERVER_HOST,
    SERVER_PORT,
    SPAWN_POINTS,
    TASK_COOLDOWN_SECONDS,
    TERMINAL_COLLISION_PADDING,
    TERMINAL_HEIGHT,
    TERMINAL_WIDTH,
    TERMINALS,
    ROLE_COLORS,
)


clients = {}
players = {}
tasks = {}
bodies = {}
known_fragments = []
breach_meter = 0
game_started_at = None
game_status = "lobby"
game_result = None
selected_difficulty = None
vote_result_started_at = None
vote_result_seconds = 3
vote_result_tied = False
vote_result_tied_options = []
roles_assigned = False
meeting = None
recovery_task = {
    "active": False,
    "holder": None,
    "next_spawn_at": None,
}
manual_disabled_until = 0


def fresh_tasks(base_difficulty="easy"):
    return {
        terminal_id: {
            "id": terminal_id,
            "completed": False,
            "cooldown_until": 0,
            "sabotaged": False,
            "difficulty": base_difficulty,
            "awarded_fragment": None,
        }
        for terminal_id in NORMAL_TERMINALS
    }


tasks = fresh_tasks()


def now():
    return time.monotonic()


def current_timer():
    if game_started_at is None:
        return GAME_DURATION_SECONDS
    elapsed = now() - game_started_at
    return max(0, GAME_DURATION_SECONDS - int(elapsed))


def task_cooldown_remaining(task):
    return max(0, int(task["cooldown_until"] - now()))


def active_players():
    return [player for player in players.values() if player.get("joined")]


def living_voters():
    return [
        player
        for player in active_players()
        if player.get("life_state") == "alive"
        and player.get("social_role") in ("crewmate", "impostor")
    ]


def living_crewmates():
    return [
        player
        for player in active_players()
        if player.get("life_state") == "alive" and player.get("social_role") == "crewmate"
    ]


def core_unlocked():
    return len(known_fragments) == len(NORMAL_TERMINALS)


def distance(a, b):
    return math.hypot(a["x"] - b["x"], a["y"] - b["y"])


def point_distance(player, point):
    return math.hypot(player["x"] - point["x"], player["y"] - point["y"])


def terminal_in_range(player, terminal_id):
    terminal = TERMINALS[terminal_id]
    return point_distance(player, terminal) <= INTERACTION_RANGE


def recovery_in_range(player):
    return point_distance(player, RECOVERY_TASK) <= INTERACTION_RANGE


def circle_hits_rect(cx, cy, radius, rect):
    left, top, right, bottom = rect
    closest_x = max(left, min(cx, right))
    closest_y = max(top, min(cy, bottom))
    return math.hypot(cx - closest_x, cy - closest_y) < radius


def terminal_collision_rect(terminal):
    half_width = TERMINAL_WIDTH / 2 + TERMINAL_COLLISION_PADDING
    half_height = TERMINAL_HEIGHT / 2 + TERMINAL_COLLISION_PADDING
    return (
        terminal["x"] - half_width,
        terminal["y"] - half_height,
        terminal["x"] + half_width,
        terminal["y"] + half_height,
    )


def position_blocked(x, y):
    return any(
        circle_hits_rect(x, y, PLAYER_RADIUS, terminal_collision_rect(terminal))
        for terminal in TERMINALS.values()
    )


def move_player(player, dx, dy):
    next_x = max(MIN_X, min(MAX_X, player["x"] + dx))
    next_y = max(MIN_Y, min(MAX_Y, player["y"] + dy))

    if player.get("life_state") in ("ghost", "angel", "ghost_crewmate"):
        player["x"] = next_x
        player["y"] = next_y
        return

    if not position_blocked(next_x, player["y"]):
        player["x"] = next_x
    if not position_blocked(player["x"], next_y):
        player["y"] = next_y


def serialize_tasks():
    result = {}
    for terminal_id, task in tasks.items():
        result[terminal_id] = {
            **task,
            "cooldown_remaining": task_cooldown_remaining(task),
            "label": TERMINALS[terminal_id]["label"],
            "x": TERMINALS[terminal_id]["x"],
            "y": TERMINALS[terminal_id]["y"],
        }
    return result


def serialize_meeting():
    if not meeting:
        return {"active": False, "votes": {}, "time_remaining": 0}
    return {
        **meeting,
        "active": True,
        "time_remaining": max(0, int(meeting["ends_at"] - now())),
    }


def serialize_recovery_task():
    next_spawn_at = recovery_task.get("next_spawn_at")
    return {
        "active": recovery_task["active"],
        "holder": recovery_task["holder"],
        "x": RECOVERY_TASK["x"],
        "y": RECOVERY_TASK["y"],
        "label": RECOVERY_TASK["label"],
        "next_spawn_in": 0 if next_spawn_at is None else max(0, int(next_spawn_at - now())),
    }


def serialize_player(player, viewer_id):
    is_self = player["id"] == viewer_id
    current_time = now()
    serialized = {
        "id": player["id"],
        "name": player["name"],
        "x": player["x"],
        "y": player["y"],
        "role": player.get("role", ""),
        "specialty": player.get("specialty", ""),
        "life_state": player.get("life_state", ""),
        "alive": player.get("alive", False),
        "color": player.get("color", (220, 220, 220)),
        "ready": player.get("ready", False),
        "joined": player.get("joined", False),
        "difficulty_vote": player.get("difficulty_vote", ""),
        "activity": player.get("activity", ""),
    }
    if is_self:
        serialized.update(
            {
                "social_role": player.get("social_role", ""),
                "has_revive_beacon": player.get("has_revive_beacon", False),
                "kill_cooldown_remaining": max(
                    0,
                    int(
                        KILL_COOLDOWN_SECONDS
                        - (current_time - player.get("last_kill_at", 0))
                    ),
                ),
                "sabotage_cooldown_remaining": max(
                    0,
                    int(
                        SABOTAGE_COOLDOWN_SECONDS
                        - (current_time - player.get("last_sabotage_at", 0))
                    ),
                ),
            }
        )
    elif game_status in ("win", "loss"):
        serialized["social_role"] = player.get("social_role", "")
    else:
        serialized["social_role"] = ""
    return serialized


def serialize_players(viewer_id):
    serialized = {}
    for player_id, player in players.items():
        serialized[player_id] = serialize_player(player, viewer_id)
    return serialized


def public_state(viewer_id):
    difficulty_votes = {difficulty: 0 for difficulty in DIFFICULTIES}
    for player in players.values():
        vote = player.get("difficulty_vote")
        if vote in difficulty_votes:
            difficulty_votes[vote] += 1

    phase = "game_over" if game_status in ("win", "loss") else game_status
    completed = sum(1 for task in tasks.values() if task["completed"])
    return {
        "players": serialize_players(viewer_id),
        "tasks": serialize_tasks(),
        "timer": current_timer(),
        "breach_meter": breach_meter,
        "status": game_status,
        "phase": phase,
        "result": game_result,
        "minimum_players": MIN_PLAYERS,
        "difficulties": DIFFICULTIES,
        "difficulty_votes": difficulty_votes,
        "selected_difficulty": selected_difficulty,
        "vote_result_seconds": vote_result_seconds,
        "vote_result_tied": vote_result_tied,
        "vote_result_tied_options": vote_result_tied_options,
        "core_unlocked": core_unlocked(),
        "known_fragments": list(known_fragments),
        "global_progress": completed / len(NORMAL_TERMINALS),
        "meeting": serialize_meeting(),
        "recovery_task": serialize_recovery_task(),
        "bodies": bodies,
        "final_flag_length": len(FINAL_FLAG),
        "manual_disabled_remaining": max(0, int(manual_disabled_until - now())),
        "map_indicators": {
            "active_tasks": [
                tid for tid, task in tasks.items()
                if not task["completed"] and task_cooldown_remaining(task) == 0
            ],
            "sabotaged_tasks": [tid for tid, task in tasks.items() if task["sabotaged"]],
            "recovery_task": recovery_task["active"],
            "exit_gate": core_unlocked(),
        },
    }


async def send(websocket, message):
    try:
        await websocket.send(json.dumps(message))
    except Exception:
        pass


async def send_error(websocket, message):
    await send(websocket, {"type": "error", "message": message})


def begin_voting_if_ready():
    global game_status
    eligible = [
        player
        for player in active_players()
        if player.get("joined") and player.get("specialty")
    ]
    if (
        game_status == "lobby"
        and len(eligible) >= MIN_PLAYERS
        and len(eligible) == len(active_players())
        and all(player["ready"] for player in eligible)
    ):
        game_status = "voting"
        for player in active_players():
            player["difficulty_vote"] = ""


def set_player_activity(player, activity):
    player["activity"] = activity


def start_game_if_voted():
    global game_status, selected_difficulty, vote_result_started_at
    global vote_result_tied, vote_result_tied_options
    if game_status != "voting":
        return
    voters = active_players()
    if len(voters) < MIN_PLAYERS:
        game_status = "lobby"
        for player in voters:
            player["ready"] = False
            player["difficulty_vote"] = ""
        return
    votes = [player.get("difficulty_vote", "") for player in voters]
    if not votes or any(vote not in DIFFICULTIES for vote in votes):
        return
    counts = {difficulty: votes.count(difficulty) for difficulty in DIFFICULTIES}
    highest_count = max(counts.values())
    winners = [difficulty for difficulty, count in counts.items() if count == highest_count]
    vote_result_tied = len(winners) > 1
    vote_result_tied_options = winners
    selected_difficulty = random.choice(winners)
    vote_result_started_at = now()
    game_status = "vote_results"


def assign_social_roles():
    global roles_assigned
    roster = active_players()
    impostor = random.choice(roster)
    for index, player in enumerate(roster):
        spawn = SPAWN_POINTS[index % len(SPAWN_POINTS)]
        player["x"] = spawn["x"]
        player["y"] = spawn["y"]
        player["social_role"] = "impostor" if player["id"] == impostor["id"] else "crewmate"
        player["life_state"] = "alive"
        player["alive"] = True
        player["has_revive_beacon"] = False
        player["last_kill_at"] = now() - KILL_COOLDOWN_SECONDS
        player["last_sabotage_at"] = now() - SABOTAGE_COOLDOWN_SECONDS
    roles_assigned = True


def start_game_after_vote_results():
    global game_started_at, game_status, tasks, recovery_task
    if game_status != "vote_results" or vote_result_started_at is None:
        return
    if now() - vote_result_started_at >= vote_result_seconds:
        tasks = fresh_tasks(selected_difficulty)
        known_fragments.clear()
        bodies.clear()
        assign_social_roles()
        game_status = "playing"
        game_started_at = now()
        recovery_task = {
            "active": False,
            "holder": None,
            "next_spawn_at": game_started_at + RECOVERY_INTERVAL_SECONDS,
        }


def reset_state():
    global breach_meter, game_started_at, game_status, selected_difficulty, game_result
    global vote_result_started_at, vote_result_tied, vote_result_tied_options, tasks
    global roles_assigned, meeting, recovery_task, manual_disabled_until
    breach_meter = 0
    game_started_at = None
    game_status = "lobby"
    game_result = None
    selected_difficulty = None
    vote_result_started_at = None
    vote_result_tied = False
    vote_result_tied_options = []
    tasks = fresh_tasks()
    known_fragments.clear()
    bodies.clear()
    roles_assigned = False
    meeting = None
    recovery_task = {"active": False, "holder": None, "next_spawn_at": None}
    manual_disabled_until = 0
    for index, player in enumerate(active_players()):
        player["x"] = 100 + (index % 6) * 45
        player["y"] = 600
        player["ready"] = False
        player["difficulty_vote"] = ""
        player["social_role"] = ""
        player["life_state"] = "lobby"
        player["alive"] = False
        player["has_revive_beacon"] = False
        player["activity"] = ""


def player_can_attempt_task(player):
    return (
        player.get("social_role") == "crewmate"
        and player.get("life_state") in ("alive", "ghost", "ghost_crewmate")
    )


def player_contributes_progress(player):
    return player.get("social_role") == "crewmate" and player.get("life_state") == "alive"


def player_can_vote(player):
    return player in living_voters()


def set_game_over(status, result):
    global game_status, game_result
    if game_status not in ("win", "loss"):
        game_status = status
        game_result = result


def check_win_loss():
    if game_status not in ("playing", "meeting"):
        return
    if roles_assigned and not living_crewmates():
        set_game_over("loss", "impostor_win")
    elif current_timer() <= 0 or breach_meter >= 100:
        set_game_over("loss", "impostor_win")


def spawn_recovery_task_if_needed():
    if game_status != "playing" or recovery_task["active"] or recovery_task["holder"]:
        return
    next_spawn_at = recovery_task.get("next_spawn_at")
    if next_spawn_at is not None and now() >= next_spawn_at:
        recovery_task["active"] = True


def kill_player(target):
    target["life_state"] = "ghost"
    target["alive"] = False
    bodies[target["id"]] = {
        "player_id": target["id"],
        "name": target["name"],
        "x": target["x"],
        "y": target["y"],
    }


def start_meeting(reason, caller_id):
    global game_status, meeting
    game_status = "meeting"
    meeting = {
        "reason": reason,
        "called_by": caller_id,
        "votes": {},
        "ends_at": now() + MEETING_DURATION_SECONDS,
    }


def finish_meeting():
    global game_status, meeting
    if not meeting:
        return
    voters = living_voters()
    eligible_count = len(voters)
    tally = {}
    for vote in meeting["votes"].values():
        tally[vote] = tally.get(vote, 0) + 1
    ejected_id = None
    if tally:
        top_count = max(tally.values())
        top_targets = [target for target, count in tally.items() if count == top_count]
        if len(top_targets) == 1 and top_count > eligible_count / 2:
            ejected_id = top_targets[0]
    if ejected_id and ejected_id != "skip" and ejected_id in players:
        target = players[ejected_id]
        target["life_state"] = "ghost"
        target["alive"] = False
        bodies.pop(ejected_id, None)
    meeting = None
    game_status = "playing"
    check_win_loss()


def nearest_kill_target(killer, requested_id=None):
    candidates = [
        player
        for player in active_players()
        if player["id"] != killer["id"]
        and player.get("life_state") == "alive"
        and player.get("social_role") == "crewmate"
        and distance(killer, player) <= KILL_RANGE
    ]
    if requested_id:
        candidates = [player for player in candidates if player["id"] == requested_id]
    return min(candidates, key=lambda target: distance(killer, target), default=None)


def nearest_body(player):
    nearby = [
        body
        for body in bodies.values()
        if math.hypot(player["x"] - body["x"], player["y"] - body["y"]) <= BODY_REPORT_RANGE
    ]
    return min(
        nearby,
        key=lambda body: math.hypot(player["x"] - body["x"], player["y"] - body["y"]),
        default=None,
    )


def nearest_ghost(player):
    candidates = [
        target
        for target in active_players()
        if target["id"] != player["id"]
        and target.get("life_state") in ("ghost", "angel")
        and distance(player, target) <= REVIVE_RANGE
    ]
    return min(candidates, key=lambda target: distance(player, target), default=None)


async def handle_message(websocket, player_id, message):
    global breach_meter, manual_disabled_until

    message_type = message.get("type")
    player = players[player_id]

    if message_type == "join":
        if game_status != "lobby":
            await send_error(websocket, "A game is already in progress.")
            return
        name = str(message.get("name", "Player")).strip()[:20]
        player["name"] = name or "Player"
        player["joined"] = True
        begin_voting_if_ready()

    elif message_type == "select_role":
        if game_status != "lobby":
            await send_error(websocket, "Specialties can only be changed in the lobby.")
            return
        specialty = message.get("role")
        if specialty not in ROLE_COLORS:
            await send_error(websocket, "Unknown specialty.")
            return
        player["role"] = specialty
        player["specialty"] = specialty
        player["color"] = ROLE_COLORS[specialty]
        player["ready"] = False
        player["difficulty_vote"] = ""
        begin_voting_if_ready()

    elif message_type == "ready":
        if game_status != "lobby":
            return
        if not player["joined"] or not player["specialty"]:
            await send_error(websocket, "Enter a name and choose a specialty first.")
            return
        player["ready"] = bool(message.get("ready", True))
        begin_voting_if_ready()

    elif message_type == "difficulty_vote":
        if game_status != "voting":
            await send_error(websocket, "Difficulty voting is not active.")
            return
        difficulty = str(message.get("difficulty", "")).lower()
        if difficulty not in DIFFICULTIES:
            await send_error(websocket, "Unknown difficulty.")
            return
        player["difficulty_vote"] = difficulty
        start_game_if_voted()

    elif message_type == "move":
        if game_status not in ("playing", "meeting"):
            return
        if game_status == "meeting" and player.get("life_state") == "alive":
            return
        try:
            dx = max(-8.0, min(8.0, float(message.get("dx", 0))))
            dy = max(-8.0, min(8.0, float(message.get("dy", 0))))
        except (TypeError, ValueError):
            await send_error(websocket, "Movement must be numeric.")
            return
        move_player(player, dx, dy)

    elif message_type == "interact":
        if game_status != "playing":
            await send_error(websocket, "Interactions are only available during play.")
            return
        terminal_id = message.get("terminal_id")
        if terminal_id == "terminal_core":
            if not terminal_in_range(player, "terminal_core"):
                await send_error(websocket, "Move closer to the Exit Gate.")
                return
            set_player_activity(player, "fixing")
            await send(
                websocket,
                {
                    "type": "task_opened",
                    "kind": "flag",
                    "terminal_id": "terminal_core",
                    "title": "Final Flag Submission",
                    "question": "Assemble and submit the recovered flag.",
                    "options": [],
                    "hint": "Use the fragments recovered by completed tasks.",
                    "role_bonus": False,
                },
            )
            return
        if terminal_id == "recovery_task":
            if not recovery_task["active"] or not recovery_in_range(player):
                await send_error(websocket, "No recovery task is available here.")
                return
            if player.get("life_state") != "alive":
                await send_error(websocket, "Only living players can recover a beacon.")
                return
            set_player_activity(player, "fixing")
            await send(
                websocket,
                {
                    "type": "task_opened",
                    "kind": "recovery",
                    "terminal_id": "recovery_task",
                    "title": RECOVERY_CHALLENGE["title"],
                    "question": RECOVERY_CHALLENGE["prompt"],
                    "options": RECOVERY_CHALLENGE["options"],
                    "hint": RECOVERY_CHALLENGE["hint"],
                    "role_bonus": False,
                },
            )
            return
        if terminal_id not in tasks:
            await send_error(websocket, "Unknown terminal.")
            return
        task = tasks[terminal_id]
        if not player_can_attempt_task(player):
            await send_error(websocket, "Only crewmates and ghosts can attempt standard tasks.")
            return
        if task["completed"]:
            await send_error(websocket, "That task is already complete.")
            return
        if task_cooldown_remaining(task):
            await send_error(websocket, "That task is cooling down.")
            return
        if not terminal_in_range(player, terminal_id):
            await send_error(websocket, "Move closer to the terminal.")
            return

        challenge = get_challenge(terminal_id, task["difficulty"])
        role_bonus = bool(challenge["role"] and player["specialty"] == challenge["role"])
        set_player_activity(player, "fixing")
        await send(
            websocket,
            {
                "type": "task_opened",
                "kind": "task",
                "terminal_id": terminal_id,
                "title": challenge["title"],
                "category": challenge["category"],
                "difficulty": challenge["difficulty"],
                "question": challenge["question"],
                "options": challenge["options"],
                "hint": challenge["hint"] if role_bonus else "",
                "role_bonus": role_bonus,
            },
        )

    elif message_type == "submit_answer":
        terminal_id = message.get("terminal_id")
        answer = message.get("answer", "")
        set_player_activity(player, "")
        if terminal_id == "recovery_task":
            if not recovery_task["active"] or not recovery_in_range(player):
                await send_error(websocket, "Recovery task is no longer available.")
                return
            if player.get("life_state") != "alive":
                await send_error(websocket, "Only living players can recover a beacon.")
                return
            correct = answer_matches(RECOVERY_CHALLENGE, answer)
            if correct:
                recovery_task["active"] = False
                recovery_task["holder"] = player_id
                player["has_revive_beacon"] = True
            else:
                breach_meter = min(100, breach_meter + 5)
            await send(
                websocket,
                {
                    "type": "task_result",
                    "terminal_id": terminal_id,
                    "correct": correct,
                    "message": "Revive Beacon acquired!" if correct else "Wrong answer. Breach increased by 5.",
                    "explanation": RECOVERY_CHALLENGE["explanation"],
                },
            )
            return
        if terminal_id not in tasks:
            await send_error(websocket, "Unknown terminal.")
            return
        task = tasks[terminal_id]
        if not player_can_attempt_task(player) or task["completed"]:
            await send_error(websocket, "That task is no longer available.")
            return
        if task_cooldown_remaining(task):
            await send_error(websocket, "That task is cooling down.")
            return
        if not terminal_in_range(player, terminal_id):
            await send_error(websocket, "You moved too far from the terminal.")
            return

        challenge = get_challenge(terminal_id, task["difficulty"])
        correct = answer_matches(challenge, answer)
        role_bonus = bool(challenge["role"] and player["specialty"] == challenge["role"])
        penalty = 5 if role_bonus else 10
        contributes = player_contributes_progress(player)
        if correct and contributes:
            task["completed"] = True
            task["awarded_fragment"] = challenge["fragment"]
            if challenge["fragment"] not in known_fragments:
                known_fragments.append(challenge["fragment"])
            breach_meter = max(0, breach_meter - 10)
        elif correct:
            pass
        elif contributes:
            task["cooldown_until"] = now() + TASK_COOLDOWN_SECONDS
            breach_meter = min(100, breach_meter + penalty)
        else:
            pass
        await send(
            websocket,
            {
                "type": "task_result",
                "terminal_id": terminal_id,
                "correct": correct,
                "message": (
                    "Fragment recovered!"
                    if correct and contributes
                    else "Ghost solved it. No team progress gained."
                    if correct
                    else f"Wrong answer. Task disabled for {TASK_COOLDOWN_SECONDS}s."
                    if contributes
                    else "Ghost answer was wrong. No team penalty applied."
                ),
                "explanation": challenge["explanation"],
            },
        )

    elif message_type == "submit_flag":
        if game_status != "playing":
            return
        set_player_activity(player, "")
        if not player_contributes_progress(player):
            await send_error(websocket, "Only living crewmates can submit the final flag.")
            return
        if not terminal_in_range(player, "terminal_core"):
            await send_error(websocket, "Move closer to the Exit Gate.")
            return
        submitted = str(message.get("flag", "")).strip()
        if submitted == FINAL_FLAG:
            set_game_over("win", "crewmate_win")
            await send(websocket, {"type": "task_result", "terminal_id": "terminal_core", "correct": True, "message": "Flag accepted!"})
        else:
            breach_meter = min(100, breach_meter + 5)
            await send(websocket, {"type": "task_result", "terminal_id": "terminal_core", "correct": False, "message": "Wrong flag. Breach increased by 5."})

    elif message_type == "kill":
        if game_status != "playing" or player.get("social_role") != "impostor" or player.get("life_state") != "alive":
            return
        remaining = KILL_COOLDOWN_SECONDS - (now() - player.get("last_kill_at", 0))
        if remaining > 0:
            await send_error(websocket, f"Kill cooldown: {int(remaining)}s.")
            return
        target = nearest_kill_target(player, message.get("target_id"))
        if not target:
            await send_error(websocket, "No crewmate in kill range.")
            return
        kill_player(target)
        player["last_kill_at"] = now()
        check_win_loss()

    elif message_type == "cancel_interaction":
        set_player_activity(player, "")

    elif message_type == "sabotage_task":
        if game_status != "playing" or player.get("social_role") != "impostor" or player.get("life_state") != "alive":
            return
        remaining = SABOTAGE_COOLDOWN_SECONDS - (now() - player.get("last_sabotage_at", 0))
        if remaining > 0:
            await send_error(websocket, f"Sabotage cooldown: {int(remaining)}s.")
            return
        terminal_id = message.get("terminal_id")
        if terminal_id not in tasks:
            await send_error(websocket, "Unknown task to sabotage.")
            return
        task = tasks[terminal_id]
        if task["completed"]:
            await send_error(websocket, "Completed tasks cannot be sabotaged.")
            return
        task["difficulty"] = next_difficulty(task["difficulty"])
        task["sabotaged"] = True
        player["last_sabotage_at"] = now()
        manual_disabled_until = now() + MANUAL_DISABLE_SECONDS

    elif message_type == "call_meeting":
        await send_error(websocket, "Meetings are disabled in this build.")

    elif message_type == "meeting_vote":
        await send_error(websocket, "Meetings are disabled in this build.")

    elif message_type == "revive":
        if game_status != "playing" or player.get("life_state") != "alive" or not player.get("has_revive_beacon"):
            return
        target = players.get(message.get("target_id")) or nearest_ghost(player)
        if (
            not target
            or target.get("life_state") not in ("ghost", "angel")
            or distance(player, target) > REVIVE_RANGE
        ):
            await send_error(websocket, "No ghost in revive range.")
            return
        if player.get("social_role") == "impostor":
            target["life_state"] = "ghost_crewmate"
            target["alive"] = False
        else:
            target["life_state"] = "alive"
            target["alive"] = True
            target["social_role"] = "crewmate"
        player["has_revive_beacon"] = False
        recovery_task["holder"] = None
        recovery_task["next_spawn_at"] = now() + RECOVERY_INTERVAL_SECONDS
        bodies.pop(target["id"], None)

    elif message_type == "angel_hint":
        if player.get("life_state") not in ("ghost", "angel"):
            return
        nearby = [
            terminal_id
            for terminal_id in NORMAL_TERMINALS
            if terminal_id in tasks
            and not tasks[terminal_id]["completed"]
            and point_distance(player, TERMINALS[terminal_id]) <= ANGEL_HINT_RANGE
        ]
        if not nearby:
            await send_error(websocket, "No active task nearby for an angel hint.")
            return
        terminal_id = nearby[0]
        challenge = get_challenge(terminal_id, tasks[terminal_id]["difficulty"])
        await send(websocket, {"type": "hint", "message": f"{TERMINALS[terminal_id]['label']}: {challenge['hint']}"})

    elif message_type == "reset_game":
        reset_state()

    else:
        await send_error(websocket, "Unknown message type.")


async def connection_handler(websocket):
    player_id = uuid.uuid4().hex[:8]
    spawn_index = len(players)
    players[player_id] = {
        "id": player_id,
        "name": "Player",
        "x": 100 + (spawn_index % 6) * 45,
        "y": 600,
        "role": "",
        "specialty": "",
        "social_role": "",
        "life_state": "lobby",
        "alive": False,
        "color": (220, 220, 220),
        "ready": False,
        "joined": False,
        "difficulty_vote": "",
        "has_revive_beacon": False,
        "last_kill_at": 0,
        "last_sabotage_at": 0,
        "activity": "",
    }
    clients[player_id] = websocket
    await send(websocket, {"type": "welcome", "player_id": player_id})
    print(f"Player {player_id} connected")

    try:
        async for raw_message in websocket:
            try:
                message = json.loads(raw_message)
            except json.JSONDecodeError:
                await send_error(websocket, "Messages must be valid JSON.")
                continue
            await handle_message(websocket, player_id, message)
    except Exception as exc:
        print(f"Player {player_id} connection closed: {exc}")
    finally:
        clients.pop(player_id, None)
        players.pop(player_id, None)
        begin_voting_if_ready()
        start_game_if_voted()
        check_win_loss()
        print(f"Player {player_id} disconnected")


async def broadcast_loop():
    while True:
        result = None
        start_game_after_vote_results()
        spawn_recovery_task_if_needed()
        if game_status == "meeting" and meeting and now() >= meeting["ends_at"]:
            finish_meeting()
        check_win_loss()
        if game_status in ("win", "loss") and game_result:
            result = game_result

        if clients:
            await asyncio.gather(
                *(
                    client.send(
                        json.dumps(
                            {
                                "type": "state_update",
                                "state": public_state(player_id),
                            }
                        )
                    )
                    for player_id, client in list(clients.items())
                ),
                return_exceptions=True,
            )
            if result:
                game_over = json.dumps({"type": "game_over", "result": result})
                await asyncio.gather(
                    *(client.send(game_over) for client in recipients),
                    return_exceptions=True,
                )

        await asyncio.sleep(1 / BROADCAST_HZ)


async def main():
    import websockets

    print(f"BREACH server listening on ws://{SERVER_HOST}:{SERVER_PORT}")
    async with websockets.serve(connection_handler, SERVER_HOST, SERVER_PORT):
        await broadcast_loop()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nServer stopped")
