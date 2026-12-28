# Common policy content v0.2

24 initial policies (4 per category) retain supplied provisional cost, effect magnitudes and upkeep; four initial defense effects are remapped to defense_administration_index pending review. Following the design update, all 24 initial policies may be enacted only once in the first four quarters; the 13 former repeat policies now have one-time effects. No additional historical or political branch restrictions, initial exclusions or tactical military gameplay were introduced. All policies are common to all routes.

- Costs are in millions of nominal RM. Upfront cost is multiplied by the current CPI index / 100. Upkeep and fiscal deltas are fixed nominal amounts, as in the provided table.
- One-time: last-enacted record prevents another enactment for the rest of the game. The optional once_per_game flag additionally prevents restarting active or delayed policies, even after expiry, cancellation or completion.
- Repeat (reserved for future standing policies): default cooldown two quarters, so enactment at turn 0 permits another at turn 2. Same-turn repeats are forbidden.
- Delayed: pay upfront; due turn is start + 3 or 4 as configured. Apply only at the boundary after that number of settlements, not in the preceding quarter's fiscal ledger. No simultaneous duplicate; re-enactment after completion is allowed only if the policy is not once_per_game.
- Active: all listed metric and fiscal effects are temporary (including disadvantages), indefinite unless an optional duration is supplied. Starting the policy immediately changes the effective view. Base state is never altered by the overlay. All active metric effects are summed then propagated once through the existing interaction solver. Ending an active policy removes its overlay and recomputes from the canonical base, never subtracts old indirect effects. Permanent shocks are applied to base metrics separately, including during an active policy. This is a transparent provisional overlay model, so permanent effects and temporary effects at bounds can differ from a fully coupled dynamic model.
- Maintenance: reserve available opening discretionary cash before settlement, oldest active policy first, ties by ID. Positive-upkeep policies without sufficient funds stop before the quarter's events/ledger. Zero-upkeep policies can remain even in deficit. Later revenue cannot finance an opening maintenance shortfall; this deterministic provisional convention avoids circular fiscal dependencies. Upkeep is charged only once in the ledger.
- Fiscal effects: tax reform permanently adds 40 to quarterly ordinary receipts; active austerity subtracts 50 and active defense budget review subtracts 25 from quarterly expenditure. Modifiers are additive after GDP scaling. Spending and revenue have a zero lower bound. Base budget and existing debt limitations remain.
- Availability: available_from_turn and available_until_turn are inclusive zero-based global turn indices. All initial policies have the window [0, 3] (1934 Q3 to 1935 Q2). Unstarted policies become unavailable at turn 4 (1935 Q3), but active policies and delayed projects already enacted continue under their normal lifecycle. The end can be omitted for future standing policies.
- Follow-up prerequisites: prerequisite_policies is an AND list; prerequisite_groups is OR-of-AND groups. Tree delayed policies satisfy downstream prerequisites only after completion; initial equivalence remains enactment-based. Unknown/self/duplicate references and dependency cycles are rejected at load. The catalog exposes prerequisite_status, prerequisite_groups_status and explicit window/prerequisite blockers. The separate catalog holds 155 imported structural drafts; all are blocked from purchase until quantitative approval. No AI-generated content is enabled.
- Requirements: every entry in a policy's `requirements` object is an inclusive minimum (logical AND). Raw metric keys use native units (e.g. administrative capacity 55, real GDP 80000); aggregate keys use 0-1000. Empty objects impose no stat condition. Unknown keys, nonfinite thresholds and thresholds outside the configured domain are rejected at load. Events retain their existing aggregate-only requirement schema.
- Eligibility is checked immediately before enactment against current effective metrics including active overlays and indirect effects. Failed enactment does not charge cash or mutate state. A condition becoming false does not automatically cancel an enacted active policy or a queued delayed policy: this is an enactment gate, not a maintenance rule.
- The catalog exposes `requirement_status` keyed by metric/index with minimum, current, met and scale; `blockers` retains the generic requirements reason. The frontend can render exact unmet conditions.
- Provisional v0.1 thresholds are in policies.json: 17 policies have gates; 7 recovery/basic policies have none. 22 are available at the default start. Trade normalization requires international trust 30, and international economic conference requires trust 30 and diplomacy 400. The trust declaration then trade normalization unlocks both. Other thresholds mainly restrict enactment if existing capacity deteriorates. These are playtest assumptions, not historical facts or final balance.
- Exclusions: configurable symmetric checks. Tree choices remain occupied by their enactment record (including former active nodes); initial policies have no assigned exclusions. Five tree XOR pairs are imported.
- Save schema version 5 stores base metrics, active and pending entries, enactment turns and permanent fiscal deltas. Earlier schema versions and different content fingerprints are rejected. The tracked data/save_game.json is a fresh, unplayed 1934 Q3 prototype generated by GameEngine.save; regenerate it after a content change. No player progress was migrated because the previous tracked file was empty. Derived overlays, scores, and nominal GDP are not stored as current state.
- Developer API: GameEngine.policy_catalog, enact_policy(id), stop_policy(id), effective_metrics, advance_turn(). CLI: python -m frontend.app --list-policies, or --policy employment_plan --turns 8.

Run the reproducible balance smoke test: python -m scripts.simulate_policies --seed 17 --seed 0 --seed 1 --seed 2 --seed 21

## Previous balance smoke results (before the four-quarter window)

