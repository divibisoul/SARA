"""SARA HTTP service v1 — boundary real sobre o runtime modular.

Sem mock/stub: todos os endpoints chamam o runtime real ou retornam erro explícito
quando a capacidade requerida está bloqueada por infraestrutura externa.
"""
from __future__ import annotations

import json
import os
import hmac
import hashlib
import uuid
import time
import threading

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, cast
from urllib.parse import urlparse

from sara.bootstrap import SaraSystem, build_default_system
from sara.contracts.federation import FederationIdentity, CapabilityDescriptor
from sara.meta.soul_federation import federation_manifest, SARA_OPERATIONS
from sara.meta.n02_external_capability import N02ExternalCapabilityAdapter
from sara.meta.sara_outbound_mesh import SaraOutboundMesh, MeshTaskError
from sara.infra.n01_circulation import N01CirculationReceiver, OriginCirculationV3, CirculationError, EVENT as N01_EVENT, CONTROL as N01_CONTROL
from sara.rgo.contracts import RGOValidationError
from sara.memory.continuity_ledger import ContinuityLedgerError

_RATE_WINDOW_S = 60
_RATE_MAX = 60
_rate_state: dict[str, tuple[int, float]] = {}
_rate_lock = threading.Lock()


class SaraAPIError(Exception):
    def __init__(self, status: int, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.details = status, code, message, details or {}


class SaraHTTPHandler(BaseHTTPRequestHandler):
    server_version = "SARA/3.1.0"

    def _runtime(self) -> SaraSystem:
        return cast(SaraHTTPServer, self.server).sara_system

    def _html(self, status: int, payload: str) -> None:
        raw = payload.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _json(self, status: int, payload: dict, *, v3_attestation=None) -> None:
        raw = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        correlation = self.headers.get("X-Correlation-ID", "").strip()
        if correlation:
            self.send_header("X-Correlation-ID", correlation)
        receipt_key = getattr(self,"_n01_receipt_key",None)
        if receipt_key:
            prefix = ("receipt:"+hashlib.sha256(self._raw_request_body).hexdigest()+":").encode()
            self.send_header("X-N01-Circulation-Receipt-Hmac",hmac.new(receipt_key.encode(),prefix+raw,hashlib.sha256).hexdigest())
        if v3_attestation is not None and status==200:
            try:
                from sara.infra.horta_sandhi_attestation import make_headers
                key,body=v3_attestation
                for name,value in make_headers(key,body,self._raw_request_body,raw,payload).items():
                    self.send_header(name,value)
            except Exception:
                pass  # The already committed owner result is never replayed or invalidated.
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _error(self, exc: SaraAPIError) -> None:
        self._json(exc.status, {"error": {"code": exc.code, "message": exc.message, "details": exc.details}})

    def _rate_limit(self) -> None:
        now = time.monotonic()
        key = self.client_address[0] if self.client_address else 'unknown'
        with _rate_lock:
            count, started = _rate_state.get(key, (0, now))
            if now - started >= _RATE_WINDOW_S:
                count, started = 0, now
            count += 1
            _rate_state[key] = (count, started)
        if count > _RATE_MAX:
            raise SaraAPIError(429, 'RATE_LIMITED', 'Limite temporário de requisições excedido.', {'window_seconds': _RATE_WINDOW_S, 'max_requests': _RATE_MAX})

    def _authorized(self, path: str) -> None:
        if path == "/health":
            return
        expected = os.getenv("SARA_API_TOKEN")
        if not expected:
            raise SaraAPIError(503, "AUTH_NOT_CONFIGURED", "SARA_API_TOKEN não configurado; API protegida por fail-closed.")
        supplied = self.headers.get("Authorization", "")
        if not hmac.compare_digest(supplied, f"Bearer {expected}"):
            raise SaraAPIError(401, "UNAUTHORIZED", "Bearer token inválido ou ausente.")

    def _body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 0 or length > (1 << 20):
                raise ValueError("request body exceeds 1 MiB")
            self._n01_receipt_key = None
            self._raw_request_body = self.rfile.read(length) or b"{}"
            data = json.loads(self._raw_request_body)
            if not isinstance(data, dict):
                raise ValueError("JSON deve ser objeto")
            return data
        except Exception as exc:
            raise SaraAPIError(400, "INVALID_JSON", str(exc)) from exc

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        try:
            self._authorized(path)
            self._rate_limit()
            system = self._runtime()
            if path == "/health":
                self._json(200, {
                    "service": "SARA",
                    "status": "ok" if system.ready else "not_ready",
                    "ready": system.ready,
                    "version": "3.1.0",
                    "protocol": "sara-http/1",
                    "invariants_ok": bool(system.invariant_report.get("ok")),
                    "trace_integrity": system.components["trace"].verify(),
                    "provenance_integrity": system.components["provenance"].verify_integrity(),
                    "rollback_chain_integrity": system.components["rollback"].verify_chain(),
                    "module_count": system.registry.snapshot()["count"],
                    "pending_infrastructure": system.registry.by_status().get("PENDING_INFRASTRUCTURE", []),
                })
                return
            if path == "/v1/capabilities":
                modules = system.registry.snapshot()["modules"]
                operation_specs = {
                    "sara.health@1.0.0": ("/health", ("monitoring",)),
                    "sara.cycle@1.0.0": (
                        "/v1/cycle",
                        tuple(p.value for p in system.components["loop"].CYCLE_PHASES),
                    ),
                    "sara.audit@1.0.0": (
                        "/v1/audit",
                        ("audit", "ethics", "validation"),
                    ),
                    "sara.regenerate@1.0.0": (
                        "/v1/regenerate",
                        ("audit", "regeneration", "ethics", "validation"),
                    ),
                    "sara.state@1.0.0": (
                        "/v1/state",
                        (),
                    ),
                    "sara.trace@1.0.0": (
                        "/v1/trace/{cycle_id}",
                        ("persistence", "monitoring"),
                    ),
                    "sara.continuity.record@1.0.0": ("/v1/continuity/record", ("persistence",)),
                    "sara.continuity.recover@1.0.0": ("/v1/continuity/recover", ("persistence", "monitoring")),
                    "sara.continuity.status@1.0.0": ("/v1/continuity/status", ("persistence", "monitoring")),
                    "sara.ccro.describe@1.0.0": ("/v1/ccro/state", ("governance", "persistence", "monitoring")),
                    "sara.ccro.validate@1.0.0": ("/v1/ccro/validate", ("audit", "validation", "governance", "persistence")),
                    "sara.ccro.transition@1.0.0": ("/v1/ccro/transition", ("audit", "validation", "governance", "persistence")),
                    "sara.ccro.reopen@1.0.0": ("/v1/ccro/reopen", ("audit", "validation", "governance", "persistence")),
                    "rgo.ingest@1.0.0": ("/v1/rgo/ingest", ("governance", "persistence", "monitoring")),
                    "rgo.state@1.0.0": ("/v1/rgo/state", ("monitoring", "persistence")),
                    "rgo.trinity.process@1.0.0": ("/v1/rgo/trinity", ("ingestion", "audit", "strategy", "ethics", "regeneration", "execution", "persistence", "monitoring")),
                    "sara.external.capability@1.0.0": ("/v1/external/capability", ("audit", "strategy", "execution", "validation", "monitoring")),
                    "sara.grce.hooks@1.0.0": ("/v1/grce/hooks", ("ingestion", "audit", "strategy", "ethics", "regeneration", "execution", "persistence", "monitoring")),
                }
                descriptors = [
                    CapabilityDescriptor(
                        name=op.split("@", 1)[0],
                        version=op.split("@", 1)[1],
                        operation=op,
                        endpoint=spec[0],
                        phases=spec[1],
                        status=(
                            system.components["ccro_domain"].describe().get("status", "PENDING_INFRASTRUCTURE")
                            if op.startswith("sara.ccro.") else "IMPLEMENTED"
                        ),
                        requires_auth=bool(SARA_OPERATIONS.get(op.split("@", 1)[0], {}).get("requires_auth", True)),
                    ).as_dict()
                    for op, spec in operation_specs.items()
                ]
                identity = FederationIdentity(node_id="SARA", node_name="SARA")
                self._json(200, {
                    "service": "SARA",
                    "protocol": "sara-http/1",
                    "contract_version": identity.protocol_version,
                    "identity": identity.as_dict(),
                    "ready": system.ready,
                    "operations": [
                        "sara.health@1.0.0",
                        "sara.cycle@1.0.0",
                        "sara.hortacore.assess@1.0.0",
                        "sara.audit@1.0.0",
                        "sara.regenerate@1.0.0",
                        "sara.state@1.0.0",
                        "sara.trace@1.0.0",
                        "sara.continuity.record@1.0.0",
                        "sara.continuity.recover@1.0.0",
                        "sara.continuity.status@1.0.0",
                        "sara.ccro.describe@1.0.0",
                        "sara.ccro.validate@1.0.0",
                        "sara.ccro.transition@1.0.0",
                        "sara.ccro.reopen@1.0.0",
                        "rgo.ingest@1.0.0",
                        "rgo.state@1.0.0",
                        "rgo.trinity.process@1.0.0",
                        "sara.external.capability@1.0.0",
                        "sara.grce.hooks@1.0.0",
                    ],
                    "phases": [p.value for p in system.components["loop"].CYCLE_PHASES],
                    "modules": modules,
                    "capability_descriptors": descriptors,
                    "activation": system.registration_report.get("pending", []),
                    "memory_layers": {
                        "working": system.components["working_memory"].describe(),
                        "episodic": system.components["memory"].describe(),
                        "semantic_vector": system.components["temporal"].describe(),
                        "continuity": system.components["continuity"].describe(),
                    },
                    "provenance_integrity": system.components["provenance"].verify_integrity() if "provenance" in system.components else None,
                    "rollback_chain_integrity": system.components["rollback"].verify_chain(),
                    "invariants": system.invariant_report,
                    "soul_federation": federation_manifest(),
                })
                return
            if path == "/v1/octacore":
                fusion = system.components.get("octacore_fusion")
                if fusion is None:
                    raise SaraAPIError(503, "OCTACORE_FUSION_UNAVAILABLE", "OctaCore fusion fabric indisponível.")
                self._json(200, {
                    "service": "SARA",
                    "operation": "octacore",
                    "identity": "G0",
                    "manifest": fusion.describe(),
                    "health": fusion.health(),
                    "audit": fusion.audit(),
                })
                return
            if path == "/v1/mesh/status":
                fusion = system.components.get("octacore_fusion")
                if fusion is None:
                    raise SaraAPIError(503, "MESH_FUSION_UNAVAILABLE", "Mesh fusion fabric indisponível.")
                health = fusion.health()
                self._json(200, {
                    "service": "SARA",
                    "operation": "mesh.status",
                    "mesh": fusion.describe().get("mesh", {}),
                    "health": health,
                    "last_probe": health.get("mesh_last_probe"),
                    "proof": {
                        "configured": bool(os.getenv("SOUL_MESH_N01_URL", "").strip()),
                        "connected": bool(health.get("mesh_last_probe") and health["mesh_last_probe"].get("status") in {"CONNECTED", "VERIFIED"}),
                        "verified": bool(health.get("mesh_last_probe") and health["mesh_last_probe"].get("status") == "VERIFIED"),
                        "unmeasurable_without_probe": health.get("mesh_last_probe") is None,
                    },
                })
                return
            if path == "/v1/state":
                self._json(200, system.sistema_vivo.state())
                return
            if path == "/v1/continuity/status":
                self._json(200, {
                    "operation": "sara.continuity.status",
                    "continuity": system.components["continuity"].describe(),
                })
                return
            if path == "/v1/ccro/state":
                adapter = system.components.get("ccro_domain")
                if adapter is None:
                    raise SaraAPIError(503, "CCRO_ADAPTER_UNAVAILABLE", "CCRODomainAdapter não registrado.")
                self._json(200, adapter.describe())
                return
            if path == "/v1/rgo/state":
                state = system.components["rgo"].state()
                self._json(200, state.__dict__)
                return
            if path == "/v1/governance/ui":
                governance = system.components["governance"]
                self._html(200, governance.render_html())
                return
            if path.startswith("/v1/trace/"):
                cycle_id = path.rsplit("/", 1)[-1]
                entries = system.components["trace"].query({"cycle_id": cycle_id})
                temporal = system.components["temporal"].by_data({"cycle_id": cycle_id})
                self._json(200, {
                    "cycle_id": cycle_id,
                    "integrity": system.components["trace"].verify(),
                    "provenance_integrity": system.components["provenance"].verify_integrity() if "provenance" in system.components else None,
                    "entries": [e.__dict__ for e in entries],
                    "temporal_records": [r.__dict__ for r in temporal],
                })
                return
            raise SaraAPIError(404, "NOT_FOUND", f"Endpointo não existe: {path}")
        except SaraAPIError as exc:
            self._error(exc)
        except Exception as exc:
            self._error(SaraAPIError(500, "INTERNAL_ERROR", str(exc)))

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        try:
            self._authorized(path)
            self._rate_limit()
            system = self._runtime()
            body = self._body()
            if not system.ready:
                raise SaraAPIError(503, "NOT_READY", "SARA não passou pelas invariantes de bootstrap.", system.invariant_report)

            if path == "/v1/continuity/record":
                record = body.get("record")
                if not isinstance(record, dict):
                    raise SaraAPIError(422, "CONTINUITY_RECORD_MUST_BE_OBJECT", "'record' deve ser objeto JSON.")
                require_durable = body.get("require_durable", True)
                if not isinstance(require_durable, bool):
                    raise SaraAPIError(422, "CONTINUITY_REQUIRE_DURABLE_MUST_BE_BOOLEAN", "'require_durable' deve ser booleano.")
                try:
                    result = system.components["continuity"].record(record, require_durable=require_durable)
                except ContinuityLedgerError as exc:
                    raise SaraAPIError(exc.status, exc.code, str(exc), exc.details) from exc
                correlation = self.headers.get("X-Correlation-ID", "").strip() or str(record.get("correlation_id", "")).strip()
                self._json(200, {
                    "operation": "sara.continuity.record",
                    "correlation_id": correlation or None,
                    **result,
                })
                return

            if path == "/v1/continuity/recover":
                scope_user = body.get("scope_user")
                scope_agent = body.get("scope_agent")
                if not isinstance(scope_user, str) or not isinstance(scope_agent, str):
                    raise SaraAPIError(422, "CONTINUITY_SCOPE_REQUIRED", "'scope_user' e 'scope_agent' devem ser strings.")
                include_closed = body.get("include_closed", False)
                if not isinstance(include_closed, bool):
                    raise SaraAPIError(422, "CONTINUITY_INCLUDE_CLOSED_MUST_BE_BOOLEAN", "'include_closed' deve ser booleano.")
                query = body.get("query", "")
                if not isinstance(query, str):
                    raise SaraAPIError(422, "CONTINUITY_QUERY_MUST_BE_STRING", "'query' deve ser string.")
                raw_limit = body.get("limit", 100)
                if not isinstance(raw_limit, int) or isinstance(raw_limit, bool):
                    raise SaraAPIError(422, "CONTINUITY_LIMIT_INVALID", "'limit' deve ser inteiro.")
                raw_offset = body.get("offset", 0)
                if not isinstance(raw_offset, int) or isinstance(raw_offset, bool):
                    raise SaraAPIError(422, "CONTINUITY_OFFSET_INVALID", "'offset' deve ser inteiro.")
                raw_snapshot_at = body.get("snapshot_at")
                if raw_snapshot_at is not None and not isinstance(raw_snapshot_at, str):
                    raise SaraAPIError(422, "CONTINUITY_SNAPSHOT_INVALID", "'snapshot_at' deve ser texto ISO-8601.")
                try:
                    result = system.components["continuity"].recover(
                        scope_user=scope_user,
                        scope_agent=scope_agent,
                        include_closed=include_closed,
                        query=query,
                        limit=raw_limit,
                        offset=raw_offset,
                        snapshot_at=raw_snapshot_at,
                    )
                except ContinuityLedgerError as exc:
                    raise SaraAPIError(exc.status, exc.code, str(exc), exc.details) from exc
                correlation = self.headers.get("X-Correlation-ID", "").strip()
                self._json(200, {
                    **result,
                    "correlation_id": correlation or None,
                })
                return

            if path in {"/v1/ccro/validate", "/v1/ccro/transition", "/v1/ccro/reopen"}:
                adapter = system.components.get("ccro_domain")
                if adapter is None:
                    raise SaraAPIError(503, "CCRO_ADAPTER_UNAVAILABLE", "CCRODomainAdapter não registrado.")
                correlation = self.headers.get("X-Correlation-ID", "").strip() or str(uuid.uuid4())
                if path == "/v1/ccro/validate":
                    result = adapter.validate(correlation_id=correlation)
                elif path == "/v1/ccro/transition":
                    current_state = body.get("current_state")
                    next_state = body.get("next_state")
                    evidence = body.get("evidence")
                    if not isinstance(current_state, str) or not isinstance(next_state, str) or not isinstance(evidence, dict):
                        raise SaraAPIError(422, "CCRO_TRANSITION_INPUT_INVALID", "'current_state', 'next_state' e 'evidence' (objeto) são obrigatórios.")
                    result = adapter.validate_transition(current_state, next_state, evidence, correlation_id=correlation)
                else:
                    current_state = body.get("current_state")
                    target_state = body.get("target_state")
                    reason = body.get("reason")
                    provenance_refs = body.get("provenance_refs")
                    if (
                        not isinstance(current_state, str)
                        or not isinstance(target_state, str)
                        or not isinstance(reason, str) or not reason.strip()
                        or not isinstance(provenance_refs, list)
                        or not provenance_refs
                        or any(not isinstance(item, str) or not item.strip() for item in provenance_refs)
                    ):
                        raise SaraAPIError(422, "CCRO_REOPEN_INPUT_INVALID", "'current_state', 'target_state', 'reason' e 'provenance_refs' não vazios são obrigatórios.")
                    result = adapter.validate_reopening(
                        current_state, target_state, reason, provenance_refs,
                        correlation_id=correlation,
                    )
                if not result.get("valid"):
                    adapter_state = adapter.describe()
                    status = 503 if (
                        not adapter_state.get("available")
                        or adapter_state.get("dependency_pin_valid") is not True
                    ) else 422
                else:
                    status = 200
                operation = {
                    "/v1/ccro/validate": "sara.ccro.validate",
                    "/v1/ccro/transition": "sara.ccro.transition",
                    "/v1/ccro/reopen": "sara.ccro.reopen",
                }[path]
                self._json(status, {
                    "operation": operation,
                    "correlation_id": correlation,
                    "result": result,
                })
                return

            if path == "/v1/external/capability":
                endpoint = os.getenv("SOUL_MESH_N07_URL", "").strip()
                if not endpoint:
                    raise SaraAPIError(503, "N07_ENDPOINT_NOT_CONFIGURED", "SOUL_MESH_N07_URL não configurado; delegação externa permanece fechada.")
                capability = body.get("capability")
                correlation = self.headers.get("X-Correlation-ID", "").strip() or str(uuid.uuid4())
                if not isinstance(capability, str) or not capability.strip():
                    raise SaraAPIError(422, "CAPABILITY_REQUIRED", "'capability' deve ser string não vazia.")
                payload = body.get("payload", {})
                workloads = body.get("workloads", [])
                candidate = body.get("candidate", {})
                strategy = body.get("strategy", "sara-external-capability")
                if not isinstance(workloads, list):
                    raise SaraAPIError(422, "WORKLOADS_MUST_BE_ARRAY", "'workloads' deve ser array.")
                if not isinstance(candidate, dict):
                    raise SaraAPIError(422, "CANDIDATE_MUST_BE_OBJECT", "'candidate' deve ser objeto.")
                adapter = N02ExternalCapabilityAdapter(
                    endpoint,
                    token=os.getenv("N07_APP_TOKEN", "").strip(),
                )
                result = adapter.execute(
                    capability=capability,
                    payload=payload,
                    correlation_id=correlation,
                    workloads=workloads,
                    candidate=candidate,
                    strategy=strategy if isinstance(strategy, str) else "sara-external-capability",
                )
                self._json(200 if result.status < 400 else result.status, {
                    "operation": "sara.external.capability",
                    "correlation_id": result.correlation_id,
                    "status": result.status,
                    "result": result.payload,
                })
                return

            if path == "/v1/hortacore/assess":
                proposal = body.get("proposal")
                if not isinstance(proposal, dict):
                    raise SaraAPIError(422, "INVALID_PROPOSAL", "'proposal' deve ser objeto.")
                bridge = system.components.get("aeternum_chimera")
                if bridge is None:
                    raise SaraAPIError(503, "AETERNUM_CHIMERA_UNAVAILABLE", "AeternumChimeraBridge indisponível.")
                provided_correlation = self.headers.get("X-Correlation-ID", "").strip()
                result = bridge.fuse_assessment(proposal,correlation_id=provided_correlation or None)
                correlation = provided_correlation or str(uuid.uuid4())
                self._json(200, {
                    "request_id": correlation,
                    "correlation_id": correlation,
                    "operation": "hortacore_assess",
                    "authority": "AeternumChimeraBridge",
                    "assessment": result,
                })
                return

            if path == "/v1/mesh/task":
                if set(body) != {"target", "capability", "task_id", "payload"}:
                    raise SaraAPIError(422, "SARA_TASK_CONTRACT_INVALID", "Campos de tarefa inválidos.")
                correlation = self.headers.get("X-Correlation-ID", "").strip()
                trace = system.components["trace"]
                try:
                    client = SaraOutboundMesh.from_environment()
                    receipt = client.initiate(target=body["target"], capability=body["capability"], task_id=body["task_id"], correlation_id=correlation, payload=body["payload"])
                except MeshTaskError as exc:
                    trace.log({"cycle_id": correlation, "kind": "sara.mesh.task", "status": exc.code})
                    raise SaraAPIError(exc.status, exc.code, "Tarefa recusada ou resultado não confirmado; sem repetição automática.") from exc
                entry = trace.log({"cycle_id": correlation, "kind": "sara.mesh.task", "status": receipt["state"], "origin": "SARA", "target": receipt["target"], "capability": receipt["capability"], "task_id": receipt["task_id"], "request_sha256": receipt["request_sha256"], "response_id": receipt["response_id"], "effect": receipt["effect"]})
                self._json(200, {"operation": "sara.mesh.task", "correlation_id": correlation, "receipt": receipt, "trace_hash": entry.hash, "trace_integrity": trace.verify(), "trace_storage": "PROCESS_LOCAL"})
                return

            if path == "/v1/mesh/probe":
                fusion = system.components.get("octacore_fusion")
                if fusion is None:
                    raise SaraAPIError(503, "MESH_FUSION_UNAVAILABLE", "Mesh fusion fabric indisponível.")
                target = str(body.get("mediator", "N01")).strip().upper()
                try:
                    probe = fusion.probe_mesh(mediator=target)
                except ValueError as exc:
                    raise SaraAPIError(422, "INVALID_MESH_MEDIATOR", str(exc)) from exc
                status_code = 200 if probe.status in {"CONNECTED", "VERIFIED", "UNMEASURABLE"} else 502
                self._json(status_code, {"operation": "mesh.probe", "probe": probe.as_dict()})
                return

            if path == "/v1/circulation/v3":
                server=cast(SaraHTTPServer,self.server)
                if server.origin_circulation is None or self.client_address[0]!="127.0.0.1":
                    raise SaraAPIError(503,"CIRCULATION_DISABLED","Recepção federada desabilitada.")
                try:
                    result=server.origin_circulation.receive(body,self.headers.get("X-Correlation-ID",""))
                except CirculationError as exc:
                    raise SaraAPIError(exc.status,exc.code,"Circulação delimitada recusada.") from exc
                self._json(200,result,v3_attestation=(server.horta_attestation_key,body) if server.horta_attestation_key else None)
                return

            if path == "/v1/vagus" and body.get("type") in (N01_EVENT,N01_CONTROL):
                server = cast(SaraHTTPServer,self.server)
                receiver = server.n01_circulation
                if receiver is None:
                    raise SaraAPIError(503,"N01_CIRCULATION_DISABLED","Recepção federada desabilitada.")
                expected = hmac.new(server.n01_circulation_key.encode(),self._raw_request_body,hashlib.sha256).hexdigest()
                if not hmac.compare_digest(expected,self.headers.get("X-N01-Circulation-Hmac","")):
                    raise SaraAPIError(403,"N01_CIRCULATION_AUTH_REQUIRED","Autorização N01 inválida.")
                self._n01_receipt_key = server.n01_circulation_key
                if body.get("correlation_id")!=self.headers.get("X-Correlation-ID",""):
                    raise SaraAPIError(422,"N01_CIRCULATION_CORRELATION_MISMATCH","Correlação inválida.")
                if body.get("type")==N01_EVENT and isinstance(body.get("payload"),dict) and body["payload"].get("kind")=="ccro.sandhi.opposite-gate.request@1.0.0":
                    def unique_review_object(items):
                        value={}
                        for key,item in items:
                            if key in value:raise ValueError("duplicate")
                            value[key]=item
                        return value
                    try:
                        if json.loads(self._raw_request_body,object_pairs_hook=unique_review_object,parse_constant=lambda _:(_ for _ in ()).throw(ValueError()))!=body:raise ValueError()
                    except ValueError as exc:
                        raise SaraAPIError(422,"OPPOSITE_REVIEW_PAYLOAD_INVALID","JSON de revisão inválido.") from exc
                try:
                    result=receiver.receive(body)
                except CirculationError as exc:
                    raise SaraAPIError(exc.status,exc.code,"Recepção/controle delimitado recusado.") from exc
                # The exact legacy body HMAC, source, correlation and owner receipt
                # are already checked. Do not promote generic event acceptance.
                if body.get("type")==N01_EVENT and body.get("payload",{}).get("kind")=="ccro.sandhi.observation@1.0.0":
                    receipt=result.get("event_receipt",{})
                    if body.get("target")=="CCRODomainAdapter" and receipt.get("consumer")=="CCRO" and receipt.get("state")=="CONSUMED" and receipt.get("ccro_validation") is True and server.sandhi_observer is not None:
                        receipt["sandhi"]=server.sandhi_observer.observe("N01",body["message_id"],body["correlation_id"],body["payload"])
                    else:
                        receipt["sandhi"]={"status":"NOT_ENABLED_OR_WRONG_OWNER","appended":False,"local_record_complete":False}
                if body.get("type")==N01_EVENT and body.get("payload",{}).get("kind")=="ccro.sandhi.opposite-gate.request@1.0.0":
                    receipt=result.get("event_receipt",{})
                    if (server.opposite_review_enabled and body.get("target")=="CCRODomainAdapter" and receipt.get("consumer")=="CCRO"
                            and receipt.get("state")=="CONSUMED" and receipt.get("ccro_validation") is True and server.sandhi_observer is not None):
                        receipt["opposite_review"]=server.sandhi_observer.review_opposite("N01",body["message_id"],body["correlation_id"],body["payload"])
                    else:
                        receipt["opposite_review"]={"status":"NOT_ENABLED_OR_WRONG_OWNER","review_record_appended":False,
                            "state_mutated":False,"inherited":False,"canonical_promotion":False,"native_effect_replayed":False}
                self._json(200,result)
                return

            if path == "/v1/vagus":
                bus = system.components.get("vagus_bus")
                if bus is None:
                    raise SaraAPIError(503, "VAGUS_BUS_UNAVAILABLE", "Vagus control plane indisponível.")
                required = ("vagus_version", "message_id", "correlation_id", "source", "target", "priority", "ttl", "type", "payload")
                missing = [key for key in required if key not in body]
                if missing:
                    raise SaraAPIError(422, "INVALID_VAGUS_ENVELOPE", "Campos obrigatórios ausentes.", {"missing": missing})
                try:
                    vagus_version = str(body["vagus_version"]).strip()
                    message_id = str(body["message_id"]).strip()
                    correlation_id = str(body["correlation_id"]).strip()
                    source = str(body["source"]).strip()
                    target = str(body["target"]).strip()
                    event_type = str(body["type"]).strip()
                    priority = int(body["priority"])
                    ttl = int(body["ttl"])
                except (TypeError, ValueError) as exc:
                    raise SaraAPIError(422, "INVALID_VAGUS_ENVELOPE", "Envelope Vagus inválido.") from exc
                payload = body["payload"]
                if not isinstance(payload, dict):
                    raise SaraAPIError(422, "INVALID_VAGUS_ENVELOPE", "'payload' deve ser objeto JSON.")
                provenance = body.get("provenance")
                if provenance is not None and not isinstance(provenance, dict):
                    raise SaraAPIError(422, "INVALID_VAGUS_PROVENANCE", "'provenance' deve ser objeto JSON.")
                provenance_json = (
                    json.dumps(provenance, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                    if provenance is not None else None
                )
                if vagus_version != "1.0":
                    raise SaraAPIError(422, "INVALID_VAGUS_VERSION", "Vagus version não suportada.")
                if not message_id or not correlation_id or not source or not target or not event_type or not 0 <= priority <= 100 or ttl <= 0:
                    raise SaraAPIError(422, "INVALID_VAGUS_ENVELOPE", "Envelope Vagus incompleto.")
                event = bus.publish_sync(
                    source,
                    target,
                    event_type,
                    payload,
                    status=str(body.get("status", "EXECUTE")).strip() or "EXECUTE",
                    correlation_id=correlation_id,
                    message_id=message_id,
                    priority=priority,
                    ttl=ttl,
                    provenance=provenance_json,
                )
                self._json(200, {"operation": "vagus", "event": event})
                return

            if path == "/v1/cycle":
                text = body.get("input")
                if not isinstance(text, str) or not text.strip():
                    raise SaraAPIError(422, "INVALID_INPUT", "'input' deve ser string não vazia.")
                cycle_id = body.get("cycle_id")
                correlation = self.headers.get("X-Correlation-ID", "").strip()
                if cycle_id is None and correlation:
                    cycle_id = correlation
                if cycle_id is not None and (
                    not isinstance(cycle_id, str) or not cycle_id.strip()
                ):
                    raise SaraAPIError(422, "INVALID_CYCLE_ID", "'cycle_id' deve ser string não vazia.")
                federated_context = body.get("context", {})
                if federated_context is None:
                    federated_context = {}
                if not isinstance(federated_context, dict):
                    raise SaraAPIError(422, "INVALID_CONTEXT", "'context' deve ser objeto JSON.")
                result = system.sistema_vivo.process(text, cycle_id=cycle_id, federated_context=federated_context)
                correlation_id = correlation or result.cycle_id
                self._json(200, {
                    "request_id": correlation_id,
                    "correlation_id": correlation_id,
                    "cycle_id": result.cycle_id,
                    "input": result.input,
                    "final_state": result.loop_report.final_state,
                    "converged": result.loop_report.converged,
                    "rollback_performed": result.loop_report.rollback_performed,
                    "execution_report": result.loop_report.execution_report,
                    "trace_hash": result.trace_hash,
                    "federated_context_hash": result.federated_context_hash,
                })
                return

            if path == "/v1/rgo/ingest":
                try:
                    finding = body.get("finding", body)
                    result = system.components["rgo"].ingest(finding)
                except RGOValidationError as exc:
                    raise SaraAPIError(422, "RGO_INVALID", str(exc)) from exc
                self._json(200, result)
                return

            if path == "/v1/rgo/trinity":
                try:
                    result = system.components["trinity_rgo"].process(body.get("finding", body), cycle_id=body.get("cycle_id"))
                except RGOValidationError as exc:
                    raise SaraAPIError(422, "RGO_INVALID", str(exc)) from exc
                self._json(200, result.as_dict())
                return

            if path == "/v1/grce/hooks":
                try:
                    result = system.components["trinity_rgo"].process(
                        body.get("finding", body), cycle_id=body.get("cycle_id")
                    )
                except RGOValidationError as exc:
                    raise SaraAPIError(422, "RGO_INVALID", str(exc)) from exc
                payload = result.as_dict()
                stages = payload.get("stages", [])
                names = [
                    str(item.get("stage", ""))
                    for item in stages
                    if isinstance(item, dict)
                ]
                hook_evidence = {
                    "RGO": any(name == "RGO" for name in names),
                    "ARA": any(name.startswith("TRINITY::ARA") for name in names),
                    "ITR": any("ITR" in name for name in names),
                    "ETR": any("ETR" in name for name in names),
                    "ERU": any(name == "ERU" for name in names),
                    "MMD": any(name == "MMD" for name in names),
                }
                self._json(200, {
                    "operation": "sara.grce.hooks",
                    "execution_authority": "RGOTrinityProcessor -> TrinityERUUnified",
                    "cycle_id": payload.get("cycle_id"),
                    "final_status": payload.get("final_status"),
                    "stages": stages,
                    "hook_evidence": hook_evidence,
                    "all_hooks_observed": all(hook_evidence.values()),
                    "provenance": {
                        "final_output_hash": payload.get("final_output_hash"),
                        "finding_id": payload.get("finding_id"),
                    },
                })
                return

            if path in ("/v1/audit", "/v1/regenerate"):
                text = body.get("input")
                if not isinstance(text, str) or not text.strip():
                    raise SaraAPIError(422, "INVALID_INPUT", "'input' deve ser string não vazia.")
                ara = system.components["ara_extended"]
                etr = system.components["etr_extended"]
                flaws = ara.detect(text)
                semantic = ara.detect_semantic(text)
                structural = ara.detect_structural(text)
                relational = ara.detect_relational(text)
                all_flaws = [*flaws, *semantic, *structural, *relational]
                if path == "/v1/audit":
                    ethical = etr.validate_multi_framework(text)
                    request_id = self.headers.get("X-Correlation-ID", "").strip() or str(uuid.uuid4())
                    self._json(200, {
                        "request_id": request_id,
                        "correlation_id": request_id,
                        "operation": "audit",
                        "flaws": [getattr(f, "__dict__", str(f)) for f in all_flaws],
                        "count": len(all_flaws),
                        "semantic": [getattr(f, "__dict__", str(f)) for f in semantic],
                        "ethical": getattr(ethical, "__dict__", str(ethical)),
                        "provenance": ara.meta_audit_complete(),
                    })
                    return
                regenerated = ara.regenerate_semantic(text, all_flaws)
                ethical = etr.validate_multi_framework(regenerated.transformed)
                request_id = self.headers.get("X-Correlation-ID", "").strip() or str(uuid.uuid4())
                self._json(200, {
                    "request_id": request_id,
                    "correlation_id": request_id,
                    "operation": "regenerate",
                    "original": regenerated.original,
                    "transformed": regenerated.transformed,
                    "applied_rules": list(regenerated.applied_rules),
                    "plan_steps": list(regenerated.plan_steps),
                    "integrity_hash": regenerated.integrity_hash,
                    "preserved_length": regenerated.preserved_length,
                    "ethical": getattr(ethical, "__dict__", str(ethical)),
                })
                return

            raise SaraAPIError(404, "NOT_FOUND", f"Endpointo não existe: {path}")
        except SaraAPIError as exc:
            self._error(exc)
        except Exception as exc:
            self._error(SaraAPIError(500, "INTERNAL_ERROR", str(exc)))

    def log_message(self, fmt: str, *args: Any) -> None:
        # Mantém o logging do servidor sem poluir stdout com dados de entrada.
        return


class SaraHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], sara_system: SaraSystem):
        self.sara_system = sara_system
        self.n01_circulation = None
        self.origin_circulation = None
        self.sandhi_observer = None
        self.logical_owner_observer = None
        self.opposite_review_enabled=os.getenv("SOUL_SANDHI_OPPOSITE_REVIEW_ENABLED")=="true"
        mirror_enabled=os.getenv("SOUL_SANDHI_MIRROR_REVIEW_ENABLED")=="true"
        regenerative_policy=None
        regenerative_config=os.getenv("SOUL_SARA_DATA_ENG_REVIEW_JSON","")
        if regenerative_config:
            if address[0]!="127.0.0.1" or os.getenv("SOUL_ORIGIN_CIRCULATION_V3_ENABLED")!="true":
                raise ValueError("DATA_ENG_REQUIRES_V3_LOOPBACK")
            from sara.ccro.regenerative_review import parse_policy
            regenerative_policy=parse_policy(regenerative_config)
        training_policy=None
        training_config=os.getenv("SOUL_SARA_TRAINING_POLICY_JSON","")
        if training_config:
            if os.getenv("SOUL_TRAINING_PERMIT_FIXTURE_ONLY")!="true" or address[0]!="127.0.0.1" or len(training_config)>4096:raise ValueError("TRAINING_REQUIRES_EXPLICIT_LOOPBACK_FIXTURE")
            training_policy=json.loads(training_config)
        lineage_plan=None
        if os.getenv("SOUL_SANDHI_GUARDED_LINEAGE_ENABLED")=="true":
            lineage_config=os.getenv("SOUL_SANDHI_GUARDED_LINEAGE_PLAN","")
            if not lineage_config or len(lineage_config)>4096 or os.getenv("SOUL_ORIGIN_CIRCULATION_V3_ENABLED")!="true":
                raise ValueError("GUARDED_LINEAGE_REQUIRES_CONFIG_AND_V3")
            lineage_plan=json.loads(lineage_config)
            if not isinstance(lineage_plan,dict):raise ValueError("GUARDED_LINEAGE_PLAN_SHAPE")
        if os.getenv("SOUL_SANDHI_OBSERVATION_ENABLED")=="true":
            from sara.ccro.sandhi_observation import SandhiObservationLedger
            self.sandhi_observer=SandhiObservationLedger(sara_system.components["memory"],review_trace=sara_system.components["trace"],rule_cases_enabled=os.getenv("SOUL_SANDHI_RULE_CASES_ENABLED")=="true",identity_registration_enabled=os.getenv("SOUL_SANDHI_IDENTITY_REGISTRATION_ENABLED","true")!="false")
        self.n01_circulation_key = os.getenv("SOUL_N01_CIRCULATION_KEY","")
        if os.getenv("SOUL_N01_CIRCULATION_ENABLED")=="true":
            key=self.n01_circulation_key
            if address[0]!="127.0.0.1" or len(key.encode())<32 or key in [os.getenv(k,"") for k in ("SARA_API_TOKEN","SOUL_MESH_SECRET","SOUL_MESH_HMAC_SECRET","SOUL_MESH_TOKEN","SOUL_SARA_OUTBOUND_KEY","SOUL_LOGICAL_SARA_GATEWAY_KEY","SOUL_LOGICAL_CCRO_GATEWAY_KEY","SOUL_LOGICAL_JEV_GATEWAY_KEY")]:
                raise ValueError("N01_CIRCULATION_REQUIRES_DISTINCT_KEY_LOOPBACK")
            self.n01_circulation=N01CirculationReceiver(sara_system.components["vagus_bus"],sara_system.components["trace"],sara_system.components["ccro_domain"])
        if os.getenv("SOUL_ORIGIN_CIRCULATION_V3_ENABLED")=="true":
            if address[0]!="127.0.0.1":raise ValueError("CIRCULATION_REQUIRES_LOOPBACK")
            keys={(origin,target):os.getenv(f"SOUL_CIRCULATION_{origin}_{target}_KEY","") for origin in [*(f"N0{i}" for i in range(2,8)),"SARA","CCRO","JEV"] for target in ("SARA","CCRO") if origin!=target}
            keys={pair:key for pair,key in keys.items() if key}
            excluded=[self.n01_circulation_key]+[os.getenv(k,"") for k in ("SARA_API_TOKEN","SOUL_MESH_SECRET","SOUL_MESH_HMAC_SECRET","SOUL_MESH_TOKEN","SOUL_SARA_OUTBOUND_KEY","SOUL_LOGICAL_SARA_GATEWAY_KEY","SOUL_LOGICAL_CCRO_GATEWAY_KEY","SOUL_LOGICAL_JEV_GATEWAY_KEY")]
            if any(key in excluded for key in keys.values()):raise ValueError("CIRCULATION_REQUIRES_DISTINCT_KEYS")
            if keys:
                if self.sandhi_observer is not None and os.getenv("SOUL_SANDHI_LOGICAL_OWNERS_ENABLED")=="true":
                    from sara.ccro.logical_owner_observation import LogicalOwnerObservations
                    from sara.infra.logical_circulation_source import LogicalGatewayClient, LogicalSource
                    if not all(pair in keys for pair in (("SARA","CCRO"),("CCRO","SARA"))):raise ValueError("SANDHI_LOGICAL_PAIRS_REQUIRED")
                    def source_factory(owner):
                        client=LogicalGatewayClient(owner,os.environ["SOUL_MESH_N01_URL"],os.environ[f"SOUL_LOGICAL_{owner}_GATEWAY_KEY"])
                        return LogicalSource(owner,sara_system.components["vagus_bus"],client.dispatch)
                    self.logical_owner_observer=LogicalOwnerObservations(source_factory)
                self.origin_circulation=OriginCirculationV3(sara_system.components["vagus_bus"],sara_system.components["trace"],sara_system.components["ccro_domain"],keys,fruit_observer=self.sandhi_observer,logical_owner_observer=self.logical_owner_observer,recovery_enabled=os.getenv("SOUL_SANDHI_RECOVERY_ENABLED")=="true",opposite_review_enabled=self.opposite_review_enabled,guarded_lineage_plan=lineage_plan,mirror_review_enabled=mirror_enabled,learning_case_enabled=os.getenv("SOUL_SANDHI_LEARNING_CASE_ENABLED")=="true",training_permit_policy=training_policy,regenerative_review_policy=regenerative_policy)
        if regenerative_policy is not None and self.origin_circulation is None:raise ValueError("DATA_ENG_REQUIRES_V3")
        if training_policy is not None and self.origin_circulation is None:raise ValueError("TRAINING_REQUIRES_V3")
        if mirror_enabled and self.origin_circulation is None:raise ValueError("MIRROR_REQUIRES_V3")
        if lineage_plan is not None and (self.origin_circulation is None or self.origin_circulation.recovery is None or self.origin_circulation.recovery.lineage is None):
            raise ValueError("GUARDED_LINEAGE_REQUIRES_ACTIVE_PAIR")
        from sara.infra.horta_sandhi_attestation import configured_key
        self.horta_attestation_key=configured_key(address[0],self.origin_circulation,self.sandhi_observer)
        super().__init__(address, SaraHTTPHandler)

    def server_close(self):
        if self.logical_owner_observer is not None:self.logical_owner_observer.close()
        super().server_close()


def create_server(host: str | None = None, port: int | None = None, *, fail_closed: bool = True) -> SaraHTTPServer:
    host = host or os.getenv("SARA_HOST", "127.0.0.1")
    port = int(os.getenv("SARA_PORT", "8080")) if port is None else int(port)
    system = build_default_system(fail_closed=fail_closed)
    return SaraHTTPServer((host, port), system)
