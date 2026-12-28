import contextlib
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from backend.game_engine import GameEngine, load_initial_state, next_turn
from backend.metrics import MetricModel
from backend.interactions import InteractionModel
from backend.content import load_data
from backend.economy import cal_tax, cal_event_expenditure
from backend.policy_engine import cal_cost


EMPTY_EVENTS = {"quarterly_events": {}, "ongoing_events": {}}
POLICY = {"requirements": {"economy": 100}, "base_cost": 500,
          "effects": {"real_gdp_million_rm": 1000}, "ongoing": True, "duration": 2, "ongoing_cost": 100}
EVENT = {"name": "test event", "probability": 100, "effects": {"production_capacity_index": 2}, "budget_effect": 50}


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.data = Path(self.temp.name)
        self.write("initial_stats.json", load_initial_state())
        self.write("game_rules.json", {"tax_scale": 1000})
        self.write("metrics.json", load_data("metrics.json"))
        # Keep legacy direct-effect tests isolated; focused tests enable the real graph.
        config = load_data("interactions.json")
        self.write("interactions.json", dict(config, interactions=[]))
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
        model = MetricModel(load_data("metrics.json"))
        model.apply(s["metrics"], {"resource_supply_pct": 10000})
        self.assertEqual(s["metrics"]["resource_supply_pct"], 100)
        model.apply(s["metrics"], {"resource_supply_pct": -10000})
        self.assertEqual(s["metrics"]["resource_supply_pct"], 0)
        self.assertEqual(model.indices(s["metrics"])["industry"], 0)

    def test_cost_and_tax(self):
        s = self.engine().state
        s["economy"]["price_index"] = 120
        self.assertEqual(cal_cost(s, POLICY), 600)
        self.assertAlmostEqual(cal_tax(s, 1000, self.engine().national_stats["economy"]), 30000)

    def test_policy_lifecycle(self):
        game = self.engine()
        self.assertTrue(game.enact_policy("test"))
        self.assertEqual(game.state["finance"]["budget"], 99500)
        self.assertAlmostEqual(game.national_stats["economy"], 201.75)
        self.assertFalse(game.enact_policy("test"))
        self.assertEqual(game.advance_turn()["budget"]["policy_upkeep"], 100)
        self.assertEqual(game.advance_turn()["expired_policies"], ["test"])
        self.assertEqual(game.advance_turn()["budget"]["policy_upkeep"], 0)
        self.assertAlmostEqual(game.national_stats["economy"], 201.75)

    def test_policy_failure_unchanged(self):
        s = load_initial_state()
        s["finance"]["budget"] = 1
        game = GameEngine(s, data_dir=self.data)
        self.assertFalse(game.enact_policy("test"))
        self.assertEqual(game.state, s)

    def test_policy_requirement(self):
        s = load_initial_state()
        s["metrics"].update(real_gdp_million_rm=0, unemployment_rate_pct=100, inflation_rate_pct=30, debt_to_gdp_pct=200)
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
        self.assertAlmostEqual(report["metric_changes"]["production_capacity_index"], 4)
        self.assertGreater(report["stat_changes"]["industry"], 0)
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

    def test_derived_indices_not_saved(self):
        a = self.engine()
        path = self.data / "raw.json"
        a.save(path)
        saved = json.loads(path.read_text(encoding="utf-8"))["state"]
        self.assertNotIn("national_stats", saved)
        self.assertNotIn("metric_scores", saved)
        self.assertEqual(len(saved["metrics"]), 19)
        self.assertEqual(len(a.national_stats), 6)
        self.assertEqual(a.metric_details["unemployment_rate_pct"]["unit"], "percent")
        self.assertAlmostEqual(a.national_stats["economy"], 200)

    def test_approved_aggregation(self):
        model = MetricModel(load_data("metrics.json"))
        s = self.engine().state["metrics"]
        s.update(production_capacity_index=80, production_efficiency_pct=70, resource_supply_pct=20)
        self.assertAlmostEqual(model.indices(s)["industry"], 1000 * .8**.4 * .7**.3 * .2**.3)
        s.update(military_size_index=80, military_readiness_pct=70, military_support_pct=20)
        self.assertAlmostEqual(model.indices(s)["military"], 1000 * .8**.4 * .7**.3 * .2**.3)

    def test_normalization_and_raw_units(self):
        model = MetricModel(load_data("metrics.json"))
        self.assertAlmostEqual(model.normalize("unemployment_rate_pct", 20), 512)
        self.assertEqual(model.normalize("real_gdp_million_rm", 200000), 1000)
        s = self.engine().state["metrics"]
        s["real_gdp_million_rm"] = 200000
        model.validate_values(s)
        self.assertEqual(s["real_gdp_million_rm"], 200000)
        self.assertEqual(model.normalize("inflation_rate_pct", -10), model.normalize("inflation_rate_pct", 10))

    def test_1934_draft_economy_normalization(self):
        model = MetricModel(load_data("metrics.json"), load_data("interactions.json"))
        values = load_initial_state()["metrics"]
        values.update(real_gdp_million_rm=80000, unemployment_rate_pct=14,
                      inflation_rate_pct=3, debt_to_gdp_pct=55)
        self.assertEqual(model.normalize("real_gdp_million_rm", 80000), 400)
        self.assertEqual(model.normalize("inflation_rate_pct", 3), 700)
        self.assertEqual(model.normalize("inflation_rate_pct", 10), 0)
        self.assertEqual(model.normalize("inflation_rate_pct", -10), 0)
        self.assertEqual(model.normalize("inflation_rate_pct", 0), 1000)
        self.assertAlmostEqual(model.indices(values)["economy"], 584.014)
        self.assertEqual(values["real_gdp_million_rm"], 80000)
        self.assertEqual(load_data("interactions.json")["scales"]["real_gdp_million_rm"], 100000)

    def test_invalid_metric_config(self):
        cfg = load_data("metrics.json")
        cfg["indices"]["industry"]["weights"]["resource_supply_pct"] = .8
        with self.assertRaises(ValueError):
            MetricModel(cfg)

    def test_aggregate_effect_rejected(self):
        self.write("policies.json", {"test": dict(POLICY, effects={"economy": 10})})
        with self.assertRaises(ValueError):
            self.engine()

    def test_invalid_raw_state(self):
        state = self.engine().state
        state["metrics"]["unemployment_rate_pct"] = 101
        with self.assertRaises(ValueError):
            GameEngine(state, data_dir=self.data)

    def test_interaction_config(self):
        cfg = load_data("interactions.json")
        self.assertEqual(len(cfg["interactions"]), 13)
        self.assertEqual(len(cfg["scales"]), 19)
        self.assertEqual(len(set(cfg["scales"]) - {e["target"] for e in cfg["interactions"]}), 10)
        model = InteractionModel(cfg, load_data("metrics.json")["metrics"])
        self.assertAlmostEqual(model.norm, .75)

    def test_interaction_cycle_exact_series(self):
        self.write("interactions.json", load_data("interactions.json"))
        game = self.engine()
        before = game.state["metrics"]
        self.assertTrue(game.enact_policy("test"))
        after = game.state["metrics"]
        gdp_delta = 1000 / (1 - .15 * .20)
        unemployment_delta = -.20 * (gdp_delta / 100000) * 100
        self.assertAlmostEqual(after["real_gdp_million_rm"] - before["real_gdp_million_rm"], gdp_delta, places=6)
        self.assertAlmostEqual(after["unemployment_rate_pct"] - before["unemployment_rate_pct"], unemployment_delta, places=8)
        living = -.30 * unemployment_delta
        self.assertAlmostEqual(after["living_stability_pct"] - before["living_stability_pct"], living, places=8)
        self.assertAlmostEqual(after["public_trust_pct"] - before["public_trust_pct"], (.20 + .15 * .15) * living, places=8)
        self.assertEqual(game.state["history"][-1]["direct_metric_effects"], {"real_gdp_million_rm": 1000})
        game.advance_turn()
        self.assertEqual(game.state["metrics"], after)  # no repeated propagation without a shock

    def test_interaction_independent_metric(self):
        model = MetricModel(load_data("metrics.json"), load_data("interactions.json"))
        before = self.engine().state["metrics"]
        after = copy.deepcopy(before)
        model.apply(after, {"debt_to_gdp_pct": 10})
        for key in before:
            self.assertAlmostEqual(after[key] - before[key], 10 if key == "debt_to_gdp_pct" else 0)

    def test_interaction_saturation_source(self):
        model = MetricModel(load_data("metrics.json"), load_data("interactions.json"))
        before = self.engine().state["metrics"]
        before["production_capacity_index"] = 99
        after = copy.deepcopy(before)
        model.apply(after, {"production_capacity_index": 100})
        self.assertEqual(after["production_capacity_index"], 100)
        self.assertAlmostEqual(after["real_gdp_million_rm"] - before["real_gdp_million_rm"],
                               250 / .97, places=6)

    def test_interaction_saturation_feedback(self):
        model = MetricModel(load_data("metrics.json"), load_data("interactions.json"))
        before = self.engine().state["metrics"]
        before["unemployment_rate_pct"] = 0
        after = copy.deepcopy(before)
        model.apply(after, {"real_gdp_million_rm": 1000})
        self.assertEqual(after["unemployment_rate_pct"], 0)
        self.assertAlmostEqual(after["real_gdp_million_rm"] - before["real_gdp_million_rm"], 1000)
        self.assertEqual(after["living_stability_pct"], before["living_stability_pct"])

    def test_interaction_reject_bad_config(self):
        metrics = load_data("metrics.json")["metrics"]
        cfg = load_data("interactions.json")
        for edge in [dict(source="unknown", target="real_gdp_million_rm", coefficient=.1),
                     cfg["interactions"][0],
                     dict(source="political_support_pct", target="real_gdp_million_rm", coefficient=.5),
                     dict(source="unemployment_rate_pct", target="unemployment_rate_pct", coefficient=.1)]:
            with self.subTest(edge=edge), self.assertRaises(ValueError):
                InteractionModel(dict(cfg, interactions=cfg["interactions"] + [edge]), metrics)
        cfg["scales"]["real_gdp_million_rm"] = 0
        with self.assertRaises(ValueError):
            InteractionModel(cfg, metrics)

    def test_interaction_events_combine_once(self):
        self.write("interactions.json", load_data("interactions.json"))
        self.write("events.json", {"quarterly_events": {
            "a": dict(EVENT, effects={"production_capacity_index": 100}),
            "b": dict(EVENT, effects={"production_capacity_index": -100}),
        }, "ongoing_events": {}})
        game = self.engine()
        before = game.state["metrics"]
        report = game.advance_turn()
        self.assertEqual(report["direct_metric_effects"], {"production_capacity_index": 0})
        self.assertEqual(game.state["metrics"], before)

    def test_interaction_save_fingerprint(self):
        self.write("interactions.json", load_data("interactions.json"))
        game = self.engine()
        game.enact_policy("test")
        path = self.data / "interaction-save.json"
        game.save(path)
        resumed = GameEngine.load(path, data_dir=self.data)
        self.assertEqual(resumed.state, game.state)
        self.assertEqual(resumed.advance_turn(), game.advance_turn())
        cfg = load_data("interactions.json")
        cfg["interactions"][0]["coefficient"] = .20
        self.write("interactions.json", cfg)
        with self.assertRaises(ValueError):
            GameEngine.load(path, data_dir=self.data)

    def test_actual_data_initializes(self):
        a = GameEngine(seed=0)
        for _ in range(8):
            a.advance_turn()
        self.assertEqual(a.state["game_date"], {"year": 1936, "quarter": 3})


if __name__ == "__main__":
    unittest.main()
