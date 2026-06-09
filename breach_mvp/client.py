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
TERMINAL_SPRITE_HEIGHT = 118
IDLE_ANIMATION_FPS = 7
RUN_ANIMATION_FPS = 12
FIX_ANIMATION_FPS = 10
POSITION_SMOOTHING = 18
SPRITE_ROOT = Path(__file__).resolve().parent / "assets" / "sprites" / "engineer"
TERMINAL_SPRITE_ROOT = Path(__file__).resolve().parent / "assets" / "sprites" / "terminal"
TERMINAL_SPRITE_FILES = {
    "terminal_python": "data_centre_sprite.png",
    "terminal_crypto": "network_core_sprite.png",
    "terminal_network": "power_grid_sprite.png",
}
MANUAL_BUTTON_RECT = pygame.Rect(WINDOW_WIDTH - 150, WINDOW_HEIGHT - 54, 130, 36)
ATTACKER_ABILITY_ROWS = (
    ("BLACKOUT", 1, "Darken nearest defender screen"),
    ("FALSE_ALERT", 2, "Force a healthy system critical"),
    ("MALWARE_INJECTION", 3, "Choose a system: -15+bonus health"),
)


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


def display_social_role(role):
    labels = {
        "crewmate": "DEFENDER",
        "impostor": "ATTACKER",
    }
    return labels.get(role, role.upper() if role else "?")


def specialty_terminal_label(specialty):
    labels = {
        "Python Engineer": "Data Center",
        "Cryptographer": "Network Core",
        "Network Analyst": "Power Grid",
    }
    return labels.get(specialty, "Choose Specialty")


def taken_specialties(state, current_player_id=None):
    taken = set()
    for other_id, player in state.get("players", {}).items():
        if other_id == current_player_id:
            continue
        specialty = player.get("specialty")
        if player.get("joined") and specialty:
            taken.add(specialty)
    return taken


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
        "fix": load_animation_frames("fix", "fix"),
    }
    if not sprites["idle"] or not sprites["run"] or not sprites["fix"]:
        print("Sprite frames missing; falling back to circle players.")
    return sprites


def load_terminal_sprites():
    sprites = {}
    for terminal_id, filename in TERMINAL_SPRITE_FILES.items():
        path = TERMINAL_SPRITE_ROOT / filename
        try:
            image = pygame.image.load(str(path)).convert_alpha()
        except pygame.error:
            continue
        width, height = image.get_size()
        scale = TERMINAL_SPRITE_HEIGHT / height
        size = (max(1, int(width * scale)), TERMINAL_SPRITE_HEIGHT)
        sprites[terminal_id] = pygame.transform.smoothscale(image, size)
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
        server_fixing = player.get("activity") == "fixing"
        if server_fixing != visual.get("fixing", False):
            visual["fixing"] = server_fixing
            if server_fixing:
                visual["fixing_started_at"] = now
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


def draw_terminal_text(surface, font, lines, status_color, x, y):
    for index, line in enumerate(lines):
        color = TEXT if index == 0 else status_color
        rendered = font.render(line, True, color)
        shadow = font.render(line, True, (3, 7, 12))
        rect = rendered.get_rect(center=(x, y + index * 18))
        surface.blit(shadow, rect.move(1, 1))
        surface.blit(rendered, rect)


def draw_interact_highlight(surface, rect, font):
    highlight_rect = rect.inflate(18, 18)
    pygame.draw.rect(surface, YELLOW, highlight_rect, 4, 8)
    badge_rect = pygame.Rect(0, 0, 26, 22)
    badge_rect.center = (highlight_rect.right - 8, highlight_rect.top + 4)
    pygame.draw.rect(surface, PANEL, badge_rect, border_radius=4)
    pygame.draw.rect(surface, YELLOW, badge_rect, 2, 4)
    draw_text(surface, font, "E", YELLOW, badge_rect.centerx, badge_rect.centery, center=True)


