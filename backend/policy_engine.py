"""Policy eligibility, cost calculation and lifecycle."""
from .content import load_data, DATA_DIR
from .state_utils import check_condition, apply_effects


def check_policy_requirements(state, policy, model):
    return all(check_condition(state, name, minimum, model)
               for name, minimum in policy["requirements"].items())


def cal_cost(state, policy):
    return policy["base_cost"] * state["economy"]["price_index"] / 100


def check_policy(state, policy, model, policy_id=None):
    return (policy_id not in state["active_policies"]
            and check_policy_requirements(state, policy, model)
            and cal_cost(state, policy) <= state["finance"]["budget"])


def run_policy(state, policy_id, policy, model):
    if not check_policy(state, policy, model, policy_id):
        return False
    apply_effects(state, policy["effects"], model)
    state["finance"]["budget"] -= cal_cost(state, policy)
    if policy["ongoing"]:
        state["active_policies"][policy_id] = {
            "remaining_turns": policy["duration"],
            "ongoing_cost": policy["ongoing_cost"],
        }
    return True


def tick_policies(state):
    expired = []
    for key, entry in sorted(state["active_policies"].items()):
        entry["remaining_turns"] -= 1
        if entry["remaining_turns"] == 0:
            expired.append(key)
    for key in expired:
        del state["active_policies"][key]
    return expired


def load_policies(data_dir=DATA_DIR):
    return load_data("policies.json", data_dir)
