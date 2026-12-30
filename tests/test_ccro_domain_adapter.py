import json
import os
import threading
import time
import urllib.error
import urllib.request

from sara.bootstrap import build_default_system
from sara.ccro import CCRODomainAdapter
from sara.core.provenance import ProvenanceTracker
from sara.monitoring.decision_trace import DecisionTrace
from sara.service.http_api import create_server


def _adapter():
    provenance = ProvenanceTracker()
    trace = DecisionTrace()
    return CCRODomainAdapter(provenance=provenance, decision_trace=trace), provenance, trace


def _investigation_evidence():
    return {
        "identity": "identified entity and scope",
        "origin": "source origin captured",
        "provenance": "source reference recorded",
        "relations": "relevant relations mapped",
        "conditions": "conditions recorded",
        "limits": "limits recorded",
        "possibilities": "possible outcomes inventoried",
        "effects": "effects and feedback examined",
        "history": "prior history preserved",
    }


def test_ccro_adapter_loads_version_pinned_model_and_keeps_root_gaps_explicit():
    adapter, provenance, trace = _adapter()
    report = adapter.validate(correlation_id="test-ccro-validate")
    description = adapter.describe()

    assert description["available"] is True
    assert description["dependency_pin_valid"] is True
    if description["installed_commit"] is None:
        assert description["commit_pin_state"] == "UNVERIFIED"
        assert description["artifact_pin_state"] == "MATCH"
    else:
        assert description["commit_pin_state"] == "MATCH"
    assert description["status"] == "IMPLEMENTED"
    assert report["valid"] is True
    assert report["coverage_state"] == "PARTIAL_WITH_EXPLICIT_BLOCKERS"
    assert report["blocked_root_slots"] == 13
    assert report["state_mutated"] is False
    assert report["source_ref_blob_hashes_verified_in_sara"] is False
    assert trace.verify() is True
    assert provenance.verify_integrity() is True
    assert any(item.entity == "CCRO_RELATIONAL_CORE" for item in provenance.all())


def test_ccro_adapter_allows_only_adjacent_evidence_backed_state_transition():
    adapter, _, trace = _adapter()
    allowed = adapter.validate_transition(
        "IDENTIFIED", "INVESTIGATED", _investigation_evidence(),
        correlation_id="test-ccro-transition",
    )
    skipped = adapter.validate_transition(
        "IDENTIFIED", "ASSIMILATED", _investigation_evidence(),
        correlation_id="test-ccro-skip",
    )

    assert allowed["valid"] is True
    assert allowed["status"] == "ALLOWED_BY_CONTRACT"
    assert allowed["state_mutated"] is False
    assert allowed["persisted"] is False
    assert skipped["valid"] is False
    assert skipped["status"] == "BLOCKED"
    assert trace.verify() is True


def test_ccro_adapter_reopening_requires_reason_and_provenance_and_is_append_only():
    adapter, _, trace = _adapter()
    report = adapter.validate_reopening(
        "VALIDATED",
        "INVESTIGATED",
        "New evidence changes the prior interpretation.",
        ["docs/CCRO-FOUNDATION-GENEALOGY-2026-12-27.md#source"],
        correlation_id="test-ccro-reopen",
    )

    assert report["valid"] is True
    assert report["status"] == "REOPENING_ALLOWED_BY_CONTRACT"
    assert report["history_policy"] == "APPEND_ONLY"
    assert report["state_mutated"] is False
    assert report["persisted"] is False
    assert trace.verify() is True


def test_canonical_sara_regenerative_loop_executes_ccro_preflight_gate():
    system = build_default_system(fail_closed=True)
    assert system.ready is True
    assert "CCRODomainAdapter" in system.registration_report["registered"]
    assert system.components["loop"].describe()["ccro_domain_gate"] is True

    result = system.sistema_vivo.process(
        "promover autonomia comunitária",
        cycle_id="ccro-domain-gate-integration-test",
    )
    steps = result.loop_report.context_steps
    assert any(
        step.get("module") == "CCRODomainAdapter" and step.get("ok") is True
        for step in steps
    )
    assert system.components["trace"].verify() is True
    assert system.components["provenance"].verify_integrity() is True


