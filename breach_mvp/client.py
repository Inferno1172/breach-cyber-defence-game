import asyncio
import json
from pathlib import Path
import queue
import sys
import threading
import time

import pygame
import websockets

from challenges import generate_handbook
from config import (
    INTERACTION_RANGE,
    KILL_RANGE,
    NORMAL_TERMINALS,
    PLAYER_RADIUS,
    PLAYER_SPEED,
    PRESSURE_PAD_RADIUS,
    PRESSURE_PADS,
    RECOVERY_TASK,
    ROLE_COLORS,
    SERVER_PORT,
    TERMINAL_HEIGHT,
    TERMINAL_WIDTH,
    TERMINALS,
    WINDOW_HEIGHT,
    WINDOW_WIDTH,
)


BG = (12, 17, 27)
PANEL = (23, 31, 46)
TEXT = (232, 237, 245)
MUTED = (150, 163, 184)
GREEN = (65, 220, 130)
RED = (245, 90, 90)
YELLOW = (245, 205, 80)
ORANGE = (255, 165, 80)
CARET_BLINK_SECONDS = 0.45
SPRITE_HEIGHT = 72
IDLE_ANIMATION_FPS = 7
RUN_ANIMATION_FPS = 12
FIX_ANIMATION_FPS = 10
POSITION_SMOOTHING = 18
SPRITE_ROOT = Path(__file__).resolve().parent / "assets" / "sprites" / "engineer"
MANUAL_BUTTON_RECT = pygame.Rect(WINDOW_WIDTH - 150, WINDOW_HEIGHT - 54, 130, 36)
ACTIONS_BUTTON_RECT = pygame.Rect(WINDOW_WIDTH - 150, WINDOW_HEIGHT - 96, 130, 36)


class NetworkClient:
    def __init__(self, uri):
        self.uri = uri
        self.incoming = queue.Queue()
        self.outgoing = queue.Queue()
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()

    def send(self, message):
        self.outgoing.put(message)

    def close(self):
        self.stop_event.set()

    def _run(self):
        asyncio.run(self._network_loop())

    async def _network_loop(self):
        try:
            async with websockets.connect(self.uri) as websocket:
                self.incoming.put({"type": "connection", "connected": True})

                async def receive():
                    async for raw_message in websocket:
                        self.incoming.put(json.loads(raw_message))

                async def transmit():
                    while not self.stop_event.is_set():
                        try:
                            message = self.outgoing.get_nowait()
                        except queue.Empty:
                            await asyncio.sleep(0.01)
                            continue
                        await websocket.send(json.dumps(message))

                receiver = asyncio.create_task(receive())
                sender = asyncio.create_task(transmit())
                done, pending = await asyncio.wait(
                    [receiver, sender], return_when=asyncio.FIRST_COMPLETED
                )
                for task in pending:
                    task.cancel()
                for task in done:
                    task.result()
        except Exception as exc:
            self.incoming.put(
                {"type": "connection", "connected": False, "message": str(exc)}
            )


def server_uri(argument):
    if argument.startswith(("ws://", "wss://")):
        return argument
    return f"ws://{argument}:{SERVER_PORT}"


def draw_text(surface, font, text, color, x, y, center=False):
    rendered = font.render(text, True, color)
    rect = rendered.get_rect()
    if center:
        rect.center = (x, y)
    else:
        rect.topleft = (x, y)
    surface.blit(rendered, rect)


def draw_typing_indicator(surface, font, text, x, y, color, now):
    if int(now / CARET_BLINK_SECONDS) % 2:
        return
    text_width = font.size(text)[0]
    caret_rect = pygame.Rect(
        x + text_width + 3,
        y + 2,
        2,
        font.get_height() - 4,
    )
    pygame.draw.rect(surface, color, caret_rect)


