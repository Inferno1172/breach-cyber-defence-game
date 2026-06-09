import asyncio
import json
import math
import time
import uuid

from challenges import CHALLENGES
from config import (
    BROADCAST_HZ,
    GAME_DURATION_SECONDS,
    INTERACTION_RANGE,
    MAX_X,
    MAX_Y,
    MIN_PLAYERS,
    MIN_X,
    MIN_Y,
    NORMAL_TERMINALS,
    PRESSURE_PAD_RADIUS,
    PRESSURE_PADS,
    ROLE_COLORS,
    SERVER_HOST,
    SERVER_PORT,
    SPAWN_POINTS,
    TERMINALS,
    WALKABLE_AREAS,
)


clients = {}
players = {}
tasks = {terminal_id: False for terminal_id in TERMINALS}
breach_meter = 0
game_started_at = None
game_status = "lobby"
pad_unlock_completed = False


def current_timer():
    if game_started_at is None:
        return GAME_DURATION_SECONDS
    elapsed = time.monotonic() - game_started_at
    return max(0, GAME_DURATION_SECONDS - int(elapsed))


def normal_tasks_complete():
    return all(tasks[terminal_id] for terminal_id in NORMAL_TERMINALS)


def core_unlocked():
    return normal_tasks_complete() and pad_unlock_completed


def pad_state():
    occupants = {}
    for pad_id, pad in PRESSURE_PADS.items():
        occupants[pad_id] = [
            player_id
            for player_id, player in players.items()
            if math.hypot(player["x"] - pad["x"], player["y"] - pad["y"])
            <= PRESSURE_PAD_RADIUS
        ]
    return occupants


def update_pressure_pads():
    global pad_unlock_completed
    occupants = pad_state()
    if not pad_unlock_completed:
        left_players = set(occupants["pad_left"])
        right_players = set(occupants["pad_right"])
        if any(left_id != right_id for left_id in left_players for right_id in right_players):
            pad_unlock_completed = True
    return occupants


def public_state():
    occupants = update_pressure_pads() if game_status == "playing" else pad_state()
    return {
        "players": players,
        "tasks": tasks,
        "timer": current_timer(),
        "breach_meter": breach_meter,
        "status": game_status,
        "minimum_players": MIN_PLAYERS,
        "pad_occupants": occupants,
        "pad_unlock_completed": pad_unlock_completed,
        "core_unlocked": core_unlocked(),
    }


async def send(websocket, message):
    try:
        await websocket.send(json.dumps(message))
    except Exception:
        pass


async def send_error(websocket, message):
    await send(websocket, {"type": "error", "message": message})


def terminal_in_range(player, terminal_id):
    terminal = TERMINALS[terminal_id]
    return math.hypot(player["x"] - terminal["x"], player["y"] - terminal["y"]) <= INTERACTION_RANGE


def spawn_position(index):
    return SPAWN_POINTS[index % len(SPAWN_POINTS)]


def point_in_rect(x, y, rect):
    rect_x, rect_y, width, height = rect
    return rect_x <= x <= rect_x + width and rect_y <= y <= rect_y + height


def walkable_position(x, y):
    return any(point_in_rect(x, y, rect) for rect in WALKABLE_AREAS)


def clamp_position(x, y):
    return max(MIN_X, min(MAX_X, x)), max(MIN_Y, min(MAX_Y, y))


def move_player(player, dx, dy):
    proposed_x, proposed_y = clamp_position(player["x"] + dx, player["y"] + dy)
    if walkable_position(proposed_x, proposed_y):
        player["x"] = proposed_x
        player["y"] = proposed_y
        return

    proposed_x, current_y = clamp_position(player["x"] + dx, player["y"])
    if walkable_position(proposed_x, current_y):
        player["x"] = proposed_x

    current_x, proposed_y = clamp_position(player["x"], player["y"] + dy)
    if walkable_position(current_x, proposed_y):
        player["y"] = proposed_y


def start_game_if_ready():
    global game_started_at, game_status
    eligible = [
        player
        for player in players.values()
        if player["joined"] and player["role"]
    ]
    if (
        game_status == "lobby"
        and len(eligible) >= MIN_PLAYERS
        and len(eligible) == len(players)
        and all(player["ready"] for player in eligible)
    ):
        game_status = "playing"
        game_started_at = time.monotonic()


def reset_state():
    global breach_meter, game_started_at, game_status, pad_unlock_completed
    breach_meter = 0
    game_started_at = None
    game_status = "lobby"
    pad_unlock_completed = False
    for terminal_id in tasks:
        tasks[terminal_id] = False
    for index, player in enumerate(players.values()):
        player["x"], player["y"] = spawn_position(index)
        player["ready"] = False


