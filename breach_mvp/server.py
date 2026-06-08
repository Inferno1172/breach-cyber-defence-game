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
    MIN_X,
    MIN_Y,
    ROLE_COLORS,
    SERVER_HOST,
    SERVER_PORT,
    TERMINALS,
)


clients = {}
players = {}
tasks = {terminal_id: False for terminal_id in TERMINALS}
breach_meter = 0
game_started_at = time.monotonic()
game_status = "playing"


def public_state():
    elapsed = time.monotonic() - game_started_at
    timer = max(0, GAME_DURATION_SECONDS - int(elapsed))
    return {
        "players": players,
        "tasks": tasks,
        "timer": timer,
        "breach_meter": breach_meter,
        "status": game_status,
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


def reset_state():
    global breach_meter, game_started_at, game_status
    breach_meter = 0
    game_started_at = time.monotonic()
    game_status = "playing"
    for terminal_id in tasks:
        tasks[terminal_id] = False
    for index, player in enumerate(players.values()):
        player["x"] = 100 + (index % 6) * 45
        player["y"] = 500 + (index // 6) * 45
        player["ready"] = False


async def handle_message(websocket, player_id, message):
    global breach_meter, game_status

    message_type = message.get("type")
    player = players[player_id]

    if message_type == "join":
        name = str(message.get("name", "Player")).strip()[:20]
        player["name"] = name or "Player"

    elif message_type == "select_role":
        role = message.get("role")
        if role not in ROLE_COLORS:
            await send_error(websocket, "Unknown role.")
            return
        player["role"] = role
        player["color"] = ROLE_COLORS[role]

    elif message_type == "ready":
        player["ready"] = bool(message.get("ready", True))

    elif message_type == "move":
        if game_status != "playing":
            return
        try:
            dx = max(-8.0, min(8.0, float(message.get("dx", 0))))
            dy = max(-8.0, min(8.0, float(message.get("dy", 0))))
        except (TypeError, ValueError):
            await send_error(websocket, "Movement must be numeric.")
            return
        player["x"] = max(MIN_X, min(MAX_X, player["x"] + dx))
        player["y"] = max(MIN_Y, min(MAX_Y, player["y"] + dy))

    elif message_type == "interact":
        terminal_id = message.get("terminal_id")
        if terminal_id not in CHALLENGES:
            await send_error(websocket, "Unknown terminal.")
            return
        if game_status != "playing":
            await send_error(websocket, "The game is over. Press R to reset.")
            return
        if tasks[terminal_id]:
            await send_error(websocket, "That terminal is already complete.")
            return
        if not terminal_in_range(player, terminal_id):
            await send_error(websocket, "Move closer to the terminal.")
            return

        challenge = CHALLENGES[terminal_id]
        await send(
            websocket,
            {
                "type": "task_opened",
                "terminal_id": terminal_id,
                "title": challenge["title"],
                "question": challenge["question"],
                "hint": challenge["hint"],
                "role_bonus": player["role"] == challenge["role"],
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
        if not terminal_in_range(player, terminal_id):
            await send_error(websocket, "You moved too far from the terminal.")
            return

        expected = CHALLENGES[terminal_id]["answer"].strip().casefold()
        answer = str(message.get("answer", "")).strip().casefold()
        correct = answer == expected
        if correct:
            tasks[terminal_id] = True
            breach_meter = max(0, breach_meter - 15)
        else:
            breach_meter = min(100, breach_meter + 10)
        await send(
            websocket,
            {
                "type": "task_result",
                "terminal_id": terminal_id,
                "correct": correct,
                "message": "Task completed!" if correct else "Wrong answer. Breach increased.",
            },
        )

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
        "y": 500 + (spawn_index // 6) * 45,
        "role": "",
        "color": (220, 220, 220),
        "ready": False,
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
        print(f"Player {player_id} disconnected")


async def broadcast_loop():
    global game_status

    while True:
        state = public_state()
        result = None
        if game_status == "playing":
            if all(tasks.values()):
                game_status = "win"
                result = "win"
            elif state["timer"] <= 0 or breach_meter >= 100:
                game_status = "loss"
                result = "loss"

        if clients:
            state_message = json.dumps({"type": "state_update", "state": public_state()})
            recipients = list(clients.values())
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
