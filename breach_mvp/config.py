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

MAP_IMAGE_RECT = (0, 110, 1000, 563)

WALKABLE_AREAS = (
    (445, 133, 282, 214),  # cafeteria/top task room
    (168, 198, 106, 112),  # upper left room
    (168, 490, 106, 112),  # lower left room
    (109, 310, 166, 182),  # left corridor spine
    (275, 310, 80, 132),  # left center room
    (277, 226, 170, 85),  # upper center corridor
    (394, 310, 54, 224),  # center vertical corridor
    (270, 532, 128, 70),  # lower left corridor
    (394, 427, 82, 108),  # lower center service room
    (473, 505, 138, 136),  # storage/spawn area
    (535, 330, 90, 220),  # center-right vertical corridor
    (620, 418, 135, 90),  # admin/core task room
    (752, 310, 160, 195),  # right corridor spine
    (728, 186, 102, 125),  # upper right room
    (755, 506, 94, 128),  # lower right room
    (908, 323, 78, 148),  # far right nav
    (830, 392, 86, 68),  # right middle connector
)

SPAWN_POINTS = (
    (500, 610),
    (535, 610),
    (570, 610),
    (595, 610),
)

PRESSURE_PADS = {
    "pad_left": {"x": 536, "y": 568},
    "pad_right": {"x": 592, "y": 568},
}

TERMINALS = {
    "terminal_python": {
        "label": "Dev Console",
        "x": 220,
        "y": 255,
        "color": (70, 150, 255),
    },
    "terminal_crypto": {
        "label": "Crypto Vault",
        "x": 565,
        "y": 235,
        "color": (190, 100, 255),
    },
    "terminal_network": {
        "label": "Firewall Panel",
        "x": 835,
        "y": 388,
        "color": (70, 220, 150),
    },
    "terminal_core": {
        "label": "Core Server",
        "x": 670,
        "y": 462,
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
