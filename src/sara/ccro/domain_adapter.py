"""SARA-owned adapter for the version-pinned CC–RO domain contract.

The adapter validates the canonical model and records evidence through SARA's
existing DecisionTrace and ProvenanceTracker. It does not create a second
ledger, mutate epistemic state, or claim global validation.
"""
from __future__ import annotations

import base64
import hashlib
import json
from importlib import metadata
from pathlib import Path
from typing import Any
from uuid import uuid4

from sara.contracts.base import CyclePhase, CycleRole, ModuleStatus
from sara.core.provenance import Provenance

CCRO_SOURCE_COMMIT = "1970edd66bace521fd2124730ea642ad53af5b5b"
# Independently pinned, tested offline wheel for this exact candidate tree.
# PEP 610 archive origin is not a VCS commit; never label it MATCH.
CCRO_WHEEL_SHA256 = "e7b879dfe0039ea1f5fa03a758440a88563a7d240be81e4d05297eac7e2cf030"
CCRO_DISTRIBUTION = "ccro-cycle-engine"

try:
    from ccro_cycle import __version__ as CCRO_PACKAGE_VERSION
    from ccro_cycle import load_relational_core_model
    from ccro_cycle.matrix_27 import load_27_position_matrix, validate_27_position_matrix
    from ccro_cycle.relational_core import (
        validate_core_model,
        validate_knowledge_state_reopening,
        validate_knowledge_state_transition,
    )
    _CCRO_IMPORT_ERROR: str | None = None
except ImportError as exc:  # Python 3.10 deployments remain explicitly pending.
    CCRO_PACKAGE_VERSION = "unavailable"
    load_relational_core_model = None
    load_27_position_matrix = None
    validate_27_position_matrix = None
    validate_core_model = None
    validate_knowledge_state_reopening = None
    validate_knowledge_state_transition = None
    _CCRO_IMPORT_ERROR = f"{type(exc).__name__}: {exc}"


