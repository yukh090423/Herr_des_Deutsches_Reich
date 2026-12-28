"""Central transactional simulation coordinator."""
from copy import deepcopy
from pathlib import Path
import hashlib
import json
import os
import random
import tempfile

from .content import DATA_DIR, load_data, read_json, validate_content, merge_policy_content, prerequisite_ids, prerequisite_groups
from .state_utils import number, validate_state
from .policy_engine import (run_policy, stop_policy, stop_unaffordable, process_policy_boundary,
                            effective_state, policy_blockers, policy_requirement_status, cal_cost,
                            policy_skipped_by, policy_prerequisite_met)
from .event import select_events, apply_event_effects, tick_events
from .economy import cal_budget, nominal_gdp, advance_price_levels, validate_fiscal_rules

from .metrics import MetricModel

SAVE_VERSION = 5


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
        self._policy_tree_config = load_data("policy_tree.json", data_dir)
        self._policies = merge_policy_content(load_data("policies.json", data_dir), self._policy_tree_config)
        self._events = load_data("events.json", data_dir)
        self._rules = load_data("game_rules.json", data_dir)
        validate_content(self._policies, self._events, self._model)
        validate_fiscal_rules(self._rules["fiscal"])
        self._validate_references(self._state)
        validate_state(self._effective(self._state), self._model)
        self._content_digest = _digest([self._rules, self._policies, self._policy_tree_config, self._events, self._metric_config, self._interaction_config])

    def _validate_references(self, state):
        if not set(state["active_events"]) <= set(self._events["ongoing_events"]):
            raise ValueError("Unknown active event")
        known = set(self._policies)
        enacted = state["policy_last_enacted"]
        if not set(enacted) <= known:
            raise ValueError("Unknown enacted policy")
        if any(self._policies[key]["type"] == "draft" for key in enacted):
            raise ValueError("Draft policy cannot have an enactment record")
        if set(state["active_policies"]) & set(state["pending_policies"]):
            raise ValueError("Policy cannot be active and pending")
        for key, entry in state["active_policies"].items():
            policy = self._policies.get(key)
            if (policy is None or policy["type"] != "active" or enacted.get(key) != entry["started_turn"]
                    or entry["ongoing_cost"] != policy["ongoing_cost"]):
                raise ValueError("Invalid active policy")
            expected = entry["started_turn"] + policy["duration_turns"] if "duration_turns" in policy else None
            if entry.get("expires_turn") != expected:
                raise ValueError("Invalid active expiry")
        for key, entry in state["pending_policies"].items():
            policy = self._policies.get(key)
            if policy is None or policy["type"] != "delayed" or key not in enacted or entry["due_turn"] != enacted[key] + policy["delay_turns"]:
                raise ValueError("Invalid pending policy")
        for key, entry in state["active_events"].items():
            if entry["remaining_turns"] > self._events["ongoing_events"][key]["duration"]:
                raise ValueError("Invalid active event")

    @property
    def state(self):
        return deepcopy(self._state)

    def _effective(self, state):
        return effective_state(state, self._policies, self._model)

    @property
    def effective_metrics(self):
        return self._effective(self._state)["metrics"]

    @property
    def national_stats(self):
        return self._model.indices(self.effective_metrics)

    @property
    def metric_details(self):
        return self._model.describe(self.effective_metrics)

    @property
    def annual_nominal_gdp(self):
        return nominal_gdp(self._effective(self._state))

    @property
    def policy_catalog(self):
        result = {}
        for key, policy in sorted(self._policies.items()):
            status = policy_requirement_status(self._state, policy, self._policies, self._model)
            reasons = policy_blockers(self._state, key, self._policies, self._model,
                                      requirement_status=status)
            result[key] = {**deepcopy(policy), "cost": cal_cost(self._state, policy),
                           "requirement_status": status,
                           "prerequisite_status": {
                               required: policy_prerequisite_met(self._state, required, self._policies)
                               for required in prerequisite_ids(policy)},
                           "prerequisite_groups_status": [
                               {"policies": group, "met": all(policy_prerequisite_met(self._state, required, self._policies)
                                                               for required in group)}
                               for group in prerequisite_groups(policy)],
                           "completed": policy_prerequisite_met(self._state, key, self._policies),
                           "skipped_by": policy_skipped_by(self._state, policy),
                           "enacted": key in self._state["policy_last_enacted"],
                           "available": not reasons, "blockers": reasons,
                           "active": key in self._state["active_policies"],
                           "pending": key in self._state["pending_policies"]}
        return result

    @property
    def initial_policy_catalog(self):
        return {key: policy for key, policy in self.policy_catalog.items()
                if policy["policy_group"] == "initial"}

    @property
    def policy_tree_catalog(self):
        return {key: policy for key, policy in self.policy_catalog.items()
                if policy["policy_group"] == "tree"}

    def _commit(self, state):
        validate_state(state, self._model)
        self._validate_references(state)
        validate_state(self._effective(state), self._model)
        self._state = state

    def enact_policy(self, policy_id):
        candidate = self.state
        before = self.effective_metrics
        policy = self._policies[policy_id]
        if not run_policy(candidate, policy_id, self._policies, self._model):
            return False
        after = self._effective(candidate)["metrics"]
        kind = policy["type"]
        candidate["history"].append({"type": "policy", "date": deepcopy(candidate["game_date"]), "id": policy_id,
                                     "policy_type": kind,
                                     "direct_metric_effects": deepcopy(policy["effects"]) if kind in ("repeat", "one_time") else {},
                                     "temporary_metric_effects": deepcopy(policy["effects"]) if kind == "active" else {},
                                     "scheduled_metric_effects": deepcopy(policy["effects"]) if kind == "delayed" else {},
                                     "metric_changes": {name: value - before[name] for name, value in after.items()}})
        self._commit(candidate)
        return True

    def stop_policy(self, policy_id):
        candidate = self.state
        before = self.effective_metrics
        if not stop_policy(candidate, policy_id):
            return False
        after = self._effective(candidate)["metrics"]
        candidate["history"].append({"type": "policy_stopped", "date": deepcopy(candidate["game_date"]),
                                     "id": policy_id, "metric_changes": {name: value - before[name] for name, value in after.items()}})
        self._commit(candidate)
        return True

    def advance_turn(self):
        candidate = self.state
        date = deepcopy(candidate["game_date"])
        before_metrics = self.effective_metrics
        before_stats = self._model.indices(before_metrics)
        stopped = stop_unaffordable(candidate)
        rng = random.Random(f'{candidate["seed"]}:{candidate["turn_index"]}')
        selection = self._effective(candidate)
        quarterly, ongoing, started = select_events(selection, self._events, rng, self._model)
        candidate["active_events"] = selection["active_events"]
        direct = apply_event_effects(candidate, quarterly, ongoing, self._model)
        settlement = self._effective(candidate)
        ledger = cal_budget(settlement, ongoing, quarterly, self._rules["fiscal"])
        candidate["finance"]["budget"] = settlement["finance"]["budget"]
        factor = advance_price_levels(settlement)
        candidate["economy"] = settlement["economy"]
        ledger["next_price_factor"] = factor
        expired_events = tick_events(candidate)
        next_turn(candidate)
        candidate["turn_index"] += 1
        expired_policies, completed_policies = process_policy_boundary(candidate, self._policies, self._model)
        after_metrics = self._effective(candidate)["metrics"]
        after_stats = self._model.indices(after_metrics)
        report = {
            "type": "turn", "date": date, "next_date": deepcopy(candidate["game_date"]),
            "quarterly_events": list(quarterly), "active_events": list(ongoing),
            "started_events": started, "expired_events": expired_events,
            "expired_policies": expired_policies, "stopped_policies": stopped,
            "completed_policies": completed_policies, "budget": ledger,
            "direct_metric_effects": direct,
            "metric_changes": {name: value - before_metrics[name] for name, value in after_metrics.items()},
            "stat_changes": {name: value - before_stats[name] for name, value in after_stats.items()},
        }
        candidate["history"].append(report)
        self._commit(candidate)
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
