"""Data-driven lifecycle, requirements and reversible policy overlays."""
from copy import deepcopy
from math import fsum
from .content import load_data, DATA_DIR, merge_policy_content, prerequisite_groups
from .state_utils import apply_effects, number

FISCAL_KEYS = ("revenue", "expenditure")


def combine_effects(items):
    totals = {}
    for effects in items:
        for key, delta in effects.items():
            totals.setdefault(key, []).append(delta)
    return {key: fsum(values) for key, values in sorted(totals.items())}


def effective_state(state, policies, model):
    """A disposable view. Base metrics and permanent fiscal effects stay canonical."""
    result = deepcopy(state)
    active = [policies[key] for key in sorted(state["active_policies"])]
    if active:
        apply_effects(result, combine_effects(p["effects"] for p in active), model)
        for field in FISCAL_KEYS:
            result["finance"]["policy_fiscal_deltas"][field] += fsum(
                p.get("fiscal_effects", {}).get(field, 0) for p in active)
    return result


def cal_cost(state, policy):
    if policy["type"] == "draft":
        return None
    return number(policy["base_cost"] * state["economy"]["price_index"] / 100, "policy cost")


def _occupied(state, key, policies):
    return key in state["active_policies"] or key in state["pending_policies"] or (
        key in state["policy_last_enacted"] and (
            policies[key]["type"] != "active" or policies[key].get("policy_group") == "tree"))


def policy_requirement_status(state, policy, policies, model):
    """AND-combined inclusive minima against the current effective state."""
    if not policy["requirements"]:
        return {}
    metrics = effective_state(state, policies, model)["metrics"]
    values = {**metrics, **model.indices(metrics)}
    return {name: {"minimum": minimum, "current": values[name],
                   "met": values[name] >= minimum,
                   "scale": "raw" if name in model.metric_names else "aggregate"}
            for name, minimum in policy["requirements"].items()}


def policy_skipped_by(state, policy):
    """An initial enactment substitutes for a root, never pays or grants its effects."""
    return sorted(key for key in policy.get("initial_equivalents", [])
                  if key in state["policy_last_enacted"])


def policy_prerequisite_met(state, policy_id, policies):
    policy = policies[policy_id]
    if policy_skipped_by(state, policy):
        return True
    if policy_id not in state["policy_last_enacted"]:
        return False
    # Initial policies substitute by enactment; a tree project must finish first.
    return policy.get("policy_group") != "tree" or policy_id not in state["pending_policies"]


def policy_blockers(state, policy_id, policies, model, *, requirement_status=None):
    policy = policies[policy_id]
    kind = policy["type"]
    last = state["policy_last_enacted"].get(policy_id)
    turn = state["turn_index"]
    result = []
    if kind == "draft":
        result.append("balance_pending")
    if turn < policy.get("available_from_turn", 0):
        result.append("not_yet_available")
    end = policy.get("available_until_turn")
    if end is not None and turn > end:
        result.append("window_closed")
    if (kind == "one_time" or policy.get("once_per_game", False)) and last is not None:
        result.append("already_enacted")
    if policy_skipped_by(state, policy):
        result.append("substituted_by_initial")
    groups = prerequisite_groups(policy)
    if not any(all(policy_prerequisite_met(state, key, policies) for key in group)
               for group in groups):
        if len(groups) == 1:
            result.extend("prerequisite:" + key for key in groups[0]
                          if not policy_prerequisite_met(state, key, policies))
        else:
            result.append("prerequisite_alternatives")
    if kind == "repeat" and last is not None and turn - last < policy.get("cooldown_turns", 2):
        result.append("cooldown")
    if policy_id in state["active_policies"]:
        result.append("already_active")
    if policy_id in state["pending_policies"]:
        result.append("already_pending")
    occupied_keys = set(state["policy_last_enacted"]) | set(state["pending_policies"]) | set(state["active_policies"])
    for key in sorted(occupied_keys):
        other = policies[key]
        if key != policy_id and _occupied(state, key, policies) and (
            key in policy.get("excludes", []) or policy_id in other.get("excludes", [])):
            result.append("excluded:" + key)
    status = (policy_requirement_status(state, policy, policies, model)
              if requirement_status is None else requirement_status)
    if not all(entry["met"] for entry in status.values()):
        result.append("requirements")
    cost = cal_cost(state, policy)
    if cost is not None and cost > state["finance"]["budget"]:
        result.append("budget")
    return result


def apply_permanent(state, effects, fiscal_effects, model):
    apply_effects(state, effects, model)
    for field, delta in fiscal_effects.items():
        state["finance"]["policy_fiscal_deltas"][field] = number(
            state["finance"]["policy_fiscal_deltas"][field] + delta, field)


def run_policy(state, policy_id, policies, model):
    if policy_blockers(state, policy_id, policies, model):
        return False
    policy = policies[policy_id]
    kind = policy["type"]
    cost = cal_cost(state, policy)
    turn = state["turn_index"]
    state["finance"]["budget"] -= cost
    state["policy_last_enacted"][policy_id] = turn
    if kind == "active":
        state["active_policies"][policy_id] = {
            "started_turn": turn, "ongoing_cost": policy["ongoing_cost"]}
        if "duration_turns" in policy:
            state["active_policies"][policy_id]["expires_turn"] = turn + policy["duration_turns"]
    elif kind == "delayed":
        state["pending_policies"][policy_id] = {"due_turn": turn + policy["delay_turns"]}
    else:
        apply_permanent(state, policy["effects"], policy.get("fiscal_effects", {}), model)
    return True


def stop_policy(state, policy_id):
    if policy_id not in state["active_policies"]:
        return False
    del state["active_policies"][policy_id]
    return True


def stop_unaffordable(state):
    """Reserve upkeep from opening discretionary cash, oldest policy first."""
    available = max(0, state["finance"]["budget"])
    stopped = []
    for key, entry in sorted(state["active_policies"].items(),
                             key=lambda pair: (pair[1]["started_turn"], pair[0])):
        cost = entry["ongoing_cost"]
        if cost <= available:
            available -= cost
        else:
            stopped.append(key)
    for key in stopped:
        stop_policy(state, key)
    return stopped


def process_policy_boundary(state, policies, model):
    """Complete delayed effects and end finite active policies at the new turn."""
    turn = state["turn_index"]
    expired = [key for key, entry in sorted(state["active_policies"].items())
               if entry.get("expires_turn", float("inf")) <= turn]
    for key in expired:
        stop_policy(state, key)
    completed = [key for key, entry in sorted(state["pending_policies"].items())
                 if entry["due_turn"] <= turn]
    if completed:
        apply_permanent(state,
                        combine_effects(policies[key]["effects"] for key in completed),
                        combine_effects(policies[key].get("fiscal_effects", {}) for key in completed),
                        model)
        for key in completed:
            del state["pending_policies"][key]
    return expired, completed


def load_policies(data_dir=DATA_DIR):
    return merge_policy_content(load_data("policies.json", data_dir), load_data("policy_tree.json", data_dir))
