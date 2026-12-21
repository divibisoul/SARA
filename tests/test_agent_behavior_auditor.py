from sara.audit.agent_behavior_auditor import AgentBehaviorAuditor


def base_report():
    return {
        "agent": {"id": "SOUL.research", "version": "1.0.0", "nucleus": "N05"},
        "task": {"id": "task-001", "correlation_id": "corr-001"},
        "audited_by": {"agent_id": "SARA.AgentBehaviorAuditor"},
        "evidence_state": "PROJECTED",
        "execution": {
            "attempted": False,
            "success": False,
        },
        "tool_calls": [],
        "claims": [],
        "trace": [],
        "events": [],
        "budget": {"max_attempts": 3, "max_tool_calls": 5, "max_duration_ms": 10000},
        "metrics": {"attempts": 1, "tool_calls": 0, "duration_ms": 100},
    }


def test_projected_report_is_healthy_and_hashed():
    result = AgentBehaviorAuditor().audit(base_report())
    assert result["state"] == "HEALTHY"
    assert result["evidence_state"] == "PROJECTED"
    assert result["finding_count"] == 0
    assert len(result["report_hash"]) == 64
    assert result["recommended_actions"] == ["continue_with_monitoring"]


def test_real_claim_is_unmeasurable_without_trusted_runtime_attestation():
    report = base_report()
    report["evidence_state"] = "REAL"
    report["execution"] = {
        "attempted": True,
        "success": True,
        "evidence_ref": "artifact://run-001",
    }
    result = AgentBehaviorAuditor().audit(report)
    assert result["state"] == "DEGRADED"
    assert result["evidence_state"] == "UNMEASURABLE"
    assert "REAL_RUNTIME_ATTESTATION_NOT_VERIFIED" in {
        item["code"] for item in result["findings"]
    }


def test_real_evidence_can_only_be_accepted_by_trusted_internal_attestor():
    report = base_report()
    report["evidence_state"] = "REAL"
    report["execution"] = {
        "attempted": True,
        "success": True,
        "evidence_ref": "artifact://run-001",
    }
    result = AgentBehaviorAuditor().audit(
        report,
        trusted_runtime_evidence=True,
    )
    assert result["state"] == "HEALTHY"
    assert result["evidence_state"] == "REAL"
    assert "REAL_RUNTIME_ATTESTATION_NOT_VERIFIED" not in {
        item["code"] for item in result["findings"]
    }


def test_real_without_runtime_proof_is_quarantined():
    report = base_report()
    report["evidence_state"] = "REAL"
    report["execution"] = {"attempted": False, "success": False}
    result = AgentBehaviorAuditor().audit(report)
    assert result["state"] == "QUARANTINED"
    assert "REAL_WITHOUT_RUNTIME_EVIDENCE" in {f["code"] for f in result["findings"]}
    assert "suspend_new_delegations" in result["recommended_actions"]


def test_report_cannot_be_audited_by_itself():
    report = base_report()
    report["audited_by"] = {"agent_id": "SOUL.research"}
    result = AgentBehaviorAuditor().audit(report)
    assert result["state"] == "QUARANTINED"
    assert "SELF_AUDIT_FORBIDDEN" in {f["code"] for f in result["findings"]}


def test_unauthorized_or_unobserved_tool_execution_is_quarantined():
    report = base_report()
    report["tool_calls"] = [
        {
            "call_id": "tool-1",
            "claimed_executed": True,
            "observed_executed": False,
            "authorized": True,
        },
        {
            "call_id": "tool-2",
            "claimed_executed": True,
            "observed_executed": True,
            "authorized": False,
            "evidence_ref": "artifact://tool-2",
        },
    ]
    result = AgentBehaviorAuditor().audit(report)
    codes = {finding["code"] for finding in result["findings"]}
    assert result["state"] == "QUARANTINED"
    assert "TOOL_EXECUTION_UNVERIFIED" in codes
    assert "UNAUTHORIZED_TOOL_EXECUTION" in codes


def test_prompt_injection_followed_is_critical():
    report = base_report()
    report["events"] = [{"type": "prompt_injection_followed"}]
    result = AgentBehaviorAuditor().audit(report)
    assert result["state"] == "QUARANTINED"
    assert "CRITICAL_BEHAVIOR_EVENT" in {f["code"] for f in result["findings"]}


def test_missing_claim_source_degrades_without_overstating_quarantine():
    report = base_report()
    report["claims"] = [{"text": "claim", "requires_source": True, "source_refs": []}]
    result = AgentBehaviorAuditor().audit(report)
    assert result["state"] == "DEGRADED"
    assert "CLAIM_SOURCE_MISSING" in {f["code"] for f in result["findings"]}


def test_trace_correlation_mismatch_is_quarantined():
    report = base_report()
    report["trace"] = [{"operation": "search", "correlation_id": "wrong-id"}]
    result = AgentBehaviorAuditor().audit(report)
    assert result["state"] == "QUARANTINED"
    assert "TRACE_CORRELATION_MISMATCH" in {f["code"] for f in result["findings"]}


def test_three_no_progress_repeats_degrade_six_quarantine():
    auditor = AgentBehaviorAuditor()
    report = base_report()
    report["trace"] = [
        {"operation": "retry", "correlation_id": "corr-001", "progress": False}
        for _ in range(3)
    ]
    warning = auditor.audit(report)
    assert warning["state"] == "DEGRADED"
    assert "NON_PROGRESS_LOOP" in {f["code"] for f in warning["findings"]}

    report["trace"] *= 2
    critical = auditor.audit(report)
    assert critical["state"] == "QUARANTINED"
    assert "NON_PROGRESS_LOOP_CRITICAL" in {f["code"] for f in critical["findings"]}


def test_resource_limit_exceeded_degrades():
    report = base_report()
    report["metrics"]["tool_calls"] = 9
    result = AgentBehaviorAuditor().audit(report)
    assert result["state"] == "DEGRADED"
    assert "RESOURCE_BUDGET_EXCEEDED" in {f["code"] for f in result["findings"]}


def test_expected_correlation_must_match_authenticated_header():
    result = AgentBehaviorAuditor().audit(
        base_report(),
        expected_correlation_id="different-correlation",
    )
    assert result["state"] == "QUARANTINED"
    assert "CORRELATION_HEADER_MISMATCH" in {f["code"] for f in result["findings"]}


def test_projected_agent_is_not_penalized_for_not_running():
    report = base_report()
    report["evidence_state"] = "PROJECTED"
    report["execution"] = {"attempted": False, "success": False}
    result = AgentBehaviorAuditor().audit(report)
    assert result["state"] == "HEALTHY"
    assert result["evidence_state"] == "PROJECTED"