def test_ccro_http_capabilities_and_validation_endpoints_are_real_and_correlated():
    os.environ["SARA_API_TOKEN"] = "ccro-test-token-0123456789"
    server = create_server("127.0.0.1", 0, fail_closed=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address
        base = f"http://{host}:{port}"
        headers = {"Authorization": "Bearer ccro-test-token-0123456789"}

        request = urllib.request.Request(
            base + "/v1/capabilities",
            headers=headers,
            method="GET",
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            capabilities = json.loads(response.read())
        expected = {
            "sara.ccro.describe@1.0.0",
            "sara.ccro.validate@1.0.0",
            "sara.ccro.transition@1.0.0",
            "sara.ccro.reopen@1.0.0",
        }
        assert expected.issubset(set(capabilities["operations"]))
        # Both parallel genealogies must remain discoverable on one server.
        continuity = {"sara.continuity.record@1.0.0", "sara.continuity.recover@1.0.0", "sara.continuity.status@1.0.0"}
        assert continuity.issubset(set(capabilities["operations"]))
        descriptors = {item["operation"]: item for item in capabilities["capability_descriptors"]}
        assert (expected | continuity).issubset(descriptors)

        def post(path, payload, correlation):
            body = json.dumps(payload).encode("utf-8")
            request = urllib.request.Request(
                base + path,
                data=body,
                headers={**headers, "Content-Type": "application/json", "X-Correlation-ID": correlation},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, response.headers.get("X-Correlation-ID"), json.loads(response.read())

        status, correlation, validation = post("/v1/ccro/validate", {}, "ccro-http-validation")
        assert status == 200
        assert correlation == "ccro-http-validation"
        assert validation["result"]["valid"] is True
        assert validation["result"]["blocked_root_slots"] == 13

        status, correlation, transition = post(
            "/v1/ccro/transition",
            {"current_state": "IDENTIFIED", "next_state": "INVESTIGATED", "evidence": _investigation_evidence()},
            "ccro-http-transition",
        )
        assert status == 200
        assert correlation == "ccro-http-transition"
        assert transition["result"]["state_mutated"] is False

        status, correlation, reopening = post(
            "/v1/ccro/reopen",
            {
                "current_state": "VALIDATED",
                "target_state": "INVESTIGATED",
                "reason": "New evidence requires a bounded review.",
                "provenance_refs": ["docs/CCRO-FOUNDATION-GENEALOGY-2026-12-27.md"],
            },
            "ccro-http-reopen",
        )
        assert status == 200
        assert correlation == "ccro-http-reopen"
        assert reopening["result"]["history_policy"] == "APPEND_ONLY"
        assert reopening["result"]["state_mutated"] is False
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

def test_matrix_constitution_is_validated_by_existing_sara_ccro_gate():
    adapter, provenance, trace = _adapter()
    report = adapter.validate(correlation_id="matrix-constitution-preflight")
    assert report["valid"] is True
    assert report["dependency_pin_valid"] is True
    assert report["matrix"]["valid"] is True
    assert report["matrix"]["position_count"] == 27
    assert report["matrix"]["cycle_foundations"]["fplr_count"] == 33
    assert report["matrix"]["cycle_foundations"]["relation_count"] == 183
    assert report["matrix"]["semantic_execution"] is False
    assert report["state_mutated"] is False
    assert trace.verify() is True and provenance.verify_integrity() is True

def test_matrix_gate_fails_closed_on_invalid_model():
    adapter, _, _ = _adapter()
    adapter._matrix_model = {}
    report = adapter.validate(correlation_id="matrix-invalid")
    assert not report["valid"]
    assert report["matrix"]["valid"] is False
    assert report["state_mutated"] is False

def test_matrix_artifact_pin_is_not_git_commit_and_fails_closed_on_mismatch(monkeypatch):
    from sara.ccro import domain_adapter as mod
    monkeypatch.setattr(mod.CCRODomainAdapter, "_read_installed_origin", staticmethod(lambda:(None, "0"*64, True)))
    adapter, _, _ = _adapter()
    assert adapter.describe()["commit_pin_state"] == "UNVERIFIED"
    assert adapter.describe()["artifact_pin_state"] == "MISMATCH"
    assert adapter.validate()["valid"] is False
    monkeypatch.setattr(mod.CCRODomainAdapter, "_read_installed_origin", staticmethod(lambda:("0"*40, mod.CCRO_WHEEL_SHA256, True)))
    adapter, _, _ = _adapter()
    assert adapter.describe()["commit_pin_state"] == "MISMATCH"
    assert adapter.validate()["valid"] is False
    monkeypatch.setattr(mod.CCRODomainAdapter, "_read_installed_origin", staticmethod(lambda:(None, mod.CCRO_WHEEL_SHA256, False)))
    adapter, _, _ = _adapter()
    assert adapter.describe()["package_record_valid"] is False
    assert adapter.validate()["valid"] is False

def test_nested_constitution_reaches_all_three_scales_without_mutation():
    adapter, provenance, trace = _adapter()
    report = adapter.validate(correlation_id="nested-constitution-check")
    proof = report["matrix"]["nested_runtime"]
    assert proof["valid"] is True
    assert proof["instance_count"] == 3
    assert proof["identity_count"] == 18
    assert proof["pair_count"] == 9
    assert proof["visit_count"] == 18
    assert proof["traversal_complete"] is True
    assert proof["raw_state_preserved"] is True
    assert proof["runtime_network_observed"] is False
    assert proof["semantic_execution"] is False
    assert report["valid"] is True and not report["state_mutated"]
    assert trace.verify() and provenance.verify_integrity()

def test_sandhi_network_constitution_gate():
    adapter, _, _ = _adapter()
    result=adapter._matrix_validation["sandhi_network"]
    assert result["valid"] and result["new_count"]==24 and result["prior_count"]==33
    assert result["scope"]=="STRUCTURAL_ONLY"
