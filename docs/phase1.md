# Phase 1 — engine foundation

## Disposition of existing code

- Reuse: quarter rollover, stat clamp, minimum stat checks, price-index-adjusted policy cost, JSON-based content.
- Refactor: game engine (no import-time side effects; one state owner and transactional turns), policy activation and expiry, finance path and event sign, event selection and expiry, validated data loading.
- Preserve untouched: placeholders for AI, world, war, national focus and country data. No new political or military rules are defined.
- Add: deterministic random selection, a versioned save envelope and content fingerprint, test suite, and a developer-only CLI.
- The original main branch is not overwritten.

## Temporary implementation conventions (not final balancing rules)

- Start: 1934 Q3, as specified by design. Preserve other initial stats.
- Existing tax rate 15 means 15%; keep the old 1000 tax-scale coefficient in game_rules.json. This is a provisional interpretation of an ambiguous old formula.
- Positive budget_effect is revenue; negative is expenditure.
- Policies charge the initial price-index-adjusted cost and apply effects once; ongoing_cost is charged on each of duration quarterly settlements, including the first settlement after enactment. Active policies cannot be re-enacted.
- Events use independent percentage chances in stable ID order. Quarterly events apply once; ongoing events apply per settlement including the triggering quarter, and may recur only after expiration.
- Turn order: evaluate events against the opening state, apply event effects, calculate finance, tick expirations, advance the date. This order is provisional.
- Empty policy data is deliberately a valid empty object. No production policy content has been invented. Tests use synthetic fixtures.
- Existing national focus placeholder and selection_count are not yet connected to gameplay.
- No third-party dependencies: use the Python standard library and unittest for this foundation. Pydantic/pytest can be introduced if needed.
- Version 1 saves use explicit paths and reject mismatched content. No automatic migration from old empty save placeholders exists.
- History captures turn outcomes; it is a diagnostic log, not a complete user-action replay format.

## Verification

From repository root, Python 3.12:

    python -m unittest discover -s tests -v
    python -m frontend.app --seed 17 --turns 8

No game UI, historical content, international simulation, or final gameplay balancing is included.
