import asyncio
import json
import os
import queue
import sys
import threading
import time

import pygame
import websockets

from config import (
    INTERACTION_RANGE,
    MAP_IMAGE_RECT,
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
TERMINAL_FACE = (16, 24, 36)
HUD_HEIGHT = 82
FOCUSED_VIEW_SCALE = 2.25
VIEW_FOCUSED = "focused"
VIEW_GLOBAL = "global"
MAP_ASSET = os.path.join(os.path.dirname(__file__), "assets", "map.png")
MAP_FALLBACK_ASSET = os.path.join(os.path.dirname(__file__), "assets", "map.webp")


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


def dim_color(color, factor):
    return tuple(max(0, min(255, int(channel * factor))) for channel in color)


def load_map_image():
    last_error = None
    for asset_path in (MAP_ASSET, MAP_FALLBACK_ASSET):
        if not os.path.exists(asset_path):
            continue
        try:
            image = pygame.image.load(asset_path).convert()
            return pygame.transform.smoothscale(
                image, (MAP_IMAGE_RECT[2], MAP_IMAGE_RECT[3])
            )
        except pygame.error as exc:
            last_error = exc

    placeholder = pygame.Surface((MAP_IMAGE_RECT[2], MAP_IMAGE_RECT[3]))
    placeholder.fill((12, 17, 27))
    pygame.draw.rect(placeholder, RED, placeholder.get_rect(), 3)
    error_font = pygame.font.SysFont("consolas", 20)
    message = "Map image could not load. Export 1.png as a real PNG."
    rendered = error_font.render(message, True, TEXT)
    placeholder.blit(rendered, rendered.get_rect(center=placeholder.get_rect().center))
    print(f"Map asset failed to load: {last_error}")
    return placeholder


def draw_facility_map(surface, map_image):
    surface.fill((0, 0, 0))
    surface.blit(map_image, MAP_IMAGE_RECT[:2])


def draw_terminal(surface, small_font, terminal, complete, locked):
    color = GREEN if complete else (MUTED if locked else terminal["color"])
    rect = pygame.Rect(0, 0, 132, 64)
    rect.center = (terminal["x"], terminal["y"])
    screen_rect = rect.inflate(-24, -22)
    screen_rect.y -= 4

    pygame.draw.rect(surface, (10, 15, 24), rect)
    pygame.draw.rect(surface, dim_color(color, 0.95), rect, 2)
    pygame.draw.rect(surface, TERMINAL_FACE, screen_rect)
    pygame.draw.rect(surface, dim_color(color, 0.75), screen_rect, 1)
    pygame.draw.line(
        surface,
        dim_color(color, 0.85),
        (rect.centerx - 18, rect.bottom - 8),
        (rect.centerx + 18, rect.bottom - 8),
        2,
    )

    draw_text(
        surface,
        small_font,
        terminal["label"],
        TEXT,
        rect.centerx,
        rect.y + 12,
        center=True,
    )
    if complete:
        terminal_status = "COMPLETE"
    elif locked:
        terminal_status = "LOCKED"
    else:
        terminal_status = "Press E"
    draw_text(surface, small_font, terminal_status, color, rect.centerx, rect.y + 39, center=True)


def clamped(value, minimum, maximum):
    return max(minimum, min(maximum, value))


def focused_source_rect(player):
    view_width = int(WINDOW_WIDTH / FOCUSED_VIEW_SCALE)
    view_height = int((WINDOW_HEIGHT - HUD_HEIGHT) / FOCUSED_VIEW_SCALE)
    if player:
        center_x = int(player["x"])
        center_y = int(player["y"])
    else:
        center_x = WINDOW_WIDTH // 2
        center_y = (WINDOW_HEIGHT + HUD_HEIGHT) // 2

    x = clamped(center_x - view_width // 2, 0, WINDOW_WIDTH - view_width)
    y = clamped(center_y - view_height // 2, HUD_HEIGHT, WINDOW_HEIGHT - view_height)
    return pygame.Rect(x, y, view_width, view_height)


def draw_game_view(surface, world_surface, player, view_mode):
    if view_mode == VIEW_GLOBAL:
        surface.blit(world_surface, (0, 0))
        return

    source_rect = focused_source_rect(player)
    focused_view = world_surface.subsurface(source_rect).copy()
    focused_view = pygame.transform.smoothscale(
        focused_view,
        (WINDOW_WIDTH, WINDOW_HEIGHT - HUD_HEIGHT),
    )
    surface.blit(focused_view, (0, HUD_HEIGHT))


def draw_focus_atmosphere(surface, breach_meter, view_mode):
    if view_mode != VIEW_FOCUSED:
        return

    overlay = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
    play_area = pygame.Rect(0, HUD_HEIGHT, WINDOW_WIDTH, WINDOW_HEIGHT - HUD_HEIGHT)
    pygame.draw.rect(overlay, (0, 0, 0, 38), play_area, 18)

    if breach_meter >= 70:
        pygame.draw.rect(
            overlay,
            (*RED, 70),
            play_area.inflate(-10, -10),
            3,
        )

    surface.blit(overlay, (0, 0))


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
    clock = pygame.time.Clock()
    title_font = pygame.font.SysFont("consolas", 36, bold=True)
    font = pygame.font.SysFont("consolas", 20)
    small_font = pygame.font.SysFont("consolas", 15)
    map_image = load_map_image()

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
    view_mode = VIEW_FOCUSED
    running = True

    while running:
        now = time.monotonic()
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
                elif screen_name == "game" and event.key == pygame.K_TAB:
                    view_mode = (
                        VIEW_GLOBAL if view_mode == VIEW_FOCUSED else VIEW_FOCUSED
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
                elif state["status"] == "lobby" and screen_name == "game":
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

        else:
            world_surface = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT))
            world_surface.fill(BG)
            completed = sum(
                bool(state["tasks"].get(terminal_id))
                for terminal_id in NORMAL_TERMINALS
            )

            draw_facility_map(world_surface, map_image)

            for terminal_id, terminal in TERMINALS.items():
                complete = state["tasks"].get(terminal_id, False)
                is_core = terminal_id == "terminal_core"
                locked = is_core and not state.get("core_unlocked", False)
                draw_terminal(world_surface, small_font, terminal, complete, locked)

            for pad_id, pad in PRESSURE_PADS.items():
                active = bool(state.get("pad_occupants", {}).get(pad_id))
                pad_color = GREEN if active else (80, 95, 115)
                pygame.draw.circle(
                    world_surface,
                    pad_color,
                    (pad["x"], pad["y"]),
                    PRESSURE_PAD_RADIUS,
                    4,
                )
                draw_text(
                    world_surface,
                    small_font,
                    "ACTIVE" if active else "PRESSURE PAD",
                    pad_color,
                    pad["x"],
                    pad["y"],
                    center=True,
                )

            for other_id, player in state["players"].items():
                color = tuple(player.get("color", (220, 220, 220)))
                position = (int(player["x"]), int(player["y"]))
                pygame.draw.circle(
                    world_surface,
                    (4, 7, 12),
                    (position[0] + 2, position[1] + 3),
                    PLAYER_RADIUS,
                )
                pygame.draw.circle(world_surface, color, position, PLAYER_RADIUS)
                pygame.draw.circle(world_surface, dim_color(color, 1.2), position, 6)
                if other_id == player_id:
                    pygame.draw.circle(
                        world_surface, TEXT, position, PLAYER_RADIUS + 5, 3
                    )
                label = player["name"] + (" (YOU)" if other_id == player_id else "")
                draw_text(
                    world_surface,
                    small_font,
                    label,
                    TEXT,
                    position[0],
                    position[1] - 43,
                    center=True,
                )
                draw_text(
                    world_surface,
                    small_font,
                    player.get("role") or "Choosing role",
                    MUTED,
                    position[0],
                    position[1] - 27,
                    center=True,
                )

            player = state["players"].get(player_id)
            draw_game_view(screen, world_surface, player, view_mode)
            draw_focus_atmosphere(screen, state["breach_meter"], view_mode)

            pygame.draw.rect(screen, (10, 14, 22), (0, 0, WINDOW_WIDTH, HUD_HEIGHT))
            pygame.draw.line(
                screen,
                (48, 58, 74),
                (0, HUD_HEIGHT - 2),
                (WINDOW_WIDTH, HUD_HEIGHT - 2),
                1,
            )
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
            breach_bar = pygame.Rect(382, 48, 150, 12)
            pygame.draw.rect(screen, (28, 36, 48), breach_bar)
            fill_width = int(breach_bar.width * state["breach_meter"] / 100)
            if fill_width:
                pygame.draw.rect(
                    screen,
                    breach_color,
                    (breach_bar.x, breach_bar.y, fill_width, breach_bar.height),
                )
            pygame.draw.rect(screen, (70, 82, 100), breach_bar, 1)
            draw_text(screen, font, f"Tasks: {completed}/3", TEXT, 590, 16)
            for index in range(3):
                pip_color = GREEN if index < completed else (53, 65, 84)
                pygame.draw.rect(
                    screen,
                    pip_color,
                    (690 + index * 18, 21, 12, 12),
                )
            draw_text(
                screen,
                small_font,
                "Move: WASD/arrows   Interact: E   View: TAB",
                MUTED,
                20,
                52,
            )
            view_label = "Focused" if view_mode == VIEW_FOCUSED else "Global"
            draw_text(screen, small_font, f"View: {view_label}", MUTED, 790, 16)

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