def draw_terminal_sprite(
    surface,
    sprite,
    font,
    terminal,
    status_text,
    status_color,
    is_close,
    health=None,
):
    sprite_rect = sprite.get_rect(midbottom=(terminal["x"], terminal["y"] + 70))
    glow_rect = sprite_rect.inflate(30, 24)
    glow = pygame.Surface(glow_rect.size, pygame.SRCALPHA)
    pygame.draw.ellipse(glow, (*status_color, 44), glow.get_rect())
    surface.blit(glow, glow_rect)

    shadow_rect = pygame.Rect(0, 0, sprite_rect.width + 38, 20)
    shadow_rect.center = (sprite_rect.centerx, sprite_rect.bottom - 5)
    pygame.draw.ellipse(surface, (2, 6, 12), shadow_rect)
    surface.blit(sprite, sprite_rect)

    draw_terminal_text(
        surface,
        font,
        (terminal["label"], status_text),
        status_color,
        sprite_rect.centerx,
        sprite_rect.top - 38,
    )
    if health is not None:
        bar_rect = pygame.Rect(0, 0, sprite_rect.width + 18, 7)
        bar_rect.center = (sprite_rect.centerx, sprite_rect.bottom + 8)
        fill_rect = bar_rect.copy()
        fill_rect.width = int(bar_rect.width * max(0, min(100, health)) / 100)
        pygame.draw.rect(surface, (8, 12, 20), bar_rect, border_radius=3)
        pygame.draw.rect(surface, status_color, fill_rect, border_radius=3)
    if is_close:
        draw_interact_highlight(surface, sprite_rect, font)