def load_animation_frames(folder_name, prefix, include_narrow=False):
    images = []
    folder = SPRITE_ROOT / folder_name
    for path in sorted(folder.glob(f"{prefix}*.png")):
        image = pygame.image.load(str(path)).convert_alpha()
        width, height = image.get_size()
        if height < 10 or (width < 10 and not include_narrow):
            continue
        images.append(image)

    if not images:
        return []

    target_width = max(
        max(1, int(image.get_width() * (SPRITE_HEIGHT / image.get_height())))
        for image in images
    )
    frames = []
    for image in images:
        width, height = image.get_size()
        scale = SPRITE_HEIGHT / height
        size = (max(1, int(width * scale)), SPRITE_HEIGHT)
        frame = pygame.transform.smoothscale(image, size)
        if frame.get_width() < target_width:
            padded = pygame.Surface((target_width, SPRITE_HEIGHT), pygame.SRCALPHA)
            padded.blit(frame, ((target_width - frame.get_width()) // 2, 0))
            frame = padded
        frames.append(frame)
    return frames


def load_player_sprites():
    sprites = {
        "idle": load_animation_frames("idle", "idle"),
        "run": load_animation_frames("run", "run"),
        "fix": load_animation_frames("fix", "fix", include_narrow=True),
    }
    if not sprites["idle"] or not sprites["run"] or not sprites["fix"]:
        print("Sprite frames missing; falling back to circle players.")
    return sprites


def update_player_visuals(visuals, players, dt, now):
    for missing_id in set(visuals) - set(players):
        del visuals[missing_id]

    smoothing = 1 - pow(2.718281828, -POSITION_SMOOTHING * dt)
    for player_id, player in players.items():
        target_x = float(player["x"])
        target_y = float(player["y"])
        visual = visuals.setdefault(
            player_id,
            {
                "x": target_x,
                "y": target_y,
                "target_x": target_x,
                "target_y": target_y,
                "facing": 1,
                "moving_until": 0,
                "fixing": False,
                "fixing_started_at": 0,
            },
        )
        target_dx = target_x - visual["target_x"]
        target_dy = target_y - visual["target_y"]
        if abs(target_dx) > 0.2 or abs(target_dy) > 0.2:
            visual["moving_until"] = now + 0.18
            if abs(target_dx) > 0.1:
                visual["facing"] = 1 if target_dx > 0 else -1

        visual["target_x"] = target_x
        visual["target_y"] = target_y
        visual["x"] += (target_x - visual["x"]) * smoothing
        visual["y"] += (target_y - visual["y"]) * smoothing


def set_player_fixing(visuals, player_id, is_fixing, now):
    visual = visuals.get(player_id)
    if not visual:
        return
    visual["fixing"] = is_fixing
    if is_fixing:
        visual["fixing_started_at"] = now


def draw_player(surface, sprites, small_font, player, visual, is_current, now):
    color = tuple(player.get("color", (220, 220, 220)))
    position = (int(visual["x"]), int(visual["y"]))
    moving = (
        now < visual["moving_until"]
        or abs(visual["target_x"] - visual["x"]) > 1.0
        or abs(visual["target_y"] - visual["y"]) > 1.0
    )
    fixing = visual.get("fixing", False)
    animation = "fix" if fixing else ("run" if moving else "idle")
    frames = sprites.get(animation) or sprites.get("idle") or []

    if frames:
        if fixing:
            elapsed = now - visual.get("fixing_started_at", now)
            frame = frames[int(elapsed * FIX_ANIMATION_FPS) % len(frames)]
        elif moving:
            frame = frames[int(now * RUN_ANIMATION_FPS) % len(frames)]
        else:
            frame = frames[0]
        if visual["facing"] < 0:
            frame = pygame.transform.flip(frame, True, False)
        rect = frame.get_rect(midbottom=(position[0], position[1] + PLAYER_RADIUS))
        shadow_rect = pygame.Rect(0, 0, 44, 12)
        shadow_rect.center = (position[0], position[1] + PLAYER_RADIUS - 3)
        pygame.draw.ellipse(surface, (4, 8, 14), shadow_rect)
        surface.blit(frame, rect)
    else:
        pygame.draw.circle(surface, color, position, PLAYER_RADIUS)
        if is_current:
            pygame.draw.circle(surface, TEXT, position, PLAYER_RADIUS + 5, 3)

    label = player["name"] + (" (YOU)" if is_current else "")
    draw_text(
        surface,
        small_font,
        label,
        TEXT,
        position[0],
        position[1] - 62,
        center=True,
    )
    draw_text(
        surface,
        small_font,
        player.get("life_state") or player.get("specialty") or "Choosing specialty",
        MUTED,
        position[0],
        position[1] - 46,
        center=True,
    )


def wrapped_lines(font, text, max_width):
    words = text.split()
    lines = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if font.size(candidate)[0] <= max_width:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def task_completed(task):
    return bool(task.get("completed")) if isinstance(task, dict) else bool(task)


def nearest_terminal(player, state):
    if not player:
        return None
    best_id = None
    best_distance = float("inf")
    for terminal_id, terminal in TERMINALS.items():
        dx = player["x"] - terminal["x"]
        dy = player["y"] - terminal["y"]
        distance = (dx * dx + dy * dy) ** 0.5
        if distance < best_distance:
            best_id = terminal_id
            best_distance = distance
    recovery = state.get("recovery_task", {})
    if recovery.get("active"):
        dx = player["x"] - recovery["x"]
        dy = player["y"] - recovery["y"]
        distance = (dx * dx + dy * dy) ** 0.5
        if distance < best_distance:
            best_id = "recovery_task"
            best_distance = distance
    return best_id if best_distance <= INTERACTION_RANGE else None


def nearest_normal_task(player):
    if not player:
        return None
    best_id = None
    best_distance = float("inf")
    for terminal_id in NORMAL_TERMINALS:
        terminal = TERMINALS[terminal_id]
        dx = player["x"] - terminal["x"]
        dy = player["y"] - terminal["y"]
        distance = (dx * dx + dy * dy) ** 0.5
        if distance < best_distance:
            best_id = terminal_id
            best_distance = distance
    return best_id if best_distance <= INTERACTION_RANGE else None


def nearest_ghost(player, players):
    if not player:
        return None
    best_id = None
    best_distance = float("inf")
    for other_id, other in players.items():
        if other_id == player.get("id") or other.get("life_state") not in ("ghost", "angel"):
            continue
        dx = player["x"] - other["x"]
        dy = player["y"] - other["y"]
        distance = (dx * dx + dy * dy) ** 0.5
        if distance < best_distance:
            best_id = other_id
            best_distance = distance
    return best_id if best_distance <= 65 else None


def nearest_kill_target(player, players):
    if not player:
        return None
    best_id = None
    best_distance = float("inf")
    for other_id, other in players.items():
        if other_id == player.get("id"):
            continue
        if other.get("life_state") != "alive" or other.get("social_role") != "crewmate":
            continue
        dx = player["x"] - other["x"]
        dy = player["y"] - other["y"]
        distance = (dx * dx + dy * dy) ** 0.5
        if distance < best_distance:
            best_id = other_id
            best_distance = distance
    return best_id if best_distance <= KILL_RANGE else None


def sabotage_options(state):
    return [
        terminal_id
        for terminal_id in NORMAL_TERMINALS
        if not task_completed(state.get("tasks", {}).get(terminal_id, {}))
    ]


def main():
    host = sys.argv[1] if len(sys.argv) > 1 else "localhost"
    uri = server_uri(host)
    network = NetworkClient(uri)
    network.start()

    pygame.init()
    screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT))
    pygame.display.set_caption("BREACH Multiplayer MVP")
    sprites = load_player_sprites()
    clock = pygame.time.Clock()
    title_font = pygame.font.SysFont("consolas", 36, bold=True)
    font = pygame.font.SysFont("consolas", 20)
    small_font = pygame.font.SysFont("consolas", 15)
    handbook = generate_handbook()

    screen_name = "name"
    name = "Player"
    connected = False
    player_id = None
    selected_role = ""
    state = {
        "players": {},
        "tasks": {terminal_id: False for terminal_id in TERMINALS},
        "timer": 300,
        "breach_meter": 0,
        "status": "lobby",
        "minimum_players": 2,
        "difficulties": ("easy", "medium", "hard"),
        "difficulty_votes": {"easy": 0, "medium": 0, "hard": 0},
        "selected_difficulty": None,
        "vote_result_seconds": 3,
        "vote_result_tied": False,
        "vote_result_tied_options": [],
        "pad_occupants": {pad_id: [] for pad_id in PRESSURE_PADS},
        "pad_unlock_completed": False,
        "core_unlocked": False,
        "phase": "lobby",
        "result": None,
        "known_fragments": [],
        "global_progress": 0,
        "recovery_task": {"active": False, "holder": None},
        "bodies": {},
        "manual_disabled_remaining": 0,
    }
    popup = None
    answer = ""
    manual_open = False
    actions_open = False
    sabotage_menu_open = False
    notice = f"Connecting to {uri}..."
    notice_color = MUTED
    notice_until = 0
    last_move_sent = 0.0
    player_visuals = {}
    last_frame_time = time.monotonic()
    running = True

    while running:
        now = time.monotonic()
        dt = min(0.05, now - last_frame_time)
        last_frame_time = now
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if MANUAL_BUTTON_RECT.collidepoint(event.pos):
                    if state.get("manual_disabled_remaining", 0) > 0:
                        notice = f"Manual disabled: {state['manual_disabled_remaining']}s"
                        notice_color = RED
                        notice_until = now + 2
                    else:
                        manual_open = not manual_open
                        actions_open = False
                elif ACTIONS_BUTTON_RECT.collidepoint(event.pos):
                    actions_open = not actions_open
                    manual_open = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    if sabotage_menu_open:
                        sabotage_menu_open = False
                    elif actions_open:
                        actions_open = False
                    elif manual_open:
                        manual_open = False
                    elif popup:
                        popup = None
                        answer = ""
                        set_player_fixing(player_visuals, player_id, False, now)
                    else:
                        running = False
                elif state["status"] in ("win", "loss") and event.key == pygame.K_r:
                    network.send({"type": "reset_game"})
                    popup = None
                    set_player_fixing(player_visuals, player_id, False, now)
                elif popup:
                    if event.key == pygame.K_RETURN:
                        if popup.get("kind") == "flag":
                            network.send({"type": "submit_flag", "flag": answer})
                        else:
                            network.send(
                                {
                                    "type": "submit_answer",
                                    "terminal_id": popup["terminal_id"],
                                    "answer": answer,
                                }
                            )
                    elif event.key in (pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4):
                        index = event.key - pygame.K_1
                        options = popup.get("options", [])
                        if index < len(options):
                            answer = chr(ord("a") + index)
                            network.send(
                                {
                                    "type": "submit_answer",
                                    "terminal_id": popup["terminal_id"],
                                    "answer": answer,
                                }
                            )
                    elif event.key == pygame.K_BACKSPACE:
                        answer = answer[:-1]
                    elif event.unicode.isprintable() and len(answer) < 60:
                        answer += event.unicode
                elif screen_name == "name":
                    if event.key == pygame.K_RETURN and connected:
                        network.send({"type": "join", "name": name})
                        screen_name = "role"
                    elif event.key == pygame.K_BACKSPACE:
                        name = name[:-1]
                    elif event.unicode.isprintable() and len(name) < 20:
                        if name == "Player":
                            name = ""
                        name += event.unicode
                elif screen_name == "role" and event.key in (
                    pygame.K_1,
                    pygame.K_2,
                    pygame.K_3,
                ):
                    roles = {
                        pygame.K_1: "Python Engineer",
                        pygame.K_2: "Cryptographer",
                        pygame.K_3: "Network Analyst",
                    }
                    selected_role = roles[event.key]
                    network.send({"type": "select_role", "role": selected_role})
                    screen_name = "lobby"
                elif screen_name == "lobby" and event.key == pygame.K_SPACE:
                    player = state["players"].get(player_id, {})
                    network.send(
                        {"type": "ready", "ready": not player.get("ready", False)}
                    )
                elif screen_name == "vote" and event.key in (
                    pygame.K_1,
                    pygame.K_2,
                    pygame.K_3,
                ):
                    difficulties = {
                        pygame.K_1: "easy",
                        pygame.K_2: "medium",
                        pygame.K_3: "hard",
                    }
                    network.send(
                        {
                            "type": "difficulty_vote",
                            "difficulty": difficulties[event.key],
                        }
                    )
                elif screen_name == "game" and event.key == pygame.K_F1:
                    if state.get("manual_disabled_remaining", 0) > 0:
                        notice = f"Manual disabled: {state['manual_disabled_remaining']}s"
                        notice_color = RED
                        notice_until = now + 2
                    else:
                        manual_open = not manual_open
                        actions_open = False
                elif screen_name == "game" and event.key == pygame.K_TAB:
                    actions_open = not actions_open
                    manual_open = False
                elif screen_name == "game" and sabotage_menu_open:
                    if event.key == pygame.K_x:
                        sabotage_menu_open = False
                    elif pygame.K_1 <= event.key <= pygame.K_9:
                        options = sabotage_options(state)
                        index = event.key - pygame.K_1
                        if index < len(options):
                            network.send(
                                {"type": "sabotage_task", "terminal_id": options[index]}
                            )
                            sabotage_menu_open = False
                elif screen_name == "game" and event.key == pygame.K_e:
                    player = state["players"].get(player_id)
                    terminal_id = nearest_terminal(player, state)
                    if terminal_id:
                        set_player_fixing(player_visuals, player_id, True, now)
                        network.send({"type": "interact", "terminal_id": terminal_id})
                    else:
                        notice = "Move within 80 pixels of a terminal."
                        notice_color = YELLOW
                        notice_until = now + 2
                elif screen_name == "game" and event.key == pygame.K_k:
                    target_id = nearest_kill_target(
                        state["players"].get(player_id), state["players"]
                    )
                    network.send({"type": "kill", "target_id": target_id})
                elif screen_name == "game" and event.key == pygame.K_x:
                    me = state["players"].get(player_id, {})
                    if me.get("social_role") == "impostor" and me.get("life_state") == "alive":
                        sabotage_menu_open = not sabotage_menu_open
                elif screen_name == "game" and event.key == pygame.K_v:
                    player = state["players"].get(player_id)
                    network.send(
                        {
                            "type": "revive",
                            "target_id": nearest_ghost(player, state["players"]),
                        }
                    )
                elif screen_name == "game" and event.key == pygame.K_h:
                    network.send({"type": "angel_hint"})

        while True:
            try:
                message = network.incoming.get_nowait()
            except queue.Empty:
                break

            message_type = message.get("type")
            if message_type == "connection":
                connected = message["connected"]
                notice = (
                    f"Connected to {uri}"
                    if connected
                    else f"Disconnected: {message.get('message', 'server unavailable')}"
                )
                notice_color = GREEN if connected else RED
                notice_until = now + 4
            elif message_type == "welcome":
                player_id = message["player_id"]
            elif message_type == "state_update":
                state = message["state"]
                if state.get("manual_disabled_remaining", 0) > 0:
                    manual_open = False
                phase = state.get("phase", state["status"])
                if phase == "playing":
                    screen_name = "game"
                elif phase == "vote_results":
                    screen_name = "vote_results"
                elif phase == "voting":
                    screen_name = "vote"
                elif phase == "lobby" and screen_name in (
                    "game",
                    "vote",
                    "vote_results",
                ):
                    screen_name = "lobby"
            elif message_type == "task_opened":
                popup = message
                answer = ""
                set_player_fixing(player_visuals, player_id, True, now)
            elif message_type == "task_result":
                notice = message["message"]
                notice_color = GREEN if message["correct"] else RED
                notice_until = now + 3
                if message["correct"]:
                    popup = None
                    answer = ""
                    set_player_fixing(player_visuals, player_id, False, now)
            elif message_type == "hint":
                notice = message["message"]
                notice_color = GREEN
                notice_until = now + 5
            elif message_type == "error":
                notice = message["message"]
                notice_color = RED
                notice_until = now + 3
                set_player_fixing(player_visuals, player_id, False, now)
            elif message_type == "game_over":
                state["result"] = message["result"]
                state["phase"] = "game_over"
                state["status"] = "win" if message["result"] == "crewmate_win" else "loss"
                popup = None
                set_player_fixing(player_visuals, player_id, False, now)

        if screen_name == "game" and not popup and state.get("phase") == "playing":
            keys = pygame.key.get_pressed()
            dx = (keys[pygame.K_d] or keys[pygame.K_RIGHT]) - (
                keys[pygame.K_a] or keys[pygame.K_LEFT]
            )
            dy = (keys[pygame.K_s] or keys[pygame.K_DOWN]) - (
                keys[pygame.K_w] or keys[pygame.K_UP]
            )
            if (dx or dy) and now - last_move_sent >= 1 / 30:
                if dx and dy:
                    dx *= 0.707
                    dy *= 0.707
                network.send(
                    {
                        "type": "move",
                        "dx": dx * PLAYER_SPEED,
                        "dy": dy * PLAYER_SPEED,
                    }
                )
                last_move_sent = now
        update_player_visuals(player_visuals, state["players"], dt, now)

        screen.fill(BG)
        if screen_name == "name":
            draw_text(
                screen, title_font, "BREACH", TEXT, WINDOW_WIDTH // 2, 180, center=True
            )
            draw_text(
                screen,
                font,
                "Networking MVP",
                MUTED,
                WINDOW_WIDTH // 2,
                225,
                center=True,
            )
            draw_text(screen, font, "Player name:", TEXT, 300, 310)
            pygame.draw.rect(screen, PANEL, (300, 345, 400, 48), border_radius=5)
            pygame.draw.rect(screen, (75, 100, 140), (300, 345, 400, 48), 2, 5)
            draw_text(screen, font, name or "", TEXT, 315, 357)
            draw_typing_indicator(screen, font, name or "", 315, 357, TEXT, now)
            prompt = "Press Enter to continue" if connected else "Waiting for server..."
            draw_text(
                screen, font, prompt, MUTED, WINDOW_WIDTH // 2, 440, center=True
            )

        elif screen_name == "role":
            draw_text(
                screen,
                title_font,
                "Choose Your Role",
                TEXT,
                WINDOW_WIDTH // 2,
                150,
                center=True,
            )
            roles = list(ROLE_COLORS.items())
            for index, (role, color) in enumerate(roles, start=1):
                y = 245 + (index - 1) * 90
                pygame.draw.rect(screen, PANEL, (260, y, 480, 62), border_radius=6)
                pygame.draw.rect(screen, color, (260, y, 480, 62), 2, 6)
                draw_text(screen, font, f"{index}  {role}", TEXT, 290, y + 18)

        elif screen_name == "lobby":
            draw_text(
                screen,
                title_font,
                "Mission Lobby",
                TEXT,
                WINDOW_WIDTH // 2,
                105,
                center=True,
            )
            draw_text(
                screen,
                font,
                "All connected players must be ready",
                MUTED,
                WINDOW_WIDTH // 2,
                150,
                center=True,
            )
            players = list(state["players"].values())
            for index, player in enumerate(players):
                y = 205 + index * 62
                color = tuple(player.get("color", MUTED))
                pygame.draw.rect(screen, PANEL, (220, y, 560, 48), border_radius=5)
                pygame.draw.rect(screen, color, (220, y, 560, 48), 2, 5)
                draw_text(screen, font, player["name"], TEXT, 240, y + 12)
                draw_text(
                    screen,
                    small_font,
                    player.get("role") or "Choosing role",
                    MUTED,
                    440,
                    y + 15,
                )
                ready_text = "READY" if player.get("ready") else "NOT READY"
                ready_color = GREEN if player.get("ready") else YELLOW
                draw_text(screen, small_font, ready_text, ready_color, 660, y + 15)

            own_player = state["players"].get(player_id, {})
            enough_players = len(players) >= state.get("minimum_players", 2)
            if not enough_players:
                prompt = (
                    f"Waiting for players ({len(players)}/"
                    f"{state.get('minimum_players', 2)})"
                )
                prompt_color = YELLOW
            elif own_player.get("ready"):
                prompt = "You are ready. Press SPACE to cancel."
                prompt_color = GREEN
            else:
                prompt = "Press SPACE when ready"
                prompt_color = TEXT
            draw_text(
                screen,
                font,
                prompt,
                prompt_color,
                WINDOW_WIDTH // 2,
                585,
                center=True,
            )
            draw_text(
                screen,
                small_font,
                f"Your role: {selected_role}",
                MUTED,
                WINDOW_WIDTH // 2,
                625,
                center=True,
            )

        elif screen_name == "vote":
            draw_text(
                screen,
                title_font,
                "Vote Difficulty",
                TEXT,
                WINDOW_WIDTH // 2,
                115,
                center=True,
            )
            draw_text(
                screen,
                font,
                "Everyone is ready. Choose the question difficulty.",
                MUTED,
                WINDOW_WIDTH // 2,
                160,
                center=True,
            )
            vote_options = [
                ("easy", "EASY", "Simple fundamentals"),
                ("medium", "MEDIUM", "Slightly trickier prompts"),
                ("hard", "HARD", "More demanding incident clues"),
            ]
            own_vote = state["players"].get(player_id, {}).get("difficulty_vote", "")
            for index, (difficulty, label, description) in enumerate(vote_options, start=1):
                y = 240 + (index - 1) * 85
                vote_count = state.get("difficulty_votes", {}).get(difficulty, 0)
                selected = own_vote == difficulty
                color = GREEN if selected else (80, 120, 175)
                pygame.draw.rect(screen, PANEL, (230, y, 540, 62), border_radius=6)
                pygame.draw.rect(screen, color, (230, y, 540, 62), 3, 6)
                draw_text(screen, font, f"{index}  {label}", TEXT, 260, y + 12)
                draw_text(screen, small_font, description, MUTED, 260, y + 38)
                draw_text(
                    screen,
                    font,
                    f"{vote_count}",
                    color,
                    720,
                    y + 20,
                    center=True,
                )
            voted = sum(1 for player in state["players"].values() if player.get("difficulty_vote"))
            total = len(state["players"])
            prompt = (
                f"Your vote: {own_vote.upper()}"
                if own_vote
                else "Press 1, 2, or 3 to vote"
            )
            draw_text(
                screen,
                font,
                prompt,
                GREEN if own_vote else TEXT,
                WINDOW_WIDTH // 2,
                555,
                center=True,
            )
            draw_text(
                screen,
                small_font,
                f"Votes received: {voted}/{total}",
                MUTED,
                WINDOW_WIDTH // 2,
                590,
                center=True,
            )
            draw_text(
                screen,
                small_font,
                "If tied, the server randomly chooses from the tied options.",
                MUTED,
                WINDOW_WIDTH // 2,
                625,
                center=True,
            )

        elif screen_name == "vote_results":
            draw_text(
                screen,
                title_font,
                "Vote Results",
                TEXT,
                WINDOW_WIDTH // 2,
                120,
                center=True,
            )
            vote_options = [
                ("easy", "EASY"),
                ("medium", "MEDIUM"),
                ("hard", "HARD"),
            ]
            for index, (difficulty, label) in enumerate(vote_options):
                y = 220 + index * 72
                votes = state.get("difficulty_votes", {}).get(difficulty, 0)
                selected = state.get("selected_difficulty") == difficulty
                color = GREEN if selected else (80, 120, 175)
                pygame.draw.rect(screen, PANEL, (280, y, 440, 50), border_radius=5)
                pygame.draw.rect(screen, color, (280, y, 440, 50), 3, 5)
                draw_text(screen, font, label, TEXT, 310, y + 13)
                draw_text(screen, font, f"{votes} vote(s)", color, 590, y + 13)

            selected = (state.get("selected_difficulty") or "").upper()
            if state.get("vote_result_tied"):
                tied = ", ".join(
                    difficulty.upper()
                    for difficulty in state.get("vote_result_tied_options", [])
                )
                result_line = f"Tie between {tied}. Random pick: {selected}"
            else:
                result_line = f"Selected difficulty: {selected}"
            draw_text(
                screen,
                font,
                result_line,
                GREEN,
                WINDOW_WIDTH // 2,
                500,
                center=True,
            )
            draw_text(
                screen,
                small_font,
                "Game starting...",
                MUTED,
                WINDOW_WIDTH // 2,
                545,
                center=True,
            )

        else:
            pygame.draw.rect(screen, PANEL, (0, 0, WINDOW_WIDTH, 82))
            me = state["players"].get(player_id, {})
            role_text = me.get("social_role", "?").upper() or "?"
            life_text = me.get("life_state", "?").upper()
            draw_text(screen, font, f"{role_text}", TEXT, 20, 14)
            draw_text(screen, small_font, f"{life_text} | {me.get('specialty') or selected_role}", MUTED, 20, 47)
            draw_text(screen, font, f"Time {state['timer']:03d}", TEXT, 240, 16)
            breach_color = RED if state["breach_meter"] >= 70 else YELLOW
            draw_text(
                screen,
                font,
                f"Breach {state['breach_meter']}%",
                breach_color,
                390,
                16,
            )
            completed = sum(
                task_completed(state["tasks"].get(terminal_id, {}))
                for terminal_id in NORMAL_TERMINALS
            )
            progress = int(state.get("global_progress", 0) * 100)
            draw_text(screen, font, f"Progress {progress}%", TEXT, 565, 16)
            difficulty = state.get("selected_difficulty") or "?"
            draw_text(screen, font, difficulty.upper(), TEXT, 760, 16)
            manual_disabled = state.get("manual_disabled_remaining", 0)
            if manual_disabled > 0:
                draw_text(
                    screen,
                    small_font,
                    f"Manual jammed by sabotage: {manual_disabled}s",
                    RED,
                    565,
                    47,
                )

            for x in range(0, WINDOW_WIDTH, 50):
                pygame.draw.line(screen, (20, 28, 42), (x, 82), (x, WINDOW_HEIGHT))
            for y in range(82, WINDOW_HEIGHT, 50):
                pygame.draw.line(screen, (20, 28, 42), (0, y), (WINDOW_WIDTH, y))

            for terminal_id, terminal in TERMINALS.items():
                task = state["tasks"].get(terminal_id, {})
                complete = task_completed(task)
                is_core = terminal_id == "terminal_core"
                locked = is_core and not state.get("core_unlocked", False)
                cooling = isinstance(task, dict) and task.get("cooldown_remaining", 0) > 0
                sabotaged = isinstance(task, dict) and task.get("sabotaged")
                color = GREEN if complete else (RED if sabotaged else (MUTED if locked else terminal["color"]))
                rect = pygame.Rect(0, 0, TERMINAL_WIDTH, TERMINAL_HEIGHT)
                rect.center = (terminal["x"], terminal["y"])
                pygame.draw.rect(screen, (28, 39, 56), rect, border_radius=5)
                pygame.draw.rect(screen, color, rect, 3, 5)
                draw_text(
                    screen,
                    small_font,
                    terminal["label"],
                    TEXT,
                    rect.centerx,
                    rect.y + 18,
                    center=True,
                )
                if complete:
                    terminal_status = "COMPLETE"
                elif is_core:
                    terminal_status = "Submit Flag" if state.get("core_unlocked") else "Need fragments"
                elif cooling:
                    terminal_status = f"Cooldown {task.get('cooldown_remaining')}s"
                elif sabotaged:
                    terminal_status = f"SABOTAGED {task.get('difficulty', '').upper()}"
                else:
                    terminal_status = f"{task.get('difficulty', difficulty).upper()} task"
                draw_text(
                    screen,
                    small_font,
                    terminal_status,
                    color,
                    rect.centerx,
                    rect.y + 47,
                    center=True,
                )

            recovery = state.get("recovery_task", {})
            if recovery.get("active"):
                rect = pygame.Rect(0, 0, TERMINAL_WIDTH, TERMINAL_HEIGHT)
                rect.center = (recovery["x"], recovery["y"])
                pygame.draw.rect(screen, (45, 34, 24), rect, border_radius=5)
                pygame.draw.rect(screen, ORANGE, rect, 3, 5)
                draw_text(screen, small_font, "Recovery Task", TEXT, rect.centerx, rect.y + 18, center=True)
                draw_text(screen, small_font, "Beacon reward", ORANGE, rect.centerx, rect.y + 47, center=True)

            for body in state.get("bodies", {}).values():
                pygame.draw.circle(screen, RED, (int(body["x"]), int(body["y"])), 13)
                draw_text(screen, small_font, "BODY", RED, int(body["x"]), int(body["y"]) - 24, center=True)

            for pad_id, pad in PRESSURE_PADS.items():
                active = bool(state.get("pad_occupants", {}).get(pad_id))
                pad_color = GREEN if active else (80, 95, 115)
                pygame.draw.circle(
                    screen,
                    pad_color,
                    (pad["x"], pad["y"]),
                    PRESSURE_PAD_RADIUS,
                    4,
                )
                draw_text(
                    screen,
                    small_font,
                    "ACTIVE" if active else "PRESSURE PAD",
                    pad_color,
                    pad["x"],
                    pad["y"],
                    center=True,
                )

            for other_id, player in state["players"].items():
                visual = player_visuals.get(other_id)
                if visual:
                    draw_player(
                        screen,
                        sprites,
                        small_font,
                        player,
                        visual,
                        other_id == player_id,
                        now,
                    )

            player = state["players"].get(player_id)
            close_terminal = nearest_terminal(player, state)
            if close_terminal:
                draw_text(
                    screen,
                    font,
                    "Press E to interact",
                    YELLOW,
                    WINDOW_WIDTH // 2,
                    650,
                    center=True,
                )
            me = state["players"].get(player_id, {})
            if me.get("social_role") == "impostor" and me.get("life_state") == "alive":
                target_id = nearest_kill_target(me, state["players"])
                kill_cd = me.get("kill_cooldown_remaining", 0)
                sabotage_cd = me.get("sabotage_cooldown_remaining", 0)
                if target_id and kill_cd == 0:
                    draw_text(
                        screen,
                        font,
                        f"Press K to eliminate {state['players'][target_id]['name']}",
                        RED,
                        WINDOW_WIDTH // 2,
                        615,
                        center=True,
                    )
                elif kill_cd > 0:
                    draw_text(
                        screen,
                        small_font,
                        f"Kill cooldown: {kill_cd}s",
                        RED,
                        WINDOW_WIDTH // 2,
                        615,
                        center=True,
                    )
                if sabotage_cd > 0:
                    draw_text(
                        screen,
                        small_font,
                        f"Sabotage cooldown: {sabotage_cd}s",
                        ORANGE,
                        WINDOW_WIDTH // 2,
                        635,
                        center=True,
                    )
                elif not sabotage_menu_open:
                    draw_text(
                        screen,
                        small_font,
                        "Press X to choose a task to sabotage",
                        ORANGE,
                        WINDOW_WIDTH // 2,
                        635,
                        center=True,
                    )

            if sabotage_menu_open:
                overlay = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
                overlay.fill((0, 0, 0, 170))
                screen.blit(overlay, (0, 0))
                box = pygame.Rect(210, 140, 580, 380)
                pygame.draw.rect(screen, PANEL, box, border_radius=8)
                pygame.draw.rect(screen, ORANGE, box, 3, 8)
                draw_text(screen, title_font, "Sabotage Task", TEXT, WINDOW_WIDTH // 2, 180, center=True)
                draw_text(
                    screen,
                    small_font,
                    "Select an unfinished task. Completed tasks are not listed.",
                    MUTED,
                    WINDOW_WIDTH // 2,
                    220,
                    center=True,
                )
                options = sabotage_options(state)
                if options:
                    for index, terminal_id in enumerate(options, start=1):
                        task = state["tasks"].get(terminal_id, {})
                        terminal = TERMINALS[terminal_id]
                        y = 260 + (index - 1) * 58
                        status = "SABOTAGED" if task.get("sabotaged") else "normal"
                        draw_text(
                            screen,
                            font,
                            f"{index}. {terminal['label']}",
                            TEXT,
                            260,
                            y,
                        )
                        draw_text(
                            screen,
                            small_font,
                            f"{task.get('difficulty', '?').upper()} -> harder   {status}",
                            ORANGE,
                            290,
                            y + 26,
                        )
                else:
                    draw_text(
                        screen,
                        font,
                        "No unfinished tasks remain.",
                        MUTED,
                        WINDOW_WIDTH // 2,
                        320,
                        center=True,
                    )
                draw_text(screen, small_font, "1-9: select   X/Esc: close", MUTED, WINDOW_WIDTH // 2, 485, center=True)

            if popup:
                overlay = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
                overlay.fill((0, 0, 0, 170))
                screen.blit(overlay, (0, 0))
                box = pygame.Rect(160, 150, 680, 400)
                pygame.draw.rect(screen, PANEL, box, border_radius=8)
                pygame.draw.rect(screen, (80, 120, 175), box, 3, 8)
                draw_text(screen, title_font, popup["title"], TEXT, 195, 180)
                y = 240
                for line in wrapped_lines(font, popup["question"], 610):
                    draw_text(screen, font, line, TEXT, 195, y)
                    y += 28
                options = popup.get("options", [])
                for index, option in enumerate(options, start=1):
                    option_y = y + 8 + (index - 1) * 25
                    draw_text(
                        screen,
                        small_font,
                        f"{index}. {option}",
                        TEXT,
                        215,
                        option_y,
                    )
                if options:
                    y += 30 + len(options) * 25
                if popup.get("role_bonus"):
                    draw_text(
                        screen,
                        small_font,
                        "ROLE BONUS",
                        GREEN,
                        195,
                        y + 15,
                    )
                    draw_text(
                        screen,
                        small_font,
                        f"Hint: {popup['hint']}",
                        MUTED,
                        195,
                        y + 42,
                    )
                elif popup["terminal_id"] != "terminal_core":
                    draw_text(
                        screen,
                        small_font,
                        "No role hint available.",
                        MUTED,
                        195,
                        y + 15,
                    )
                input_label = "Final flag" if popup.get("kind") == "flag" else "Answer"
                pygame.draw.rect(screen, BG, (195, 440, 610, 48), border_radius=4)
                pygame.draw.rect(screen, (80, 120, 175), (195, 440, 610, 48), 2, 4)
                draw_text(screen, small_font, f"{input_label}:", MUTED, 205, 421)
                draw_text(screen, font, answer, TEXT, 210, 452)
                draw_typing_indicator(screen, font, answer, 210, 452, TEXT, now)
                draw_text(
                    screen,
                    small_font,
                    "1-4: choose MCQ   Enter: submit   Esc: close",
                    MUTED,
                    195,
                    505,
                )

            if state["status"] in ("win", "loss"):
                overlay = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
                overlay.fill((4, 7, 12, 220))
                screen.blit(overlay, (0, 0))
                won = state["status"] == "win"
                draw_text(
                    screen,
                    title_font,
                    "BREACH CONTAINED" if won else "SYSTEM COMPROMISED",
                    GREEN if won else RED,
                    WINDOW_WIDTH // 2,
                    285,
                    center=True,
                )
                draw_text(
                    screen,
                    font,
                    "Press R to reset the shared game",
                    TEXT,
                    WINDOW_WIDTH // 2,
                    350,
                    center=True,
                )

        pygame.draw.rect(screen, PANEL, ACTIONS_BUTTON_RECT, border_radius=5)
        pygame.draw.rect(screen, (80, 120, 175), ACTIONS_BUTTON_RECT, 2, 5)
        draw_text(
            screen,
            small_font,
            "Actions (Tab)",
            TEXT,
            ACTIONS_BUTTON_RECT.centerx,
            ACTIONS_BUTTON_RECT.centery,
            center=True,
        )

        pygame.draw.rect(screen, PANEL, MANUAL_BUTTON_RECT, border_radius=5)
        manual_disabled = state.get("manual_disabled_remaining", 0)
        button_color = RED if manual_disabled > 0 else (80, 120, 175)
        pygame.draw.rect(screen, button_color, MANUAL_BUTTON_RECT, 2, 5)
        draw_text(
            screen,
            small_font,
            f"Manual {manual_disabled}s" if manual_disabled > 0 else "Manual (F1)",
            RED if manual_disabled > 0 else TEXT,
            MANUAL_BUTTON_RECT.centerx,
            MANUAL_BUTTON_RECT.centery,
            center=True,
        )

        if actions_open:
            box = pygame.Rect(WINDOW_WIDTH - 340, WINDOW_HEIGHT - 330, 320, 220)
            pygame.draw.rect(screen, PANEL, box, border_radius=8)
            pygame.draw.rect(screen, (80, 120, 175), box, 3, 8)
            me = state["players"].get(player_id, {})
            y = box.y + 18
            draw_text(screen, font, "Actions", TEXT, box.centerx, y, center=True)
            y += 36
            rows = [
                "E  Interact / task / flag",
                "V  Revive nearby ghost",
                "H  Ghost hint near task",
                "F1 Open manual",
            ]
            if me.get("social_role") == "impostor" and me.get("life_state") == "alive":
                rows.insert(1, "K  Kill nearby crewmate")
                rows.insert(2, "X  Open sabotage menu")
            for row in rows:
                draw_text(screen, small_font, row, TEXT, box.x + 22, y)
                y += 23
            fragments = " ".join(state.get("known_fragments", [])) or "None yet"
            for wrapped in wrapped_lines(small_font, f"Fragments: {fragments}", 275):
                draw_text(screen, small_font, wrapped, YELLOW, box.x + 22, y)
                y += 20
            manual_disabled = state.get("manual_disabled_remaining", 0)
            if manual_disabled > 0:
                draw_text(
                    screen,
                    small_font,
                    f"Manual disabled: {manual_disabled}s",
                    RED,
                    box.x + 22,
                    y,
                )

        if manual_open:
            overlay = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
            overlay.fill((0, 0, 0, 190))
            screen.blit(overlay, (0, 0))
            box = pygame.Rect(110, 75, 780, 560)
            pygame.draw.rect(screen, PANEL, box, border_radius=8)
            pygame.draw.rect(screen, (80, 120, 175), box, 3, 8)
            draw_text(screen, title_font, "Cyber Handbook", TEXT, WINDOW_WIDTH // 2, 110, center=True)
            y = 155
            for category, entries in handbook.items():
                draw_text(screen, font, category, YELLOW, 145, y)
                y += 28
                for entry in entries[:3]:
                    line = f"{entry['difficulty'].upper()} - {entry['title']}: {entry['explanation']}"
                    for wrapped in wrapped_lines(small_font, line, 700):
                        draw_text(screen, small_font, wrapped, TEXT, 165, y)
                        y += 19
                    y += 4
                y += 8
                if y > 590:
                    break
            draw_text(screen, small_font, "Esc or F1 to close", MUTED, WINDOW_WIDTH // 2, 610, center=True)

        if notice and (notice_until == 0 or now < notice_until):
            rendered_width = small_font.size(notice)[0]
            if screen_name != "game":
                draw_text(
                    screen,
                    small_font,
                    notice,
                    notice_color,
                    WINDOW_WIDTH // 2,
                    620,
                    center=True,
                )
            else:
                pygame.draw.rect(
                    screen,
                    PANEL,
                    (WINDOW_WIDTH - rendered_width - 35, 10, rendered_width + 25, 30),
                )
                draw_text(
                    screen,
                    small_font,
                    notice,
                    notice_color,
                    WINDOW_WIDTH - rendered_width - 23,
                    17,
                )

        pygame.display.flip()
        clock.tick(60)

    network.close()
    pygame.quit()


if __name__ == "__main__":
    main()
    