The original balance run used 47 tests; 52 unit tests passed with requirement gates and a verified prototype save (historical result). 5 scripted plans x 5 seeds (0, 1, 2, 17, 21) x 12 quarters = 300 simulated settlements completed. This is not exhaustive balancing.

Seed 17 (no random events):

| Plan | Final cash (million RM) | Economy | Industry | Society |
|---|---:|---:|---:|---:|
| Cash reserve | 1110.46 | 584.01 | 578.80 | 395.00 |
| Fiscal | 2425.46 | 584.01 | 578.80 | 369.41 |
| Industry | 2518.81 | 618.28 | 779.76 | 398.64 |
| Employment/welfare | 852.92 | 620.98 | 578.80 | 473.04 |
| Delayed investment | 1514.41 | 600.01 | 673.85 | 396.71 |

Seed 0 included a four-quarter recession; welfare was stopped for insufficient maintenance and two later purchases were rejected. Seed 21 included an industrial boom. Structural risk: nominal revenues rise with inflation while ordinary expenditure stays fixed in nominal terms, so cash can grow indefinitely without policy action if inflation remains positive. Tax reform plus both austerity policies adds 115 million RM per quarter after a one-time cost of 65, with relatively modest stable score penalties. Industrial investment also increases fiscal revenue via feedback. Consider nominal expenditure indexing, stronger costs or sinks, and diminishing marginal benefits before later-stage balance. No provided policy numbers were changed.

## Four-quarter window balance smoke results

56 unit tests pass. Six scripted strategies x five seeds x twelve quarters = 360 settlements. The fiscal-first sweep enacts tax reform and both expenditure reductions first, then repeatedly buys the cheapest currently available policy during turns 0 through 3. It purchased 18 of 24 policies in all five tested seeds; this is a heuristic result, not a proven maximum. Total nominal base purchase cost is 1210 million RM. No cost, direct effect, interaction coefficient or fiscal rule was adjusted in this change. The time restriction prevents infinite policy repetition but still permits a broad fiscal-first purchase strategy. Consider a separately approved quarterly enactment limit or administrative capacity budget; neither is yet imposed. After the window, additional policy purchases remain impossible until draft nodes receive approved balance values and lifecycle.

Seed 17:

| Plan | Policies enacted | Final cash (million RM) |
|---|---:|---:|
| Cash reserve | 0 | 1110.46 |
| Fiscal | 3 | 2425.46 |
| Industry | 4 | 2264.40 |
| Employment/welfare | 5 | 692.47 |
| Delayed investment | 3 | 1655.23 |
| Fiscal-first sweep | 18 | 1893.72 |

## Separate policy tree (engine foundation)

- `data/policies.json` contains the 24 initial policies. `data/policy_tree.json` contains a separate `nodes` map and the phase start `available_from_turn: 4` (1935 Q3). Tree nodes may set a later start, never an earlier start. Node IDs must be globally unique. The common policy engine still handles money, metrics, enactment windows and lifecycle for both catalogs.
- A root (a tree node with no tree prerequisites) can declare `initial_equivalents: ["industrial_development"]` or multiple initial IDs (OR). If any listed initial policy was enacted, the root is substituted rather than enacted. This counts for downstream `prerequisite_policies` (AND). It is based on the recorded initial **enactment**, not completion; stopping an initial active policy does not undo the substitution. A substituted root cannot be bought or grant rewards, incur costs or create a fake enactment record. Any other requirements of downstream nodes remain in force.
- Tree edges reference tree nodes, not the initial catalog; an unknown, duplicate, self or cyclic prerequisite is invalid. Initial-equivalent links may point only to genuine initial policy IDs and only from roots. Exclusions continue to track actual policy occupation, not a virtual substitution.
- GameEngine.initial_policy_catalog and GameEngine.policy_tree_catalog are separate read-only views. The combined policy_catalog remains backwards-compatible for existing clients. Each record exposes policy_group, enacted, skipped_by, prerequisite_status and blockers. A save derives substitutions anew from the recorded policy enactments and content fingerprint; no copied completion flags are stored.
- CLI: `--list-initial-policies` or `--list-policy-tree` (the latter shows 155 imported draft nodes). The bundled prototype has been refreshed. Existing saves with old content fingerprints are rejected.
- 60 unit tests passed, including both root paths, multiple equivalent alternatives, AND prerequisites, phase boundaries, zero duplicate effects/costs, reload, and invalid graph validation. Historical foundation result; v0.2 imported actual structural content without approving numeric balance.

## General tree v0.2 import

The attached confirmed planning tables were imported verbatim for ID, Korean name, stage, primary effect direction, secondary effects/cost candidates and strategic role. The 155 nodes have null costs/upkeep, empty executable effects, and type draft, so they cannot be enacted for free. A root may still be logically completed by initial-policy substitution. There are 24 one-to-one mappings, 13 stage-six nodes, 18 OR-of-AND expressions, five symmetric XOR pairs and two cross-category alternative paths. The 30 defense records are divided into six specified subcategories; historical labels are catalog content only.

All 32 binary XOR selections were explored structurally (without economic/lifecycle restrictions); every node is reachable in at least one legal combination. An executable synthetic fixture verifies AND/OR, mutually exclusive choices, and delayed predecessor completion. The current real tree cannot be used for quantitative balance simulation. See [operations architecture](operations-v02.md) for project/operating expenditure boundaries.
