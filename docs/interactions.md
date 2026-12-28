# Instantaneous metric interactions v0.2

The approved draft contains 12 directed interactions and 22 raw metrics.
14 metrics have no incoming edges; missing edges are exactly zero. No self-edges or duplicates.
Coefficients are provisional game balance numbers, not estimated historical relationships.

## Coordinates and solving

Store raw GDP in millions of constant-price RM, and raw percentages/index values in their existing units.
Use linear scaled deltas: GDP / 100000 (fixed prototype reference), other raw metrics / 100.
The display-score normalization functions are NOT used for propagation; thus a negative unemployment delta remains negative, even though its display score rises.
The reference GDP is a configuration parameter, not current GDP and not a factual 1934 measurement.

C[target, source] acts on these dimensionless deltas. For external policy/event shock u and no active bounds:
    d = u + C d = sum(k>=0) C^k u.
Require max row absolute sum < 1 (current: 0.75), a sufficient contraction condition stricter than spectral radius < 1.
Instead of explicit matrix inversion, perform fixed-point iteration to dimensionless error tolerance 1e-12, with a finite 10000-iteration cap. Reject nonconvergent configurations or failed solves without mutating game state.

For bounded raw metrics use d = P(u + C d), where P projects final raw levels to their valid domains and converts the resulting realized changes back to dimensionless deltas.
Projection is nonexpansive in these coordinates, so this remains a contraction. Bound-limited changes, not impossible changes, flow onward. Without bounds iteration is the Neumann series. This is a provisional saturation convention.

Policy effects resolve together when enacted; selected quarterly/ongoing event effects resolve as one combined shock at settlement, before the fiscal ledger. A previous resolved shock is not propagated again merely because time advances. Duration-based events still emit their explicitly defined effect each settlement.
The diagnostic history records direct requested effects and total realized native-unit changes; their difference can include clipping, not solely indirect effects.
The previous military support to readiness coefficient (+0.25) is deleted; the other twelve edges and their coefficients are unchanged. All six new military metrics have zero incoming and outgoing edges.
The configuration joins the content fingerprint; earlier saves with the old fingerprint are rejected rather than silently reinterpreted.
