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

TERMINALS = {
    "terminal_python": {
        "label": "Python Terminal",
        "x": 150,
        "y": 250,
        "color": (70, 150, 255),
    },
    "terminal_crypto": {
        "label": "Crypto Terminal",
        "x": 450,
        "y": 250,
        "color": (190, 100, 255),
    },
    "terminal_network": {
        "label": "Network Terminal",
        "x": 750,
        "y": 250,
        "color": (70, 220, 150),
    },
}

ROLE_COLORS = {
    "Python Engineer": (70, 150, 255),
    "Cryptographer": (190, 100, 255),
    "Network Analyst": (70, 220, 150),
}