def draw_terminal_card(surface, font, terminal, status_text, status_color, is_close):
    rect = pygame.Rect(0, 0, TERMINAL_WIDTH, TERMINAL_HEIGHT)
    rect.center = (terminal["x"], terminal["y"])
    shadow = pygame.Rect(rect.x + 5, rect.y + 6, rect.width, rect.height)
    pygame.draw.rect(surface, (3, 7, 14), shadow, border_radius=7)
    pygame.draw.rect(surface, (28, 39, 56), rect, border_radius=5)
    pygame.draw.rect(surface, status_color, rect, 3, 5)
    if is_close:
        draw_interact_highlight(surface, rect, font)
    draw_terminal_text(
        surface,
        font,
        (terminal["label"], status_text),
        status_color,
        rect.centerx,
        rect.y + 16,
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


def system_health_color(task, fallback):
    if not isinstance(task, dict) or "health" not in task:
        return fallback
    health = int(task.get("health", 0))
    if health >= 100:
        return GREEN
    if health <= 25:
        return RED
    if health <= 50:
        return ORANGE
    return YELLOW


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
    return best_id if best_distance <= INTERACTION_RANGE else None


def sabotage_options(state):
    return [
        terminal_id
        for terminal_id in NORMAL_TERMINALS
        if isinstance(state.get("tasks", {}).get(terminal_id), dict)
        and state["tasks"][terminal_id].get("health", 0) > 0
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
    terminal_sprites = load_terminal_sprites()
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
        "phase": "lobby",
        "result": None,
        "known_fragments": [],
        "global_progress": 0,
        "recovery_task": {"active": False, "holder": None},
        "bodies": {},
        "manual_disabled_remaining": 0,
        "effects": {"blackout_remaining": 0, "false_alert": None},
    }
    popup = None
    result_popup = None
    pending_task = None
    answer = ""
    manual_open = False
    sabotage_menu_open = False
    ability_target_mode = ""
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
                if pending_task:
                    continue
                if MANUAL_BUTTON_RECT.collidepoint(event.pos):
                    manual_open = not manual_open
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    if sabotage_menu_open:
                        sabotage_menu_open = False
                        ability_target_mode = ""
                    elif manual_open:
                        manual_open = False
                    elif result_popup:
                        result_popup = None
                    elif pending_task:
                        notice = "Challenge is still generating..."
                        notice_color = YELLOW
                        notice_until = now + 2
                    elif popup:
                        network.send({"type": "cancel_interaction"})
                        set_player_fixing(player_visuals, player_id, False, now)
                        popup = None
                        answer = ""
                    else:
                        running = False
                elif state["status"] in ("win", "loss") and event.key == pygame.K_r:
                    network.send({"type": "reset_game"})
                    set_player_fixing(player_visuals, player_id, False, now)
                    popup = None
                    result_popup = None
                    pending_task = None
                elif result_popup:
                    if event.key in (pygame.K_RETURN, pygame.K_ESCAPE):
                        result_popup = None
                elif pending_task:
                    pass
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
                    requested_role = roles[event.key]
                    if requested_role in taken_specialties(state, player_id):
                        notice = f"{requested_role} is already taken."
                        notice_color = RED
                        notice_until = now + 2
                    else:
                        selected_role = requested_role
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
                    manual_open = not manual_open
                elif screen_name == "game" and sabotage_menu_open:
                    if event.key == pygame.K_x:
                        sabotage_menu_open = False
                        ability_target_mode = ""
                    elif pygame.K_1 <= event.key <= pygame.K_9:
                        index = event.key - pygame.K_1
                        if ability_target_mode == "malware":
                            options = sabotage_options(state)
                            if index < len(options):
                                network.send(
                                    {
                                        "type": "use_ability",
                                        "ability": "MALWARE_INJECTION",
                                        "terminal_id": options[index],
                                    }
                                )
                                sabotage_menu_open = False
                                ability_target_mode = ""
                        elif index == 0:
                            network.send({"type": "use_ability", "ability": "BLACKOUT"})
                            sabotage_menu_open = False
                        elif index == 1:
                            network.send({"type": "use_ability", "ability": "FALSE_ALERT"})
                            sabotage_menu_open = False
                        elif index == 2:
                            ability_target_mode = "malware"
                    elif ability_target_mode == "malware" and event.key == pygame.K_BACKSPACE:
                        ability_target_mode = ""
                elif screen_name == "game" and event.key == pygame.K_e:
                    player = state["players"].get(player_id)
                    terminal_id = nearest_terminal(player, state)
                    if terminal_id:
                        network.send({"type": "interact", "terminal_id": terminal_id})
                        set_player_fixing(player_visuals, player_id, True, now)
                        me = state["players"].get(player_id, {})
                        terminal_label = TERMINALS.get(terminal_id, {}).get("label", "System")
                        if terminal_id == "terminal_core":
                            action_label = "Opening lab control"
                        elif me.get("social_role") == "impostor":
                            action_label = "Generating attack challenge"
                        else:
                            action_label = "Generating repair challenge"
                        pending_task = {
                            "terminal_id": terminal_id,
                            "label": terminal_label,
                            "action": action_label,
                            "started_at": now,
                        }
                    else:
                        notice = "Move within 80 pixels of a terminal."
                        notice_color = YELLOW
                        notice_until = now + 2
                elif screen_name == "game" and event.key == pygame.K_x:
                    me = state["players"].get(player_id, {})
                    if me.get("social_role") == "impostor" and me.get("life_state") == "alive":
                        sabotage_menu_open = not sabotage_menu_open
                        ability_target_mode = ""

        while True:
            try:
                message = network.incoming.get_nowait()
            except queue.Empty:
                break

            message_type = message.get("type")
            if message_type == "connection":
                connected = message["connected"]
                if not connected:
                    pending_task = None
                    set_player_fixing(player_visuals, player_id, False, now)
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
                phase = state.get("phase", state["status"])
                if phase != "playing" and pending_task:
                    pending_task = None
                    set_player_fixing(player_visuals, player_id, False, now)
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
                pending_task = None
                popup = message
                answer = ""
                set_player_fixing(player_visuals, player_id, True, now)
            elif message_type == "task_result":
                notice = message["message"]
                notice_color = GREEN if message["correct"] else RED
                notice_until = now + 3
                set_player_fixing(player_visuals, player_id, False, now)
                result_popup = message
                popup = None
                pending_task = None
                answer = ""
            elif message_type == "hint":
                notice = message["message"]
                notice_color = GREEN
                notice_until = now + 5
            elif message_type == "ability_result":
                notice = message["message"]
                notice_color = ORANGE
                notice_until = now + 4
            elif message_type == "error":
                notice = message["message"]
                notice_color = RED
                notice_until = now + 3
                pending_task = None
                set_player_fixing(player_visuals, player_id, False, now)
            elif message_type == "game_over":
                state["result"] = message["result"]
                state["phase"] = "game_over"
                state["status"] = "win" if message["result"] == "crewmate_win" else "loss"
                set_player_fixing(player_visuals, player_id, False, now)
                popup = None
                result_popup = None
                pending_task = None

        if screen_name == "game" and not popup and not pending_task and state.get("phase") == "playing":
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
                "Cyber Defense Lab",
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
                "Choose Your Specialty",
                TEXT,
                WINDOW_WIDTH // 2,
                150,
                center=True,
            )
            roles = list(ROLE_COLORS.items())
            taken = taken_specialties(state, player_id)
            for index, (role, color) in enumerate(roles, start=1):
                y = 245 + (index - 1) * 90
                is_taken = role in taken
                border_color = MUTED if is_taken else color
                text_color = MUTED if is_taken else TEXT
                pygame.draw.rect(screen, PANEL, (260, y, 480, 62), border_radius=6)
                pygame.draw.rect(screen, border_color, (260, y, 480, 62), 2, 6)
                draw_text(screen, font, f"{index}  {role}", text_color, 290, y + 18)
                if is_taken:
                    draw_text(screen, small_font, "TAKEN", RED, 660, y + 21)
                else:
                    draw_text(screen, small_font, specialty_terminal_label(role), border_color, 560, y + 21)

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
                f"Your specialty: {selected_role}",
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
            specialty = me.get("specialty") or selected_role
            role_text = display_social_role(me.get("social_role", ""))
            draw_text(screen, font, f"{role_text}", TEXT, 20, 14)
            draw_text(
                screen,
                small_font,
                f"{specialty_terminal_label(specialty)} | {specialty}",
                MUTED,
                20,
                47,
            )
            draw_text(screen, font, f"Time {state['timer']:03d}", TEXT, 240, 16)
            integrity = max(0, 100 - state["breach_meter"])
            integrity_color = RED if integrity <= 30 else YELLOW
            draw_text(
                screen,
                font,
                f"Integrity {integrity}%",
                integrity_color,
                390,
                16,
            )
            progress = int(state.get("global_progress", 0) * 100)
            draw_text(screen, font, f"Restored {progress}%", TEXT, 610, 16)
            difficulty = state.get("selected_difficulty") or "?"
            draw_text(screen, font, difficulty.upper(), TEXT, 760, 16)
            if me.get("social_role") == "impostor" and me.get("life_state") == "alive":
                attack_points = me.get("attack_points", 0)
                attack_bonus = me.get("attack_bonus", 0)
                attack_line = f"AP {attack_points} | X abilities"
                if attack_bonus > 0:
                    attack_line += f" | +{attack_bonus}"
                draw_text(screen, small_font, attack_line, ORANGE, 760, 47)

            for x in range(0, WINDOW_WIDTH, 50):
                pygame.draw.line(screen, (20, 28, 42), (x, 82), (x, WINDOW_HEIGHT))
            for y in range(82, WINDOW_HEIGHT, 50):
                pygame.draw.line(screen, (20, 28, 42), (0, y), (WINDOW_WIDTH, y))

            player = state["players"].get(player_id)
            close_terminal = nearest_terminal(player, state)
            for terminal_id, terminal in TERMINALS.items():
                task = state["tasks"].get(terminal_id, {})
                complete = task_completed(task)
                is_core = terminal_id == "terminal_core"
                locked = is_core and not state.get("core_unlocked", False)
                cooling = isinstance(task, dict) and task.get("cooldown_remaining", 0) > 0
                sabotaged = isinstance(task, dict) and task.get("sabotaged")
                color = system_health_color(task, terminal["color"])
                if locked:
                    color = MUTED
                elif sabotaged and not complete:
                    color = RED
                if is_core:
                    terminal_status = "Lab restored" if state.get("core_unlocked") else "Restore systems"
                elif isinstance(task, dict) and "health" in task and cooling:
                    action_label = "Attack" if me.get("social_role") == "impostor" else "Repair"
                    terminal_status = (
                        f"{action_label} lock {task.get('cooldown_remaining')}s | "
                        f"{task.get('health', 0)}%"
                    )
                elif isinstance(task, dict) and "health" in task:
                    terminal_status = f"{task.get('status', 'STABLE')} {task.get('health', 0)}%"
                elif sabotaged:
                    terminal_status = f"DISRUPTED {task.get('difficulty', '').upper()}"
                else:
                    terminal_status = f"{task.get('difficulty', difficulty).upper()} repair"

                health = task.get("health") if isinstance(task, dict) else None
                sprite = terminal_sprites.get(terminal_id)
                if sprite:
                    draw_terminal_sprite(
                        screen,
                        sprite,
                        small_font,
                        terminal,
                        terminal_status,
                        color,
                        terminal_id == close_terminal,
                        health,
                    )
                else:
                    draw_terminal_card(
                        screen,
                        small_font,
                        terminal,
                        terminal_status,
                        color,
                        terminal_id == close_terminal,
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

            if sabotage_menu_open:
                overlay = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
                overlay.fill((0, 0, 0, 170))
                screen.blit(overlay, (0, 0))
                box = pygame.Rect(190, 125, 620, 430)
                pygame.draw.rect(screen, PANEL, box, border_radius=8)
                pygame.draw.rect(screen, ORANGE, box, 3, 8)
                me = state["players"].get(player_id, {})
                points = me.get("attack_points", 0)
                attack_bonus = me.get("attack_bonus", 0)
                cooldowns = me.get("ability_cooldowns_remaining", {})
                if ability_target_mode == "malware":
                    draw_text(screen, title_font, "Malware Target", TEXT, WINDOW_WIDTH // 2, 165, center=True)
                    draw_text(
                        screen,
                        small_font,
                        f"Attack Points: {points}   Cost: 3   Banked bonus: +{attack_bonus}",
                        ORANGE,
                        WINDOW_WIDTH // 2,
                        210,
                        center=True,
                    )
                    options = sabotage_options(state)
                    if options:
                        for index, terminal_id in enumerate(options, start=1):
                            task = state["tasks"].get(terminal_id, {})
                            terminal = TERMINALS[terminal_id]
                            y = 250 + (index - 1) * 62
                            health = task.get("health", 0)
                            draw_text(screen, font, f"{index}. {terminal['label']}", TEXT, 245, y)
                            draw_text(
                                screen,
                                small_font,
                                f"{health}% health   {task.get('status', 'STABLE')}",
                                ORANGE,
                                275,
                                y + 28,
                            )
                    else:
                        draw_text(
                            screen,
                            font,
                            "No online systems remain.",
                            MUTED,
                            WINDOW_WIDTH // 2,
                            320,
                            center=True,
                        )
                    draw_text(screen, small_font, "1-3: select   Backspace: abilities   X/Esc: close", MUTED, WINDOW_WIDTH // 2, 510, center=True)
                else:
                    draw_text(screen, title_font, "Attacker Abilities", TEXT, WINDOW_WIDTH // 2, 165, center=True)
                    draw_text(screen, font, f"Attack Points: {points}   Bonus +{attack_bonus}", ORANGE, WINDOW_WIDTH // 2, 210, center=True)
                    for index, (ability, cost, description) in enumerate(ATTACKER_ABILITY_ROWS, start=1):
                        y = 250 + (index - 1) * 72
                        cooldown = cooldowns.get(ability, 0)
                        if cooldown:
                            status = f"CD {cooldown}s"
                            status_color = MUTED
                        elif points < cost:
                            status = f"Need {cost}"
                            status_color = RED
                        else:
                            status = "READY"
                            status_color = GREEN
                        draw_text(screen, font, f"{index}. {ability}", TEXT, 245, y)
                        draw_text(screen, small_font, description, MUTED, 275, y + 28)
                        draw_text(screen, small_font, f"Cost {cost}   {status}", status_color, 620, y + 18)
                    draw_text(screen, small_font, "1-2: launch   3: choose target   X/Esc: close", MUTED, WINDOW_WIDTH // 2, 510, center=True)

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
                    bonus = popup.get("specialty_bonus", {})
                    draw_text(
                        screen,
                        small_font,
                        "SPECIALTY BONUS",
                        GREEN,
                        195,
                        y + 15,
                    )
                    if bonus.get("applies"):
                        draw_text(
                            screen,
                            small_font,
                            f"{bonus.get('track', '').title()}: {bonus.get('label', '')}",
                            GREEN,
                            335,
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

            if pending_task and not popup and not result_popup:
                overlay = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
                overlay.fill((0, 0, 0, 165))
                screen.blit(overlay, (0, 0))
                box = pygame.Rect(250, 215, 500, 230)
                pygame.draw.rect(screen, PANEL, box, border_radius=8)
                pygame.draw.rect(screen, YELLOW, box, 3, 8)
                elapsed = max(0.0, now - pending_task.get("started_at", now))
                dots = "." * (int(elapsed * 2) % 4)
                spinner_center = (WINDOW_WIDTH // 2, 322)
                spinner_radius = 30
                pygame.draw.circle(screen, (49, 62, 82), spinner_center, spinner_radius, 5)
                start_angle = (elapsed * 4.0) % 6.283
                end_angle = start_angle + 1.8
                spinner_rect = pygame.Rect(0, 0, spinner_radius * 2, spinner_radius * 2)
                spinner_rect.center = spinner_center
                pygame.draw.arc(screen, YELLOW, spinner_rect, start_angle, end_angle, 5)
                draw_text(
                    screen,
                    title_font,
                    "Preparing Challenge",
                    TEXT,
                    WINDOW_WIDTH // 2,
                    250,
                    center=True,
                )
                draw_text(
                    screen,
                    font,
                    f"{pending_task.get('action', 'Generating challenge')}{dots}",
                    TEXT,
                    WINDOW_WIDTH // 2,
                    282,
                    center=True,
                )
                draw_text(
                    screen,
                    font,
                    pending_task.get("label", "System"),
                    YELLOW,
                    WINDOW_WIDTH // 2,
                    370,
                    center=True,
                )
                helper_text = (
                    "AI is tailoring this question to your recent answers."
                    if elapsed < 4
                    else "Still generating. The server will fall back if AI is slow."
                )
                draw_text(
                    screen,
                    small_font,
                    helper_text,
                    MUTED,
                    WINDOW_WIDTH // 2,
                    400,
                    center=True,
                )
                draw_text(
                    screen,
                    small_font,
                    f"Waiting {int(elapsed)}s",
                    MUTED,
                    WINDOW_WIDTH // 2,
                    424,
                    center=True,
                )

            if result_popup:
                overlay = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
                overlay.fill((0, 0, 0, 180))
                screen.blit(overlay, (0, 0))
                box = pygame.Rect(150, 125, 700, 455)
                result_color = GREEN if result_popup.get("correct") else RED
                pygame.draw.rect(screen, PANEL, box, border_radius=8)
                pygame.draw.rect(screen, result_color, box, 3, 8)
                draw_text(
                    screen,
                    title_font,
                    "Challenge Complete" if result_popup.get("correct") else "Challenge Review",
                    TEXT,
                    WINDOW_WIDTH // 2,
                    165,
                    center=True,
                )
                draw_text(screen, font, result_popup.get("message", ""), result_color, 185, 215)
                y = 260
                details = [
                    ("Correct answer", result_popup.get("correct_answer", "")),
                    ("Explanation", result_popup.get("explanation", "")),
                    ("Real-world relevance", result_popup.get("relevance", "")),
                ]
                for label, text in details:
                    draw_text(screen, small_font, f"{label}:", YELLOW, 185, y)
                    y += 22
                    for line in wrapped_lines(small_font, str(text or "Not available."), 630):
                        draw_text(screen, small_font, line, TEXT, 205, y)
                        y += 20
                    y += 12
                draw_text(
                    screen,
                    small_font,
                    "Enter/Esc: close",
                    MUTED,
                    WINDOW_WIDTH // 2,
                    545,
                    center=True,
                )

            if state["status"] in ("win", "loss"):
                overlay = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
                overlay.fill((4, 7, 12, 220))
                screen.blit(overlay, (0, 0))
                won = state["status"] == "win"
                draw_text(
                    screen,
                    title_font,
                    "DEFENDERS RESTORED THE LAB" if won else "ATTACKERS CRASHED THE LAB",
                    GREEN if won else RED,
                    WINDOW_WIDTH // 2,
                    285,
                    center=True,
                )
                draw_text(
                    screen,
                    font,
                    "Systems restored to 100%" if won else "Systems reduced to 0%",
                    TEXT,
                    WINDOW_WIDTH // 2,
                    350,
                    center=True,
                )
                draw_text(
                    screen,
                    small_font,
                    "Press R to reset the shared lab",
                    MUTED,
                    WINDOW_WIDTH // 2,
                    390,
                    center=True,
                )

        pygame.draw.rect(screen, PANEL, MANUAL_BUTTON_RECT, border_radius=5)
        pygame.draw.rect(screen, (80, 120, 175), MANUAL_BUTTON_RECT, 2, 5)
        draw_text(
            screen,
            small_font,
            "Manual (F1)",
            TEXT,
            MANUAL_BUTTON_RECT.centerx,
            MANUAL_BUTTON_RECT.centery,
            center=True,
        )

        if manual_open:
            overlay = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
            overlay.fill((0, 0, 0, 190))
            screen.blit(overlay, (0, 0))
            box = pygame.Rect(110, 75, 780, 560)
            pygame.draw.rect(screen, PANEL, box, border_radius=8)
            pygame.draw.rect(screen, (80, 120, 175), box, 3, 8)
            draw_text(screen, title_font, "Lab Guide", TEXT, WINDOW_WIDTH // 2, 110, center=True)
            y = 155
            draw_text(screen, font, "System Health", YELLOW, 145, y)
            y += 30
            for terminal_id in NORMAL_TERMINALS:
                task = state.get("tasks", {}).get(terminal_id, {})
                label = TERMINALS[terminal_id]["label"]
                health = task.get("health", 0) if isinstance(task, dict) else 0
                status = task.get("status", "UNKNOWN") if isinstance(task, dict) else "UNKNOWN"
                draw_text(screen, small_font, f"{label}: {health}%  {status}", TEXT, 165, y)
                y += 23
            y += 16
            guide_rows = [
                ("Domains", "Data Center: Python Basics. Network Core: Pwn / binary exploitation. Power Grid: Reverse Engineering."),
                ("Defender", "Press E near a system, solve the challenge, and restore health. All systems at 100% wins."),
                ("Attacker", "Press E near a system to complete an attack challenge and earn Attack Points."),
                ("Abilities", "Press X as Attacker. BLACKOUT costs 1, FALSE_ALERT forces critical for 2, MALWARE_INJECTION costs 3."),
                ("Bonuses", "Matching your specialty gives +5 repair or banks +5 malware damage."),
                ("Learning", "Every result shows the correct answer, explanation, and real-world relevance."),
            ]
            for label, text in guide_rows:
                draw_text(screen, font, label, YELLOW, 145, y)
                y += 25
                for wrapped in wrapped_lines(small_font, text, 700):
                    draw_text(screen, small_font, wrapped, TEXT, 165, y)
                    y += 20
                y += 10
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

        blackout_remaining = state.get("effects", {}).get("blackout_remaining", 0)
        if blackout_remaining > 0:
            overlay = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
            overlay.fill((0, 0, 0, 210))
            screen.blit(overlay, (0, 0))
            draw_text(
                screen,
                title_font,
                "BLACKOUT",
                RED,
                WINDOW_WIDTH // 2,
                WINDOW_HEIGHT // 2 - 20,
                center=True,
            )
            draw_text(
                screen,
                font,
                f"Signal lost: {blackout_remaining}s",
                TEXT,
                WINDOW_WIDTH // 2,
                WINDOW_HEIGHT // 2 + 30,
                center=True,
            )

        pygame.display.flip()
        clock.tick(60)

    network.close()
    pygame.quit()


if __name__ == "__main__":
    main()
    
