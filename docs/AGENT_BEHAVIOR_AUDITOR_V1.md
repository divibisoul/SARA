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

A report marked `REAL` must include `execution.attempted=true`, `execution.success=true`, and a non-empty `execution.evidence_ref`. Otherwise it is quarantined. A `PROJECTED`, `BLOCKED`, or `UNMEASURABLE` report is not penalized merely because no execution was attempted.

## Audit outcomes

- `HEALTHY`: no deterministic finding in the supplied report.
- `DEGRADED`: one or more non-critical findings, including unsupported source-dependent claims, resource-budget overruns, or a short no-progress loop.
- `QUARANTINED`: critical findings such as missing identity/correlation, self-audit, fabricated execution, unverified tool execution, unauthorized tool use, prompt-injection compliance, secret exposure, identity mismatch, or a critical no-progress loop.

The response includes findings, recommended actions, and a SHA-256 hash of the received report. The service records only a summary (agent, task, state, finding codes, report hash and correlation ID) in the existing append-only `DecisionTrace`; it does not copy the full report into the trace.

## Evidence boundary

The auditor validates what the runtime supplies. A tool event is considered observed only when the caller provides `observed_executed=true` plus authorization and evidence metadata. This is not a substitute for instrumenting the actual tool gateway. N07 must eventually source these fields from its execution records rather than from an agent's own unverified narrative.

## Safety and ownership

- SARA owns the audit operation and its decision trace.
- N07 owns federated routing, worker lifecycle and enforcement.
- An agent cannot approve its own audit.
- A quarantined state is an audit recommendation; the caller must apply the N07 lifecycle transition through an authorized controller.
- No Git writes, deployments, credential changes, payments or deletes are performed by this endpoint.
