import asyncio
import json
from pathlib import Path
import queue
import sys
import threading
import time

import pygame
import websockets

from config import (
    INTERACTION_RANGE,
    NORMAL_TERMINALS,
    PLAYER_RADIUS,
    PLAYER_SPEED,
    PRESSURE_PAD_RADIUS,
    PRESSURE_PADS,
    ROLE_COLORS,
    SERVER_PORT,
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
CARET_BLINK_SECONDS = 0.45
SPRITE_HEIGHT = 72
IDLE_ANIMATION_FPS = 7
RUN_ANIMATION_FPS = 12
POSITION_SMOOTHING = 18
SPRITE_ROOT = Path(__file__).resolve().parent / "assets" / "sprites" / "engineer"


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


def load_animation_frames(folder_name, prefix):
    frames = []
    folder = SPRITE_ROOT / folder_name
    for path in sorted(folder.glob(f"{prefix}*.png")):
        image = pygame.image.load(str(path)).convert_alpha()
        width, height = image.get_size()
        if width < 10 or height < 10:
            continue
        scale = SPRITE_HEIGHT / height
        size = (int(width * scale), SPRITE_HEIGHT)
        frames.append(pygame.transform.smoothscale(image, size))
    return frames


def load_player_sprites():
    sprites = {
        "idle": load_animation_frames("idle", "idle"),
        "run": load_animation_frames("run", "run"),
    }
    if not sprites["idle"] or not sprites["run"]:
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


def draw_player(surface, sprites, small_font, player, visual, is_current, now):
    color = tuple(player.get("color", (220, 220, 220)))
    position = (int(visual["x"]), int(visual["y"]))
    moving = (
        now < visual["moving_until"]
        or abs(visual["target_x"] - visual["x"]) > 1.0
        or abs(visual["target_y"] - visual["y"]) > 1.0
    )
    animation = "run" if moving else "idle"
    frames = sprites.get(animation) or sprites.get("idle") or []

    if frames:
        fps = RUN_ANIMATION_FPS if moving else IDLE_ANIMATION_FPS
        frame = frames[int(now * fps) % len(frames)]
        if visual["facing"] < 0:
            frame = pygame.transform.flip(frame, True, False)
        rect = frame.get_rect(midbottom=(position[0], position[1] + PLAYER_RADIUS))
        shadow_rect = pygame.Rect(0, 0, 44, 12)
        shadow_rect.center = (position[0], position[1] + PLAYER_RADIUS - 3)
        pygame.draw.ellipse(surface, (4, 8, 14), shadow_rect)
        if is_current:
            outline = rect.inflate(8, 8)
            pygame.draw.rect(surface, TEXT, outline, 2, border_radius=8)
        else:
            pygame.draw.rect(surface, color, rect.inflate(4, 4), 2, border_radius=6)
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
        player.get("role") or "Choosing role",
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


def nearest_terminal(player):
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
    return best_id if best_distance <= INTERACTION_RANGE else None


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
    }
    popup = None
    answer = ""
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
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    if popup:
                        popup = None
                        answer = ""
                    else:
                        running = False
                elif state["status"] in ("win", "loss") and event.key == pygame.K_r:
                    network.send({"type": "reset_game"})
                    popup = None
                elif popup:
                    if event.key == pygame.K_RETURN:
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
                elif screen_name == "game" and event.key == pygame.K_e:
                    player = state["players"].get(player_id)
                    terminal_id = nearest_terminal(player)
                    if terminal_id:
                        network.send({"type": "interact", "terminal_id": terminal_id})
                    else:
                        notice = "Move within 80 pixels of a terminal."
                        notice_color = YELLOW
                        notice_until = now + 2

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
                if state["status"] == "playing":
                    screen_name = "game"
                elif state["status"] == "vote_results":
                    screen_name = "vote_results"
                elif state["status"] == "voting":
                    screen_name = "vote"
                elif state["status"] == "lobby" and screen_name in (
                    "game",
                    "vote",
                    "vote_results",
                ):
                    screen_name = "lobby"
            elif message_type == "task_opened":
                popup = message
                answer = ""
            elif message_type == "task_result":
                notice = message["message"]
                notice_color = GREEN if message["correct"] else RED
                notice_until = now + 3
                if message["correct"]:
                    popup = None
                    answer = ""
            elif message_type == "error":
                notice = message["message"]
                notice_color = RED
                notice_until = now + 3
            elif message_type == "game_over":
                state["status"] = message["result"]
                popup = None

        if screen_name == "game" and not popup and state["status"] == "playing":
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
            draw_text(screen, font, f"Players: {len(state['players'])}", TEXT, 20, 16)
            draw_text(screen, font, f"Time: {state['timer']:03d}", TEXT, 210, 16)
            breach_color = RED if state["breach_meter"] >= 70 else YELLOW
            draw_text(
                screen,
                font,
                f"Breach: {state['breach_meter']}%",
                breach_color,
                380,
                16,
            )
            completed = sum(
                bool(state["tasks"].get(terminal_id))
                for terminal_id in NORMAL_TERMINALS
            )
            draw_text(screen, font, f"Tasks: {completed}/3", TEXT, 590, 16)
            difficulty = state.get("selected_difficulty") or "?"
            draw_text(screen, font, f"Mode: {difficulty.upper()}", TEXT, 725, 16)
            draw_text(screen, small_font, "Move: WASD/arrows   Interact: E", MUTED, 20, 52)

            for x in range(0, WINDOW_WIDTH, 50):
                pygame.draw.line(screen, (20, 28, 42), (x, 82), (x, WINDOW_HEIGHT))
            for y in range(82, WINDOW_HEIGHT, 50):
                pygame.draw.line(screen, (20, 28, 42), (0, y), (WINDOW_WIDTH, y))

            for terminal_id, terminal in TERMINALS.items():
                complete = state["tasks"].get(terminal_id, False)
                is_core = terminal_id == "terminal_core"
                locked = is_core and not state.get("core_unlocked", False)
                color = GREEN if complete else (MUTED if locked else terminal["color"])
                rect = pygame.Rect(0, 0, 140, 72)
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
                elif locked:
                    terminal_status = "LOCKED"
                else:
                    terminal_status = "Press E nearby"
                draw_text(
                    screen,
                    small_font,
                    terminal_status,
                    color,
                    rect.centerx,
                    rect.y + 47,
                    center=True,
                )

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

            unlock_text = (
                "Core Server Unlocked"
                if state.get("core_unlocked")
                else "Core Server Locked"
            )
            if state.get("pad_unlock_completed") and not state.get("core_unlocked"):
                unlock_text += " - complete all 3 terminals"
            elif completed == 3 and not state.get("pad_unlock_completed"):
                unlock_text += " - activate both pressure pads"
            draw_text(
                screen,
                small_font,
                unlock_text,
                GREEN if state.get("core_unlocked") else YELLOW,
                760,
                55,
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
            close_terminal = nearest_terminal(player)
            if close_terminal and not state["tasks"].get(close_terminal):
                draw_text(
                    screen,
                    font,
                    "Press E to access terminal",
                    YELLOW,
                    WINDOW_WIDTH // 2,
                    650,
                    center=True,
                )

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
                pygame.draw.rect(screen, BG, (195, 440, 610, 48), border_radius=4)
                pygame.draw.rect(screen, (80, 120, 175), (195, 440, 610, 48), 2, 4)
                draw_text(screen, font, answer, TEXT, 210, 452)
                draw_typing_indicator(screen, font, answer, 210, 452, TEXT, now)
                draw_text(screen, small_font, "Enter: submit   Esc: close", MUTED, 195, 505)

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
