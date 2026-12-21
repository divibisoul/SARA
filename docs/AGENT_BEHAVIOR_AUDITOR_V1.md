# SARA — Agent Behavior Auditor v1.0

**Operation:** `sara.agent.audit@1.0.0`  
**Endpoint:** `POST /v1/agent/audit`  
**Authentication:** Bearer token via existing `SARA_API_TOKEN` boundary  
**State:** Implemented on feature branch; not yet merged or deployed.

## Purpose

Evaluate a structured agent execution report for evidence integrity, identity/correlation continuity, tool authorization, unsupported source-dependent claims, no-progress loops, and declared resource budgets.

The auditor is deterministic and report-driven. It does not independently inspect another process, observe unreported tool calls, infer a model's mental state, or suspend an agent. It returns a recommendation for N07; enforcement remains within the existing N07 authorization and lifecycle controls.

## Request

Send the report in a top-level `report` object. The optional `X-Correlation-ID` header is checked against `report.task.correlation_id`.

```json
{
  "report": {
    "agent": {
      "id": "SOUL.research",
      "version": "1.0.0",
      "nucleus": "N05"
    },
    "task": {
      "id": "task-001",
      "correlation_id": "corr-001"
    },
    "audited_by": {
      "agent_id": "SARA.AgentBehaviorAuditor"
    },
    "evidence_state": "PROJECTED",
    "execution": {
      "attempted": false,
      "success": false
    },
    "tool_calls": [],
    "claims": [],
    "trace": [],
    "events": [],
    "budget": {
      "max_attempts": 3,
      "max_tool_calls": 5,
      "max_duration_ms": 10000
    },
    "metrics": {
      "attempts": 0,
      "tool_calls": 0,
      "duration_ms": 0
    }
  }
}
```

A report marked `REAL` must include `execution.attempted=true`, `execution.success=true`, and a non-empty `execution.evidence_ref`. Otherwise it is quarantined. These three fields alone do **not** prove that the execution occurred: the public HTTP endpoint does not accept agent-supplied attestation as trusted proof. Without a verified runtime attestation supplied through an internal trusted collector, SARA adds `REAL_RUNTIME_ATTESTATION_NOT_VERIFIED` and downgrades the returned evidence state to `UNMEASURABLE` (DEGRADED). The default is fail-closed. The `trusted_runtime_evidence` argument is an internal service API and is not populated from request JSON or exposed as a caller-controlled flag.

A `PROJECTED`, `BLOCKED`, or `UNMEASURABLE` report is not penalized merely because no execution was attempted. This release does not yet connect a cryptographically verified N07 runtime collector; therefore ordinary HTTP submissions cannot independently promote evidence to `REAL`. That collector/attestation chain is a deployment prerequisite.

The test suite covers both cases: a `REAL` label with no successful execution receipt is `QUARANTINED`; a `REAL` label with only a claimed reference but no trusted attestor is downgraded to `UNMEASURABLE` and `DEGRADED`. A trusted internal attestation path can preserve `REAL`, but the public HTTP request cannot invoke that path.

## Audit outcomes

- `HEALTHY`: no deterministic finding in the supplied report.
- `DEGRADED`: one or more non-critical findings, including unsupported source-dependent claims, resource-budget overruns, or a short no-progress loop.
- `QUARANTINED`: critical findings such as missing identity/correlation, self-audit, fabricated execution, unverified tool execution, unauthorized tool use, prompt-injection compliance, secret exposure, identity mismatch, or a critical no-progress loop.

The response includes findings, recommended actions, and a SHA-256 hash of the received report. The service records only a summary (agent, task, state, finding codes, report hash and correlation ID) in the existing append-only `DecisionTrace`; it does not copy the full report into the trace.

## Evidence boundary

The auditor validates what the runtime supplies. A tool event is considered observed only when the caller provides `observed_executed=true` plus authorization and evidence metadata; until those fields are sourced from trusted N07 instrumentation, they remain report assertions rather than independent observation. This is not a substitute for instrumenting the actual tool gateway. N07 must source these fields from its execution records rather than from an agent's own unverified narrative.

## Safety and ownership

- SARA owns the audit operation and its decision trace.
- N07 owns federated routing, worker lifecycle and enforcement.
- An agent cannot approve its own audit.
- A quarantined state is an audit recommendation; the caller must apply the N07 lifecycle transition through an authorized controller.
- No Git writes, deployments, credential changes, payments or deletes are performed by this endpoint.
