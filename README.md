# Herr-des-Deutsches-Reich
Alternate History Strategy TRPG

## Phase 1 development foundation

Run from the repository root with Python 3.12:

```sh
python -m unittest discover -s tests -v
python -m frontend.app --seed 17 --turns 8
```

See [Phase 1 technical notes](docs/phase1.md) for retained code, provisional conventions, and limitations.

Metric model: see [native-unit metrics](docs/metrics.md).

Interaction model: see [convergent metric propagation](docs/interactions.md).

Initial scenario and fiscal ledger: see [1934 Q3 scenario](docs/scenario-1934.md).

Common policies and lifecycle: see [policy content](docs/policies.md).

Load the bundled fresh prototype or save a separate playtest:

```sh
python -m frontend.app --load data/save_game.json --list-policies
python -m frontend.app --load data/save_game.json --policy employment_plan --turns 2 --save playtest.json
```

After changing game content, regenerate the tracked prototype (not a player's saved progress):

```sh
python -m frontend.app --turns 0 --save data/save_game.json
```

General policy v0.2: 155 structural draft nodes are visible via `--list-policy-tree` but not enactable before balancing. See [construction and operating expenditure architecture](docs/operations-v02.md). The prototype uses save schema 5 and synthetic military initial values pending approval.
