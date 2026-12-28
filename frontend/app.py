"""Development-only command line smoke runner."""
import argparse
import json
from backend.game_engine import GameEngine


def main():
    parser = argparse.ArgumentParser(description="Herr des Deutsches Reich simulation smoke runner")
    parser.add_argument("--turns", type=int, default=1)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--seed", type=int)
    source.add_argument("--load", metavar="PATH", help="Resume a compatible save")
    parser.add_argument("--save", metavar="PATH", help="Save final state")
    catalog = parser.add_mutually_exclusive_group()
    catalog.add_argument("--list-policies", action="store_true")
    catalog.add_argument("--list-initial-policies", action="store_true")
    catalog.add_argument("--list-policy-tree", action="store_true")
    parser.add_argument("--policy", action="append", default=[], help="Enact a policy at startup by ID; repeat flag for multiple policies")
    args = parser.parse_args()
    if args.turns < 0:
        parser.error("--turns must be nonnegative")
    try:
        game = GameEngine.load(args.load) if args.load else GameEngine(seed=args.seed)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(f"cannot load game: {exc}")
    if args.list_policies or args.list_initial_policies or args.list_policy_tree:
        selected = (game.initial_policy_catalog if args.list_initial_policies
                    else game.policy_tree_catalog if args.list_policy_tree
                    else game.policy_catalog)
        print(json.dumps(selected, ensure_ascii=False, indent=2))
        return
    for key in args.policy:
        if key not in game.policy_catalog:
            parser.error(f"unknown policy: {key}")
        if not game.enact_policy(key):
            parser.error(f"policy unavailable: {key}: {game.policy_catalog[key]['blockers']}")
    for _ in range(args.turns):
        print(json.dumps(game.advance_turn(), ensure_ascii=False))
    if args.save:
        game.save(args.save)
    print(json.dumps({"date": game.state["game_date"], "indices": game.national_stats, "metrics": game.metric_details}, ensure_ascii=False))


if __name__ == "__main__":
    main()
