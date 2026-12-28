"""Shared state validation, conditions and effects."""
from math import isfinite

STAT_MIN, STAT_MAX = 0, 1000


def number(value, label):
    if type(value) not in (int, float) or not isfinite(value):
        raise ValueError(f"{label}: expected a finite number")
    return value


def check_condition(state, stat_name, minpoint):
    return state["national_stats"][stat_name] >= minpoint


def stats_change(state, stat_name, deltapoint, *, bounds=(STAT_MIN, STAT_MAX)):
    current = state["national_stats"][stat_name]
    state["national_stats"][stat_name] = max(bounds[0], min(bounds[1], current + deltapoint))


def apply_effects(state, effects, *, bounds=(STAT_MIN, STAT_MAX)):
    for name, delta in effects.items():
        number(delta, name)
        if name not in state["national_stats"]:
            raise ValueError(f"Unknown stat: {name}")
    for name, delta in effects.items():
        stats_change(state, name, delta, bounds=bounds)


def validate_state(state):
    date = state["game_date"]
    if type(date["year"]) is not int or type(date["quarter"]) is not int or not 1 <= date["quarter"] <= 4:
        raise ValueError("Invalid game date")
    if type(state["turn_index"]) is not int or state["turn_index"] < 0:
        raise ValueError("Invalid turn index")
    if type(state["seed"]) is not int:
        raise ValueError("Invalid seed")
    if not isinstance(state["player_country"], str) or not state["player_country"]:
        raise ValueError("Invalid player country")
    stats = state["national_stats"]
    if not isinstance(stats, dict) or not stats:
        raise ValueError("Expected national stats")
    for name, value in stats.items():
        if not STAT_MIN <= number(value, name) <= STAT_MAX:
            raise ValueError(f"Stat out of range: {name}")
    finance = state["finance"]
    for key in ("budget", "reserve", "tax_rate"):
        number(finance[key], key)
    if not 0 <= finance["tax_rate"] <= 100:
        raise ValueError("tax_rate must be a percentage")
    if number(state["economy"]["price_index"], "price_index") <= 0:
        raise ValueError("price_index must be positive")
    for group in ("active_policies", "active_events"):
        if not isinstance(state[group], dict):
            raise ValueError(f"Invalid {group}")
        for entry in state[group].values():
            if type(entry["remaining_turns"]) is not int or entry["remaining_turns"] <= 0:
                raise ValueError(f"Invalid duration in {group}")
            if group == "active_policies" and number(entry["ongoing_cost"], "ongoing_cost") < 0:
                raise ValueError("Negative ongoing cost")
    if not isinstance(state["history"], list):
        raise ValueError("Invalid history")
    return state
