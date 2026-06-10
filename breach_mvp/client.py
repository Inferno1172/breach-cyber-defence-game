import asyncio
import json
import math
from pathlib import Path
import queue
import random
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
CURRENT_PLAYER_LABEL = (95, 230, 255)
CARET_BLINK_SECONDS = 0.45
SPRITE_HEIGHT = 72
TERMINAL_SPRITE_HEIGHT = 136
ROLE_REVEAL_SECONDS = 3.2
ROLE_REVEAL_BLACK_SECONDS = 1.0
ROLE_REVEAL_FADE_SECONDS = 0.45
ROLE_REVEAL_GLITCH_SECONDS = 1.35
ROLE_REVEAL_BLACK_HOLD_SECONDS = 1.5
ROLE_REVEAL_SPOTLIGHT_SECONDS = 1.2
GAME_OVER_ANIMATION_SECONDS = 6.0
GAME_OVER_TRANSITION_SECONDS = 0.75
WRONG_ANSWER_EFFECT_SECONDS = 0.55
WRONG_ANSWER_SHAKE_PIXELS = 10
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
LAB_AMBIENT_PROPS = (
    {"kind": "monitor", "x": 92, "y": 430, "color": (70, 150, 255), "phase": 0.0},
    {"kind": "scanner", "x": 330, "y": 575, "color": (245, 205, 80), "phase": 1.4},
    {"kind": "monitor", "x": 680, "y": 585, "color": (70, 220, 150), "phase": 3.1},
    {"kind": "scanner", "x": 905, "y": 430, "color": (255, 165, 80), "phase": 4.0},
)
TITLE_FONT_CANDIDATES = ("bahnschrift", "segoeuisemibold", "segoeui", "arial")
UI_FONT_CANDIDATES = ("bahnschrift", "segoeui", "arial", "calibri")
GUIDE_BUTTON_RECT = pygame.Rect(WINDOW_WIDTH - 150, WINDOW_HEIGHT - 54, 130, 36)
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


def compact_number(value):
    try:
        return f"{float(value):g}"
    except (TypeError, ValueError):
        return str(value)


def format_insight_topic(row):
    topic = row.get("topic", "Topic")
    correct = row.get("correct", 0)
    attempts = row.get("attempts", 0)
    accuracy = row.get("accuracy", 0)
    return f"{topic} {correct}/{attempts} ({accuracy}%)"


def format_insight_list(rows, fallback):
    if not rows:
        return fallback
    return ", ".join(format_insight_topic(row) for row in rows[:2])


