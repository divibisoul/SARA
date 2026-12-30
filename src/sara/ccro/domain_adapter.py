"""SARA-owned adapter for the version-pinned CC–RO domain contract.

The adapter validates the canonical model and records evidence through SARA's
existing DecisionTrace and ProvenanceTracker. It does not create a second
ledger, mutate epistemic state, or claim global validation.
"""
from __future__ import annotations

import hashlib
import json
from importlib import metadata
from typing import Any
from uuid import uuid4

from sara.contracts.base import CyclePhase, CycleRole, ModuleStatus
from sara.core.provenance import Provenance

CCRO_SOURCE_COMMIT = "9f28288c71d69919d7edd0ccb79f1dff914ec69f"
CCRO_DISTRIBUTION = "ccro-cycle-engine"

try:
    from ccro_cycle import __version__ as CCRO_PACKAGE_VERSION
    from ccro_cycle import load_relational_core_model
    from ccro_cycle.relational_core import (
        validate_core_model,
        validate_knowledge_state_reopening,
        validate_knowledge_state_transition,
    )
    _CCRO_IMPORT_ERROR: str | None = None
except ImportError as exc:  # Python 3.10 deployments remain explicitly pending.
    CCRO_PACKAGE_VERSION = "unavailable"
    load_relational_core_model = None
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
        self.STATUS = ModuleStatus.PENDING_INFRASTRUCTURE

        if load_relational_core_model is None or validate_core_model is None:
            return

        try:
            self._model = load_relational_core_model()
            canonical = json.dumps(
                self._model, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
            self._model_hash = hashlib.sha256(canonical).hexdigest()
            self._validation = validate_core_model(self._model)
            self._installed_commit = self._read_installed_commit()
            self._pin_state = (
                "MATCH" if self._installed_commit == CCRO_SOURCE_COMMIT
                else "MISMATCH" if self._installed_commit
                else "UNVERIFIED"
            )
            if self._validation.get("valid") and self._pin_state == "MATCH":
                self.STATUS = ModuleStatus.IMPLEMENTED
                if self._provenance is not None:
                    self._provenance.register(
                        entity="CCRO_RELATIONAL_CORE",
                        provenance=Provenance.RECONSTRUCTED,
                        evidence=self._model_hash,
                        source=f"{CCRO_DISTRIBUTION}@{CCRO_SOURCE_COMMIT}",
                    )
            else:
                self.STATUS = ModuleStatus.IN_PROGRESS
        except Exception as exc:
            self._load_error = f"{type(exc).__name__}: {exc}"
            self.STATUS = ModuleStatus.IN_PROGRESS

    @staticmethod
    def _read_installed_commit() -> str | None:
        try:
            raw = metadata.distribution(CCRO_DISTRIBUTION).read_text("direct_url.json")
            if not raw:
                return None
            payload = json.loads(raw)
            return payload.get("vcs_info", {}).get("commit_id")
        except (metadata.PackageNotFoundError, json.JSONDecodeError, OSError, AttributeError):
            return None

    @property
    def available(self) -> bool:
        return self._model is not None and self._validation is not None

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

        validation = validate_core_model(self._model)
        description = self.describe()
        result = {
            "valid": bool(validation.get("valid")) and self._pin_state == "MATCH",
            "status": "PASS" if validation.get("valid") and self._pin_state == "MATCH" else "BLOCKED",
            "findings": list(validation.get("findings", [])),
            "counts": validation.get("counts", {}),
            "coverage_state": description["coverage_state"],
            "blocked_root_slots": description["blocked_root_slots"],
            "foundation_count": description["foundation_count"],
            "genealogy_record_count": description["genealogy_record_count"],
            "cross_foundation_relation_count": description["cross_foundation_relation_count"],
            "model_hash_sha256": self._model_hash,
            "package_version": CCRO_PACKAGE_VERSION,
            "commit_pin_state": self._pin_state,
            "source_ref_blob_hashes_verified_in_sara": False,
            "state_mutated": False,
            "validation_scope": "STRUCTURAL_CCRO_CONTRACT_ONLY; NOT_GLOBAL_SEMANTIC_VALIDATION",
        }
        if self._pin_state != "MATCH":
            result["findings"].append({
                "code": "CCRO_DEPENDENCY_COMMIT_MISMATCH" if self._pin_state == "MISMATCH" else "CCRO_DEPENDENCY_COMMIT_UNVERIFIED",
                "message": "Installed CC–RO package commit must match the immutable source pin before this capability is admitted.",
            })
        self._record("sara.ccro.validate", correlation, result)
        self._verify_operation_integrity(result)
        return result

    def _contract_ready(self) -> bool:
        return bool(
            self.available
            and self._validation
            and self._validation.get("valid")
            and self._pin_state == "MATCH"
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
