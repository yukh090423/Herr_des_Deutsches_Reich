"""Development-only command line smoke runner."""
import argparse
import json
from backend.game_engine import GameEngine


def main():
    parser = argparse.ArgumentParser(description="Herr des Deutsches Reich simulation smoke runner")
    parser.add_argument("--turns", type=int, default=1)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    if args.turns < 0:
        parser.error("--turns must be nonnegative")
    game = GameEngine(seed=args.seed)
    for _ in range(args.turns):
        print(json.dumps(game.advance_turn(), ensure_ascii=False))
    print(json.dumps({"date": game.state["game_date"], "indices": game.national_stats, "metrics": game.metric_details}, ensure_ascii=False))


if __name__ == "__main__":
    main()