class CCRODomainAdapter:
    """Read-only CC–RO contract gate integrated with SARA's existing trace."""

    NAME = "CCRODomainAdapter"
    VERSION = "1.0.0"
    ROLE = CycleRole.GOVERNANCE
    DEPENDENCIES = ("DecisionTrace", "ProvenanceTracker")
    CYCLE_PHASES = (
        CyclePhase.INGESTION,
        CyclePhase.AUDIT,
        CyclePhase.VALIDATION,
        CyclePhase.PERSISTENCE,
        CyclePhase.GOVERNANCE,
    )

    def __init__(self, *, provenance: Any, decision_trace: Any) -> None:
        self._provenance = provenance
        self._trace = decision_trace
        self._model: dict[str, Any] | None = None
        self._validation: dict[str, Any] | None = None
        self._model_hash: str | None = None
        self._load_error = _CCRO_IMPORT_ERROR
        self._installed_commit: str | None = None
        self._pin_state = "UNVERIFIED"
        self._artifact_hash: str | None = None
        self._artifact_pin_state = "UNVERIFIED"
        self._package_record_valid = False
        self._dependency_pin_valid = False
        self._matrix_model: dict[str, Any] | None = None
        # Serialized snapshot is immutable; per-call decoded receipts never alias it.
        self._admission_snapshot: bytes | None = None
        self._admission_snapshot_sha: str | None = None
        self._admission_inputs: tuple[str, str, str, str] | None = None
        self._matrix_validation: dict[str, Any] = {"valid": False, "status": "UNAVAILABLE"}
        self.STATUS = ModuleStatus.PENDING_INFRASTRUCTURE

        if load_relational_core_model is None or validate_core_model is None or load_27_position_matrix is None or validate_27_position_matrix is None:
            return

        try:
            initial_manifest = self._distribution_fingerprint()
            self._model = load_relational_core_model()
            canonical = json.dumps(
                self._model, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
            self._model_hash = hashlib.sha256(canonical).hexdigest()
            self._validation = validate_core_model(self._model)
            self._matrix_model = load_27_position_matrix()
            self._matrix_validation = self._validate_matrix()
            self._installed_commit, self._artifact_hash, self._package_record_valid = self._read_installed_origin()
            self._pin_state = (
                "MATCH" if self._installed_commit == CCRO_SOURCE_COMMIT
                else "MISMATCH" if self._installed_commit
                else "UNVERIFIED"
            )
            self._artifact_pin_state = ("MATCH" if self._artifact_hash == CCRO_WHEEL_SHA256
                else "MISMATCH" if self._artifact_hash else "UNVERIFIED")
            self._dependency_pin_valid = self._package_record_valid and (
                self._pin_state == "MATCH" or (self._installed_commit is None and self._artifact_pin_state == "MATCH")
            )
            current_manifest = self._distribution_fingerprint()
            if initial_manifest is None or initial_manifest != current_manifest:
                self._dependency_pin_valid = False
            if self._validation.get("valid") and self._matrix_validation.get("valid") and self._dependency_pin_valid:
                self._admission_inputs = self._immutable_inputs(current_manifest)
                self._admission_snapshot = self._canonical_bytes({
                    "core": self._validation, "matrix": self._matrix_validation,
                    "inputs": self._admission_inputs,
                })
                self._admission_snapshot_sha = hashlib.sha256(self._admission_snapshot).hexdigest()
                self.STATUS = ModuleStatus.IMPLEMENTED
                if self._provenance is not None:
                    self._provenance.register(
                        entity="CCRO_RELATIONAL_CORE",
                        provenance=Provenance.RECONSTRUCTED,
                        evidence=self._model_hash,
                        source=f"{CCRO_DISTRIBUTION}@{CCRO_SOURCE_COMMIT}",
                    )
                    self._provenance.register(
                        entity="CCRO_MATRIX_CONSTITUTION",
                        provenance=Provenance.RECONSTRUCTED,
                        evidence=self._matrix_validation["model_hash_sha256"],
                        source=f"{CCRO_DISTRIBUTION}@{CCRO_SOURCE_COMMIT}#matrix-contract",
                    )
            else:
                self.STATUS = ModuleStatus.IN_PROGRESS
        except Exception as exc:
            self._load_error = f"{type(exc).__name__}: {exc}"
            self.STATUS = ModuleStatus.IN_PROGRESS

    @staticmethod
    def _read_installed_origin() -> tuple[str | None, str | None, bool]:
        try:
            dist = metadata.distribution(CCRO_DISTRIBUTION)
            raw = dist.read_text("direct_url.json")
            if not raw:
                return None, None, False
            payload = json.loads(raw)
            vcs = payload.get("vcs_info")
            archive = payload.get("archive_info")
            # Distinguish local archive provenance from VCS; never infer a Git SHA.
            if isinstance(vcs, dict) and vcs.get("vcs") == "git" and archive is None:
                commit, artifact = vcs.get("commit_id"), None
            elif isinstance(archive, dict) and vcs is None and isinstance(archive.get("hashes"), dict):
                commit, artifact = None, archive["hashes"].get("sha256")
            else:
                return None, None, False
            # The actual imported module must reside in the verified distribution,
            # not a shadow package earlier on sys.path.
            import ccro_cycle
            if Path(ccro_cycle.__file__).resolve() != Path(dist.locate_file("ccro_cycle/__init__.py")).resolve():
                return commit, artifact, False
            files = [f for f in (dist.files or []) if str(f).startswith("ccro_cycle/") and not str(f).endswith(".pyc")]
            if not files or len(files) > 500:
                return commit, artifact, False
            total = 0
            for f in files:
                if not f.hash or f.hash.mode != "sha256" or not isinstance(f.size, int) or f.size < 0 or f.size > 8_000_000:
                    return commit, artifact, False
                total += f.size
                if total > 16_000_000:
                    return commit, artifact, False
                with dist.locate_file(f).open("rb") as source:
                    contents = source.read(f.size + 1)
                if len(contents) != f.size or base64.urlsafe_b64encode(hashlib.sha256(contents).digest()).decode().rstrip("=") != f.hash.value:
                    return commit, artifact, False
            return commit, artifact, True
        except (metadata.PackageNotFoundError, json.JSONDecodeError, OSError, AttributeError, TypeError, ValueError):
            return None, None, False

    @staticmethod
    def _canonical_bytes(value: Any) -> bytes:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")

    @staticmethod
    def _distribution_fingerprint() -> str | None:
        """Bind admitted package metadata to startup; RECORD bytes are separately checked."""
        try:
            dist = metadata.distribution(CCRO_DISTRIBUTION)
            record = dist.read_text("RECORD")
            origin = dist.read_text("direct_url.json")
            if not record or not origin:
                return None
            return hashlib.sha256(CCRODomainAdapter._canonical_bytes(
                [record, origin, str(Path(dist.locate_file("ccro_cycle/__init__.py")).resolve())]
            )).hexdigest()
        except (metadata.PackageNotFoundError, OSError, TypeError, ValueError):
            return None

    def _immutable_inputs(self, manifest: str) -> tuple[str, str, str, str]:
        return (hashlib.sha256(self._canonical_bytes(self._model)).hexdigest(),
                hashlib.sha256(self._canonical_bytes(self._matrix_model)).hexdigest(),
                manifest, CCRO_PACKAGE_VERSION)

    def _admission_input_check(self) -> str | None:
        """Re-hash package bytes and in-memory inputs; no dynamic evidence is cached."""
        if self._admission_snapshot is None or self._admission_inputs is None:
            return "CCRO_IMMUTABLE_PROOF_UNAVAILABLE"
        try:
            current = self._read_installed_origin()
            if current != (self._installed_commit, self._artifact_hash, True):
                return "CCRO_DEPENDENCY_PIN_INVALID"
            if not self._dependency_pin_valid or not (
                current[0] == CCRO_SOURCE_COMMIT or (current[0] is None and current[1] == CCRO_WHEEL_SHA256)
            ):
                return "CCRO_DEPENDENCY_PIN_INVALID"
            manifest = self._distribution_fingerprint()
            if manifest is None or self._immutable_inputs(manifest) != self._admission_inputs:
                return "CCRO_IMMUTABLE_PROOF_INPUT_CHANGED"
            return None
        except (TypeError, ValueError, OSError):
            return "CCRO_IMMUTABLE_PROOF_INPUT_CHANGED"

    @staticmethod
    def _execute_bounded_nested() -> dict[str, Any]:
        """Exercise the canonical nested template and review traversal; no mutation."""
        try:
            from ccro_cycle.nested_foundations import (
                create_nested_graph, add_nested_scale, validate_nested_graph, trace_foundation_review,
            )
            from ccro_cycle.matrix_cycles import make_fact
            graph = create_nested_graph("sara-root", "macro", "CCRO")
            graph = add_nested_scale(graph, parent_id="sara-root", host_identity="BRAHMA", instance_id="sara-child", scale="meso", owner="CCRO")
            graph = add_nested_scale(graph, parent_id="sara-child", host_identity="LAKSHMI", instance_id="sara-leaf", scale="micro", owner="CCRO")
            checked = validate_nested_graph(graph)
            raw = {"facts": [make_fact("sara-matrix-fixture", b"local foundation review preflight", "scope")], "interpretations": [], "cursor": {"position": 27, "step_id": "return", "offset": 0}, "links": []}
            before = json.dumps(raw, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
            plan = trace_foundation_review(graph, raw, foundation_ids=["F1.E"], seed_instance_id="sara-leaf", max_visits=100, max_edges=500)
            preserved = before == json.dumps(raw, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
            visits = plan.get("visits", [])
            unique = {x["identity_id"] for x in visits}
            valid = bool(checked.get("valid") and checked.get("instance_count") == 3 and checked.get("identity_count") == 18
                         and checked.get("pair_count") == 9 and plan.get("traversal_complete") and not plan.get("pending_frontier")
                         and len(visits) == len(unique) == 18 and preserved and checked.get("runtime_network_observed") is False
                         and plan.get("semantic_execution") is False)
            return {"valid":valid, "scope":plan.get("scope"), "fixture":True,
                    **{k:checked.get(k) for k in ("instance_count","identity_count","pair_count","directed_edge_count","lineage_count","max_depth_observed","runtime_network_observed")},
                    "visit_count":len(unique), "traversal_complete":plan.get("traversal_complete"),
                    "raw_state_preserved":preserved, "graph_sha256":plan.get("graph_sha256"),
                    "raw_facts_sha256":plan.get("raw_facts_sha256"), "review_sha256":plan.get("review_sha256"),
                    "semantic_execution":False, "state_mutated":False}
        except Exception as exc:
            return {"valid": False, "status": "BLOCKED", "error_type": type(exc).__name__, "state_mutated":False}

    def _validate_matrix(self) -> dict[str, Any]:
        # Reuse the owner package validator. Only bounded receipt fields leave SARA;
        # ontology/semantic claims remain separate from a structurally valid contract.
        try:
            if self._matrix_model is None or validate_27_position_matrix is None:
                return {"valid": False, "status": "UNAVAILABLE"}
            r = validate_27_position_matrix(self._matrix_model)
            f = r.get("fusion", {}).get("validation", {})
            c = r.get("cycle_foundations", {}).get("validation", {})
            n = r.get("nested_foundations", {}).get("validation", {})
            result = {"valid": bool(r.get("valid") and f.get("valid") and c.get("valid")),
                "status": r.get("status"), "position_count": r.get("position_count"),
                "matrix_count": r.get("matrix_count"), "audit_law_count": r.get("audit_law_count"),
                "model_hash_sha256": hashlib.sha256(json.dumps(self._matrix_model, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
                "fusion": {"sha256": r.get("fusion", {}).get("sha256"), "structural_count": f.get("structural_count"), "operational_count": f.get("operational_count")},
                "cycle_foundations": {"sha256": r.get("cycle_foundations", {}).get("sha256"), **{k: c.get(k) for k in ("cycle_count", "fplr_count", "fruit_count", "relation_count", "state", "semantic_execution", "canonicalized")}},
                "semantic_execution": False, "execution_claim": r.get("execution_claim"),
                "finding_count": len(r.get("findings", []))}
            if not n:
                result["valid"] = False
                result["nested_runtime"] = {"valid": False, "status": "NESTED_CONTRACT_REQUIRED"}
            else:
                result["nested_foundations"]={"sha256":r.get("nested_foundations",{}).get("sha256"), **{k:n.get(k) for k in ("valid","identity_count","pair_count","state","infinite_execution","source_scope")}}
                result["nested_runtime"] = self._execute_bounded_nested()
                result["valid"] = result["valid"] and bool(n.get("valid") and result["nested_runtime"].get("valid"))
            from ccro_cycle.sandhi_network import load_constitution, validate_constitution
            constitution = load_constitution()
            network = validate_constitution(constitution)
            result["sandhi_network"] = {**network, "sha256": hashlib.sha256(json.dumps(constitution, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()}
            result["valid"] = result["valid"] and network["valid"]
            return result
        except Exception as exc:
            return {"valid": False, "status": "BLOCKED", "error_type": type(exc).__name__}

    @property
    def available(self) -> bool:
        return self._model is not None and self._validation is not None and self._matrix_model is not None

    def describe(self) -> dict[str, Any]:
        registry = self._model.get("domain_registry", {}) if self._model else {}
        recursive = registry.get("recursive_foundation_registry", {})
        return {
            "name": self.NAME,
            "version": self.VERSION,
            "status": self.STATUS.value,
            "role": self.ROLE.value,
            "dependencies": list(self.DEPENDENCIES),
            "phases": [phase.value for phase in self.CYCLE_PHASES],
            "available": self.available,
            "package": CCRO_DISTRIBUTION,
            "package_version": CCRO_PACKAGE_VERSION,
            "expected_commit": CCRO_SOURCE_COMMIT,
            "installed_commit": self._installed_commit,
            "commit_pin_state": self._pin_state,
            "artifact_pin_state": self._artifact_pin_state,
            "artifact_sha256": self._artifact_hash,
            "dependency_pin_valid": self._dependency_pin_valid,
            "package_record_valid": self._package_record_valid,
            "matrix": json.loads(self._canonical_bytes(self._matrix_validation)),
            "model_hash_sha256": self._model_hash,
            "model_valid": bool(self._validation and self._validation.get("valid")),
            "coverage_state": recursive.get("coverage_state"),
            "foundation_count": len(registry.get("foundations", [])),
            "genealogy_record_count": len(recursive.get("records", [])),
            "cross_foundation_relation_count": len(recursive.get("cross_foundation_relations", [])),
            "blocked_root_slots": len(recursive.get("unresolved_root_slots", [])),
            "source_ref_blob_hashes_verified_in_sara": False,
            "load_error": self._load_error,
        }

    def _verify_operation_integrity(self, result: dict[str, Any]) -> None:
        trace_integrity = self._trace.verify() if self._trace is not None else None
        provenance_integrity = (
            self._provenance.verify_integrity()
            if self._provenance is not None and hasattr(self._provenance, "verify_integrity")
            else None
        )
        result["trace_integrity"] = trace_integrity
        result["provenance_integrity"] = provenance_integrity
        if trace_integrity is False or provenance_integrity is False:
            result["valid"] = False
            result["status"] = "BLOCKED"
            result.setdefault("findings", []).append({
                "code": "CCRO_RUNTIME_INTEGRITY_FAILED",
                "message": "SARA DecisionTrace or ProvenanceTracker integrity check failed after CC–RO operation.",
            })

    def validate(self, *, correlation_id: str | None = None) -> dict[str, Any]:
        correlation = correlation_id or str(uuid4())
        if not self.available:
            result = {
                "valid": False,
                "status": "BLOCKED",
                "reason": "CCRO_PACKAGE_UNAVAILABLE",
                "findings": [{"code": "CCRO_PACKAGE_UNAVAILABLE", "message": self._load_error or "CC–RO package is unavailable."}],
                "state_mutated": False,
            }
            self._record("sara.ccro.validate", correlation, result)
            self._verify_operation_integrity(result)
            return result

        # Explicit audit remains a full recomputation; it does not refresh the
        # immutable admission proof or silently accept a changed dependency.
        validation = validate_core_model(self._model)
        matrix = self._validate_matrix()
        self._matrix_validation = matrix
        reason = self._admission_input_check()
        result = self._validation_result(validation, matrix, reason)
        self._record("sara.ccro.validate", correlation, result)
        self._verify_operation_integrity(result)
        return result

    def admission_validate(self, *, correlation_id: str | None = None) -> dict[str, Any]:
        """Mesh admission: reuse only a valid structural proof, verify live evidence."""
        correlation = correlation_id or str(uuid4())
        reason = self._admission_input_check()
        # Capture once to avoid re-reading a replaceable attribute between
        # integrity check and use. The digest is the startup seal, not a newly
        # computed assertion of authority over potentially replaced bytes.
        payload = self._admission_snapshot
        seal = self._admission_snapshot_sha
        if reason is None:
            if not isinstance(payload, bytes) or not isinstance(seal, str) or hashlib.sha256(payload).hexdigest() != seal:
                reason = "CCRO_IMMUTABLE_PROOF_CORRUPTED"
            else:
                try:
                    snapshot = json.loads(payload)
                    if (not isinstance(snapshot, dict) or not isinstance(snapshot.get("core"), dict)
                            or not isinstance(snapshot.get("matrix"), dict) or not isinstance(snapshot.get("inputs"), list)
                            or snapshot["core"].get("valid") is not True or snapshot["matrix"].get("valid") is not True):
                        reason = "CCRO_IMMUTABLE_PROOF_CORRUPTED"
                    elif tuple(snapshot["inputs"]) != self._admission_inputs:
                        reason = "CCRO_IMMUTABLE_PROOF_INPUT_CHANGED"
                except (ValueError, TypeError, UnicodeError):
                    reason = "CCRO_IMMUTABLE_PROOF_CORRUPTED"
        if reason is not None:
            result = {"valid": False, "status": "BLOCKED", "reason": reason,
                      "findings": [{"code": reason, "message": "Pinned structural proof unavailable or inputs changed; explicit review required."}],
                      "state_mutated": False}
        else:
            result = self._validation_result(snapshot["core"], snapshot["matrix"], None)
            result["cache_scope"] = "IMMUTABLE_PINNED_STRUCTURAL_PROOF_ONLY"
            result["structural_proof_sha256"] = seal
        self._record("sara.ccro.admission", correlation, result)
        self._verify_operation_integrity(result)
        # For actual admission, missing live evidence is not verification.
        # Preserve the older explicit-audit contract and injected fallback.
        if result.get("trace_integrity") is not True or result.get("provenance_integrity") is not True:
            result["valid"] = False
            result["status"] = "BLOCKED"
            result.setdefault("findings", []).append({
                "code": "CCRO_LIVE_INTEGRITY_REQUIRED",
                "message": "Mesh admission requires affirmative live trace and provenance verification.",
            })
        return result

    def _validation_result(self, validation: dict[str, Any], matrix: dict[str, Any], reason: str | None) -> dict[str, Any]:
        # No result references private mutable state or another request's proof.
        valid = bool(validation.get("valid") and matrix.get("valid") and self._dependency_pin_valid and reason is None)
        description = self.describe()
        result = {
            "valid": valid,
            "status": "PASS" if valid else "BLOCKED",
            "findings": json.loads(self._canonical_bytes(validation.get("findings", []))),
            "counts": json.loads(self._canonical_bytes(validation.get("counts", {}))),
            "coverage_state": description["coverage_state"],
            "blocked_root_slots": description["blocked_root_slots"],
            "foundation_count": description["foundation_count"],
            "genealogy_record_count": description["genealogy_record_count"],
            "cross_foundation_relation_count": description["cross_foundation_relation_count"],
            "model_hash_sha256": self._model_hash,
            "package_version": CCRO_PACKAGE_VERSION,
            "commit_pin_state": self._pin_state,
            "artifact_pin_state": self._artifact_pin_state,
            "artifact_sha256": self._artifact_hash,
            "dependency_pin_valid": self._dependency_pin_valid and reason != "CCRO_DEPENDENCY_PIN_INVALID",
            "package_record_valid": self._package_record_valid and reason != "CCRO_DEPENDENCY_PIN_INVALID",
            "matrix": json.loads(self._canonical_bytes(matrix)),
            "source_ref_blob_hashes_verified_in_sara": False,
            "state_mutated": False,
            "validation_scope": "STRUCTURAL_CCRO_CONTRACT_ONLY; NOT_GLOBAL_SEMANTIC_VALIDATION",
        }
        if not matrix.get("valid"):
            result["findings"].append({
                "code": "CCRO_MATRIX_CONSTITUTION_INVALID",
                "message": "Matrix, three cycles and bounded nested foundation review must pass before admission.",
            })
        if reason is not None or not self._dependency_pin_valid:
            reason = reason or "CCRO_DEPENDENCY_PIN_INVALID"
            result["reason"] = reason
            result["findings"].append({"code": reason, "message": "Pinned immutable proof input failed; explicit review required."})
        return result

    def _contract_ready(self) -> bool:
        return bool(
            self.available
            and self._validation
            and self._validation.get("valid")
            and self._dependency_pin_valid
            and self._validate_matrix().get("valid")
        )

    def validate_transition(
        self, current_state: Any, next_state: Any, evidence: Any,
        *, correlation_id: str | None = None,
    ) -> dict[str, Any]:
        correlation = correlation_id or str(uuid4())
        if not self._contract_ready():
            result = {"valid": False, "status": "BLOCKED", "reason": "CCRO_CONTRACT_NOT_READY", "state_mutated": False}
        else:
            state_machine = self._model["domain_registry"]["generation_contract"]["knowledge_state_machine"]
            validation = validate_knowledge_state_transition(state_machine, current_state, next_state, evidence)
            result = {
                **validation,
                "status": "ALLOWED_BY_CONTRACT" if validation.get("valid") else "BLOCKED",
                "state_mutated": False,
                "persisted": False,
                "validation_scope": "ONE_ADJACENT_EPISTEMIC_TRANSITION",
            }
        self._record("sara.ccro.transition", correlation, result)
        self._verify_operation_integrity(result)
        return result

    def validate_reopening(
        self, current_state: Any, target_state: Any, reason: Any, provenance_refs: Any,
        *, correlation_id: str | None = None,
    ) -> dict[str, Any]:
        correlation = correlation_id or str(uuid4())
        if not self._contract_ready():
            result = {"valid": False, "status": "BLOCKED", "reason": "CCRO_CONTRACT_NOT_READY", "state_mutated": False}
        else:
            state_machine = self._model["domain_registry"]["generation_contract"]["knowledge_state_machine"]
            validation = validate_knowledge_state_reopening(
                state_machine, current_state, target_state, reason, provenance_refs
            )
            result = {
                **validation,
                "status": "REOPENING_ALLOWED_BY_CONTRACT" if validation.get("valid") else "BLOCKED",
                "state_mutated": False,
                "persisted": False,
                "history_policy": "APPEND_ONLY",
                "validation_scope": "SCOPED_REOPENING_ONLY",
            }
        self._record("sara.ccro.reopen", correlation, result)
        self._verify_operation_integrity(result)
        return result

    def _record(self, operation: str, correlation_id: str, result: dict[str, Any]) -> None:
        if self._trace is None:
            return
        digest = hashlib.sha256(
            json.dumps(result, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
        ).hexdigest()
        self._trace.log({
            "event": "ccro_domain_operation",
            "operation": operation,
            "correlation_id": correlation_id,
            "valid": bool(result.get("valid")),
            "status": result.get("status"),
            "model_hash_sha256": self._model_hash,
            "result_hash_sha256": digest,
            "state_mutated": False,
            "source": self.NAME,
        })

    def emit_trace(self, ctx) -> None:
        if hasattr(ctx, "record"):
            ctx.record(
                CyclePhase.GOVERNANCE.value,
                self.NAME,
                self.available and bool(self._validation and self._validation.get("valid")),
                status=self.STATUS.value,
                model_hash_sha256=self._model_hash,
                coverage_state=self.describe().get("coverage_state"),
                commit_pin_state=self._pin_state,
            )
