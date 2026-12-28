# Metric model v0.1

Canonical state stores 19 raw metrics. Six aggregate indices and normalized component scores are calculated on demand. No derived current index is persisted in the save state. Historical turn reports contain diagnostic score changes only.

- Raw percentage values use 0–100 (percentage points for additive effects), not fractional ratios. GDP is expressed in millions of constant-price RM for prototype purposes. Abstract quantities lacking an agreed physical unit use a provisional 0–100 index or percentage-like proxy, not claimed historical measurements.
- The six aggregate weights and methods in data/metrics.json follow the design agreement. Arithmetic mean for economy, diplomacy, regime stability and social stability; weighted geometric mean for industry and military. A zero component makes a geometric aggregate zero.
- Normalization anchors, unemployment exponent 3, inflation target 0 with distance 30, GDP and debt reference scales are provisional balancing settings, not historical or economic claims. Higher GDP is clipped at the score ceiling but raw GDP is not capped by that ceiling. Initial raw values are synthetic inverse-normalized values to reproduce the old six scores, not verified 1934 statistics.
- Policy/event requirements continue to refer to derived aggregate indices; effects refer exclusively to raw metric identifiers and native-unit additive deltas. Existing two sample events are converted to illustrative native-unit effects; the previous aggregate changes are not exactly reproduced.
- The prior provisional tax calculation still reads the derived economic index, not GDP. Fiscal and dynamic equations are not redesigned in this change.
- Save schema 2 rejects old version-1 saves; raw values cannot be uniquely inferred from historical aggregate values. Configuration is included in the save content fingerprint to prevent silent reinterpretation.
- Frontend smoke CLI shows the aggregate indices as well as raw values, units and normalized scores.
