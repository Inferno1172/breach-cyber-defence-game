CHALLENGES = {
    "terminal_python": {
        "role": "Python Engineer",
        "difficulties": {
            "easy": {
                "title": "Broken Login",
                "question": "Which operator checks equality in Python?",
                "answer": "==",
                "hint": "One equals assigns. Two equals compares.",
            },
            "medium": {
                "title": "Password Check Bug",
                "question": "Fill the missing operator: if password ___ saved_password:",
                "answer": "==",
                "hint": "Use the comparison operator, not assignment.",
            },
            "hard": {
                "title": "Auth Logic Audit",
                "question": "What Python keyword combines two required checks: if user_ok ___ password_ok:",
                "answer": "and",
                "hint": "Both conditions must be true.",
            },
        },
    },
    "terminal_crypto": {
        "role": "Cryptographer",
        "difficulties": {
            "easy": {
                "title": "Caesar Firewall Key",
                "question": "Decode Caesar shift -3: KHOOR",
                "answer": "HELLO",
                "hint": "Move each letter 3 letters backward.",
            },
            "medium": {
                "title": "Shifted Access Token",
                "question": "Decode Caesar shift -3: VHFXUH",
                "answer": "SECURE",
                "hint": "Move each letter 3 letters backward.",
            },
            "hard": {
                "title": "Incident Cipher",
                "question": "Decode Caesar shift -7: AOPZ PZ H ALZA",
                "answer": "THIS IS A TEST",
                "hint": "Move each letter 7 letters backward.",
            },
        },
    },
    "terminal_network": {
        "role": "Network Analyst",
        "difficulties": {
            "easy": {
                "title": "Suspicious Login",
                "question": (
                    "Which IP is suspicious? 10.0.0.5 login success, "
                    "10.0.0.8 login success, 185.199.108.1 failed 12 times"
                ),
                "answer": "185.199.108.1",
                "hint": "Repeated failed logins are suspicious.",
            },
            "medium": {
                "title": "Noisy Auth Logs",
                "question": (
                    "Which IP needs investigation? 10.0.0.4 success, "
                    "172.16.0.12 success, 203.0.113.77 failed 18 times"
                ),
                "answer": "203.0.113.77",
                "hint": "Look for repeated failed authentication attempts.",
            },
            "hard": {
                "title": "Port Scan Trace",
                "question": (
                    "Which IP looks like a scanner? 10.0.0.9 ports 80,443; "
                    "198.51.100.24 ports 21,22,23,25,53,80,110,143,443"
                ),
                "answer": "198.51.100.24",
                "hint": "A scan touches many ports quickly.",
            },
        },
    },
    "terminal_core": {
        "role": None,
        "difficulties": {
            "easy": {
                "title": "Core Server Shutdown",
                "question": "Enter the emergency command to contain the breach.",
                "answer": "SHUTDOWN",
                "hint": "",
            },
            "medium": {
                "title": "Core Server Shutdown",
                "question": "Final containment command required. Type the shutdown command.",
                "answer": "SHUTDOWN",
                "hint": "",
            },
            "hard": {
                "title": "Core Server Shutdown",
                "question": "Containment is armed. Enter the exact final command.",
                "answer": "SHUTDOWN",
                "hint": "",
            },
        },
    },
}


def get_challenge(terminal_id, difficulty):
    challenge = CHALLENGES[terminal_id]
    details = challenge["difficulties"][difficulty]
    return {
        "role": challenge["role"],
        "title": details["title"],
        "question": details["question"],
        "answer": details["answer"],
        "hint": details["hint"],
    }
