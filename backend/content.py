"""Explicit loading and validation of data-driven content."""
import json
from pathlib import Path
from .state_utils import number

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"


def read_json(path):
    with Path(path).open(encoding="utf-8") as file:
        return json.load(file)


def load_data(name, data_dir=DATA_DIR):
    return read_json(Path(data_dir) / name)


def _stat_map(mapping, stats):
    if not isinstance(mapping, dict):
        raise ValueError("Expected stat-to-number map")
    for name, value in mapping.items():
        if name not in stats:
            raise ValueError(f"Unknown stat: {name}")
        number(value, name)


def _duration(value):
    if type(value) is not int or value < 1:
        raise ValueError("Duration must be a positive integer")


def validate_content(policies, events, model):
    if not isinstance(policies, dict):
        raise ValueError("Policies must be an object")
    for key, policy in policies.items():
        if number(policy["base_cost"], key) < 0:
            raise ValueError(f"Negative policy cost: {key}")
        _stat_map(policy["requirements"], model.index_names)
        _stat_map(policy["effects"], model.metric_names)
        if type(policy["ongoing"]) is not bool:
            raise ValueError(f"Invalid ongoing flag: {key}")
        if policy["ongoing"]:
            _duration(policy["duration"])
            if number(policy["ongoing_cost"], key) < 0:
                raise ValueError(f"Negative ongoing cost: {key}")
    if set(events) != {"quarterly_events", "ongoing_events"}:
        raise ValueError("Invalid event groups")
    if set(events["quarterly_events"]) & set(events["ongoing_events"]):
        raise ValueError("Duplicate event ID")
    for group, entries in events.items():
        for key, event in entries.items():
            if not 0 <= number(event["probability"], key) <= 100:
                raise ValueError(f"Invalid event probability: {key}")
            _stat_map(event["effects"], model.metric_names)
            _stat_map(event.get("requirements", {}), model.index_names)
            number(event["budget_effect"], key)
            if group == "ongoing_events":
                _duration(event["duration"])
