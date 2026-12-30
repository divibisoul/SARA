# CC–RO domain integration in SARA

## Ownership

The CC–RO domain contract remains versioned in the dedicated `campo-da-compreensao-regra-de-ouro` repository. SARA consumes it as a pinned Python dependency through `CCRODomainAdapter`.

This integration does not create a second SARA, RGO ledger, provenance store, or decision-trace system. It uses SARA's existing `DecisionTrace`, `ProvenanceTracker`, `ModuleRegistry`, and `RegenerativeLoop`.

## Runtime contract

- Distribution: `ccro-cycle-engine==0.7.0`
- Immutable source commit: `9f28288c71d69919d7edd0ccb79f1dff914ec69f`
- Python 3.11+: the dependency marker activates the package on Python 3.11 and later.
- Python 3.10: the adapter remains `PENDING_INFRASTRUCTURE`; the canonical SARA loop fails closed at the CC–RO gate rather than pretending the contract is active.

## Cycle integration

The canonical `RegenerativeLoop` receives `CCRODomainAdapter` during bootstrap. The existing `RGOEngine` also receives the same adapter, so direct `/v1/rgo/ingest`, `/v1/rgo/trinity` and GRCE hook paths cannot bypass the CC–RO gate. Accepted RGO chain records bind the CCRO model hash and validation status into their append-only hash chain.

Before any regenerative cycle proceeds, it:

1. Verifies the existing SARA trace and provenance chains.
2. Validates the packaged CC–RO model, including the recursive foundation genealogy.
3. Records the bounded validation result in the cycle context and DecisionTrace.
4. Rechecks trace and provenance integrity.
5. Blocks the cycle if the adapter, model, or immutable package pin is unavailable or invalid.

The current model is structurally valid while declaring `PARTIAL_WITH_EXPLICIT_BLOCKERS`: three registered foundations, three proposed cross-foundation relations, and thirteen unrecovered `CORE-01..CORE-13` slots. This is not promoted to full semantic or historical completeness.

## HTTP operations

All operations require the SARA bearer token and preserve correlation IDs.

| Operation | Method and endpoint | Semantics |
|---|---|---|
| `sara.ccro.describe@1.0.0` | GET `/v1/ccro/state` | Describe package pin, model status, coverage and blockers. |
| `sara.ccro.validate@1.0.0` | POST `/v1/ccro/validate` | Validate the canonical model structurally. |
| `sara.ccro.transition@1.0.0` | POST `/v1/ccro/transition` | Validate one adjacent epistemic-state transition. |
| `sara.ccro.reopen@1.0.0` | POST `/v1/ccro/reopen` | Validate reopening with reason and provenance. |

Transition and reopening endpoints are validation-only. They return `state_mutated=false` and `persisted=false`; they do not pretend to change a durable epistemic state. Each request is correlated and appended to SARA's existing DecisionTrace.

## Federation

The four operations are advertised in SARA's federation manifest and preferred by N01–N07. SARA remains the operation owner; each SOUL nucleus remains owner of its own domain and execution.

N07 and N01 must forward the same operation IDs and correlation IDs. A configured URL is not proof of connectivity; only a real request and valid correlated response can establish a connection.

## Evidence boundary

SARA validates the packaged model and verifies the dependency's installed VCS commit against the immutable pin. It does not independently re-download every source blob referenced by the CC–RO model. The adapter reports `source_ref_blob_hashes_verified_in_sara=false` rather than claiming that it did.

The HTTP surface and cycle gate are code-level integration candidates. They become operational only after CI passes and the service is deployed with the pinned dependency.
