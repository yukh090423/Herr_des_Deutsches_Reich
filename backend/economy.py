"""Quarterly fiscal calculations. No I/O or random state."""
def cal_tax(state, tax_scale, economy_index):
    return state["finance"]["tax_rate"] / 100 * economy_index * tax_scale


def cal_ongoing_expenditure(state):
    return sum(policy["ongoing_cost"] for policy in state["active_policies"].values())


def cal_event_expenditure(ongoing_events, quarterly_events):
    # Positive budget_effect is revenue, negative is expenditure.
    return -sum(event["budget_effect"] for group in (ongoing_events, quarterly_events)
                for event in group.values())


def cal_extra_expenditure(state, ongoing_events, quarterly_events):
    return cal_ongoing_expenditure(state) + cal_event_expenditure(ongoing_events, quarterly_events)


def cal_budget(state, ongoing_events, quarterly_events, tax_scale, economy_index):
    income = cal_tax(state, tax_scale, economy_index)
    upkeep = cal_ongoing_expenditure(state)
    event_delta = -cal_event_expenditure(ongoing_events, quarterly_events)
    before = state["finance"]["budget"]
    state["finance"]["budget"] += income - upkeep + event_delta
    return {"before": before, "tax_income": income, "policy_upkeep": upkeep,
            "event_delta": event_delta, "after": state["finance"]["budget"]}
