"""Quarterly fiscal ledger in millions of nominal RM."""
from .state_utils import number

QUARTERS_PER_YEAR = 4


def validate_fiscal_rules(rules):
    if rules["currency"] != "million RM":
        raise ValueError("Unexpected fiscal currency")
    if number(rules["reference_annual_nominal_gdp"], "reference GDP") <= 0:
        raise ValueError("Reference GDP must be positive")
    for name in ("annual_ordinary_revenue", "annual_ordinary_expenditure"):
        if number(rules[name], name) < 0:
            raise ValueError(f"Negative fiscal baseline: {name}")


def nominal_gdp(state):
    """Annualized nominal GDP, not a quarterly flow."""
    return state["metrics"]["real_gdp_million_rm"] * state["economy"]["gdp_deflator"] / 100


def ordinary_revenue(state, rules):
    return max(0, rules["annual_ordinary_revenue"] / QUARTERS_PER_YEAR
               * nominal_gdp(state) / rules["reference_annual_nominal_gdp"]
               + state["finance"]["policy_fiscal_deltas"]["revenue"])


def ordinary_expenditure(state, rules):
    return max(0, rules["annual_ordinary_expenditure"] / QUARTERS_PER_YEAR
               + state["finance"]["policy_fiscal_deltas"]["expenditure"])


def cal_ongoing_expenditure(state):
    return sum(policy["ongoing_cost"] for policy in state["active_policies"].values())


def cal_event_expenditure(ongoing_events, quarterly_events):
    # Positive budget_effect is revenue, negative is expenditure.
    return -sum(event["budget_effect"] for group in (ongoing_events, quarterly_events)
                for event in group.values())


def cal_budget(state, ongoing_events, quarterly_events, rules):
    income = ordinary_revenue(state, rules)
    expenditure = ordinary_expenditure(state, rules)
    upkeep = cal_ongoing_expenditure(state)
    event_delta = -cal_event_expenditure(ongoing_events, quarterly_events)
    before = state["finance"]["budget"]
    ordinary_balance = income - expenditure
    state["finance"]["budget"] = number(before + ordinary_balance - upkeep + event_delta, "budget")
    annual_nominal = nominal_gdp(state)
    return {"before": before, "currency": rules["currency"],
            "annual_real_gdp": state["metrics"]["real_gdp_million_rm"],
            "annual_nominal_gdp": annual_nominal,
            "quarter_nominal_gdp": annual_nominal / QUARTERS_PER_YEAR,
            "ordinary_revenue": income, "ordinary_expenditure": expenditure,
            "ordinary_balance": ordinary_balance, "policy_upkeep": upkeep,
            "policy_fiscal_deltas": dict(state["finance"]["policy_fiscal_deltas"]),
            "event_delta": event_delta, "after": state["finance"]["budget"]}


def advance_price_levels(state):
    """Provisional proxy: annual CPI inflation drives the two price levels for next quarter."""
    rate = state["metrics"]["inflation_rate_pct"] / 100
    factor = (1 + rate) ** (1 / QUARTERS_PER_YEAR)
    if factor <= 0:
        raise ValueError("Inflation would make the price level nonpositive")
    for name in ("price_index", "gdp_deflator"):
        state["economy"][name] = number(state["economy"][name] * factor, name)
    return factor
