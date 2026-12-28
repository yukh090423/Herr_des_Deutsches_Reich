# v0.2 policy, construction and operating expenditure architecture

Status: structural design, not a committed fiscal formula or playable investment subsystem.

## Responsibility boundaries

- National focus: long-term national direction; independent from the general policy graph.
- Policy engine: one-time reform/research/access approval. A completed tree node and a currently active program are different concepts. Delayed tree work must finish before downstream nodes are eligible; initial substitutions remain based on initial enactment.
- Catalog: historical labels are collectible/reference entries, not real equipment designs, specifications, production counts, or operations. Proposed catalog unlock records are distinct from metric changes or access to projects.
- Investment engine (proposed backend/investment.py): validate project definition and access, quote current price, reserve one-time cost, track a unique project instance and due quarter, settle completion once, maintain facility instances. Project definitions in data/investments.json can be repeated; completed facilities and queued projects are separate records. Civil factories, transport, power, resources, schools, research institutions, hospitals, housing and generic public administration facilities are candidate records. No approved costs, duration, upkeep or effects yet.
- Operating expenditure engine (proposed backend/operations.py): validate a quarterly allocation plan, eligible programs and budget availability; return an auditable ledger and a single set of abstract raw-metric changes. Civil industry, public services, welfare and abstract defense administration are candidate categories. No real-world equipment production or operational simulation.

## Proposed interfaces and data contract

| Logical object | Fields (names provisional) |
|---|---|
| Project definition | stable ID, category, prerequisite expression, upfront cost, duration, completion effects, upkeep |
| Project instance | unique ID, definition ID, start/due turn, paid cost, status |
| Facility instance | unique ID, source project ID, commissioned turn, status |
| Operating allocation | quarter index, program ID, allocated nominal RM |
| Approval/access | completed policy node IDs, specific project or program grant IDs |

Use a dedicated project queue, facility registry and allocation map in the canonical save; never reuse policy_last_enacted as a facility counter. Access is computed from completed nodes and explicit grant IDs. Pending work must not grant access. Initial replacement applies only to approved corresponding roots. Historical catalog registration is independent of economic or abstract military effects.

## Settlement proposal to review before implementation

1. Enact eligible reforms and start projects transactionally; upfront costs debited once.
2. At quarter settlement, reserve approved operating expenditures and maintenance separately from ordinary baseline expenditure, under a defined budget-shortfall rule.
3. Resolve recurring program and event effects exactly once through the existing interaction solver, with explicit temporary/permanent treatment.
4. Close the fiscal ledger, advance time, complete due projects and apply their one-time commissioning effects.
5. Publish costs, allocations, project completion and effective-vs-base metric changes in the report.

Open decisions: whether program allocation is additional to or carved out of ordinary expenditure, payment priority, project capacity constraints, price adjustments, upkeep cancellation, allocation-to-impact curves, depreciation, permanent versus temporary effects, exact capstones/discounts and fiscal shock buffers. No unsupported effect has been converted to a numeric metric. Project/operating gameplay is intentionally not implemented until these rules are approved.

## Implementation status

Metrics schema, structural policy graph and prerequisite logic are executable today; all 155 new nodes are draft-only and return balance_pending. The CLI lists them with cost null and their descriptive effect directions. Quantitative approval and separate engine implementation are required before the general tree becomes playable.
