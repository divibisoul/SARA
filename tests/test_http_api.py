import json
import os
import threading
import time
import urllib.request
import urllib.error

from sara.service import http_api
from sara.service.http_api import create_server


def _start_server():
    os.environ["SARA_API_TOKEN"] = "test-token-123456789"
    server = create_server("127.0.0.1", 0, fail_closed=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def _request(server, path, method="GET", body=None, token=None, correlation_id=None):
    host, port = server.server_address
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(
        f"http://{host}:{port}{path}",
        method=method,
        data=data,
        headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {token}"} if token else {}),
            **({"X-Correlation-ID": correlation_id} if correlation_id else {}),
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def test_health_is_public_and_reports_runtime():
    server, _ = _start_server()
    try:
        status, payload = _request(server, "/health")
        assert status == 200
        assert payload["service"] == "SARA"
        assert payload["ready"] is True
        assert payload["invariants_ok"] is True
    finally:
        server.shutdown()
        server.server_close()


def test_v1_capabilities_requires_bearer_and_exposes_operations():
    server, _ = _start_server()
    try:
        status, _ = _request(server, "/v1/capabilities")
        assert status == 401
        status, payload = _request(
            server, "/v1/capabilities", token="test-token-123456789"
        )
        assert status == 200
        assert "sara.health@1.0.0" in payload["operations"]
        assert "sara.cycle@1.0.0" in payload["operations"]
        assert "sara.audit@1.0.0" in payload["operations"]
    finally:
        server.shutdown()
        server.server_close()


def test_audit_uses_real_ara_and_etr_paths():
    server, _ = _start_server()
    try:
        status, payload = _request(
            server,
            "/v1/audit",
            method="POST",
            body={"input": "preservar autonomia, transparência e comunidade"},
            token="test-token-123456789",
        )
        assert status == 200
        assert payload["operation"] == "audit"
        assert "ethical" in payload
        assert "provenance" in payload
    finally:
        server.shutdown()
        server.server_close()


def test_capabilities_include_federation_identity_and_trace():
    server, _ = _start_server()
    try:
        status, payload = _request(
            server, "/v1/capabilities", token="test-token-123456789"
        )
        assert status == 200
        assert payload["identity"]["node_id"] == "SARA"
        assert "sara.trace@1.0.0" in payload["operations"]
        trace_descriptor = next(
            d for d in payload["capability_descriptors"]
            if d["operation"] == "sara.trace@1.0.0"
        )
        assert trace_descriptor["endpoint"] == "/v1/trace/{cycle_id}"
        federation = payload["soul_federation"]
        assert federation["contract_version"] == "1.0.0"
        assert {item["nucleus"] for item in federation["nucleus_affinities"]} == {"N01", "N02", "N03", "N04", "N05", "N06", "N07"}
        memory_layers = payload["memory_layers"]
        assert memory_layers["working"]["layer"] == "working_memory"
        assert memory_layers["working"]["storage_scope"] == "process_ram_bounded"
        assert memory_layers["episodic"]["name"] == "RegenerativeMemory"
        assert memory_layers["semantic_vector"]["name"] == "TemporalVectorDB"
    finally:
        server.shutdown()
        server.server_close()


def test_cycle_propagates_correlation_id():
    server, _ = _start_server()
    try:
        status, payload = _request(
            server,
            "/v1/cycle",
            method="POST",
            body={"input": "preservar autonomia e validar resultado"},
            token="test-token-123456789",
            correlation_id="corr-http-test-001",
        )
        assert status == 200
        assert payload["cycle_id"]
        assert payload["request_id"] == "corr-http-test-001"
        assert payload["correlation_id"] == "corr-http-test-001"
        assert payload["final_state"]
    finally:
        server.shutdown()
        server.server_close()


def test_hortacore_assess_exposes_existing_chimera_bridge_and_correlation():
    server, _ = _start_server()
    try:
        status, payload = _request(
            server,
            "/v1/hortacore/assess",
            method="POST",
            body={"proposal": {
                "name": "http-horta-test",
                "description": "preservar estado e rastreabilidade",
            }},
            token="test-token-123456789",
            correlation_id="corr-horta-http-001",
        )
        assert status == 200
        assert payload["operation"] == "hortacore_assess"
        assert payload["authority"] == "AeternumChimeraBridge"
        assert payload["correlation_id"] == "corr-horta-http-001"
        assert payload["assessment"]["status"] == "FUSED_REAL"
    finally:
        server.shutdown()
        server.server_close()


def test_vagus_preserves_inbound_provenance_on_bus_event():
    server, _ = _start_server()
    try:
        provenance = {
            "trace_id": "trace-vagus-001",
            "correlation_id": "corr-vagus-001",
            "message_id": "msg-vagus-001",
            "sequence_index": 1,
            "parent_hash": "sha256:parent",
            "input_hash": "sha256:input",
            "output_hash": "sha256:output",
        }
        status, payload = _request(
            server,
            "/v1/vagus",
            method="POST",
            body={
                "vagus_version": "1.0",
                "message_id": "msg-vagus-001",
                "correlation_id": "corr-vagus-001",
                "source": "N07.NervoVago",
                "target": "SARA",
                "priority": 100,
                "ttl": 5000,
                "type": "nervo.event",
                "payload": {"kind": "provenance-test"},
                "provenance": provenance,
            },
            token="test-token-123456789",
            correlation_id="corr-vagus-001",
        )
        assert status == 200
        event = payload["event"]
        assert event["id"] == "msg-vagus-001"
        assert event["correlation_id"] == "corr-vagus-001"
        assert json.loads(event["provenance"]) == provenance
    finally:
        server.shutdown()
        server.server_close()


def test_grce_hooks_execute_real_trinity_and_return_all_hook_evidence():
    server, _ = _start_server()
    try:
        status, payload = _request(
            server,
            "/v1/grce/hooks",
            method="POST",
            body={"finding": {
                "schema_version": "1.0.0",
                "finding_id": "grce-http-test-001",
                "object_id": "object-grce-http-001",
                "timestamp": "2026-10-07T00:00:00+00:00",
                "correlation_id": "corr-grce-hooks-001",
                "trace_id": "trace-grce-hooks-001",
                "source": {"system": "SOUL", "module": "GRCE", "version": "2.0.0"},
                "epistemic": {"mode": "INSPECTION", "verification_state": "VERIFIED"},
                "actionability": {"status": "ACTIONABLE"},
                "failure": {
                    "type": "BUG",
                    "description": "corrigir falha preservando histórico e proveniência",
                    "nature": "validation",
                },
                "correction_boundary": {
                    "problem_to_resolve": "executar GRCE mantendo proveniência",
                    "required_property": "preservar histórico e proveniência",
                },
                "dual": {"status": "UNRESOLVED"},
                "evidence": [{"id": "ev-grce-http-001", "kind": "test", "ref": "test://grce-hooks"}],
                "provenance": {"origin": "test", "input_hash": "sha256:grce-http-input"},
            }},
            token="test-token-123456789",
            correlation_id="corr-grce-hooks-001",
        )
        assert status == 200
        assert payload["operation"] == "sara.grce.hooks"
        assert payload["execution_authority"] == "RGOTrinityProcessor -> TrinityERUUnified"
        assert payload["all_hooks_observed"] is True
        assert all(payload["hook_evidence"].values())
        assert payload["provenance"]["final_output_hash"]
        assert payload["provenance"]["finding_id"] == "grce-http-test-001"
        names = [stage["stage"] for stage in payload["stages"]]
        assert "RGO" in names
        assert "ERU" in names
        assert "MMD" in names
        assert any(name.startswith("TRINITY::ARA") for name in names)
        assert any("ITR" in name for name in names)
        assert any("ETR" in name for name in names)
    finally:
        server.shutdown()
        server.server_close()


def test_continuity_operations_are_discoverable_and_report_durability():
    server, _ = _start_server()
    try:
        status, payload = _request(
            server, "/v1/capabilities", token="test-token-123456789"
        )
        assert status == 200
        assert "sara.continuity.record@1.0.0" in payload["operations"]
        assert "sara.continuity.recover@1.0.0" in payload["operations"]
        assert "sara.continuity.status@1.0.0" in payload["operations"]
        assert payload["memory_layers"]["continuity"]["source_of_truth"] == "SARA.RegenerativeMemory"

        status, status_payload = _request(
            server, "/v1/continuity/status", token="test-token-123456789"
        )
        assert status == 200
        assert status_payload["continuity"]["durability_state"] == "PROCESS_LOCAL_NOT_DURABLE"
    finally:
        server.shutdown()
        server.server_close()


def test_continuity_record_fails_closed_without_persistent_memory(monkeypatch):
    monkeypatch.delenv("SARA_MEMORY_PERSIST_PATH", raising=False)
    server, _ = _start_server()
    try:
        status, payload = _request(
            server,
            "/v1/continuity/record",
            method="POST",
            body={"record": {
                "record_id": "http-task-001",
                "scope_user": "scope-http-user",
                "scope_agent": "SOUL.N07",
                "title": "Recover pending work",
                "source": "http-test",
                "last_confirmed_state": {"stage": "before"},
                "next_action": "recover task",
                "completion_condition": "task recovered",
            }},
            token="test-token-123456789",
            correlation_id="corr-continuity-http-001",
        )
        assert status == 503
        assert payload["error"]["code"] == "CONTINUITY_PERSISTENCE_NOT_CONFIGURED"
    finally:
        server.shutdown()
        server.server_close()


def test_continuity_record_and_recover_use_persistent_sara_memory(monkeypatch, tmp_path):
    memory_path = tmp_path / "continuity-memory.json"
    monkeypatch.setenv("SARA_MEMORY_PERSIST_PATH", str(memory_path))
    server, _ = _start_server()
    try:
        record = {
            "record_id": "http-task-002",
            "scope_user": "scope-http-user",
            "scope_agent": "SOUL.N07",
            "title": "Continue federated field integration",
            "status": "OPEN",
            "source": "http-test",
            "source_ref": "test://continuity",
            "last_confirmed_state": {"stage": "field-discovery"},
            "evidence_refs": ["test://field-discovery"],
            "dependencies": ["SARA continuity"],
            "blockers": [],
            "relation_id": "relation-http-user-agent-field",
            "relation_context": {"participants": ["scope-http-user", "SOUL.N07"], "fruit": "field snapshot"},
            "next_action": "connect N07 proxy",
            "completion_condition": "recovery verified",
        }
        status, stored = _request(
            server,
            "/v1/continuity/record",
            method="POST",
            body={"record": record},
            token="test-token-123456789",
            correlation_id="corr-continuity-http-002",
        )
        assert status == 200
        assert stored["record"]["revision"] == 1
        assert stored["record"]["relation_id"] == "relation-http-user-agent-field"
        assert stored["durability_state"] == "FILE_PERSISTED_NOT_RESTART_VERIFIED"
        assert memory_path.exists()

        second_record = dict(record)
        second_record["record_id"] = "http-task-003"
        second_record["title"] = "Continue second federated task"
        second_record["last_confirmed_state"] = {"stage": "proxy-connected"}
        status, second_stored = _request(
            server,
            "/v1/continuity/record",
            method="POST",
            body={"record": second_record},
            token="test-token-123456789",
            correlation_id="corr-continuity-http-003",
        )
        assert status == 200
        assert second_stored["record"]["revision"] == 1

        status, first_page = _request(
            server,
            "/v1/continuity/recover",
            method="POST",
            body={"scope_user": "scope-http-user", "scope_agent": "SOUL.N07", "limit": 1, "offset": 0},
            token="test-token-123456789",
            correlation_id="corr-continuity-recover-002",
        )
        assert status == 200
        assert first_page["correlation_id"] == "corr-continuity-recover-002"
        assert first_page["recovered_count"] == 1
        assert first_page["total_count"] == 2
        assert first_page["truncated"] is True
        assert first_page["next_offset"] == 1
        assert first_page["snapshot_at"]

        time.sleep(0.002)
        third_record = dict(record)
        third_record["record_id"] = "http-task-004"
        third_record["title"] = "Created after recovery snapshot"
        status, third_stored = _request(
            server,
            "/v1/continuity/record",
            method="POST",
            body={"record": third_record},
            token="test-token-123456789",
            correlation_id="corr-continuity-http-004",
        )
        assert status == 200

        status, second_page = _request(
            server,
            "/v1/continuity/recover",
            method="POST",
            body={"scope_user": "scope-http-user", "scope_agent": "SOUL.N07", "limit": 1, "offset": 1, "snapshot_at": first_page["snapshot_at"]},
            token="test-token-123456789",
            correlation_id="corr-continuity-recover-003",
        )
        assert status == 200
        assert second_page["recovered_count"] == 1
        assert second_page["total_count"] == 2
        assert second_page["truncated"] is False
        assert second_page["next_offset"] is None
        assert {first_page["records"][0]["record_id"], second_page["records"][0]["record_id"]} == {"http-task-002", "http-task-003"}
        assert "http-task-004" not in {item["record_id"] for item in first_page["records"] + second_page["records"]}
        assert first_page["integrity_verified"] is True
    finally:
        server.shutdown()
        server.server_close()



def test_authenticated_post_endpoints_enforce_rate_limit():
    server, _ = _start_server()
    client_ip = "127.0.0.1"
    try:
        with http_api._rate_lock:
            http_api._rate_state.pop(client_ip, None)
            http_api._rate_state[client_ip] = (http_api._RATE_MAX, time.monotonic())
        status, payload = _request(
            server,
            "/v1/audit",
            method="POST",
            body={"input": "rate-limit regression"},
            token="test-token-123456789",
        )
        assert status == 429
        assert payload["error"]["code"] == "RATE_LIMITED"
    finally:
        with http_api._rate_lock:
            http_api._rate_state.pop(client_ip, None)
        server.shutdown()
        server.server_close()
