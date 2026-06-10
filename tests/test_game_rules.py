import unittest

from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "breach_mvp"))

from game_rules import (  # noqa: E402
    all_systems_offline,
    all_systems_restored,
    clamp_health,
    specialty_bonus_applies,
    sync_system_task,
    system_score_summary,
    system_status,
    timed_match_result,
)
from protocol import RESULT_ATTACKERS_WIN, RESULT_DEFENDERS_WIN  # noqa: E402


def task(health, compromised=False):
    return {
        "health": health,
        "status": "",
        "completed": False,
        "compromised": compromised,
    }


class GameRulesTests(unittest.TestCase):
    def test_health_is_clamped_and_statused(self):
        self.assertEqual(clamp_health(-5), 0)
        self.assertEqual(clamp_health(120), 100)
        self.assertEqual(system_status(100), "RESTORED")
        self.assertEqual(system_status(65), "STABLE")
        self.assertEqual(system_status(50), "DEGRADED")
        self.assertEqual(system_status(25), "CRITICAL")
        self.assertEqual(system_status(0), "OFFLINE")

    def test_sync_system_task_sets_completion_and_clears_compromise(self):
        system = task(115, compromised=True)
        sync_system_task(system)
        self.assertEqual(system["health"], 100)
        self.assertEqual(system["status"], "RESTORED")
        self.assertTrue(system["completed"])
        self.assertFalse(system["compromised"])

    def test_score_summary_and_timed_winner_use_baseline(self):
        systems = {
            "data": task(70),
            "network": task(50),
            "power": task(80),
        }
        score = system_score_summary(systems, baseline_health=50)
        self.assertEqual(score["average_health"], 66.7)
        self.assertEqual(score["defender_score"], 16.7)
        self.assertEqual(score["attacker_score"], 0)
        self.assertEqual(timed_match_result(systems, 50), RESULT_DEFENDERS_WIN)

        damaged = {
            "data": task(25),
            "network": task(50),
            "power": task(50),
        }
        self.assertEqual(timed_match_result(damaged, 50), RESULT_ATTACKERS_WIN)

    def test_objective_end_conditions(self):
        restored = {"a": task(100), "b": task(100), "c": task(100)}
        offline = {"a": task(0), "b": task(0), "c": task(0)}
        mixed = {"a": task(100), "b": task(0), "c": task(50)}
        self.assertTrue(all_systems_restored(restored))
        self.assertTrue(all_systems_offline(offline))
        self.assertFalse(all_systems_restored(mixed))
        self.assertFalse(all_systems_offline(mixed))

    def test_specialty_bonus_match(self):
        self.assertTrue(specialty_bonus_applies("Python Engineer", "Python Engineer"))
        self.assertFalse(specialty_bonus_applies("Cryptographer", "Python Engineer"))


if __name__ == "__main__":
    unittest.main()
