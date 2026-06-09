CHALLENGES = {
    "terminal_python": {
        "role": "Python Engineer",
        "label": "Python Lab",
        "difficulties": {
            "easy": {
                "id": "py_easy_len",
                "title": "Python Length Check",
                "category": "Python Logic",
                "difficulty": "easy",
                "prompt": "What does len(['a', 'b', 'c']) return?",
                "options": ["1", "2", "3", "4"],
                "answers": ["3", "c"],
                "explanation": "len() returns the number of items in a sequence.",
                "hint": "Count the items in the list.",
                "fragment": "CTF{",
            },
            "medium": {
                "id": "py_medium_loop",
                "title": "Loop Counter Audit",
                "category": "Python Logic",
                "difficulty": "medium",
                "prompt": "What is printed by: total=0; for n in [1,2,3]: total += n; print(total)",
                "options": ["3", "5", "6", "123"],
                "answers": ["6", "c"],
                "explanation": "The loop adds 1 + 2 + 3, producing 6.",
                "hint": "Track the running total after each loop.",
                "fragment": "CTF{",
            },
            "hard": {
                "id": "py_hard_nested",
                "title": "Nested Function Trace",
                "category": "Python Logic",
                "difficulty": "hard",
                "prompt": "What is returned by f(3) if def f(x): return (lambda y: y*x)(x+2)?",
                "options": ["5", "6", "15", "25"],
                "answers": ["15", "c"],
                "explanation": "x is 3, y becomes 5, and 5 * 3 is 15.",
                "hint": "Substitute x first, then evaluate the lambda.",
                "fragment": "CTF{",
            },
        },
    },
    "terminal_crypto": {
        "role": "Cryptographer",
        "label": "Pwn Lab",
        "difficulties": {
            "easy": {
                "id": "pwn_easy_nc",
                "title": "Netcat Basics",
                "category": "Pwn Concepts",
                "difficulty": "easy",
                "prompt": "Which command commonly connects to a remote challenge on host example.com port 31337?",
                "options": [
                    "nc example.com 31337",
                    "ssh example.com 31337",
                    "ping example.com 31337",
                    "curl 31337 example.com",
                ],
                "answers": ["nc example.com 31337", "a"],
                "explanation": "netcat is commonly used to connect to TCP challenge services.",
                "hint": "The short command is often called nc.",
                "fragment": "PYTH",
            },
            "medium": {
                "id": "pwn_medium_recv",
                "title": "Pwntools Receive",
                "category": "Python for Cybersecurity",
                "difficulty": "medium",
                "prompt": "In pwntools, which method receives data until a marker appears?",
                "options": ["recvuntil()", "sendline()", "p64()", "process()"],
                "answers": ["recvuntil()", "a"],
                "explanation": "recvuntil() reads from the target until the chosen delimiter.",
                "hint": "The method name says it receives until something.",
                "fragment": "PYTH",
            },
            "hard": {
                "id": "pwn_hard_pack",
                "title": "Payload Packing",
                "category": "Pwn Concepts",
                "difficulty": "hard",
                "prompt": "Which pwntools helper packs a 64-bit little-endian integer for a payload?",
                "options": ["p32()", "p64()", "u64()", "flatstr()"],
                "answers": ["p64()", "b"],
                "explanation": "p64() packs a value into 64-bit little-endian bytes.",
                "hint": "The helper name includes the target bit width.",
                "fragment": "PYTH",
            },
        },
    },
    "terminal_network": {
        "role": "Network Analyst",
        "label": "Reverse Engineering Lab",
        "difficulties": {
            "easy": {
                "id": "rev_easy_return",
                "title": "Return Value",
                "category": "Reverse Engineering",
                "difficulty": "easy",
                "prompt": "In decompiled C, what does `return 0;` usually mean for main()?",
                "options": ["Crash", "Success", "Network error", "Infinite loop"],
                "answers": ["success", "b"],
                "explanation": "A main() return value of 0 conventionally indicates success.",
                "hint": "Think of process exit codes.",
                "fragment": "0N_RULES}",
            },
            "medium": {
                "id": "rev_medium_branch",
                "title": "Suspicious Branch",
                "category": "Reverse Engineering",
                "difficulty": "medium",
                "prompt": "A check says `if (strcmp(input, \"open\") == 0)`. Which input passes?",
                "options": ["admin", "open", "0", "strcmp"],
                "answers": ["open", "b"],
                "explanation": "strcmp returns 0 when strings are equal.",
                "hint": "In C, strcmp equality is represented by zero.",
                "fragment": "0N_RULES}",
            },
            "hard": {
                "id": "rev_hard_trace",
                "title": "Function Trace",
                "category": "Reverse Engineering",
                "difficulty": "hard",
                "prompt": "If check(x) returns `(x ^ 0x2a) == 0x10`, which x passes?",
                "options": ["0x10", "0x2a", "0x3a", "0x40"],
                "answers": ["0x3a", "c"],
                "explanation": "x must equal 0x10 ^ 0x2a, which is 0x3a.",
                "hint": "XOR both sides by 0x2a.",
                "fragment": "0N_RULES}",
            },
        },
    },
}

RECOVERY_CHALLENGE = {
    "id": "recovery_forensics",
    "title": "Recovery Beacon Trace",
    "category": "Forensics",
    "difficulty": "medium",
    "prompt": "Which artifact is most useful for finding a deleted file's name?",
    "options": ["Recycle Bin metadata", "Monitor brightness", "Keyboard layout", "Mouse DPI"],
    "answers": ["recycle bin metadata", "a"],
    "explanation": "Forensics often uses filesystem and recycle-bin metadata to recover deleted-file clues.",
    "hint": "Look for metadata left by the operating system.",
    "fragment": None,
}


def get_challenge(terminal_id, difficulty):
    challenge = CHALLENGES[terminal_id]
    details = challenge["difficulties"][difficulty]
    return {
        "id": details["id"],
        "role": challenge["role"],
        "title": details["title"],
        "category": details["category"],
        "difficulty": details["difficulty"],
        "question": details["prompt"],
        "prompt": details["prompt"],
        "options": details["options"],
        "answers": details["answers"],
        "answer": details["answers"][0],
        "explanation": details["explanation"],
        "hint": details["hint"],
        "fragment": details["fragment"],
    }


def next_difficulty(difficulty):
    order = ("easy", "medium", "hard")
    index = order.index(difficulty)
    return order[min(index + 1, len(order) - 1)]


def answer_matches(challenge, answer):
    normalized = str(answer).strip().casefold()
    return normalized in {str(value).strip().casefold() for value in challenge["answers"]}


def generate_handbook():
    sections = {}
    for challenge in CHALLENGES.values():
        for details in challenge["difficulties"].values():
            category = details["category"]
            sections.setdefault(category, []).append(
                {
                    "title": details["title"],
                    "difficulty": details["difficulty"],
                    "explanation": details["explanation"],
                }
            )
    sections.setdefault("Forensics", []).append(
        {
            "title": RECOVERY_CHALLENGE["title"],
            "difficulty": RECOVERY_CHALLENGE["difficulty"],
            "explanation": RECOVERY_CHALLENGE["explanation"],
        }
    )
    return sections