async def handle_message(websocket, player_id, message):
    global breach_meter

    message_type = message.get("type")
    player = players[player_id]

    if message_type == "join":
        if game_status != "lobby":
            await send_error(websocket, "A game is already in progress.")
            return
        name = str(message.get("name", "Player")).strip()[:20]
        player["name"] = name or "Player"
        player["joined"] = True
        start_game_if_ready()

    elif message_type == "select_role":
        if game_status != "lobby":
            await send_error(websocket, "Roles can only be changed in the lobby.")
            return
        role = message.get("role")
        if role not in ROLE_COLORS:
            await send_error(websocket, "Unknown role.")
            return
        player["role"] = role
        player["color"] = ROLE_COLORS[role]
        player["ready"] = False
        start_game_if_ready()

    elif message_type == "ready":
        if game_status != "lobby":
            return
        if not player["joined"] or not player["role"]:
            await send_error(websocket, "Enter a name and choose a role first.")
            return
        player["ready"] = bool(message.get("ready", True))
        start_game_if_ready()

    elif message_type == "move":
        if game_status != "playing":
            return
        try:
            dx = max(-8.0, min(8.0, float(message.get("dx", 0))))
            dy = max(-8.0, min(8.0, float(message.get("dy", 0))))
        except (TypeError, ValueError):
            await send_error(websocket, "Movement must be numeric.")
            return
        move_player(player, dx, dy)
        update_pressure_pads()

    elif message_type == "interact":
        terminal_id = message.get("terminal_id")
        if terminal_id not in CHALLENGES:
            await send_error(websocket, "Unknown terminal.")
            return
        if game_status != "playing":
            await send_error(websocket, "Tasks are only available during the game.")
            return
        if terminal_id == "terminal_core" and not core_unlocked():
            await send_error(
                websocket,
                "Core Server locked: complete all terminals and activate both pads.",
            )
            return
        if tasks[terminal_id]:
            await send_error(websocket, "That terminal is already complete.")
            return
        if not terminal_in_range(player, terminal_id):
            await send_error(websocket, "Move closer to the terminal.")
            return

        challenge = CHALLENGES[terminal_id]
        role_bonus = bool(challenge["role"] and player["role"] == challenge["role"])
        await send(
            websocket,
            {
                "type": "task_opened",
                "terminal_id": terminal_id,
                "title": challenge["title"],
                "question": challenge["question"],
                "hint": challenge["hint"] if role_bonus else "",
                "role_bonus": role_bonus,
            },
        )

    elif message_type == "submit_answer":
        terminal_id = message.get("terminal_id")
        if terminal_id not in CHALLENGES:
            await send_error(websocket, "Unknown terminal.")
            return
        if game_status != "playing" or tasks[terminal_id]:
            await send_error(websocket, "That task is no longer available.")
            return
        if terminal_id == "terminal_core" and not core_unlocked():
            await send_error(websocket, "The Core Server is still locked.")
            return
        if not terminal_in_range(player, terminal_id):
            await send_error(websocket, "You moved too far from the terminal.")
            return

        challenge = CHALLENGES[terminal_id]
        expected = challenge["answer"].strip().casefold()
        answer = str(message.get("answer", "")).strip().casefold()
        correct = answer == expected
        role_bonus = bool(challenge["role"] and player["role"] == challenge["role"])
        penalty = 5 if role_bonus else 10
        if correct:
            tasks[terminal_id] = True
            breach_meter = max(0, breach_meter - 15)
        else:
            breach_meter = min(100, breach_meter + penalty)
        await send(
            websocket,
            {
                "type": "task_result",
                "terminal_id": terminal_id,
                "correct": correct,
                "message": (
                    "Task completed!"
                    if correct
                    else f"Wrong answer. Breach increased by {penalty}."
                ),
            },
        )

    elif message_type == "reset_game":
        reset_state()

    else:
        await send_error(websocket, "Unknown message type.")


async def connection_handler(websocket):
    player_id = uuid.uuid4().hex[:8]
    spawn_index = len(players)
    spawn_x, spawn_y = spawn_position(spawn_index)
    players[player_id] = {
        "id": player_id,
        "name": "Player",
        "x": spawn_x,
        "y": spawn_y,
        "role": "",
        "color": (220, 220, 220),
        "ready": False,
        "joined": False,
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
        start_game_if_ready()
        print(f"Player {player_id} disconnected")


async def broadcast_loop():
    global game_status

    while True:
        state = public_state()
        result = None
        if game_status == "playing":
            if tasks["terminal_core"]:
                game_status = "win"
                result = "win"
            elif state["timer"] <= 0 or breach_meter >= 100:
                game_status = "loss"
                result = "loss"

        if clients:
            recipients = list(clients.values())
            state_message = json.dumps({"type": "state_update", "state": public_state()})
            await asyncio.gather(
                *(client.send(state_message) for client in recipients),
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