def make_font(candidates, size, bold=False):
    available_fonts = set(pygame.font.get_fonts())
    for name in candidates:
        normalized = name.lower().replace(" ", "")
        if normalized in available_fonts:
            return pygame.font.SysFont(normalized, size, bold=bold)
    return pygame.font.SysFont("arial", size, bold=bold)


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

    label = player["name"]
    label_color = CURRENT_PLAYER_LABEL if is_current else TEXT
    shadow = small_font.render(label, True, (3, 7, 12))
    shadow_rect = shadow.get_rect(center=(position[0] + 1, position[1] - 53))
    surface.blit(shadow, shadow_rect)
    draw_text(
        surface,
        small_font,
        label,
        label_color,
        position[0],
        position[1] - 54,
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


def draw_hud_metric(surface, font, small_font, label, value, color, x):
    draw_text(surface, small_font, label, MUTED, x, 14)
    draw_text(surface, font, value, color, x, 39)


def draw_system_pad(surface, terminal, color, is_close):
    pad_rect = pygame.Rect(0, 0, 190, 62)
    pad_rect.center = (terminal["x"], terminal["y"] + 82)
    pad = pygame.Surface(pad_rect.size, pygame.SRCALPHA)
    pygame.draw.ellipse(pad, (*color, 14), pad.get_rect())
    pygame.draw.ellipse(pad, (*color, 64 if is_close else 28), pad.get_rect(), 2)
    pygame.draw.line(
        pad,
        (*color, 34),
        (38, pad_rect.height // 2),
        (pad_rect.width - 38, pad_rect.height // 2),
        1,
    )
    surface.blit(pad, pad_rect)


def draw_ambient_lab_props(surface, small_font, now):
    for prop in LAB_AMBIENT_PROPS:
        bob = math.sin(now * 0.75 + prop["phase"]) * 5
        x = int(prop["x"])
        y = int(prop["y"] + bob)
        color = prop["color"]
        kind = prop["kind"]

        glow_rect = pygame.Rect(0, 0, 86, 54)
        glow_rect.center = (x, y)
        glow = pygame.Surface(glow_rect.size, pygame.SRCALPHA)
        pygame.draw.ellipse(glow, (*color, 20), glow.get_rect())
        surface.blit(glow, glow_rect)

        if kind == "monitor":
            base = pygame.Rect(0, 0, 52, 30)
            base.center = (x, y)
            pygame.draw.rect(surface, (10, 16, 26), base, border_radius=4)
            pygame.draw.rect(surface, (*color, 120), base, 2, border_radius=4)
            line_y = base.y + 10
            pygame.draw.line(surface, color, (base.x + 9, line_y), (base.x + 22, line_y), 1)
            pygame.draw.line(surface, color, (base.x + 27, line_y + 7), (base.right - 8, line_y + 7), 1)
            pygame.draw.line(surface, (4, 8, 14), (x - 18, base.bottom + 7), (x + 18, base.bottom + 7), 3)
        elif kind == "scanner":
            pygame.draw.circle(surface, (10, 16, 26), (x, y), 18)
            pygame.draw.circle(surface, (*color, 130), (x, y), 18, 2)
            sweep_angle = now * 0.55 + prop["phase"]
            end = (x + int(math.cos(sweep_angle) * 24), y + int(math.sin(sweep_angle) * 24))
            pygame.draw.line(surface, color, (x, y), end, 2)
            pygame.draw.circle(surface, color, (x, y), 4)


def draw_action_strip(surface, small_font, me):
    strip = pygame.Rect(24, WINDOW_HEIGHT - 58, 560, 34)
    pygame.draw.rect(surface, (13, 20, 32), strip, border_radius=5)
    pygame.draw.rect(surface, (42, 56, 78), strip, 1, 5)
    is_attacker = me.get("social_role") == "impostor"
    goal = "Goal: destroy the most before time ends" if is_attacker else "Goal: recover the most before time ends"
    action = "E challenge  |  X abilities" if is_attacker else "E challenge near a highlighted system"
    draw_text(surface, small_font, goal, TEXT, strip.x + 14, strip.y + 8)
    draw_text(surface, small_font, action, ORANGE if is_attacker else YELLOW, strip.x + 285, strip.y + 8)


class GlitchIntro:
    def __init__(
        self,
        size,
        duration=ROLE_REVEAL_GLITCH_SECONDS,
        intensity=0.82,
        slice_count=28,
        jitter_strength=9,
        noise_amount=0.32,
        rgb_split=True,
        label="SIGNAL LOADING",
    ):
        self.size = size
        self.duration = duration
        self.intensity = intensity
        self.slice_count = slice_count
        self.jitter_strength = jitter_strength
        self.noise_amount = noise_amount
        self.rgb_split = rgb_split
        self.label = label
        self.started_at = None
        self._rng = random.Random()
        self._last_plan_at = -1.0
        self._slices = []
        self._blocks = []

    def start(self, now):
        self.started_at = now
        self._rng.seed(int(now * 1000))
        self._last_plan_at = -1.0
        self._slices = []
        self._blocks = []

    def is_finished(self, now):
        return self.started_at is not None and now - self.started_at >= self.duration

    def _progress(self, now):
        if self.started_at is None:
            return 0.0
        return max(0.0, min(1.0, (now - self.started_at) / self.duration))

    def _refresh_plan(self, progress, now):
        if now - self._last_plan_at < 0.045:
            return
        self._last_plan_at = now
        width, height = self.size
        remaining = max(0.12, 1.0 - progress)
        strength = self.intensity * (0.35 + remaining * 0.9)
        count = max(8, int(self.slice_count * (0.55 + remaining)))
        self._slices = []
        y = 0
        while y < height and len(self._slices) < count:
            slice_h = self._rng.randint(4, max(9, int(34 * strength)))
            if self._rng.random() < 0.35:
                slice_h = self._rng.randint(2, 6)
            max_shift = max(3, int(width * 0.065 * strength))
            shift = self._rng.randint(-max_shift, max_shift)
            visible = progress > 0.78 or self._rng.random() < 0.28 + progress * 0.8
            self._slices.append((y, min(slice_h, height - y), shift, visible))
            y += slice_h + self._rng.randint(0, max(2, int(12 * strength)))

        block_count = int(7 + 20 * self.noise_amount * strength)
        self._blocks = []
        for _ in range(block_count):
            block_w = self._rng.randint(10, max(18, int(85 * strength)))
            block_h = self._rng.randint(4, max(8, int(28 * strength)))
            x = self._rng.randint(0, max(0, width - block_w))
            y = self._rng.randint(0, max(0, height - block_h))
            shift = self._rng.randint(-max_shift, max_shift)
            color = self._rng.choice(
                (
                    (0, 255, 235, self._rng.randint(55, 145)),
                    (255, 35, 190, self._rng.randint(55, 145)),
                    (245, 205, 80, self._rng.randint(40, 110)),
                    (255, 255, 255, self._rng.randint(25, 80)),
                )
            )
            self._blocks.append((x, y, block_w, block_h, shift, color))

    def draw(self, target, source, now, font=None):
        progress = self._progress(now)
        self._refresh_plan(progress, now)
        width, height = self.size
        remaining = max(0.0, 1.0 - progress)
        burst = 0.25 + remaining * self.intensity
        shake = int(self.jitter_strength * burst)
        base_dx = self._rng.randint(-shake, shake) if shake else 0
        base_dy = self._rng.randint(-max(1, shake // 2), max(1, shake // 2)) if shake else 0

        target.fill((0, 0, 0))
        hidden_alpha = int(205 * max(0.0, 1.0 - progress * 1.45))
        if progress > 0.74:
            target.blit(source, (base_dx, base_dy))

        for y, slice_h, shift, visible in self._slices:
            if not visible:
                continue
            target.blit(source, (base_dx + shift, base_dy + y), pygame.Rect(0, y, width, slice_h))
            if self.rgb_split and self._rng.random() < 0.7:
                rgb_shift = max(2, abs(shift) // 2 + self._rng.randint(1, 7))
                target.blit(source, (base_dx + shift - rgb_shift, base_dy + y), pygame.Rect(0, y, width, slice_h), special_flags=pygame.BLEND_ADD)
                cyan = pygame.Surface((width, slice_h), pygame.SRCALPHA)
                cyan.fill((0, 220, 255, int(32 + 65 * burst)))
                target.blit(cyan, (base_dx + shift + rgb_shift, base_dy + y), special_flags=pygame.BLEND_RGBA_ADD)

        for x, y, block_w, block_h, shift, color in self._blocks:
            rect = pygame.Rect(x, y, block_w, block_h)
            if self._rng.random() < 0.55:
                target.blit(source, (x + shift, y), rect)
            block = pygame.Surface((block_w, block_h), pygame.SRCALPHA)
            block.fill(color)
            target.blit(block, (x, y))

        static = pygame.Surface((width, height), pygame.SRCALPHA)
        line_alpha = int(18 + 55 * self.noise_amount * burst)
        for y in range(self._rng.randint(0, 3), height, 4):
            color = (255, 255, 255, line_alpha if y % 8 else line_alpha // 2)
            pygame.draw.line(static, color, (0, y), (width, y), 1)
        specks = int(95 * self.noise_amount * (0.35 + burst))
        for _ in range(specks):
            x = self._rng.randrange(width)
            y = self._rng.randrange(height)
            alpha = self._rng.randint(30, 105)
            pygame.draw.rect(static, (255, 255, 255, alpha), (x, y, self._rng.randint(1, 3), 1))
        target.blit(static, (0, 0))

        if hidden_alpha > 0:
            veil = pygame.Surface((width, height), pygame.SRCALPHA)
            veil.fill((0, 0, 0, hidden_alpha))
            target.blit(veil, (0, 0))

        if font and self.label:
            label = self.label
            if self._rng.random() < 0.22:
                label = "SIGNAL L0ADING"
            rendered = font.render(label, True, (180, 245, 235))
            rect = rendered.get_rect(center=(width // 2 + base_dx, height // 2 + 150 + base_dy))
            target.blit(rendered, rect)
            if self.rgb_split:
                red = font.render(label, True, (255, 55, 95))
                cyan = font.render(label, True, (40, 230, 255))
                target.blit(red, rect.move(-4, 0))
                target.blit(cyan, rect.move(4, 0), special_flags=pygame.BLEND_ADD)


def role_reveal_total_seconds(reveal):
    intro = reveal.get("glitch_intro") if reveal else None
    intro_seconds = intro.duration if intro else 0.0
    return (
        intro_seconds
        + ROLE_REVEAL_BLACK_HOLD_SECONDS
        + ROLE_REVEAL_SPOTLIGHT_SECONDS
        + ROLE_REVEAL_SECONDS
    )


def draw_spotlight_reveal(surface, source, progress, now):
    progress = max(0.0, min(1.0, progress))
    eased = 1.0 - (1.0 - progress) ** 3
    max_radius = int(math.hypot(WINDOW_WIDTH, WINDOW_HEIGHT))
    radius = int(28 + (max_radius - 28) * eased)
    center = (
        WINDOW_WIDTH // 2 + int(math.sin(now * 18.0) * 8 * (1.0 - progress)),
        WINDOW_HEIGHT // 2 + int(math.cos(now * 15.0) * 6 * (1.0 - progress)),
    )

    surface.blit(source, (0, 0))
    overlay = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
    overlay.fill((0, 0, 0, 255))
    pygame.draw.circle(overlay, (0, 0, 0, 0), center, radius)
    surface.blit(overlay, (0, 0))

    ring_alpha = int(170 * (1.0 - progress))
    if ring_alpha > 0:
        ring = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
        pygame.draw.circle(ring, (95, 230, 255, ring_alpha), center, radius, 3)
        pygame.draw.circle(
            ring,
            (255, 35, 190, ring_alpha // 2),
            (center[0] - 4, center[1]),
            radius + 4,
            1,
        )
        surface.blit(ring, (0, 0))


def draw_role_reveal(surface, title_font, font, small_font, reveal, now):
    intro = reveal.get("glitch_intro")
    if intro and not intro.is_finished(now):
        intro.draw(surface, surface.copy(), now, small_font)
        return

    intro_seconds = intro.duration if intro else 0.0
    transition_elapsed = max(0.0, now - reveal["started_at"] - intro_seconds)
    source = surface.copy()
    if transition_elapsed < ROLE_REVEAL_BLACK_HOLD_SECONDS:
        surface.fill((0, 0, 0))
        return

    spotlight_elapsed = transition_elapsed - ROLE_REVEAL_BLACK_HOLD_SECONDS
    if spotlight_elapsed < ROLE_REVEAL_SPOTLIGHT_SECONDS:
        draw_spotlight_reveal(
            surface,
            source,
            spotlight_elapsed / ROLE_REVEAL_SPOTLIGHT_SECONDS,
            now,
        )
        return

    elapsed = max(0.0, spotlight_elapsed - ROLE_REVEAL_SPOTLIGHT_SECONDS)
    role = reveal["role"]
    specialty = reveal.get("specialty") or "Specialist"
    is_attacker = role == "impostor"
    role_label = "ATTACKER" if is_attacker else "DEFENDER"
    accent = ORANGE if is_attacker else GREEN
    mission = (
        "Disrupt systems and cause the most damage before time expires."
        if is_attacker
        else "Repair systems and recover the most infrastructure before time expires."
    )
    tip = "Press X for abilities after earning points." if is_attacker else "Press E near highlighted systems to repair."
    if intro:
        black_alpha = max(
            185,
            220 - int(35 * min(1.0, elapsed / ROLE_REVEAL_FADE_SECONDS)),
        )
        card_progress = max(0.0, min(1.0, elapsed / ROLE_REVEAL_FADE_SECONDS))
    elif elapsed < ROLE_REVEAL_BLACK_SECONDS:
        black_alpha = 255
        card_progress = 0.0
    else:
        fade_elapsed = elapsed - ROLE_REVEAL_BLACK_SECONDS
        black_alpha = max(
            185,
            255 - int(70 * min(1.0, fade_elapsed / ROLE_REVEAL_FADE_SECONDS)),
        )
        card_progress = max(
            0.0,
            min(1.0, (elapsed - ROLE_REVEAL_BLACK_SECONDS) / ROLE_REVEAL_FADE_SECONDS),
        )

    overlay = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
    overlay.fill((2, 5, 12, black_alpha))
    surface.blit(overlay, (0, 0))
    if card_progress <= 0:
        return

    card_alpha = int(255 * card_progress)
    card = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
    box = pygame.Rect(150, 135, 700, 380)
    pygame.draw.rect(card, (16, 24, 38, int(245 * card_progress)), box, border_radius=8)
    pygame.draw.rect(card, (*accent, card_alpha), box, 3, 8)
    pygame.draw.line(
        card,
        (42, 56, 78, card_alpha),
        (box.x + 45, box.y + 96),
        (box.right - 45, box.y + 96),
        1,
    )

    muted_color = (*MUTED, card_alpha)
    text_color = (*TEXT, card_alpha)
    accent_color = (*accent, card_alpha)
    yellow_color = (*YELLOW, card_alpha)
    draw_text(card, small_font, "ROLE ASSIGNED", muted_color, WINDOW_WIDTH // 2, box.y + 42, center=True)
    draw_text(card, title_font, role_label, accent_color, WINDOW_WIDTH // 2, box.y + 105, center=True)
    draw_text(card, font, specialty, text_color, WINDOW_WIDTH // 2, box.y + 165, center=True)
    draw_text(card, small_font, specialty_terminal_label(specialty), muted_color, WINDOW_WIDTH // 2, box.y + 196, center=True)

    draw_text(card, font, "Mission", yellow_color, box.x + 80, box.y + 250)
    for index, line in enumerate(wrapped_lines(small_font, mission, 520)):
        draw_text(card, small_font, line, text_color, box.x + 100, box.y + 286 + index * 22)
    draw_text(card, small_font, tip, accent_color, box.x + 100, box.y + 344)
    draw_text(card, small_font, "Enter / Space / Esc to skip", muted_color, WINDOW_WIDTH // 2, box.bottom - 30, center=True)
    surface.blit(card, (0, 0))


def draw_wrong_answer_flash(surface, effect, now):
    elapsed = now - effect["started_at"]
    if elapsed >= WRONG_ANSWER_EFFECT_SECONDS:
        return
    progress = max(0.0, min(1.0, elapsed / WRONG_ANSWER_EFFECT_SECONDS))
    alpha = int(150 * (1.0 - progress))
    overlay = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
    overlay.fill((255, 24, 48, alpha))
    surface.blit(overlay, (0, 0))


def shake_offset(effect, now):
    if not effect:
        return (0, 0)
    elapsed = now - effect["started_at"]
    if elapsed >= WRONG_ANSWER_EFFECT_SECONDS:
        return (0, 0)
    strength = int(WRONG_ANSWER_SHAKE_PIXELS * (1.0 - elapsed / WRONG_ANSWER_EFFECT_SECONDS))
    if strength <= 0:
        return (0, 0)
    return (random.randint(-strength, strength), random.randint(-strength, strength))


def draw_interact_highlight(surface, rect, font):
    highlight_rect = rect.inflate(18, 18)
    pygame.draw.rect(surface, YELLOW, highlight_rect, 3, 8)
    badge_rect = pygame.Rect(0, 0, 26, 22)
    badge_rect.center = (highlight_rect.right - 8, highlight_rect.top + 14)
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
    glow_rect = sprite_rect.inflate(44, 34)
    glow = pygame.Surface(glow_rect.size, pygame.SRCALPHA)
    pygame.draw.ellipse(glow, (*status_color, 38), glow.get_rect())
    surface.blit(glow, glow_rect)

    shadow_rect = pygame.Rect(0, 0, sprite_rect.width + 54, 22)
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
        bar_rect = pygame.Rect(0, 0, sprite_rect.width + 28, 8)
        bar_rect.center = (sprite_rect.centerx, sprite_rect.bottom + 10)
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


def local_player_won(result, player):
    social_role = player.get("social_role", "")
    if result == "crewmate_win":
        return social_role != "impostor"
    if result == "impostor_win":
        return social_role == "impostor"
    return False


def game_over_title(result, ended_by_timer):
    if result == "crewmate_win":
        return "DEFENDERS HELD THE LAB" if ended_by_timer else "DEFENDERS RESTORED THE LAB"
    if ended_by_timer:
        return "ATTACKERS OVERRAN THE LAB"
    return "ATTACKERS CRASHED THE LAB"


class EndScreenAnimation:
    def __init__(
        self,
        size,
        mode,
        duration=GAME_OVER_ANIMATION_SECONDS,
        intensity=1.0,
        particle_count=150,
        speed=1.0,
    ):
        self.size = size
        self.mode = mode
        self.duration = duration
        self.intensity = intensity
        self.particle_count = particle_count
        self.speed = speed
        self.started_at = None
        self._rng = random.Random()
        self._confetti = []
        self._last_glitch_at = -1.0
        self._glitch_slices = []
        self._glitch_blocks = []

    def start(self, now):
        self.started_at = now
        self._rng.seed(int(now * 1000))
        self._last_glitch_at = -1.0
        self._glitch_slices = []
        self._glitch_blocks = []
        self._confetti = []
        if self.mode == "victory":
            self._spawn_confetti()

    def transition_progress(self, now):
        if self.started_at is None:
            return 0.0
        elapsed = max(0.0, now - self.started_at)
        return max(0.0, min(1.0, elapsed / GAME_OVER_TRANSITION_SECONDS))

    def _spawn_confetti(self):
        width, height = self.size
        palette = (
            (95, 230, 255),
            (65, 220, 130),
            (245, 205, 80),
            (255, 105, 185),
            (255, 165, 80),
            (170, 130, 255),
            (255, 255, 255),
        )
        for index in range(self.particle_count):
            side = -1 if index % 2 == 0 else 1
            x = -30 if side < 0 else width + 30
            y = self._rng.uniform(65, height * 0.62)
            speed_x = self._rng.uniform(210, 520) * -side * self.speed
            speed_y = self._rng.uniform(-260, 95) * self.speed
            size = self._rng.randint(4, 11)
            shape = self._rng.choice(("rect", "line", "circle"))
            self._confetti.append(
                {
                    "x": x + self._rng.uniform(-80, 35) * side,
                    "y": y,
                    "vx": speed_x,
                    "vy": speed_y,
                    "size": size,
                    "angle": self._rng.uniform(0, math.tau),
                    "spin": self._rng.uniform(-7.0, 7.0),
                    "color": self._rng.choice(palette),
                    "shape": shape,
                    "delay": self._rng.uniform(0.0, 0.45),
                }
            )

    def _draw_confetti(self, surface, elapsed):
        width, height = self.size
        fade = max(0.0, min(1.0, (self.duration - elapsed) / 1.4))
        for piece in self._confetti:
            active_time = (elapsed - piece["delay"]) * self.speed
            if active_time < 0:
                continue
            gravity = 220 * self.intensity
            drift = math.sin(active_time * 4.2 + piece["angle"]) * 28
            x = piece["x"] + piece["vx"] * active_time + drift
            y = piece["y"] + piece["vy"] * active_time + 0.5 * gravity * active_time * active_time
            if y > height + 40 or x < -90 or x > width + 90:
                continue
            alpha = int(230 * fade)
            color = (*piece["color"], alpha)
            size = piece["size"]
            angle = piece["angle"] + piece["spin"] * active_time
            if piece["shape"] == "circle":
                pygame.draw.circle(surface, color, (int(x), int(y)), max(2, size // 2))
            elif piece["shape"] == "line":
                dx = math.cos(angle) * size * 1.5
                dy = math.sin(angle) * size * 1.5
                pygame.draw.line(surface, color, (x - dx, y - dy), (x + dx, y + dy), 2)
            else:
                rect = pygame.Rect(0, 0, size * 2, size)
                rect.center = (int(x), int(y))
                pygame.draw.rect(surface, color, rect, border_radius=2)

    def _refresh_loss_glitch(self, now, elapsed):
        if now - self._last_glitch_at < 0.055:
            return
        self._last_glitch_at = now
        width, height = self.size
        pulse = 0.65 + 0.35 * math.sin(elapsed * 11.0)
        strength = self.intensity * pulse
        slice_count = max(10, int(18 * strength))
        self._glitch_slices = []
        for _ in range(slice_count):
            y = self._rng.randint(0, height - 2)
            h = self._rng.randint(2, max(5, int(22 * strength)))
            shift = self._rng.randint(-int(48 * strength), int(48 * strength))
            alpha = self._rng.randint(35, 120)
            self._glitch_slices.append((y, h, shift, alpha))

        block_count = max(4, int(14 * strength))
        self._glitch_blocks = []
        for _ in range(block_count):
            block_w = self._rng.randint(24, 150)
            block_h = self._rng.randint(4, 34)
            x = self._rng.randint(0, max(0, width - block_w))
            y = self._rng.randint(70, max(70, height - block_h))
            color = self._rng.choice(
                (
                    (120, 0, 18, self._rng.randint(70, 160)),
                    (190, 20, 35, self._rng.randint(55, 135)),
                    (55, 0, 8, self._rng.randint(100, 190)),
                    (255, 40, 55, self._rng.randint(35, 95)),
                )
            )
            self._glitch_blocks.append((x, y, block_w, block_h, color))

    def _draw_loss_glitch(self, surface, elapsed, now):
        width, height = self.size
        self._refresh_loss_glitch(now, elapsed)
        layer = pygame.Surface((width, height), pygame.SRCALPHA)
        layer.fill((20, 0, 5, int(35 + 40 * self.intensity)))
        for y, h, shift, alpha in self._glitch_slices:
            color = (210, 20, 42, alpha)
            pygame.draw.rect(layer, color, pygame.Rect(max(0, shift), y, width, h))
            if self._rng.random() < 0.45:
                pygame.draw.rect(layer, (40, 0, 8, alpha + 40), pygame.Rect(0, y + h, width, 2))
        for x, y, block_w, block_h, color in self._glitch_blocks:
            pygame.draw.rect(layer, color, pygame.Rect(x, y, block_w, block_h))
        for y in range(self._rng.randint(0, 5), height, 6):
            pygame.draw.line(layer, (120, 0, 18, 42), (0, y), (width, y), 1)
        if self._rng.random() < 0.35:
            tear_y = self._rng.randint(95, height - 80)
            pygame.draw.rect(layer, (255, 20, 35, 120), pygame.Rect(0, tear_y, width, 3))
        surface.blit(layer, (self._rng.randint(-4, 4), self._rng.randint(-2, 2)))

    def draw(self, surface, now):
        if self.started_at is None:
            self.start(now)
        elapsed = max(0.0, now - self.started_at)
        if self.mode == "victory":
            layer = pygame.Surface(self.size, pygame.SRCALPHA)
            self._draw_confetti(layer, min(elapsed, self.duration))
            surface.blit(layer, (0, 0))
        else:
            self._draw_loss_glitch(surface, min(elapsed, self.duration), now)


def main():
    host = sys.argv[1] if len(sys.argv) > 1 else "localhost"
    uri = server_uri(host)
    network = NetworkClient(uri)
    network.start()

    pygame.init()
    pygame.key.set_repeat(250, 45)
    display = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT))
    pygame.display.set_caption("BREACH Multiplayer MVP")
    screen = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT))
    sprites = load_player_sprites()
    terminal_sprites = load_terminal_sprites()
    clock = pygame.time.Clock()
    title_font = make_font(TITLE_FONT_CANDIDATES, 36, bold=True)
    font = make_font(UI_FONT_CANDIDATES, 20)
    small_font = make_font(UI_FONT_CANDIDATES, 15)
    screen_name = "name"
    name = "Player"
    connected = False
    player_id = None
    selected_role = ""
    state = {
        "players": {},
        "tasks": {terminal_id: False for terminal_id in TERMINALS},
        "timer": 200,
        "breach_meter": 0,
        "status": "lobby",
        "minimum_players": 2,
        "difficulties": ("easy", "medium", "hard"),
        "difficulty_votes": {"easy": 0, "medium": 0, "hard": 0},
        "selected_difficulty": None,
        "vote_result_seconds": 3,
        "vote_result_tied": False,
        "vote_result_tied_options": [],
        "phase": "lobby",
        "result": None,
        "game_over_reason": "",
        "global_progress": 0,
        "score": {
            "baseline_health": 50,
            "average_health": 50,
            "net_health": 0,
            "defender_score": 0,
            "attacker_score": 0,
        },
        "learning_insights": {"self": None, "players": []},
        "recovery_task": {"active": False, "holder": None},
        "bodies": {},
        "manual_disabled_remaining": 0,
        "effects": {"blackout_remaining": 0, "false_alert": None},
    }
    popup = None
    result_popup = None
    pending_task = None
    answer = ""
    guide_open = False
    sabotage_menu_open = False
    ability_target_mode = ""
    role_reveal = None
    role_reveal_seen = False
    wrong_answer_effect = None
    insights_scroll = 0
    insights_scroll_max = 0
    insights_scroll_track_rect = pygame.Rect(0, 0, 0, 0)
    insights_scroll_thumb_rect = pygame.Rect(0, 0, 0, 0)
    insights_scroll_up_rect = pygame.Rect(0, 0, 0, 0)
    insights_scroll_down_rect = pygame.Rect(0, 0, 0, 0)
    insights_scroll_dragging = False
    insights_scroll_drag_offset = 0
    end_screen_animation = None
    end_screen_animation_key = None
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
        if state.get("status") in ("win", "loss") and insights_scroll_max > 0:
            held_keys = pygame.key.get_pressed()
            held_direction = 0
            if held_keys[pygame.K_DOWN] or held_keys[pygame.K_s] or held_keys[pygame.K_j] or held_keys[pygame.K_SPACE]:
                held_direction += 1
            if held_keys[pygame.K_UP] or held_keys[pygame.K_w] or held_keys[pygame.K_k]:
                held_direction -= 1
            if held_direction:
                insights_scroll = max(
                    0,
                    min(insights_scroll_max, insights_scroll + int(480 * dt * held_direction)),
                )
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif role_reveal and now - role_reveal["started_at"] < role_reveal_total_seconds(role_reveal):
                if event.type == pygame.KEYDOWN and event.key in (
                    pygame.K_RETURN,
                    pygame.K_SPACE,
                    pygame.K_ESCAPE,
                ):
                    role_reveal["started_at"] = now - role_reveal_total_seconds(role_reveal)
            elif event.type == pygame.MOUSEWHEEL and state.get("status") in ("win", "loss"):
                insights_scroll = max(0, min(insights_scroll_max, insights_scroll - event.y * 160))
            elif event.type == pygame.MOUSEBUTTONDOWN and state.get("status") in ("win", "loss") and event.button in (4, 5):
                direction = -1 if event.button == 4 else 1
                insights_scroll = max(0, min(insights_scroll_max, insights_scroll + direction * 160))
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                insights_scroll_dragging = False
            elif event.type == pygame.MOUSEMOTION and insights_scroll_dragging:
                track_range = insights_scroll_track_rect.height - insights_scroll_thumb_rect.height
                if track_range > 0 and insights_scroll_max > 0:
                    thumb_y = event.pos[1] - insights_scroll_drag_offset
                    thumb_y = max(
                        insights_scroll_track_rect.y,
                        min(insights_scroll_track_rect.bottom - insights_scroll_thumb_rect.height, thumb_y),
                    )
                    ratio = (thumb_y - insights_scroll_track_rect.y) / track_range
                    insights_scroll = int(ratio * insights_scroll_max)
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if state.get("status") in ("win", "loss"):
                    if insights_scroll_up_rect.collidepoint(event.pos):
                        insights_scroll = 0
                        continue
                    if insights_scroll_down_rect.collidepoint(event.pos):
                        insights_scroll = min(insights_scroll_max, insights_scroll + 260)
                        continue
                    if insights_scroll_track_rect.collidepoint(event.pos) and insights_scroll_max > 0:
                        if insights_scroll_thumb_rect.collidepoint(event.pos):
                            insights_scroll_dragging = True
                            insights_scroll_drag_offset = event.pos[1] - insights_scroll_thumb_rect.y
                        elif event.pos[1] < insights_scroll_thumb_rect.y:
                            insights_scroll = max(0, insights_scroll - 180)
                        else:
                            insights_scroll = min(insights_scroll_max, insights_scroll + 180)
                        continue
                    if insights_scroll_thumb_rect.collidepoint(event.pos):
                        insights_scroll_dragging = True
                        insights_scroll_drag_offset = event.pos[1] - insights_scroll_thumb_rect.y
                        continue
                if pending_task:
                    continue
                if GUIDE_BUTTON_RECT.collidepoint(event.pos):
                    guide_open = not guide_open
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    if sabotage_menu_open:
                        sabotage_menu_open = False
                        ability_target_mode = ""
                    elif guide_open:
                        guide_open = False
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
                    selected_role = ""
                    end_screen_animation = None
                    end_screen_animation_key = None
                    insights_scroll = 0
                    insights_scroll_dragging = False
                    set_player_fixing(player_visuals, player_id, False, now)
                    popup = None
                    result_popup = None
                    pending_task = None
                elif state["status"] in ("win", "loss") and event.key in (
                    pygame.K_UP,
                    pygame.K_DOWN,
                    pygame.K_PAGEUP,
                    pygame.K_PAGEDOWN,
                    pygame.K_HOME,
                    pygame.K_END,
                    pygame.K_w,
                    pygame.K_s,
                    pygame.K_k,
                    pygame.K_j,
                    pygame.K_SPACE,
                ):
                    if event.key in (pygame.K_UP, pygame.K_w, pygame.K_k):
                        insights_scroll = max(0, insights_scroll - 70)
                    elif event.key in (pygame.K_DOWN, pygame.K_s, pygame.K_j):
                        insights_scroll = min(insights_scroll_max, insights_scroll + 70)
                    elif event.key == pygame.K_PAGEUP:
                        insights_scroll = max(0, insights_scroll - 190)
                    elif event.key in (pygame.K_PAGEDOWN, pygame.K_SPACE):
                        insights_scroll = min(insights_scroll_max, insights_scroll + 190)
                    elif event.key == pygame.K_HOME:
                        insights_scroll = 0
                    elif event.key == pygame.K_END:
                        insights_scroll = insights_scroll_max
                elif result_popup:
                    if event.key in (pygame.K_RETURN, pygame.K_ESCAPE):
                        result_popup = None
                elif pending_task:
                    pass
                elif popup:
                    if event.key == pygame.K_RETURN:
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
                        if me.get("social_role") == "impostor":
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
                    wrong_answer_effect = None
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
                me = state["players"].get(player_id, {})
                server_specialty = me.get("specialty", "")
                if server_specialty != selected_role:
                    selected_role = server_specialty
                if phase != "playing" and pending_task:
                    pending_task = None
                    set_player_fixing(player_visuals, player_id, False, now)
                if phase == "playing":
                    screen_name = "game"
                    assigned_role = me.get("social_role", "")
                    if (
                        not role_reveal_seen
                        and assigned_role in ("crewmate", "impostor")
                    ):
                        glitch_intro = GlitchIntro((WINDOW_WIDTH, WINDOW_HEIGHT))
                        glitch_intro.start(now)
                        role_reveal = {
                            "started_at": now,
                            "role": assigned_role,
                            "specialty": me.get("specialty", ""),
                            "glitch_intro": glitch_intro,
                        }
                        role_reveal_seen = True
                        guide_open = False
                        sabotage_menu_open = False
                        ability_target_mode = ""
                        pending_task = None
                        set_player_fixing(player_visuals, player_id, False, now)
                elif phase == "vote_results":
                    screen_name = "vote_results"
                elif phase == "voting":
                    screen_name = "vote"
                elif phase == "lobby" and screen_name in (
                    "game",
                    "vote",
                    "vote_results",
                    "lobby",
                ):
                    screen_name = "role" if me.get("joined") and not server_specialty else "lobby"
                if phase != "playing":
                    role_reveal = None
                    role_reveal_seen = False
                    wrong_answer_effect = None
                if phase not in ("game_over", "win", "loss"):
                    end_screen_animation = None
                    end_screen_animation_key = None
            elif message_type == "task_opened":
                pending_task = None
                popup = message
                answer = ""
                set_player_fixing(player_visuals, player_id, True, now)
            elif message_type == "task_result":
                notice = message["message"]
                notice_color = GREEN if message["correct"] else RED
                notice_until = now + 3
                if not message.get("correct"):
                    wrong_answer_effect = {"started_at": now}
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
                insights_scroll = 0
                end_screen_animation = None
                end_screen_animation_key = None
                set_player_fixing(player_visuals, player_id, False, now)
                popup = None
                result_popup = None
                pending_task = None
                role_reveal = None
                wrong_answer_effect = None
                insights_scroll_dragging = False

        reveal_active = bool(
            role_reveal and now - role_reveal["started_at"] < role_reveal_total_seconds(role_reveal)
        )
        if (
            screen_name == "game"
            and not popup
            and not pending_task
            and not reveal_active
            and state.get("phase") == "playing"
        ):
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
            pygame.draw.line(screen, (42, 56, 78), (0, 82), (WINDOW_WIDTH, 82), 1)
            me = state["players"].get(player_id, {})
            specialty = me.get("specialty") or selected_role
            role_text = display_social_role(me.get("social_role", ""))
            draw_text(screen, small_font, "ROLE", MUTED, 24, 14)
            draw_text(screen, font, f"{role_text}", TEXT, 24, 39)
            draw_text(
                screen,
                small_font,
                f"{specialty_terminal_label(specialty)} | {specialty}",
                MUTED,
                24,
                62,
            )
            pygame.draw.line(screen, (42, 56, 78), (315, 16), (315, 66), 1)
            lab_health = max(0, min(100, int(state.get("global_progress", 0) * 100)))
            health_color = GREEN if lab_health >= 75 else YELLOW if lab_health >= 30 else RED
            difficulty = state.get("selected_difficulty") or "?"
            hud_items = (
                ("LAB HEALTH", f"{lab_health}%", health_color, 350),
                ("TIME", f"{state['timer']:03d}", TEXT, 500),
                ("DIFFICULTY", difficulty.upper(), TEXT, 625),
            )
            for label, value, color, x in hud_items:
                draw_hud_metric(screen, font, small_font, label, value, color, x)
            pygame.draw.line(screen, (42, 56, 78), (765, 16), (765, 66), 1)
            if me.get("social_role") == "impostor" and me.get("life_state") == "alive":
                attack_points = me.get("attack_points", 0)
                attack_bonus = me.get("attack_bonus", 0)
                draw_hud_metric(screen, font, small_font, "ATTACK POINTS", str(attack_points), ORANGE, 795)
                tools_note = "X abilities"
                if attack_bonus > 0:
                    tools_note += f" | Bonus +{attack_bonus} dmg"
                draw_text(screen, small_font, tools_note, ORANGE, 795, 62)
            else:
                draw_hud_metric(screen, font, small_font, "DEFENDER GOAL", "recover", GREEN, 795)
                draw_text(screen, small_font, "most by time", MUTED, 795, 62)

            for x in range(0, WINDOW_WIDTH, 50):
                pygame.draw.line(screen, (20, 28, 42), (x, 82), (x, WINDOW_HEIGHT))
            for y in range(82, WINDOW_HEIGHT, 50):
                pygame.draw.line(screen, (20, 28, 42), (0, y), (WINDOW_WIDTH, y))

            draw_ambient_lab_props(screen, small_font, now)

            player = state["players"].get(player_id)
            close_terminal = nearest_terminal(player, state)
            for terminal_id, terminal in TERMINALS.items():
                task = state["tasks"].get(terminal_id, {})
                complete = task_completed(task)
                cooling = isinstance(task, dict) and task.get("cooldown_remaining", 0) > 0
                sabotaged = isinstance(task, dict) and task.get("sabotaged")
                color = system_health_color(task, terminal["color"])
                if sabotaged and not complete:
                    color = RED
                if isinstance(task, dict) and "health" in task and cooling:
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
                draw_system_pad(screen, terminal, color, terminal_id == close_terminal)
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

            draw_action_strip(screen, small_font, me)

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
                else:
                    draw_text(
                        screen,
                        small_font,
                        "No role hint available.",
                        MUTED,
                        195,
                        y + 15,
                    )
                input_label = "Answer" if options else "One-word answer"
                pygame.draw.rect(screen, BG, (195, 440, 610, 48), border_radius=4)
                pygame.draw.rect(screen, (80, 120, 175), (195, 440, 610, 48), 2, 4)
                draw_text(screen, small_font, f"{input_label}:", MUTED, 205, 421)
                draw_text(screen, font, answer, TEXT, 210, 452)
                draw_typing_indicator(screen, font, answer, 210, 452, TEXT, now)
                help_text = "1-4: choose MCQ   Enter: submit   Esc: close" if options else "Type the term   Enter: submit   Esc: close"
                draw_text(
                    screen,
                    small_font,
                    help_text,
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
                result = state.get("result") or ("crewmate_win" if state["status"] == "win" else "impostor_win")
                me = state["players"].get(player_id, {})
                player_won = local_player_won(result, me)
                animation_mode = "victory" if player_won else "defeat"
                animation_key = (result, animation_mode)
                if end_screen_animation is None or end_screen_animation_key != animation_key:
                    end_screen_animation = EndScreenAnimation(
                        (WINDOW_WIDTH, WINDOW_HEIGHT),
                        animation_mode,
                        intensity=1.0 if animation_mode == "victory" else 1.12,
                        particle_count=170 if animation_mode == "victory" else 90,
                        speed=1.0,
                    )
                    end_screen_animation.start(now)
                    end_screen_animation_key = animation_key

                transition = end_screen_animation.transition_progress(now)
                overlay = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
                overlay.fill((4, 7, 12, int(220 * transition)))
                screen.blit(overlay, (0, 0))
                end_screen_animation.draw(screen, now)
                score = state.get("score", {})
                average_health = score.get("average_health", 0)
                baseline_health = score.get("baseline_health", 50)
                defender_score = score.get("defender_score", 0)
                attacker_score = score.get("attacker_score", 0)
                average_text = compact_number(average_health)
                baseline_text = compact_number(baseline_health)
                defender_text = compact_number(defender_score)
                attacker_text = compact_number(attacker_score)
                ended_by_timer = state.get("game_over_reason") == "timer"
                title = game_over_title(result, ended_by_timer)
                defenders_won = result == "crewmate_win"
                if ended_by_timer and defenders_won:
                    detail = f"Final lab health {average_text}% vs starting {baseline_text}%"
                    score_line = f"Net recovered: +{defender_text}%"
                elif ended_by_timer:
                    detail = f"Final lab health {average_text}% vs starting {baseline_text}%"
                    score_line = f"Net destroyed: +{attacker_text}%"
                else:
                    detail = "Systems restored to 100%" if defenders_won else "Systems reduced to 0%"
                    score_line = f"Final lab health: {average_text}%"
                title_color = GREEN if defenders_won else ORANGE
                if not player_won:
                    title_color = RED
                draw_text(
                    screen,
                    title_font,
                    title,
                    (3, 7, 12),
                    WINDOW_WIDTH // 2 + 2,
                    132,
                    center=True,
                )
                draw_text(
                    screen,
                    title_font,
                    title,
                    title_color,
                    WINDOW_WIDTH // 2,
                    130,
                    center=True,
                )
                draw_text(
                    screen,
                    font,
                    detail,
                    TEXT,
                    WINDOW_WIDTH // 2,
                    185,
                    center=True,
                )
                draw_text(
                    screen,
                    small_font,
                    score_line,
                    YELLOW,
                    WINDOW_WIDTH // 2,
                    215,
                    center=True,
                )
                insights = state.get("learning_insights", {})
                own_insight = insights.get("self") or {}
                player_insights = insights.get("players", [])
                panel = pygame.Rect(55, 245, 890, 405)
                pygame.draw.rect(screen, PANEL, panel, border_radius=8)
                pygame.draw.rect(screen, (80, 120, 175), panel, 2, 8)
                draw_text(screen, font, "Player Insights", YELLOW, panel.x + 24, panel.y + 16)
                draw_text(screen, small_font, "Mouse wheel, hold Down/S/Space, or click MORE", MUTED, panel.right - 410, panel.y + 20)
                mistakes = own_insight.get("mistakes", [])
                scroll_rect = pygame.Rect(panel.x + 24, panel.y + 50, panel.width - 48, panel.height - 90)
                report_lines = []
                insight_line_height = small_font.get_linesize() + 5

                def add_report_line(text, color=TEXT, indent=0, gap=0):
                    if text:
                        width = scroll_rect.width - 34 - indent
                        for line in wrapped_lines(small_font, text, width):
                            report_lines.append((line, color, indent, insight_line_height))
                    if gap:
                        report_lines.append(("", color, indent, gap))

                add_report_line("Summary Statistics", YELLOW, gap=8)
                if own_insight.get("attempts", 0):
                    accuracy = own_insight.get("accuracy", 0)
                    add_report_line(
                        f"You: {own_insight.get('correct', 0)}/{own_insight.get('attempts', 0)} correct ({accuracy}%)"
                    )
                    add_report_line(
                        "Strong: "
                        + format_insight_list(
                            own_insight.get("strengths", [])[:1],
                            "not enough correct answers yet",
                        ),
                        GREEN,
                    )
                    add_report_line(
                        "Review: "
                        + format_insight_list(
                            own_insight.get("weaknesses", [])[:1],
                            "no weak topic found",
                        ),
                        ORANGE,
                        gap=10,
                    )
                else:
                    add_report_line("No challenge attempts recorded this round.", MUTED, gap=10)

                add_report_line("Missed Questions", YELLOW, gap=6)
                if mistakes:
                    for index, mistake in enumerate(mistakes, start=1):
                        add_report_line(
                            f"{index}. {mistake.get('topic', 'Topic')} | {mistake.get('system', 'Lab')}",
                            YELLOW,
                        )
                        add_report_line(f"Question: {mistake.get('question', '')}", TEXT, indent=14)
                        add_report_line(
                            f"Your answer: {mistake.get('your_answer', '(blank)')}",
                            ORANGE,
                            indent=14,
                        )
                        add_report_line(
                            f"Correct answer: {mistake.get('correct_answer', '')}",
                            GREEN,
                            indent=14,
                            gap=10,
                        )
                else:
                    add_report_line("No wrong answers to review yet.", MUTED)
                add_report_line("", gap=8)
                add_report_line("Team Snapshot", YELLOW, gap=4)
                for insight in player_insights[:5]:
                    name = insight.get("name", "Player")[:18]
                    attempts = insight.get("attempts", 0)
                    accuracy = insight.get("accuracy", 0)
                    line = f"{name}: {accuracy}% over {attempts} Qs" if attempts else f"{name}: no attempts"
                    add_report_line(line, TEXT if attempts else MUTED)

                content_height = sum(height for _, _, _, height in report_lines) + 32
                max_scroll = max(0, content_height - scroll_rect.height)
                insights_scroll = min(insights_scroll, max_scroll)

                pygame.draw.rect(screen, (11, 16, 26), scroll_rect, border_radius=5)
                old_clip = screen.get_clip()
                screen.set_clip(scroll_rect)
                draw_y = scroll_rect.y + 8 - insights_scroll
                for text, color, indent, line_height in report_lines:
                    if text and scroll_rect.y - 22 <= draw_y <= scroll_rect.bottom:
                        draw_text(screen, small_font, text, color, scroll_rect.x + 12 + indent, draw_y)
                    draw_y += line_height
                screen.set_clip(old_clip)

                if max_scroll > 0:
                    track = pygame.Rect(scroll_rect.right - 10, scroll_rect.y + 6, 4, scroll_rect.height - 12)
                    thumb_height = max(18, int(track.height * scroll_rect.height / content_height))
                    thumb_y = track.y + int((track.height - thumb_height) * (insights_scroll / max_scroll))
                    pygame.draw.rect(screen, (42, 56, 78), track, border_radius=2)
                    thumb = pygame.Rect(track.x - 3, thumb_y, 10, thumb_height)
                    pygame.draw.rect(screen, YELLOW, thumb, border_radius=3)
                    insights_scroll_track_rect = track.inflate(16, 4)
                    insights_scroll_thumb_rect = thumb.inflate(10, 4)
                    insights_scroll_max = max_scroll
                    top_button = pygame.Rect(panel.right - 208, panel.bottom - 35, 92, 28)
                    more_button = pygame.Rect(panel.right - 106, panel.bottom - 35, 92, 28)
                    insights_scroll_up_rect = top_button.inflate(16, 16)
                    insights_scroll_down_rect = more_button.inflate(16, 16)
                    pygame.draw.rect(screen, (13, 20, 32), top_button, border_radius=4)
                    pygame.draw.rect(screen, (80, 120, 175), top_button, 1, 4)
                    pygame.draw.rect(screen, (13, 20, 32), more_button, border_radius=4)
                    pygame.draw.rect(screen, YELLOW, more_button, 1, 4)
                    draw_text(screen, small_font, "TOP", MUTED, top_button.centerx, top_button.centery, center=True)
                    draw_text(screen, small_font, "MORE", YELLOW, more_button.centerx, more_button.centery, center=True)
                    draw_text(screen, small_font, "Hold S/Down/Space or click MORE", MUTED, panel.x + 24, panel.bottom - 30)
                else:
                    insights_scroll_track_rect = pygame.Rect(0, 0, 0, 0)
                    insights_scroll_thumb_rect = pygame.Rect(0, 0, 0, 0)
                    insights_scroll_up_rect = pygame.Rect(0, 0, 0, 0)
                    insights_scroll_down_rect = pygame.Rect(0, 0, 0, 0)
                    insights_scroll_max = 0
                draw_text(
                    screen,
                    small_font,
                    "Press R to reset the shared lab",
                    MUTED,
                    WINDOW_WIDTH // 2,
                    674,
                    center=True,
                )

        pygame.draw.rect(screen, PANEL, GUIDE_BUTTON_RECT, border_radius=5)
        pygame.draw.rect(screen, (80, 120, 175), GUIDE_BUTTON_RECT, 2, 5)
        draw_text(
            screen,
            small_font,
            "Guide",
            TEXT,
            GUIDE_BUTTON_RECT.centerx,
            GUIDE_BUTTON_RECT.centery,
            center=True,
        )

        if guide_open:
            overlay = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
            overlay.fill((0, 0, 0, 190))
            screen.blit(overlay, (0, 0))
            box = pygame.Rect(110, 75, 780, 560)
            pygame.draw.rect(screen, PANEL, box, border_radius=8)
            pygame.draw.rect(screen, (80, 120, 175), box, 3, 8)
            draw_text(screen, title_font, "Lab Guide", TEXT, WINDOW_WIDTH // 2, 110, center=True)
            left_x = 150
            right_x = 520
            y = 150

            draw_text(screen, font, "Systems", YELLOW, left_x, y)
            y += 30
            for terminal_id in NORMAL_TERMINALS:
                task = state.get("tasks", {}).get(terminal_id, {})
                label = TERMINALS[terminal_id]["label"]
                health = task.get("health", 0) if isinstance(task, dict) else 0
                status = task.get("status", "UNKNOWN") if isinstance(task, dict) else "UNKNOWN"
                draw_text(screen, small_font, f"{label}", TEXT, left_x + 20, y)
                draw_text(screen, small_font, f"{health}% {status}", system_health_color(task, YELLOW), left_x + 190, y)
                y += 24

            y += 22
            draw_text(screen, font, "Objectives", YELLOW, left_x, y)
            y += 30
            objective_lines = [
                "Defender: recover as much health as possible before time ends.",
                "Attacker: destroy as much health as possible before time ends.",
                "At time 0, highest net recovery/damage wins.",
                "Use E near the highlighted system.",
            ]
            for line in objective_lines:
                for wrapped in wrapped_lines(small_font, line, 315):
                    draw_text(screen, small_font, wrapped, TEXT, left_x + 20, y)
                    y += 22

            y = 150
            draw_text(screen, font, "Controls", YELLOW, right_x, y)
            y += 30
            control_lines = [
                "WASD / arrows: move",
                "E: open nearby challenge",
                "1-4: answer multiple choice",
                "Enter: submit typed answer",
                "X: attacker abilities",
                "Esc: close panels",
            ]
            for line in control_lines:
                draw_text(screen, small_font, line, TEXT, right_x + 20, y)
                y += 24

            y += 22
            draw_text(screen, font, "Specialties", YELLOW, right_x, y)
            y += 30
            specialty_lines = [
                "Python Engineer -> Data Center",
                "Cryptographer -> Network Core",
                "Network Analyst -> Power Grid",
                "Matching system gives +5 bonus.",
            ]
            for line in specialty_lines:
                draw_text(screen, small_font, line, TEXT, right_x + 20, y)
                y += 24

            y = 455
            pygame.draw.line(screen, (80, 120, 175), (145, y - 18), (855, y - 18), 1)
            draw_text(screen, font, "Attacker Abilities", YELLOW, left_x, y)
            ability_lines = [
                "BLACKOUT: 1 AP, darkens one defender screen.",
                "FALSE_ALERT: 2 AP, forces a healthy system critical.",
                "MALWARE_INJECTION: 3 AP, damages a chosen system.",
            ]
            y += 30
            for line in ability_lines:
                draw_text(screen, small_font, line, TEXT, left_x + 20, y)
                y += 23
            draw_text(screen, small_font, "Results show the correct answer, explanation, and real-world relevance.", MUTED, left_x + 20, 578)
            draw_text(screen, small_font, "Esc to close", MUTED, WINDOW_WIDTH // 2, 610, center=True)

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

        if role_reveal:
            if now - role_reveal["started_at"] < role_reveal_total_seconds(role_reveal):
                draw_role_reveal(screen, title_font, font, small_font, role_reveal, now)
            else:
                role_reveal = None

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

        if wrong_answer_effect:
            if now - wrong_answer_effect["started_at"] < WRONG_ANSWER_EFFECT_SECONDS:
                draw_wrong_answer_flash(screen, wrong_answer_effect, now)
            else:
                wrong_answer_effect = None

        display.fill((2, 5, 12))
        offset_x, offset_y = shake_offset(wrong_answer_effect, now)
        display.blit(screen, (offset_x, offset_y))
        pygame.display.flip()
        clock.tick(60)

    network.close()
    pygame.quit()


if __name__ == "__main__":
    main()
    
