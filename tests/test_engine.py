import contextlib
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from backend.game_engine import GameEngine, load_initial_state, next_turn
from backend.state_utils import stats_change
from backend.economy import cal_tax, cal_event_expenditure
from backend.policy_engine import cal_cost


EMPTY_EVENTS = {"quarterly_events": {}, "ongoing_events": {}}
POLICY = {"requirements": {"economy": 100}, "base_cost": 500,
          "effects": {"economy": 10}, "ongoing": True, "duration": 2, "ongoing_cost": 100}
EVENT = {"name": "test event", "probability": 100, "effects": {"industry": 2}, "budget_effect": 50}


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.data = Path(self.temp.name)
        self.write("initial_stats.json", load_initial_state())
        self.write("game_rules.json", {"tax_scale": 1000})
        self.write("policies.json", {"test": POLICY})
        self.write("events.json", EMPTY_EVENTS)

    def write(self, name, value):
        (self.data / name).write_text(json.dumps(value), encoding="utf-8")

    def engine(self, seed=13):
        return GameEngine(data_dir=self.data, seed=seed)

    def test_initial_date_and_rollover(self):
        game = self.engine()
        self.assertEqual(game.state["game_date"], {"year": 1934, "quarter": 3})
        game.advance_turn()
        game.advance_turn()
        self.assertEqual(game.state["game_date"], {"year": 1935, "quarter": 1})
        self.assertEqual(game.state["turn_index"], 2)

    def test_stat_bounds(self):
        s = self.engine().state
        stats_change(s, "economy", 10000)
        self.assertEqual(s["national_stats"]["economy"], 1000)
        stats_change(s, "economy", -10000)
        self.assertEqual(s["national_stats"]["economy"], 0)

    def test_cost_and_tax(self):
        s = self.engine().state
        s["economy"]["price_index"] = 120
        self.assertEqual(cal_cost(s, POLICY), 600)
        self.assertEqual(cal_tax(s, 1000), 48000)

    def test_policy_lifecycle(self):
        game = self.engine()
        self.assertTrue(game.enact_policy("test"))
        self.assertEqual(game.state["finance"]["budget"], 99500)
        self.assertEqual(game.state["national_stats"]["economy"], 330)
        self.assertFalse(game.enact_policy("test"))
        self.assertEqual(game.advance_turn()["budget"]["policy_upkeep"], 100)
        self.assertEqual(game.advance_turn()["expired_policies"], ["test"])
        self.assertEqual(game.advance_turn()["budget"]["policy_upkeep"], 0)
        self.assertEqual(game.state["national_stats"]["economy"], 330)

    def test_policy_failure_unchanged(self):
        s = load_initial_state()
        s["finance"]["budget"] = 1
        game = GameEngine(s, data_dir=self.data)
        self.assertFalse(game.enact_policy("test"))
        self.assertEqual(game.state, s)

    def test_policy_requirement(self):
        s = load_initial_state()
        s["national_stats"]["economy"] = 0
        game = GameEngine(s, data_dir=self.data)
        self.assertFalse(game.enact_policy("test"))
        self.assertEqual(game.state, s)

    def test_event_delta_and_conditions(self):
        self.write("events.json", {"quarterly_events": {
            "positive": EVENT, "blocked": dict(EVENT, requirements={"economy": 900}),
            "negative": dict(EVENT, budget_effect=-20), "never": dict(EVENT, probability=0)
        }, "ongoing_events": {}})
        game = self.engine()
        report = game.advance_turn()
        self.assertEqual(report["quarterly_events"], ["negative", "positive"])
        self.assertEqual(report["budget"]["event_delta"], 30)
        self.assertEqual(report["stat_changes"]["industry"], 4)
        self.assertEqual(cal_event_expenditure({}, {"event": EVENT}), -50)

    def test_ongoing_event_lifecycle(self):
        self.write("events.json", {"quarterly_events": {},
            "ongoing_events": {"test": dict(EVENT, duration=2)}})
        game = self.engine()
        r1 = game.advance_turn()
        r2 = game.advance_turn()
        self.assertEqual(r1["started_events"], ["test"])
        self.assertEqual(r2["started_events"], [])
        self.assertEqual(r2["expired_events"], ["test"])
        self.assertEqual(r1["budget"]["event_delta"], 50)
        self.assertEqual(r2["budget"]["event_delta"], 50)
        self.assertEqual(game.state["active_events"], {})

    def test_seed_replay(self):
        self.write("events.json", {"quarterly_events": {"test": dict(EVENT, probability=50)}, "ongoing_events": {}})
        a, b = self.engine(), self.engine()
        for _ in range(20):
            self.assertEqual(a.advance_turn(), b.advance_turn())
        self.assertEqual(a.state, b.state)

    def test_save_roundtrip_and_resume(self):
        self.write("events.json", {"quarterly_events": {"test": dict(EVENT, probability=50)}, "ongoing_events": {}})
        a = self.engine()
        a.enact_policy("test")
        a.advance_turn()
        path = self.data / "save.json"
        a.save(path)
        b = GameEngine.load(path, data_dir=self.data)
        self.assertEqual(a.state, b.state)
        self.assertEqual(a.advance_turn(), b.advance_turn())

    def test_save_content_mismatch(self):
        a = self.engine()
        path = self.data / "save.json"
        a.save(path)
        self.write("game_rules.json", {"tax_scale": 2})
        with self.assertRaises(ValueError):
            GameEngine.load(path, data_dir=self.data)

    def test_snapshot_isolation(self):
        a = self.engine()
        s = a.state
        s["finance"]["budget"] = -100
        self.assertEqual(a.state["finance"]["budget"], 100000)

    def test_atomic_turn_failure(self):
        a = self.engine()
        before = a.state
        with patch("backend.game_engine.cal_budget", side_effect=RuntimeError("failure")):
            with self.assertRaises(RuntimeError):
                a.advance_turn()
        self.assertEqual(a.state, before)

    def test_invalid_content(self):
        self.write("policies.json", {"test": dict(POLICY, effects={"unknown": 1})})
        with self.assertRaises(ValueError):
            self.engine()

    def test_actual_data_initializes(self):
        a = GameEngine(seed=0)
        for _ in range(8):
            a.advance_turn()
        self.assertEqual(a.state["game_date"], {"year": 1936, "quarter": 3})


if __name__ == "__main__":
    unittest.main()
