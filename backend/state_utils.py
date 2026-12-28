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
    if set(finance["policy_fiscal_deltas"]) != {"revenue", "expenditure"}:
        raise ValueError("Invalid permanent fiscal effects")
    for key, value in finance["policy_fiscal_deltas"].items():
        number(value, key)
    for name in ("price_index", "gdp_deflator"):
        if number(state["economy"][name], name) <= 0:
            raise ValueError(f"{name} must be positive")
    if state["metrics"]["inflation_rate_pct"] <= -100:
        raise ValueError("Inflation must be greater than -100 percent for positive prices")
    if "nominal_gdp" in state["economy"]:
        raise ValueError("Nominal GDP is derived, not saved")
    turn = state["turn_index"]
    for group in ("active_policies", "pending_policies", "policy_last_enacted", "active_events"):
        if not isinstance(state[group], dict):
            raise ValueError(f"Invalid {group}")
    for entry in state["active_events"].values():
        if type(entry["remaining_turns"]) is not int or entry["remaining_turns"] <= 0:
            raise ValueError("Invalid active event duration")
    for value in state["policy_last_enacted"].values():
        if type(value) is not int or not 0 <= value <= turn:
            raise ValueError("Invalid policy enactment turn")
    for entry in state["active_policies"].values():
        if type(entry["started_turn"]) is not int or not 0 <= entry["started_turn"] <= turn:
            raise ValueError("Invalid active policy start")
        if number(entry["ongoing_cost"], "ongoing_cost") < 0:
            raise ValueError("Negative ongoing cost")
        if "expires_turn" in entry and (type(entry["expires_turn"]) is not int or entry["expires_turn"] <= turn):
            raise ValueError("Invalid active policy expiry")
    for entry in state["pending_policies"].values():
        if type(entry["due_turn"]) is not int or entry["due_turn"] <= turn:
            raise ValueError("Invalid pending policy deadline")
    if not isinstance(state["history"], list):
        raise ValueError("Invalid history")
    return state
