# Common policy content v0.1

24 policies (4 per category) match the supplied provisional cost, direct raw effects, upkeep and type. No additional historical or political branch restrictions, initial exclusions or tactical military gameplay were introduced. All policies are common to all routes.

- Costs are in millions of nominal RM. Upfront cost is multiplied by the current CPI index / 100. Upkeep and fiscal deltas are fixed nominal amounts, as in the provided table.
- One-time: last-enacted record prevents another enactment for the rest of the game.
- Repeat: default cooldown two quarters, so enactment at turn 0 permits another at turn 2. Same-turn repeats are forbidden.
- Delayed: pay upfront; due turn is start + 3 or 4 as configured. Apply only at the boundary after that number of settlements, not in the preceding quarter's fiscal ledger. Can be re-enacted after completion; no simultaneous duplicate.
- Active: all listed metric and fiscal effects are temporary (including disadvantages), indefinite unless an optional duration is supplied. Starting the policy immediately changes the effective view. Base state is never altered by the overlay. All active metric effects are summed then propagated once through the existing interaction solver. Ending an active policy removes its overlay and recomputes from the canonical base, never subtracts old indirect effects. Permanent shocks are applied to base metrics separately, including during an active policy. This is a transparent provisional overlay model, so permanent effects and temporary effects at bounds can differ from a fully coupled dynamic model.
- Maintenance: reserve available opening discretionary cash before settlement, oldest active policy first, ties by ID. Positive-upkeep policies without sufficient funds stop before the quarter's events/ledger. Zero-upkeep policies can remain even in deficit. Later revenue cannot finance an opening maintenance shortfall; this deterministic provisional convention avoids circular fiscal dependencies. Upkeep is charged only once in the ledger.
- Fiscal effects: tax reform permanently adds 40 to quarterly ordinary receipts; active austerity subtracts 50 and active defense budget review subtracts 25 from quarterly expenditure. Modifiers are additive after GDP scaling. Spending and revenue have a zero lower bound. Base budget and existing debt limitations remain.
- Exclusions: configurable symmetric conflict checks against an active/pending or previously enacted permanent policy; none assigned in v0.1.
- Save schema version 4 stores base metrics, active and pending entries, enactment turns and permanent fiscal deltas. Earlier saves are rejected. Derived overlays, scores, and nominal GDP are not stored as current state.
- Developer API: GameEngine.policy_catalog, enact_policy(id), stop_policy(id), effective_metrics, advance_turn(). CLI: python -m frontend.app --list-policies, or --policy employment_plan --turns 8.

Run the reproducible balance smoke test: python -m scripts.simulate_policies --seed 17 --seed 0 --seed 1 --seed 2 --seed 21

## Initial balance smoke results

47 unit tests pass. 5 scripted plans x 5 seeds (0, 1, 2, 17, 21) x 12 quarters = 300 simulated settlements completed. This is not exhaustive balancing.

Seed 17 (no random events):

| Plan | Final cash (million RM) | Economy | Industry | Society |
|---|---:|---:|---:|---:|
| Cash reserve | 1110.46 | 584.01 | 578.80 | 395.00 |
| Fiscal | 2425.46 | 584.01 | 578.80 | 369.41 |
| Industry | 2518.81 | 618.28 | 779.76 | 398.64 |
| Employment/welfare | 852.92 | 620.98 | 578.80 | 473.04 |
| Delayed investment | 1514.41 | 600.01 | 673.85 | 396.71 |

Seed 0 included a four-quarter recession; welfare was stopped for insufficient maintenance and two later purchases were rejected. Seed 21 included an industrial boom. Structural risk: nominal revenues rise with inflation while ordinary expenditure stays fixed in nominal terms, so cash can grow indefinitely without policy action if inflation remains positive. Tax reform plus both austerity policies adds 115 million RM per quarter after a one-time cost of 65, with relatively modest stable score penalties. Industrial investment also increases fiscal revenue via feedback. Consider nominal expenditure indexing, stronger costs or sinks, and diminishing marginal benefits before later-stage balance. No provided policy numbers were changed.
