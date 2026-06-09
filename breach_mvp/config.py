WINDOW_WIDTH = 1000
WINDOW_HEIGHT = 700
SERVER_HOST = "0.0.0.0"
SERVER_PORT = 8765
BROADCAST_HZ = 20

PLAYER_RADIUS = 18
PLAYER_SPEED = 4
MIN_X = PLAYER_RADIUS
MAX_X = WINDOW_WIDTH - PLAYER_RADIUS
MIN_Y = 90 + PLAYER_RADIUS
MAX_Y = WINDOW_HEIGHT - PLAYER_RADIUS

INTERACTION_RANGE = 80
GAME_DURATION_SECONDS = 300
MIN_PLAYERS = 2
PRESSURE_PAD_RADIUS = 38

MAP_ROOMS = (
    {
        "name": "Dev Console",
        "rect": (55, 130, 230, 170),
        "floor_color": (24, 42, 62),
        "wall_color": (70, 150, 255),
    },
    {
        "name": "Crypto Vault",
        "rect": (385, 115, 230, 155),
        "floor_color": (43, 32, 63),
        "wall_color": (190, 100, 255),
    },
    {
        "name": "Firewall Ops",
        "rect": (715, 130, 230, 170),
        "floor_color": (22, 49, 45),
        "wall_color": (70, 220, 150),
    },
    {
        "name": "Malware Lab",
        "rect": (60, 400, 245, 175),
        "floor_color": (54, 34, 38),
        "wall_color": (245, 90, 90),
    },
    {
        "name": "Backbone Hub",
        "rect": (365, 320, 270, 135),
        "floor_color": (34, 43, 58),
        "wall_color": (150, 163, 184),
    },
    {
        "name": "Core Server",
        "rect": (710, 395, 235, 190),
        "floor_color": (57, 47, 25),
        "wall_color": (245, 205, 80),
    },
    {
        "name": "Spawn",
        "rect": (390, 555, 220, 100),
        "floor_color": (29, 46, 50),
        "wall_color": (120, 210, 220),
    },
)

MAP_CORRIDORS = (
    {"rect": (285, 190, 100, 70)},
    {"rect": (615, 190, 100, 70)},
    {"rect": (475, 270, 70, 285)},
    {"rect": (305, 465, 170, 70)},
    {"rect": (545, 465, 165, 70)},
    {"rect": (465, 520, 90, 55)},
)

WALKABLE_AREAS = tuple(room["rect"] for room in MAP_ROOMS) + tuple(
    corridor["rect"] for corridor in MAP_CORRIDORS
)

SPAWN_POINTS = (
    (430, 610),
    (480, 610),
    (530, 610),
    (570, 610),
)

SERVER_RACKS = (
    {"label": "DEV-01", "rect": (80, 160, 42, 100), "color": (70, 150, 255)},
    {"label": "DEV-02", "rect": (135, 160, 42, 100), "color": (70, 150, 255)},
    {"label": "KEY-01", "rect": (410, 145, 44, 92), "color": (190, 100, 255)},
    {"label": "KEY-02", "rect": (555, 145, 34, 92), "color": (190, 100, 255)},
    {"label": "FW-01", "rect": (740, 160, 42, 100), "color": (70, 220, 150)},
    {"label": "FW-02", "rect": (885, 160, 34, 100), "color": (70, 220, 150)},
    {"label": "LAB-01", "rect": (90, 430, 42, 105), "color": (245, 90, 90)},
    {"label": "LAB-02", "rect": (240, 430, 36, 105), "color": (245, 90, 90)},
    {"label": "RTR-01", "rect": (390, 345, 42, 80), "color": (150, 163, 184)},
    {"label": "RTR-02", "rect": (568, 345, 42, 80), "color": (150, 163, 184)},
    {"label": "CORE-A", "rect": (735, 425, 46, 118), "color": (245, 205, 80)},
    {"label": "CORE-B", "rect": (880, 425, 38, 118), "color": (245, 205, 80)},
)

PRESSURE_PADS = {
    "pad_left": {"x": 430, "y": 505},
    "pad_right": {"x": 625, "y": 505},
}

TERMINALS = {
    "terminal_python": {
        "label": "Dev Console",
        "x": 215,
        "y": 220,
        "color": (70, 150, 255),
    },
    "terminal_crypto": {
        "label": "Crypto Vault",
        "x": 500,
        "y": 205,
        "color": (190, 100, 255),
    },
    "terminal_network": {
        "label": "Firewall Panel",
        "x": 830,
        "y": 220,
        "color": (70, 220, 150),
    },
    "terminal_core": {
        "label": "Core Server",
        "x": 825,
        "y": 485,
        "color": (245, 205, 80),
    },
}

NORMAL_TERMINALS = (
    "terminal_python",
    "terminal_crypto",
    "terminal_network",
)

ROLE_COLORS = {
    "Python Engineer": (70, 150, 255),
    "Cryptographer": (190, 100, 255),
    "Network Analyst": (70, 220, 150),
}
