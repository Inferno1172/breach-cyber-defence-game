import random
import unittest

from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "breach_mvp"))

from challenges import (  # noqa: E402
    CHEATSHEET_TOPICS,
    answer_matches,
    get_challenge,
    make_local_challenge,
)
from config import DIFFICULTIES, INFRASTRUCTURE_SYSTEMS, NORMAL_TERMINALS  # noqa: E402


class ChallengeTests(unittest.TestCase):
    def test_cheatsheet_covers_every_system_with_unique_topics(self):
        self.assertEqual(set(CHEATSHEET_TOPICS), set(NORMAL_TERMINALS))
        for terminal_id in NORMAL_TERMINALS:
            section = CHEATSHEET_TOPICS[terminal_id]
            topic_names = [topic[0] for topic in section["topics"]]
            self.assertTrue(section["title"].strip())
            self.assertTrue(section["summary"].strip())
            self.assertGreaterEqual(len(topic_names), 3)
            self.assertEqual(len(topic_names), len(set(topic_names)))
            self.assertTrue(
                all(description.strip() for _, description in section["topics"])
            )

    def test_static_challenges_have_current_lab_shape(self):
        for terminal_id in NORMAL_TERMINALS:
            for difficulty in DIFFICULTIES:
                challenge = get_challenge(terminal_id, difficulty)
                self.assertIn("question", challenge)
                self.assertIn("answers", challenge)
                self.assertIn("lesson", challenge)
                self.assertIn("relevance", challenge)
                self.assertTrue(challenge["lesson"].strip())
                self.assertNotIn("fragment", challenge)

    def test_answer_matching_accepts_letters_and_text(self):
        challenge = get_challenge("terminal_python", "easy")
        self.assertTrue(answer_matches(challenge, "3"))
        self.assertTrue(answer_matches(challenge, "c"))
        self.assertFalse(answer_matches(challenge, "4"))

    def test_local_challenge_generation_supports_both_sides(self):
        random.seed(1)
        for terminal_id in NORMAL_TERMINALS:
            for action in ("repair", "attack"):
                challenge = make_local_challenge(
                    terminal_id,
                    "easy",
                    action=action,
                    force_terminology=True,
                )
                self.assertEqual(challenge["options"], [])
                self.assertIn("answer", challenge)
                self.assertIn("concept", challenge)
                self.assertIn("lesson", challenge)
                self.assertIn("relevance", challenge)
                self.assertIn(INFRASTRUCTURE_SYSTEMS[terminal_id], challenge["question"])
                self.assertTrue(challenge["lesson"].strip())
                self.assertNotIn("fragment", challenge)


if __name__ == "__main__":
    unittest.main()
