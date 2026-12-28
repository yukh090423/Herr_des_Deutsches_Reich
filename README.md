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
