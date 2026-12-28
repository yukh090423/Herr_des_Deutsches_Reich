"""Shared state validation, conditions and effects."""
from math import isfinite

STAT_MIN, STAT_MAX = 0, 1000


def number(value, label):
    if type(value) not in (int, float) or not isfinite(value):
        raise ValueError(f"{label}: expected a finite number")
    return value


def check_condition(state, stat_name, minpoint, model):
    return model.indices(state["metrics"])[stat_name] >= minpoint


def apply_effects(state, effects, model):
    model.apply(state["metrics"], effects)


def validate_state(state, model):
    date = state["game_date"]
    if type(date["year"]) is not int or type(date["quarter"]) is not int or not 1 <= date["quarter"] <= 4:
        raise ValueError("Invalid game date")
    if type(state["turn_index"]) is not int or state["turn_index"] < 0:
        raise ValueError("Invalid turn index")
    if type(state["seed"]) is not int:
        raise ValueError("Invalid seed")
    if not isinstance(state["player_country"], str) or not state["player_country"]:
        raise ValueError("Invalid player country")
    if "national_stats" in state or "metric_scores" in state:
        raise ValueError("Derived indices must not be stored in game state")
    model.validate_values(state["metrics"])
    finance = state["finance"]
    number(finance["budget"], "budget")
    for name in ("price_index", "gdp_deflator"):
        if number(state["economy"][name], name) <= 0:
            raise ValueError(f"{name} must be positive")
    if state["metrics"]["inflation_rate_pct"] <= -100:
        raise ValueError("Inflation must be greater than -100 percent for positive prices")
    if "nominal_gdp" in state["economy"]:
        raise ValueError("Nominal GDP is derived, not saved")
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
