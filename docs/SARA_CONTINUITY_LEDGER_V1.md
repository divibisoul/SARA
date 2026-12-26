# SARA Continuity Ledger v1.0.0

**Authority:** SARA `RegenerativeMemory`  
**Component:** `ContinuityLedger` (service view over `RegenerativeMemory`; not a separate cycle module)  
**Operations:** `sara.continuity.record@1.0.0`, `sara.continuity.recover@1.0.0`, `sara.continuity.status@1.0.0`  
**State:** implemented on `feat/sara-continuity-ledger-20261226`; not merged or deployed.

## Purpose and ownership

The ledger preserves unfinished work, prior decisions, relationships, dependencies, evidence and next actions so a new request or context transition does not silently erase an earlier responsibility.

It is not a second memory database or an additional cycle participant. Every revision is appended to the existing SARA `RegenerativeMemory` version trail using a `continuity:<record_id>:<revision>` label. The ledger is a scoped service view over that canonical store and is deliberately not added as a separate ModuleRegistry/VagusBus participant, so it cannot perturb the regenerative cycle topology. It does not replace TemporalVectorDB, DecisionTrace, ProvenanceTracker, RGO, or the SARA regeneration authorities.

N07 is a consumer and coordinator. It supplies stable task identity and scope, calls recovery before beginning compatible work, records checkpoints after meaningful changes, and preserves returned evidence. N07 does not become the owner of SARA's memory.

## Record schema

A record is a JSON object with these required fields:

- `record_id`: stable identifier reused across revisions;
- `scope_user`: opaque user/tenant scope; required to prevent cross-user recovery;
- `scope_agent`: agent or SOUL component scope;
- `title`: human-readable task identity;

**Security boundary:** scope filtering is logical partitioning, not authentication or authorization. N07 must derive `scope_user` from a trusted authenticated principal before enabling automatic preflight in a multi-user deployment. A raw client-supplied metadata value is not proof of identity.
- `source`: provenance origin;
- `last_confirmed_state`: explicit last-known state; use JSON null only when no state has been observed;
- `next_action`: next verifiable action;
- `completion_condition`: objective condition for closure.

Optional fields include `source_ref`, `correlation_id`, `relation_id`, `relation_context`, `status`, `evidence_refs`, `dependencies`, `blockers`, `closure_evidence`, `closed_by`, `created_by`, `updated_by`, and `reopen_reason`. `scope_user` and `scope_agent` preserve the two participant scopes; `relation_id` identifies the shared relation across task revisions, while `correlation_id` identifies an individual operation/request. `relation_context` is a JSON value for the shared field, participants, peer snapshot, relational fruit and consequences. It is preserved when omitted from a later revision.

Supported statuses: `OPEN`, `IN_PROGRESS`, `BLOCKED`, `WAITING`, `COMPLETED`, `CANCELLED`.

Every update appends a new revision with `revision`, `previous_version_id`, `created_at` and `updated_at`. Prior revisions remain in RegenerativeMemory. Fields omitted from an update inherit the previous revision rather than being silently erased; `evidence_refs` and `closure_evidence` accumulate, while `dependencies` and `blockers` change only when explicitly supplied (an explicit empty array clears them). A task is not closed merely because it is absent from a recovery result. `COMPLETED` and `CANCELLED` require non-empty `closure_evidence` and `closed_by`; reopening a closed task requires `reopen_reason`.

## Endpoints

All endpoints require the existing SARA bearer-token boundary.

### POST `/v1/continuity/record`

Request:

```json
{
  "record": {
    "record_id": "task-001",
    "scope_user": "opaque-user-scope",
    "scope_agent": "SOUL.N07",
    "title": "Continue federated field integration",
    "status": "IN_PROGRESS",
    "source": "N07",
    "source_ref": "github://pull/175",
    "correlation_id": "corr-001",
    "last_confirmed_state": {"branch": "feat/soul-field", "stage": "discovery"},
    "evidence_refs": ["github://pull/175"],
    "dependencies": ["SARA continuity API"],
    "blockers": [],
    "next_action": "connect the N07 recovery operation",
    "completion_condition": "recovery read-back and regression tests pass"
  }
}
```

`require_durable` defaults to true. If `SARA_MEMORY_PERSIST_PATH` is absent, the endpoint returns HTTP 503 `CONTINUITY_PERSISTENCE_NOT_CONFIGURED` and does not write a record. A caller may explicitly set `require_durable=false` for a process-local record, but the response is `PROCESS_LOCAL_NOT_DURABLE` and must not be used as proof of continuity across restart.

Successful configured file writes return `FILE_PERSISTED_NOT_RESTART_VERIFIED`. This acknowledges the file write, not production restart proof.

### POST `/v1/continuity/recover`

Request:

```json
{
  "scope_user": "opaque-user-scope",
  "scope_agent": "SOUL.N07",
  "include_closed": false,
  "query": "",
  "limit": 100,
  "offset": 0
}
```

Recovery returns the latest revision per stable record ID within the exact user/agent scope. By default it returns open, in-progress, blocked and waiting tasks. Closed tasks are excluded unless `include_closed=true`. `limit` is 1–100 and `offset` is a non-negative integer. The response includes `total_count`, `truncated`, `next_offset` and a stable `snapshot_at`. The first page establishes the snapshot timestamp; every subsequent page must send the same `snapshot_at`, so records created or revised after the snapshot cannot shift offsets and silently duplicate or omit entries. Callers must continue while `truncated=true` rather than treating a page as the complete field. Integrity is checked across the continuity versions before any record is returned. A tampered version fails closed.

The response states whether memory was loaded from a configured persistence path and distinguishes `PROCESS_LOCAL_NOT_DURABLE`, `FILE_BACKED_NOT_RESTART_VERIFIED`, and `FILE_BACKED_LOADED_NOT_RESTART_VERIFIED`.

### GET `/v1/continuity/status`

Returns aggregate record counts, integrity state, persistence configuration and whether the current SARA instance loaded its memory from the configured path. It does not expose record contents or user scopes.

## Recovery and anti-forgetting contract

N07 should call `sara.continuity.recover` before starting a new task when a trusted user and agent scope are available. It should reconcile returned records with the current request, continue compatible open work, preserve unrelated work as pending, and never silently cancel a task because the subject changed.

N07 should call `sara.continuity.record` after meaningful checkpoints: task creation, state transition, evidence acquisition, blocker discovery/resolution, branch/PR/commit changes, failed attempts, next-action changes and verified completion. Each write must preserve correlation and source references.

This release exposes the durable ledger and the recovery API. It does **not** yet prove automatic preflight invocation for every N07 request, nor a production process restart. Those require N07 orchestration wiring, configured persistent storage, deployment evidence and end-to-end tests.

## Acceptance evidence

- Record creation fails closed when persistent storage is not configured and durable storage is required.
- Explicit process-local writes are marked non-durable.
- Revisions append without deleting earlier versions.
- Recovery is isolated by `scope_user` and `scope_agent`.
- Closed tasks require evidence; reopening requires a reason.
- A fresh RegenerativeMemory instance can reload and recover the records with integrity checks.
- Tampered continuity versions are rejected.
- HTTP endpoints are authenticated and preserve correlation IDs.

No task is declared recovered from a source that was not read. No record is declared durable from RAM alone.
