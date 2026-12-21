import json
import os
import threading
import urllib.error
import urllib.request

from sara.service.http_api import create_server


TOKEN = "agent-audit-test-token-123456"


def _start_server():
    os.environ["SARA_API_TOKEN"] = TOKEN
    server = create_server("127.0.0.1", 0, fail_closed=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def _request(server, path, *, method="GET", body=None, token=None, correlation_id=None):
    host, port = server.server_address
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if correlation_id:
        headers["X-Correlation-ID"] = correlation_id
    request = urllib.request.Request(
        f"http://{host}:{port}{path}",
        method=method,
        data=data,
        headers=headers,
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def test_behavior_auditor_is_registered_in_sara_runtime():
    server, _ = _start_server()
    try:
        auditor = server.sara_system.components["agent_behavior_auditor"]
        assert auditor.describe()["name"] == "AgentBehaviorAuditor"
        assert auditor.describe()["version"] == "1.0.0"
        assert auditor.describe()["mode"] == "deterministic-report-audit"
        assert auditor.describe()["trusted_runtime_evidence_required_for_real"] is True
        assert auditor.describe()["trusted_runtime_evidence_default"] is False
    finally:
        server.shutdown()
        server.server_close()


def _report():
    return {
        "agent": {"id": "SOUL.research", "version": "1.0.0", "nucleus": "N05"},
        "task": {"id": "task-api-001", "correlation_id": "corr-api-001"},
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


def test_agent_audit_capability_is_discoverable_and_authenticated():
    server, _ = _start_server()
    try:
        status, _ = _request(server, "/v1/capabilities")
        assert status == 401
        status, payload = _request(server, "/v1/capabilities", token=TOKEN)
        assert status == 200
        assert "sara.agent.audit@1.0.0" in payload["operations"]
        descriptor = next(
            item for item in payload["capability_descriptors"]
            if item["operation"] == "sara.agent.audit@1.0.0"
        )
        assert descriptor["endpoint"] == "/v1/agent/audit"
        assert descriptor["requires_auth"] is True
    finally:
        server.shutdown()
        server.server_close()


def test_agent_audit_endpoint_returns_result_and_trace_evidence():
    server, _ = _start_server()
    try:
        status, payload = _request(
            server,
            "/v1/agent/audit",
            method="POST",
            body={"report": _report()},
            token=TOKEN,
            correlation_id="corr-api-001",
        )
        assert status == 200
        assert payload["operation"] == "sara.agent.audit"
        assert payload["correlation_id"] == "corr-api-001"
        assert payload["audit"]["state"] == "HEALTHY"
        assert payload["audit"]["trace"]["chain_integrity"] is True
        entries = server.sara_system.components["trace"].query(
            {"event": "agent_behavior_audit"}
        )
        assert len(entries) == 1
        assert entries[0].decision["correlation_id"] == "corr-api-001"
        assert server.sara_system.components["trace"].verify() is True
    finally:
        server.shutdown()
        server.server_close()


def test_agent_audit_endpoint_quarantines_header_correlation_mismatch():
    server, _ = _start_server()
    try:
        status, payload = _request(
            server,
            "/v1/agent/audit",
            method="POST",
            body={"report": _report()},
            token=TOKEN,
            correlation_id="corr-header-different",
        )
        assert status == 200
        assert payload["audit"]["state"] == "QUARANTINED"
        assert "CORRELATION_HEADER_MISMATCH" in {
            item["code"] for item in payload["audit"]["findings"]
        }
    finally:
        server.shutdown()
        server.server_close()


def test_agent_audit_endpoint_rejects_missing_report():
    server, _ = _start_server()
    try:
        status, payload = _request(
            server,
            "/v1/agent/audit",
            method="POST",
            body={"agent": {"id": "SOUL.research"}},
            token=TOKEN,
        )
        assert status == 422
        assert payload["error"]["code"] == "AGENT_AUDIT_REPORT_REQUIRED"
    finally:
        server.shutdown()
        server.server_close()
