"""Central transactional simulation coordinator."""
from copy import deepcopy
from pathlib import Path
import hashlib
import json
import os
import random
import tempfile

from .content import DATA_DIR, load_data, read_json, validate_content
from .state_utils import number, validate_state
from .policy_engine import run_policy, tick_policies
from .event import select_events, apply_event_effects, tick_events
from .economy import cal_budget, nominal_gdp, advance_price_levels, validate_fiscal_rules

from .metrics import MetricModel

SAVE_VERSION = 3


def load_initial_state(data_dir=DATA_DIR):
    return load_data("initial_stats.json", data_dir)


def next_turn(state):
    date = state["game_date"]
    date["quarter"] += 1
    if date["quarter"] > 4:
        date["quarter"] = 1
        date["year"] += 1


def _digest(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class GameEngine:
    def __init__(self, state=None, *, data_dir=DATA_DIR, seed=None):
        self._state = deepcopy(load_initial_state(data_dir) if state is None else state)
        if seed is not None:
            self._state["seed"] = seed
        self._metric_config = load_data("metrics.json", data_dir)
        self._interaction_config = load_data("interactions.json", data_dir)
        self._model = MetricModel(self._metric_config, self._interaction_config)
        validate_state(self._state, self._model)
        self._policies = load_data("policies.json", data_dir)
        self._events = load_data("events.json", data_dir)
        self._rules = load_data("game_rules.json", data_dir)
        validate_content(self._policies, self._events, self._model)
        validate_fiscal_rules(self._rules["fiscal"])
        self._validate_references(self._state)
        self._content_digest = _digest([self._rules, self._policies, self._events, self._metric_config, self._interaction_config])

    def _validate_references(self, state):
        if not set(state["active_events"]) <= set(self._events["ongoing_events"]):
            raise ValueError("Unknown active event")
        if not set(state["active_policies"]) <= set(self._policies):
            raise ValueError("Unknown active policy")
        for key, entry in state["active_policies"].items():
            policy = self._policies[key]
            if not policy["ongoing"] or entry["remaining_turns"] > policy["duration"] or entry["ongoing_cost"] != policy["ongoing_cost"]:
                raise ValueError("Invalid active policy")
        for key, entry in state["active_events"].items():
            if entry["remaining_turns"] > self._events["ongoing_events"][key]["duration"]:
                raise ValueError("Invalid active event")

    @property
    def state(self):
        return deepcopy(self._state)

    @property
    def national_stats(self):
        return self._model.indices(self._state["metrics"])

    @property
    def metric_details(self):
        return self._model.describe(self._state["metrics"])

    @property
    def annual_nominal_gdp(self):
        return nominal_gdp(self._state)

    def enact_policy(self, policy_id):
        candidate = self.state
        before = deepcopy(candidate["metrics"])
        if not run_policy(candidate, policy_id, self._policies[policy_id], self._model):
            return False
        candidate["history"].append({"type": "policy", "date": deepcopy(candidate["game_date"]), "id": policy_id,
                                     "direct_metric_effects": deepcopy(self._policies[policy_id]["effects"]),
                                     "metric_changes": {name: value - before[name] for name, value in candidate["metrics"].items()}})
        validate_state(candidate, self._model)
        self._state = candidate
        return True

    def advance_turn(self):
        candidate = self.state
        date = deepcopy(candidate["game_date"])
        before_metrics = deepcopy(candidate["metrics"])
        before_stats = self._model.indices(before_metrics)
        rng = random.Random(f'{candidate["seed"]}:{candidate["turn_index"]}')
        quarterly, ongoing, started = select_events(candidate, self._events, rng, self._model)
        direct = apply_event_effects(candidate, quarterly, ongoing, self._model)
        after_stats = self._model.indices(candidate["metrics"])
        ledger = cal_budget(candidate, ongoing, quarterly, self._rules["fiscal"])
        # Settle using the opening price level; update prices for the next quarter.
        factor = advance_price_levels(candidate)
        ledger["next_price_factor"] = factor
        expired_policies = tick_policies(candidate)
        expired_events = tick_events(candidate)
        next_turn(candidate)
        candidate["turn_index"] += 1
        report = {
            "type": "turn", "date": date, "next_date": deepcopy(candidate["game_date"]),
            "quarterly_events": list(quarterly), "active_events": list(ongoing),
            "started_events": started, "expired_events": expired_events,
            "expired_policies": expired_policies, "budget": ledger,
            "direct_metric_effects": direct,
            "metric_changes": {name: value - before_metrics[name] for name, value in candidate["metrics"].items()},
            "stat_changes": {name: value - before_stats[name] for name, value in after_stats.items()},
        }
        candidate["history"].append(report)
        validate_state(candidate, self._model)
        self._state = candidate
        return deepcopy(report)

    def save(self, path):
        payload = {"version": SAVE_VERSION, "content_digest": self._content_digest, "state": self.state}
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
                temp = Path(file.name)
                json.dump(payload, file, ensure_ascii=False, indent=2, allow_nan=False)
            os.replace(temp, path)
        finally:
            if temp is not None and temp.exists():
                temp.unlink()

    @classmethod
    def load(cls, path, *, data_dir=DATA_DIR):
        payload = read_json(path)
        if payload["version"] != SAVE_VERSION:
            raise ValueError("Unsupported save version")
        engine = cls(payload["state"], data_dir=data_dir)
        if payload["content_digest"] != engine._content_digest:
            raise ValueError("Save content differs from current game data")
        return engine
