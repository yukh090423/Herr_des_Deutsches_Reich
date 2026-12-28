# Metric model v0.2

Canonical state stores 22 raw metrics. Six aggregate indices and normalized component scores are calculated on demand. No derived current index is persisted in the save state. Historical turn reports contain diagnostic score changes only.

- Raw percentage values use 0–100 (percentage points for additive effects), not fractional ratios. GDP is annualized, in millions of 1928 constant-price RM. Abstract quantities lacking an agreed physical unit use a provisional 0–100 index or percentage-like proxy, not claimed historical measurements.
- The six aggregate weights and methods in data/metrics.json follow the design agreement. Arithmetic mean for economy, diplomacy, regime stability and social stability; weighted geometric mean for industry and military. A zero component makes a geometric aggregate zero.
- Normalization anchors, unemployment exponent 3, inflation target 0 with distance 10 percentage points, GDP score ceiling of 200000 million constant-price RM, and debt reference scale are provisional balancing settings, not historical or economic claims. Higher GDP is clipped at the score ceiling but raw GDP is not capped by that ceiling. The non-military initial raw values use the approved 1934 Q3 scenario; the six new military scores are synthetic 50-point testing placeholders, not approved historical/game-balance values. The economic score is 584.014. The GDP interaction reference remains 100000, independent of the display normalization anchor.
- Policy requirements can refer to raw or aggregate indices; event requirements refer to aggregate indices; effects refer exclusively to raw metric identifiers and native-unit additive deltas. Existing two sample events are converted to illustrative native-unit effects; the previous aggregate changes are not exactly reproduced.
- The fiscal ledger now uses derived nominal GDP and ordinary revenue/expenditure; see docs/scenario-1934.md.
- Save schema 5 rejects earlier save schemas; raw values cannot be uniquely inferred from historical aggregate values. Configuration is included in the save content fingerprint to prevent silent reinterpretation.
- Frontend smoke CLI shows the aggregate indices as well as raw values, units and normalized scores.

## Military index v0.2 (provisional weights)

| Raw metric (abstract 0-100) | Weight |
|---|---:|
| infantry_strength_index | 0.20 |
| armor_strength_index | 0.20 |
| artillery_strength_index | 0.15 |
| air_strength_index | 0.15 |
| naval_strength_index | 0.10 |
| defense_administration_index | 0.20 |

The existing geometric aggregation remains; under the current normalization any zero makes the aggregate zero. A positive normalization floor may be considered later. Initial scores of 50 are solely a synthetic test profile (aggregate 500), not a historical estimate or mapping of old scores. No old save is migrated. The four old initial defense-related policy effects target the new defense-administration metric with their prior magnitudes pending review.
