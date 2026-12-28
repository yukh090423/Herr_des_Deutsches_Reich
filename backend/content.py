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


def merge_policy_content(initial, tree):
    """Combine separate catalogs without allowing either to overwrite the other."""
    if not isinstance(initial, dict) or not isinstance(tree, dict) or set(tree) != {"available_from_turn", "nodes"}:
        raise ValueError("Invalid policy catalogs")
    start, nodes = tree["available_from_turn"], tree["nodes"]
    if type(start) is not int or start < 0 or not isinstance(nodes, dict):
        raise ValueError("Invalid policy tree start or nodes")
    if set(initial) & set(nodes):
        raise ValueError("Duplicate policy ID across initial catalog and policy tree")
    merged = {}
    for group, entries in (("initial", initial), ("tree", nodes)):
        for key, policy in entries.items():
            if not isinstance(policy, dict):
                raise ValueError(f"Invalid policy object: {key}")
            entry = dict(policy, policy_group=group)
            if group == "tree":
                first = entry.setdefault("available_from_turn", start)
                if type(first) is not int or first < start:
                    raise ValueError(f"Tree policy starts before tree phase: {key}")
            merged[key] = entry
    return merged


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


def prerequisite_groups(policy):
    """OR across groups, AND within each group; legacy list is one AND group."""
    if "prerequisite_groups" in policy:
        return policy["prerequisite_groups"]
    return [policy.get("prerequisite_policies", [])]


def prerequisite_ids(policy):
    return sorted({key for group in prerequisite_groups(policy) for key in group})


def validate_content(policies, events, model):
    if not isinstance(policies, dict):
        raise ValueError("Policies must be an object")
    for key, policy in policies.items():
        draft = policy["type"] == "draft"
        if draft:
            if (policy.get("policy_group") != "tree" or policy.get("base_cost") is not None
                    or policy.get("ongoing_cost") is not None or policy.get("effects")
                    or policy.get("fiscal_effects") or policy.get("requirements")):
                raise ValueError(f"Draft policy must not define executable balance: {key}")
        elif number(policy["base_cost"], key) < 0:
            raise ValueError(f"Negative policy cost: {key}")
        requirements = policy["requirements"]
        _stat_map(requirements, model.index_names | model.metric_names)
        for name, minimum in requirements.items():
            low, high = model.requirement_bounds(name)
            if minimum < low or (high is not None and minimum > high):
                raise ValueError(f"Policy requirement outside domain: {key}: {name}")
        _stat_map(policy["effects"], model.metric_names)
        kind = policy["type"]
        if kind not in ("one_time", "repeat", "active", "delayed", "draft"):
            raise ValueError(f"Invalid policy type: {key}")
        if not isinstance(policy["name"], str) or not policy["name"] or not isinstance(policy["category"], str):
            raise ValueError(f"Invalid policy metadata: {key}")
        if not draft:
            upkeep = number(policy["ongoing_cost"], key)
            if upkeep < 0 or (kind != "active" and upkeep != 0):
                raise ValueError(f"Invalid policy upkeep: {key}")
        _stat_map(policy.get("fiscal_effects", {}), {"revenue", "expenditure"})
        if kind == "repeat":
            _duration(policy.get("cooldown_turns", 2))
        if kind == "delayed":
            _duration(policy["delay_turns"])
        if "duration_turns" in policy:
            if kind != "active":
                raise ValueError(f"Only active policies may have a duration: {key}")
            _duration(policy["duration_turns"])
        once = policy.get("once_per_game", False)
        if type(once) is not bool:
            raise ValueError(f"Invalid once-per-game flag: {key}")
        first = policy.get("available_from_turn", 0)
        last = policy.get("available_until_turn")
        if type(first) is not int or first < 0 or (
                last is not None and (type(last) is not int or last < first)):
            raise ValueError(f"Invalid policy availability window: {key}")
        if "prerequisite_groups" in policy and "prerequisite_policies" in policy:
            raise ValueError(f"Ambiguous policy prerequisites: {key}")
        groups = prerequisite_groups(policy)
        if (not isinstance(groups, list) or not groups or any(
                not isinstance(group, list)
                or ("prerequisite_groups" in policy and not group)
                or any(not isinstance(x, str) or x == key or x not in policies for x in group)
                or len(set(group)) != len(group) for group in groups)):
            raise ValueError(f"Invalid policy prerequisites: {key}")
        required = prerequisite_ids(policy)
        if "stage" in policy:
            stage = policy["stage"]
            if type(stage) is not int or not 1 <= stage <= 6:
                raise ValueError(f"Invalid policy stage: {key}")
            if any(policies[x].get("stage", 0) >= stage for x in required):
                raise ValueError(f"Policy dependency does not precede stage: {key}")
        equivalents = policy.get("initial_equivalents", [])
        if (not isinstance(equivalents, list) or any(
                not isinstance(x, str) or x not in policies
                or policies[x].get("policy_group") != "initial" for x in equivalents)
                or len(set(equivalents)) != len(equivalents)):
            raise ValueError(f"Invalid initial policy equivalents: {key}")
        if equivalents and (policy.get("policy_group") != "tree" or required):
            raise ValueError(f"Only a tree root may have initial equivalents: {key}")
        if policy.get("policy_group") == "tree" and any(
                policies[x].get("policy_group") != "tree" for x in required):
            raise ValueError(f"Tree prerequisites must be tree nodes: {key}")
        excluded = policy.get("excludes", [])
        if not isinstance(excluded, list) or any(not isinstance(x, str) or x == key or x not in policies for x in excluded):
            raise ValueError(f"Invalid policy exclusions: {key}")
    # Reject dependency cycles at content load, not during a playthrough.
    unresolved = {key: set(prerequisite_ids(p)) for key, p in policies.items()}
    while unresolved:
        ready = {key for key, dependencies in unresolved.items() if not dependencies}
        if not ready:
            raise ValueError("Cyclic policy prerequisites")
        unresolved = {key: dependencies - ready for key, dependencies in unresolved.items()
                      if key not in ready}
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
