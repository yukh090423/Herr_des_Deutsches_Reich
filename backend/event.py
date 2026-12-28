"""Deterministic selection and lifetime handling for data-defined events."""
from math import fsum
from .content import load_data, DATA_DIR
from .state_utils import apply_effects, check_condition


def load_events(data_dir=DATA_DIR):
    return load_data("events.json", data_dir)


def classify_events(events):
    return events["quarterly_events"], events["ongoing_events"]


def select_events(state, events, rng, model):
    quarterly, ongoing = classify_events(events)
    active = state["active_events"]
    selected = {}
    started = []
    for group, definitions in (("quarterly", quarterly), ("ongoing", ongoing)):
        for key, event in sorted(definitions.items()):
            if key in active:
                continue
            if not all(check_condition(state, name, minimum, model)
                       for name, minimum in event.get("requirements", {}).items()):
                continue
            if rng.random() * 100 >= event["probability"]:
                continue
            if group == "quarterly":
                selected[key] = event
            else:
                active[key] = {"remaining_turns": event["duration"]}
                started.append(key)
    running = {key: ongoing[key] for key in sorted(active)}
    return selected, running, started


def apply_event_effects(state, quarterly, ongoing, model):
    effects = {}
    for group in (quarterly, ongoing):
        for event in group.values():
            for name, delta in event["effects"].items():
                effects.setdefault(name, []).append(delta)
    # Resolve all events in the same settlement as one shock, not sequentially.
    direct = {name: fsum(deltas) for name, deltas in effects.items()}
    apply_effects(state, direct, model)
    return direct


def tick_events(state):
    expired = []
    for key, entry in sorted(state["active_events"].items()):
        entry["remaining_turns"] -= 1
        if entry["remaining_turns"] == 0:
            expired.append(key)
    for key in expired:
        del state["active_events"][key]
    return expired
