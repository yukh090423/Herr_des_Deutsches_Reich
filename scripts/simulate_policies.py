"""Reproducible early-policy balance smoke test; run from repository root as a module."""
import argparse
import json
from backend.game_engine import GameEngine

PLANS = {
    "cash_reserve": {},
    "fiscal": {0: ["tax_reform", "austerity", "defense_budget_review"]},
    "industry": {0: ["industrial_development", "industrial_modernization", "resource_import_agreement"],
                 3: ["domestic_resources"], 6: ["industrial_development"], 8: ["industrial_modernization"]},
    "employment_and_welfare": {0: ["employment_plan", "living_stability_plan", "social_security"],
                               2: ["employment_plan"], 4: ["social_integration"], 6: ["employment_plan"]},
    "long_term": {0: ["domestic_resources", "education_reform"], 4: ["industrial_modernization"], 8: ["education_reform"]},
}


def simulate(strategy, seed, turns=12):
    game = GameEngine(seed=seed)
    applied, skipped, events, stopped = [], [], [], []
    minimum = game.state["finance"]["budget"]
    for turn in range(turns):
        for key in PLANS[strategy].get(turn, []):
            (applied if game.enact_policy(key) else skipped).append(key)
        minimum = min(minimum, game.state["finance"]["budget"])
        report = game.advance_turn()
        minimum = min(minimum, game.state["finance"]["budget"])
        events.extend(report["quarterly_events"] + report["active_events"])
        stopped.extend(report["stopped_policies"])
    return {"strategy": strategy, "seed": seed, "turns": turns,
            "budget": round(game.state["finance"]["budget"], 2), "min_budget": round(minimum, 2),
            "indices": {key: round(value, 2) for key, value in game.national_stats.items()},
            "applied": applied, "skipped": skipped, "stopped": stopped,
            "active": list(game.state["active_policies"]), "events": events}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, action="append")
    args = parser.parse_args()
    for seed in args.seed or [17]:
        for strategy in PLANS:
            print(json.dumps(simulate(strategy, seed), ensure_ascii=False))


if __name__ == "__main__":
    main()
