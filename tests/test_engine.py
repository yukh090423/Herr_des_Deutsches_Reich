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
from backend.economy import nominal_gdp, ordinary_revenue, cal_event_expenditure
from backend.policy_engine import cal_cost


EMPTY_EVENTS = {"quarterly_events": {}, "ongoing_events": {}}
POLICY = {"name": "test", "category": "economy", "requirements": {"economy": 100},
          "type": "repeat", "base_cost": 50, "effects": {"real_gdp_million_rm": 1000}, "ongoing_cost": 0,
          "cooldown_turns": 2, "fiscal_effects": {}, "excludes": []}
EVENT = {"name": "test event", "probability": 100, "effects": {"production_capacity_index": 2}, "budget_effect": 50}


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.data = Path(self.temp.name)
        self.write("initial_stats.json", load_initial_state())
        self.write("game_rules.json", load_data("game_rules.json"))
        self.write("metrics.json", load_data("metrics.json"))
        # Keep legacy direct-effect tests isolated; focused tests enable the real graph.
        config = load_data("interactions.json")
        self.write("interactions.json", dict(config, interactions=[]))
        self.write("policies.json", {"test": POLICY})
        self.write("policy_tree.json", {"available_from_turn": 4, "nodes": {}})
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

    def test_cost_and_revenue(self):
        s = self.engine().state
        s["economy"]["price_index"] = 120
        self.assertEqual(cal_cost(s, POLICY), 60)
        self.assertAlmostEqual(ordinary_revenue(s, load_data("game_rules.json")["fiscal"]), 1615)

    def test_policy_lifecycle(self):
        game = self.engine()
        self.assertTrue(game.enact_policy("test"))
        self.assertEqual(game.state["finance"]["budget"], 250)
        self.assertAlmostEqual(game.national_stats["economy"], 585.764)
        self.assertFalse(game.enact_policy("test"))
        self.assertEqual(game.advance_turn()["budget"]["policy_upkeep"], 0)
        self.assertFalse(game.enact_policy("test"))
        game.advance_turn()
        self.assertAlmostEqual(game.national_stats["economy"], 585.764)
        self.assertTrue(game.enact_policy("test"))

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
        rules = load_data("game_rules.json")
        rules["fiscal"]["annual_ordinary_revenue"] = 6400
        self.write("game_rules.json", rules)
        with self.assertRaises(ValueError):
            GameEngine.load(path, data_dir=self.data)

    def test_snapshot_isolation(self):
        a = self.engine()
        s = a.state
        s["finance"]["budget"] = -100
        self.assertEqual(a.state["finance"]["budget"], 300)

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
        self.assertEqual(len(saved["metrics"]), 22)
        self.assertEqual(len(a.national_stats), 6)
        self.assertEqual(a.metric_details["unemployment_rate_pct"]["unit"], "percent")
        self.assertAlmostEqual(a.national_stats["economy"], 584.014)

    def test_approved_aggregation(self):
        model = MetricModel(load_data("metrics.json"))
        s = self.engine().state["metrics"]
        s.update(production_capacity_index=80, production_efficiency_pct=70, resource_supply_pct=20)
        self.assertAlmostEqual(model.indices(s)["industry"], 1000 * .8**.4 * .7**.3 * .2**.3)
        s.update(infantry_strength_index=80, armor_strength_index=70, artillery_strength_index=60, air_strength_index=50, naval_strength_index=40, defense_administration_index=20)
        self.assertAlmostEqual(model.indices(s)["military"], 1000 * .8**.2 * .7**.2 * .6**.15 * .5**.15 * .4**.1 * .2**.2)
        s["air_strength_index"] = 0
        self.assertEqual(model.indices(s)["military"], 0)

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
        self.assertEqual(len(cfg["interactions"]), 12)
        self.assertEqual(len(cfg["scales"]), 22)
        self.assertEqual(len(set(cfg["scales"]) - {e["target"] for e in cfg["interactions"]}), 14)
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

    def test_initial_scenario_values(self):
        game = GameEngine(seed=17)
        self.assertEqual(list(game.state["metrics"].values()),
                         [80000, 14, 3, 55, 70, 65, 40, 25, 50, 35, 25, 40, 65, 50, 30, 35, 50, 50, 50, 50, 50, 50])
        self.assertEqual(game.state["country_name"], "Deutsches Reich")
        self.assertEqual(game.state["scenario"]["historical_divergence_date"], "1934-08-03")
        self.assertEqual(game.state["government"]["presidency"], "abolished")
        self.assertIsNone(game.state["national_focus"]["political"])
        self.assertEqual(game.state["military"]["organization_name"], "Reichswehr")
        self.assertAlmostEqual(game.annual_nominal_gdp, 63560)
        self.assertEqual(game.state["turn_index"], 0)
        self.assertEqual(game.state["history"], [])
        self.assertEqual(game.state["finance"], {"budget": 300, "policy_fiscal_deltas": {"revenue": 0, "expenditure": 0}})

    def test_balanced_first_quarter_and_price_growth(self):
        game = self.engine()
        self.assertAlmostEqual(nominal_gdp(game.state), 63560)
        before = game.state["metrics"]
        report = game.advance_turn()["budget"]
        self.assertAlmostEqual(report["annual_real_gdp"], 80000)
        self.assertAlmostEqual(report["quarter_nominal_gdp"], 15890)
        self.assertAlmostEqual(report["ordinary_revenue"], 1615)
        self.assertAlmostEqual(report["ordinary_expenditure"], 1615)
        self.assertAlmostEqual(report["ordinary_balance"], 0)
        self.assertAlmostEqual(report["after"], 300)
        self.assertEqual(game.state["metrics"], before)
        self.assertAlmostEqual(game.state["economy"]["gdp_deflator"], 79.45 * 1.03**.25)
        self.assertAlmostEqual(game.state["economy"]["price_index"], 100 * 1.03**.25)
        second = game.advance_turn()["budget"]
        self.assertAlmostEqual(second["ordinary_revenue"], 1615 * 1.03**.25)
        self.assertAlmostEqual(second["ordinary_expenditure"], 1615)

    def test_revenue_uses_nominal_gdp(self):
        rules = load_data("game_rules.json")["fiscal"]
        s = self.engine().state
        s["metrics"]["real_gdp_million_rm"] *= 1.1
        self.assertAlmostEqual(ordinary_revenue(s, rules), 1615 * 1.1)
        s["economy"]["gdp_deflator"] *= 1.1
        self.assertAlmostEqual(ordinary_revenue(s, rules), 1615 * 1.21)

    def test_rebalanced_boom(self):
        events = load_data("events.json")
        event = dict(events["quarterly_events"]["event_001"], probability=100)
        self.write("events.json", {"quarterly_events": {"event_001": event}, "ongoing_events": {}})
        self.write("interactions.json", load_data("interactions.json"))
        game = self.engine()
        report = game.advance_turn()
        self.assertEqual(report["direct_metric_effects"], {"production_capacity_index": 1})
        self.assertAlmostEqual(report["metric_changes"]["real_gdp_million_rm"], 250/.97, places=6)
        self.assertEqual(report["budget"]["event_delta"], 15)
        self.assertAlmostEqual(report["budget"]["after"], 315 + 1615 * (250/.97)/80000, places=6)

    def test_rebalanced_recession(self):
        event = dict(load_data("events.json")["ongoing_events"]["event_101"], probability=100)
        self.write("events.json", {"quarterly_events": {}, "ongoing_events": {"event_101": event}})
        self.write("interactions.json", load_data("interactions.json"))
        game = self.engine()
        for i in range(4):
            report = game.advance_turn()
            self.assertEqual(report["direct_metric_effects"], {"real_gdp_million_rm": -600})
            self.assertAlmostEqual(report["metric_changes"]["real_gdp_million_rm"], -600/.97, places=6)
            self.assertEqual(report["budget"]["event_delta"], -15)
            self.assertEqual(report["expired_events"], ["event_101"] if i == 3 else [])
        self.assertEqual(game.state["active_events"], {})

    def test_fiscal_rules_and_deflator_validation(self):
        bad = self.engine().state
        bad["economy"]["gdp_deflator"] = 0
        with self.assertRaises(ValueError):
            GameEngine(bad, data_dir=self.data)
        rules = load_data("game_rules.json")
        rules["fiscal"]["reference_annual_nominal_gdp"] = 0
        self.write("game_rules.json", rules)
        with self.assertRaises(ValueError):
            self.engine()

    def common_game(self):
        self.write("policies.json", load_data("policies.json"))
        self.write("interactions.json", load_data("interactions.json"))
        return self.engine()

    def test_common_policy_catalog_and_one_time(self):
        game = self.common_game()
        self.assertEqual(len(game.policy_catalog), 24)
        categories = {}
        for policy in game.policy_catalog.values():
            categories[policy["category"]] = categories.get(policy["category"], 0) + 1
        self.assertEqual(sum(p["available"] for p in game.policy_catalog.values()), 22)
        self.assertEqual(sorted(categories.values()), [4] * 6)
        self.assertTrue(game.enact_policy("tax_reform"))
        self.assertAlmostEqual(game.state["finance"]["budget"], 265)
        self.assertAlmostEqual(game.effective_metrics["political_support_pct"], 35)
        self.assertFalse(game.enact_policy("tax_reform"))
        self.assertIn("already_enacted", game.policy_catalog["tax_reform"]["blockers"])
        ledger = game.advance_turn()["budget"]
        self.assertAlmostEqual(ledger["ordinary_revenue"], 1655)
        self.assertAlmostEqual(ledger["after"], 305)

    def test_active_overlay_reversal_and_base_shock(self):
        game = self.common_game()
        base = game.state["metrics"]
        self.assertTrue(game.enact_policy("resource_import_agreement"))
        self.assertEqual(game.state["metrics"], base)
        self.assertAlmostEqual(game.effective_metrics["resource_supply_pct"], base["resource_supply_pct"] + 10)
        self.assertAlmostEqual(game.effective_metrics["real_gdp_million_rm"] - base["real_gdp_million_rm"], 1500/.97, places=6)
        self.assertFalse(game.enact_policy("resource_import_agreement"))
        self.assertTrue(game.enact_policy("industrial_development"))
        permanent = game.state["metrics"]
        ledger = game.advance_turn()["budget"]
        self.assertEqual(ledger["policy_upkeep"], 15)
        self.assertEqual(game.state["metrics"], permanent)
        self.assertTrue(game.stop_policy("resource_import_agreement"))
        self.assertEqual(game.effective_metrics, permanent)
        self.assertFalse(game.stop_policy("resource_import_agreement"))

    def test_active_fiscal_modifiers_do_not_double_apply(self):
        game = self.common_game()
        self.assertTrue(game.enact_policy("austerity"))
        self.assertTrue(game.enact_policy("defense_budget_review"))
        self.assertEqual(game.state["finance"]["policy_fiscal_deltas"]["expenditure"], 0)
        self.assertEqual(game.state["metrics"]["living_stability_pct"], 50)
        self.assertAlmostEqual(game.effective_metrics["living_stability_pct"], 45)
        ledger = game.advance_turn()["budget"]
        self.assertEqual(ledger["ordinary_expenditure"], 1540)
        self.assertTrue(game.stop_policy("austerity"))
        self.assertAlmostEqual(game.effective_metrics["living_stability_pct"], 50)
        self.assertEqual(game.advance_turn()["budget"]["ordinary_expenditure"], 1590)

    def test_active_upkeep_insufficient(self):
        game = self.common_game()
        self.assertTrue(game.enact_policy("social_security"))
        self.assertTrue(game.enact_policy("industrial_development"))
        self.assertTrue(game.enact_policy("industrial_modernization"))
        self.assertTrue(game.enact_policy("public_consultation"))
        self.assertEqual(game.state["finance"]["budget"], 15)
        report = game.advance_turn()
        self.assertEqual(report["stopped_policies"], ["social_security"])
        self.assertEqual(report["budget"]["policy_upkeep"], 0)
        self.assertNotIn("social_security", game.state["active_policies"])

    def test_delayed_policy_boundary(self):
        game = self.common_game()
        self.assertTrue(game.enact_policy("domestic_resources"))
        self.assertTrue(game.enact_policy("education_reform"))
        self.assertFalse(game.enact_policy("domestic_resources"))
        before = game.state["metrics"]
        for _ in range(2):
            self.assertEqual(game.advance_turn()["completed_policies"], [])
            self.assertEqual(game.state["metrics"], before)
        third = game.advance_turn()
        self.assertEqual(third["completed_policies"], ["domestic_resources"])
        self.assertAlmostEqual(game.state["metrics"]["resource_supply_pct"], before["resource_supply_pct"] + 12)
        fourth = game.advance_turn()
        self.assertEqual(fourth["completed_policies"], ["education_reform"])
        self.assertAlmostEqual(game.state["metrics"]["production_efficiency_pct"], before["production_efficiency_pct"] + 5)
        self.assertAlmostEqual(game.state["metrics"]["administrative_capacity_pct"], before["administrative_capacity_pct"] + 5)
        self.assertEqual(game.state["pending_policies"], {})
        self.assertIn("already_enacted", game.policy_catalog["domestic_resources"]["blockers"])
        self.assertIn("window_closed", game.policy_catalog["domestic_resources"]["blockers"])

    def test_overlay_clipping_does_not_lose_base(self):
        self.write("policies.json", load_data("policies.json"))
        state = load_initial_state()
        state["metrics"]["resource_supply_pct"] = 98
        game = GameEngine(state, data_dir=self.data)
        self.assertTrue(game.enact_policy("resource_import_agreement"))
        self.assertEqual(game.effective_metrics["resource_supply_pct"], 100)
        self.assertEqual(game.state["metrics"]["resource_supply_pct"], 98)
        self.assertTrue(game.stop_policy("resource_import_agreement"))
        self.assertEqual(game.effective_metrics["resource_supply_pct"], 98)

    def test_exclusion_symmetric_and_release(self):
        policies = load_data("policies.json")
        policies["austerity"]["excludes"] = ["social_security"]
        self.write("policies.json", policies)
        game = self.engine()
        self.assertTrue(game.enact_policy("social_security"))
        self.assertFalse(game.enact_policy("austerity"))
        self.assertTrue(game.stop_policy("social_security"))
        self.assertTrue(game.enact_policy("austerity"))
        self.assertFalse(game.enact_policy("social_security"))

    def test_policy_save_all_lifecycle_states(self):
        game = self.common_game()
        for key in ("tax_reform", "public_consultation", "resource_import_agreement", "domestic_resources"):
            self.assertTrue(game.enact_policy(key))
        path = self.data / "policies-save.json"
        game.save(path)
        resumed = GameEngine.load(path, data_dir=self.data)
        self.assertEqual(resumed.state, game.state)
        self.assertEqual(resumed.effective_metrics, game.effective_metrics)
        self.assertEqual(resumed.policy_catalog, game.policy_catalog)
        for _ in range(4):
            self.assertEqual(resumed.advance_turn(), game.advance_turn())
        self.assertEqual(resumed.state, game.state)

    def test_repeat_cooldown_override(self):
        self.write("policies.json", {"test": dict(POLICY, cooldown_turns=3)})
        game = self.engine()
        self.assertTrue(game.enact_policy("test"))
        for _ in range(2):
            game.advance_turn()
            self.assertFalse(game.enact_policy("test"))
        game.advance_turn()
        self.assertTrue(game.enact_policy("test"))

    def test_declared_policy_expiry(self):
        policies = load_data("policies.json")
        policies["austerity"]["duration_turns"] = 2
        self.write("policies.json", policies)
        game = self.engine()
        self.assertTrue(game.enact_policy("austerity"))
        self.assertEqual(game.advance_turn()["expired_policies"], [])
        self.assertEqual(game.advance_turn()["expired_policies"], ["austerity"])
        self.assertEqual(game.effective_metrics["living_stability_pct"], 50)

    def test_common_policy_initial_availability(self):
        locked = {"international_economic_conference", "trade_normalization"}
        for key in GameEngine().initial_policy_catalog:
            with self.subTest(key=key):
                game = GameEngine(seed=17)
                policy = game.policy_catalog[key]
                before = game.state
                self.assertEqual(game.enact_policy(key), key not in locked)
                if key in locked:
                    self.assertEqual(game.state, before)
                    self.assertIn("requirements", policy["blockers"])
                    continue
                self.assertAlmostEqual(game.state["finance"]["budget"], 300 - policy["base_cost"])
                self.assertIn(key, game.state["policy_last_enacted"])
                if policy["type"] == "active":
                    self.assertIn(key, game.state["active_policies"])
                if policy["type"] == "delayed":
                    self.assertIn(key, game.state["pending_policies"])

    def test_policy_requirement_boundary_and_and_logic(self):
        self.write("policies.json", {"test": dict(POLICY, requirements={
            "administrative_capacity_pct": 65, "economy": 500, "real_gdp_million_rm": 80000})})
        game = self.engine()
        status = game.policy_catalog["test"]["requirement_status"]
        self.assertEqual(status["administrative_capacity_pct"], {
            "current": 65, "minimum": 65, "met": True, "scale": "raw"})
        self.assertEqual(status["economy"]["scale"], "aggregate")
        self.assertTrue(game.enact_policy("test"))
        for key in ("administrative_capacity_pct", "real_gdp_million_rm"):
            state = load_initial_state()
            state["metrics"][key] -= 1
            game = GameEngine(state, data_dir=self.data)
            self.assertFalse(game.policy_catalog["test"]["requirement_status"][key]["met"])
            self.assertFalse(game.enact_policy("test"))
            self.assertEqual(game.state, state)

    def test_policy_requirement_invalid_content(self):
        for req in ({"missing": 1}, {"economy": 1001},
                    {"administrative_capacity_pct": 101}, {"real_gdp_million_rm": -1},
                    {"political_support_pct": True}, {"economy": float("nan")}, []):
            with self.subTest(req=req):
                self.write("policies.json", {"test": dict(POLICY, requirements=req)})
                with self.assertRaises(ValueError):
                    self.engine()

    def test_policy_unlock_by_current_effective_stats(self):
        game = self.common_game()
        self.assertFalse(game.enact_policy("trade_normalization"))
        self.assertFalse(game.enact_policy("international_economic_conference"))
        self.assertTrue(game.enact_policy("international_trust_declaration"))
        self.assertTrue(game.enact_policy("trade_normalization"))
        self.assertTrue(game.enact_policy("international_economic_conference"))

    def test_active_overlay_unlock_and_relock(self):
        policies = load_data("policies.json")
        policies["domestic_resources"]["requirements"] = {"resource_supply_pct": 50}
        self.write("policies.json", policies)
        game = self.engine()
        self.assertFalse(game.policy_catalog["domestic_resources"]["available"])
        self.assertTrue(game.enact_policy("resource_import_agreement"))
        self.assertTrue(game.policy_catalog["domestic_resources"]["available"])
        self.assertTrue(game.stop_policy("resource_import_agreement"))
        self.assertFalse(game.policy_catalog["domestic_resources"]["available"])
        self.assertFalse(game.enact_policy("resource_import_agreement"))
        self.assertIn("already_enacted", game.policy_catalog["resource_import_agreement"]["blockers"])
        # A separate playthrough can enact the delayed policy while the overlay is active.
        game = self.engine()
        self.assertTrue(game.enact_policy("resource_import_agreement"))
        self.assertTrue(game.enact_policy("domestic_resources"))
        self.assertTrue(game.stop_policy("resource_import_agreement"))
        for _ in range(3):
            game.advance_turn()
        self.assertEqual(game.effective_metrics["resource_supply_pct"], 52)

    def test_initial_policy_window_boundaries_and_one_use(self):
        game = self.common_game()
        for key, policy in game.policy_catalog.items():
            self.assertTrue(policy["once_per_game"], key)
            self.assertEqual(policy["available_from_turn"], 0)
            self.assertEqual(policy["available_until_turn"], 3)
        self.assertTrue(game.enact_policy("public_consultation"))
        for _ in range(3):
            game.advance_turn()
        self.assertEqual(game.state["game_date"], {"year": 1935, "quarter": 2})
        self.assertFalse(game.enact_policy("public_consultation"))
        self.assertTrue(game.enact_policy("education_reform"))
        self.assertTrue(game.enact_policy("austerity"))
        game.advance_turn()
        self.assertEqual(game.state["game_date"], {"year": 1935, "quarter": 3})
        before = game.state
        self.assertFalse(game.enact_policy("transitional_government_declaration"))
        self.assertEqual(game.state, before)
        self.assertTrue(all("window_closed" in x["blockers"] for x in game.policy_catalog.values()))
        self.assertIn("austerity", game.state["active_policies"])
        self.assertTrue(game.stop_policy("austerity"))
        self.assertFalse(game.enact_policy("austerity"))
        for _ in range(3):
            report = game.advance_turn()
        self.assertEqual(report["completed_policies"], ["education_reform"])
        self.assertFalse(game.enact_policy("education_reform"))

    def test_once_per_game_survives_stop_completion_and_reload(self):
        game = self.common_game()
        self.assertTrue(game.enact_policy("resource_import_agreement"))
        self.assertTrue(game.stop_policy("resource_import_agreement"))
        self.assertTrue(game.enact_policy("domestic_resources"))
        for _ in range(3):
            game.advance_turn()
        self.assertNotIn("domestic_resources", game.state["pending_policies"])
        path = self.data / "save.json"
        game.save(path)
        game = GameEngine.load(path, data_dir=self.data)
        for key in ("resource_import_agreement", "domestic_resources"):
            self.assertIn("already_enacted", game.policy_catalog[key]["blockers"])
            before = game.state
            self.assertFalse(game.enact_policy(key))
            self.assertEqual(game.state, before)

    def test_followup_policy_prerequisite_and_start(self):
        first = dict(POLICY, type="one_time", available_until_turn=0)
        followup = dict(POLICY, type="one_time", available_from_turn=1,
                        prerequisite_policies=["first"])
        self.write("policies.json", {"first": first, "followup": followup})
        game = self.engine()
        self.assertIn("not_yet_available", game.policy_catalog["followup"]["blockers"])
        self.assertIn("prerequisite:first", game.policy_catalog["followup"]["blockers"])
        self.assertTrue(game.enact_policy("first"))
        self.assertTrue(game.policy_catalog["followup"]["prerequisite_status"]["first"])
        self.assertFalse(game.enact_policy("followup"))
        game.advance_turn()
        self.assertTrue(game.enact_policy("followup"))
        self.assertFalse(game.enact_policy("followup"))

    def test_invalid_window_and_prerequisites(self):
        for changes in ({"once_per_game": 1}, {"available_from_turn": -1},
                        {"available_from_turn": 2, "available_until_turn": 1},
                        {"available_until_turn": True}, {"prerequisite_policies": ["missing"]},
                        {"prerequisite_policies": ["test"]}):
            with self.subTest(changes=changes):
                self.write("policies.json", {"test": dict(POLICY, **changes)})
                with self.assertRaises(ValueError):
                    self.engine()
        self.write("policies.json", {"a": dict(POLICY, prerequisite_policies=["b"]),
                                     "b": dict(POLICY, prerequisite_policies=["a"])})
        with self.assertRaises(ValueError):
            self.engine()

    def _tree_fixture(self):
        initial = {
            "initial_a": dict(POLICY, type="one_time", available_until_turn=3),
            "initial_b": dict(POLICY, type="one_time", available_until_turn=3)
        }
        nodes = {
            "root": dict(POLICY, type="one_time", initial_equivalents=["initial_a", "initial_b"]),
            "second": dict(POLICY, type="one_time", prerequisite_policies=["root"]),
            "other_root": dict(POLICY, type="one_time"),
            "combined": dict(POLICY, type="one_time", prerequisite_policies=["second", "other_root"])
        }
        self.write("policies.json", initial)
        self.write("policy_tree.json", {"available_from_turn": 4, "nodes": nodes})
        return initial, nodes

    def test_initial_policy_substitutes_tree_root_without_effect_or_cost(self):
        self._tree_fixture()
        for selected in ("initial_a", "initial_b"):
            with self.subTest(selected=selected):
                game = self.engine()
                self.assertEqual(set(game.initial_policy_catalog), {"initial_a", "initial_b"})
                self.assertEqual(set(game.policy_tree_catalog), {"root", "second", "other_root", "combined"})
                self.assertTrue(game.enact_policy(selected))
                self.assertFalse(game.enact_policy("second"))
                self.assertIn("not_yet_available", game.policy_tree_catalog["second"]["blockers"])
                for _ in range(4):
                    game.advance_turn()
                root = game.policy_tree_catalog["root"]
                self.assertEqual(root["skipped_by"], [selected])
                self.assertFalse(root["enacted"])
                self.assertIn("substituted_by_initial", root["blockers"])
                before = game.state
                self.assertFalse(game.enact_policy("root"))
                self.assertEqual(game.state, before)
                self.assertTrue(game.policy_tree_catalog["second"]["prerequisite_status"]["root"])
                self.assertTrue(game.enact_policy("second"))
                self.assertNotIn("root", game.state["policy_last_enacted"])
                self.assertFalse(game.enact_policy("combined"))
                self.assertTrue(game.enact_policy("other_root"))
                self.assertTrue(game.enact_policy("combined"))

    def test_tree_root_required_when_initial_not_selected(self):
        self._tree_fixture()
        game = self.engine()
        self.assertFalse(game.enact_policy("root"))
        for _ in range(4):
            game.advance_turn()
        self.assertFalse(game.enact_policy("second"))
        self.assertIn("prerequisite:root", game.policy_tree_catalog["second"]["blockers"])
        self.assertTrue(game.enact_policy("root"))
        self.assertTrue(game.enact_policy("second"))
        self.assertTrue(game.policy_tree_catalog["root"]["enacted"])
        self.assertEqual(game.policy_tree_catalog["root"]["skipped_by"], [])

    def test_tree_substitution_save_roundtrip(self):
        self._tree_fixture()
        game = self.engine()
        self.assertTrue(game.enact_policy("initial_a"))
        for _ in range(4):
            game.advance_turn()
        path = self.data / "tree-save.json"
        game.save(path)
        resumed = GameEngine.load(path, data_dir=self.data)
        self.assertEqual(resumed.policy_tree_catalog, game.policy_tree_catalog)
        self.assertEqual(resumed.state, game.state)
        self.assertTrue(resumed.enact_policy("second"))

    def test_tree_validation_rejects_invalid_structure(self):
        initial, nodes = self._tree_fixture()
        for bad_nodes in (
                {**nodes, "initial_a": nodes["root"]},
                {**nodes, "root": dict(nodes["root"], initial_equivalents=["missing"])},
                {**nodes, "root": dict(nodes["root"], initial_equivalents=["other_root"])},
                {**nodes, "second": dict(nodes["second"], initial_equivalents=["initial_a"])},
                {**nodes, "second": dict(nodes["second"], prerequisite_policies=["initial_a"])},
                {**nodes, "root": dict(nodes["root"], available_from_turn=3)},
                {**nodes, "root": dict(nodes["root"], initial_equivalents=[], prerequisite_policies=["second"])},
        ):
            with self.subTest(nodes=bad_nodes):
                self.write("policy_tree.json", {"available_from_turn": 4, "nodes": bad_nodes})
                with self.assertRaises(ValueError):
                    self.engine()

    def test_real_policy_tree_structure(self):
        from collections import Counter
        from itertools import product
        from backend.content import prerequisite_groups
        game = GameEngine()
        nodes = game.policy_tree_catalog
        self.assertEqual(len(game.policy_catalog), 179)
        self.assertEqual(len(nodes), 155)
        self.assertEqual(Counter(p["category"] for p in nodes.values()), {
            "economy":25,"industry":25,"society":25,"government":25,"diplomacy":25,"defense":30})
        self.assertEqual(sum(p["stage"] == 6 for p in nodes.values()), 13)
        self.assertEqual(Counter(p["subcategory"] for p in nodes.values() if p["category"] == "defense"),
                         {"infantry":5,"armor":5,"artillery":5,"aviation":4,"naval":4,"administration":7})
        self.assertCountEqual([key for p in nodes.values() for key in p["initial_equivalents"]],
                              list(game.initial_policy_catalog))
        pairs = sorted({tuple(sorted((key, other))) for key, p in nodes.items() for other in p["excludes"]})
        self.assertEqual(len(pairs), 5)
        reachable = set()
        for forbidden in product(*pairs):
            completed = set()
            for key, p in sorted(nodes.items(), key=lambda item: item[1]["stage"]):
                if key not in forbidden and any(set(group) <= completed for group in prerequisite_groups(p)):
                    completed.add(key)
            reachable.update(completed)
        self.assertEqual(reachable, set(nodes))
        self.assertTrue(all(p["cost"] is None and "balance_pending" in p["blockers"] for p in nodes.values()))
        for _ in range(4):
            game.advance_turn()
        before = game.state
        self.assertFalse(game.enact_policy("eco_employment_foundation"))
        self.assertEqual(game.state, before)

    def test_actual_root_bypass_for_draft(self):
        game = GameEngine()
        self.assertTrue(game.enact_policy("employment_plan"))
        for _ in range(4):
            game.advance_turn()
        self.assertTrue(game.policy_tree_catalog["eco_employment_foundation"]["completed"])
        p = game.policy_tree_catalog["eco_regional_jobs"]
        self.assertTrue(p["prerequisite_status"]["eco_employment_foundation"])
        self.assertIn("balance_pending", p["blockers"])
        self.assertNotIn("prerequisite:eco_employment_foundation", p["blockers"])

    def test_or_and_xor_lifecycle(self):
        self.write("policies.json", {})
        node = dict(POLICY, type="one_time", base_cost=0)
        nodes = {"a": dict(node, excludes=["b"]), "b": node,
                 "c": dict(node, type="delayed", delay_turns=1),
                 "d": dict(node, prerequisite_groups=[["a","c"],["b"]])}
        self.write("policy_tree.json", {"available_from_turn":0,"nodes":nodes})
        game = self.engine()
        self.assertTrue(game.enact_policy("a"))
        self.assertFalse(game.enact_policy("b"))
        self.assertTrue(game.enact_policy("c"))
        self.assertFalse(game.enact_policy("d"))
        self.assertIn("prerequisite_alternatives", game.policy_tree_catalog["d"]["blockers"])
        game.advance_turn()
        self.assertTrue(game.enact_policy("d"))
        game = self.engine()
        self.assertTrue(game.enact_policy("b"))
        self.assertFalse(game.enact_policy("a"))
        self.assertTrue(game.enact_policy("d"))

    def test_new_defense_metric_independent_and_old_save_rejected(self):
        game = GameEngine()
        before = game.effective_metrics
        self.assertTrue(game.enact_policy("defense_administration"))
        after = game.effective_metrics
        self.assertAlmostEqual(after["defense_administration_index"], before["defense_administration_index"] + 6)
        self.assertEqual({k:v for k,v in after.items() if k!="defense_administration_index"},
                         {k:v for k,v in before.items() if k!="defense_administration_index"})
        path = self.data / "old_save.json"
        path.write_text(json.dumps({"version":4,"state":game.state}),encoding="utf-8")
        with self.assertRaisesRegex(ValueError,"Unsupported save version"):
            GameEngine.load(path)

    def test_prototype_save_matches_initial_state(self):
        from backend.content import DATA_DIR
        game = GameEngine.load(DATA_DIR / "save_game.json")
        self.assertEqual(game.state, GameEngine().state)
        self.assertEqual(game.policy_catalog, GameEngine().policy_catalog)

    def test_actual_data_initializes(self):
        a = GameEngine(seed=0)
        for _ in range(8):
            a.advance_turn()
        self.assertEqual(a.state["game_date"], {"year": 1936, "quarter": 3})


if __name__ == "__main__":
    unittest.main()
