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

INTERACTION_RANGE = 120
TERMINAL_WIDTH = 140
TERMINAL_HEIGHT = 72
TERMINAL_COLLISION_PADDING = 8
GAME_DURATION_SECONDS = 300
MIN_PLAYERS = 3
PRESSURE_PAD_RADIUS = 38
DIFFICULTIES = ("easy", "medium", "hard")
TASK_COOLDOWN_SECONDS = 30
KILL_RANGE = 55
KILL_COOLDOWN_SECONDS = 30
SABOTAGE_COOLDOWN_SECONDS = 180
MANUAL_DISABLE_SECONDS = 20
MEETING_DURATION_SECONDS = 45
RECOVERY_INTERVAL_SECONDS = 120
REVIVE_RANGE = 65
BODY_REPORT_RANGE = 80
ANGEL_HINT_RANGE = 110
FINAL_FLAG = "CTF{PYTH0N_RULES}"

PRESSURE_PADS = {
    "pad_left": {"x": 350, "y": 510},
    "pad_right": {"x": 650, "y": 510},
}

MEETING_BUTTON = {"x": 500, "y": 585}
RECOVERY_TASK = {"label": "Recovery Task", "x": 850, "y": 510, "color": (255, 165, 80)}
SPAWN_POINTS = (
    {"x": 455, "y": 560},
    {"x": 500, "y": 525},
    {"x": 545, "y": 560},
    {"x": 455, "y": 610},
    {"x": 545, "y": 610},
    {"x": 500, "y": 640},
)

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
    "terminal_core": {
        "label": "Core Server",
        "x": 500,
        "y": 390,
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
