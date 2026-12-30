"""Append-only continuity records built on SARA's existing RegenerativeMemory.

This module is an index/contract over the canonical SARA memory authority. It
does not create a second database or replace RegenerativeMemory.
"""
from __future__ import annotations

import copy
import json
import threading
from datetime import UTC, datetime
from typing import Any, Mapping

from sara.contracts.base import CyclePhase, CycleRole, ModuleStatus
from sara.memory.regenerative_memory import RegenerativeMemory


OPEN_STATUSES = frozenset({"OPEN", "IN_PROGRESS", "BLOCKED", "WAITING"})
CLOSED_STATUSES = frozenset({"COMPLETED", "CANCELLED"})
VALID_STATUSES = OPEN_STATUSES | CLOSED_STATUSES
SCHEMA_VERSION = "1.0.0"


class ContinuityLedgerError(RuntimeError):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        status: int = 422,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.details = details or {}


class ContinuityLedger:
    """Stable task identity, append-only revisions, scoped recovery and evidence."""

    NAME = "ContinuityLedger"
    VERSION = "1.0.0"
    STATUS = ModuleStatus.IMPLEMENTED
    ROLE = CycleRole.MEMORY
    DEPENDENCIES = ("RegenerativeMemory",)
    CYCLE_PHASES = (CyclePhase.PERSISTENCE,)

    def __init__(
        self,
        memory: RegenerativeMemory,
        *,
        loaded_from_persistent_store: bool = False,
    ) -> None:
        if memory is None:
            raise ValueError("CONTINUITY_MEMORY_AUTHORITY_REQUIRED")
        self._memory = memory
        self._loaded_from_persistent_store = bool(loaded_from_persistent_store)
        self._lock = threading.RLock()

    @staticmethod
    def _required_text(record: Mapping[str, Any], key: str, limit: int = 1024) -> str:
        value = record.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ContinuityLedgerError(
                f"CONTINUITY_{key.upper()}_REQUIRED",
                f"'{key}' must be a non-empty string.",
            )
        value = value.strip()
        if len(value) > limit:
            raise ContinuityLedgerError(
                f"CONTINUITY_{key.upper()}_TOO_LONG",
                f"'{key}' exceeds {limit} characters.",
            )
        return value

    @staticmethod
    def _string_list(record: Mapping[str, Any], key: str, *, required: bool = False) -> list[str]:
        value = record.get(key, [])
        if value is None:
            value = []
        if not isinstance(value, list):
            raise ContinuityLedgerError(
                f"CONTINUITY_{key.upper()}_MUST_BE_ARRAY",
                f"'{key}' must be an array of strings.",
            )
        if required and not value:
            raise ContinuityLedgerError(
                f"CONTINUITY_{key.upper()}_REQUIRED",
                f"'{key}' must contain at least one item.",
            )
        if len(value) > 100:
            raise ContinuityLedgerError(
                f"CONTINUITY_{key.upper()}_TOO_LARGE",
                f"'{key}' exceeds 100 items.",
            )
        result: list[str] = []
        for item in value:
            if not isinstance(item, str) or not item.strip():
                raise ContinuityLedgerError(
                    f"CONTINUITY_{key.upper()}_INVALID_ITEM",
                    f"'{key}' items must be non-empty strings.",
                )
            result.append(item.strip())
        return result

    def _latest_records(
        self,
        *,
        snapshot_at: str | None = None,
    ) -> dict[tuple[str, str, str], tuple[Any, dict[str, Any]]]:
        latest: dict[tuple[str, str, str], tuple[Any, dict[str, Any]]] = {}
        ancestry: dict[tuple[str, str, str], tuple[Any, dict[str, Any]]] = {}
        for version in self._memory.trail():
            if not version.label.startswith("continuity:"):
                continue
            if not self._memory.verify_integrity(version.id):
                raise ContinuityLedgerError(
                    "CONTINUITY_INTEGRITY_FAILED",
                    f"Continuity version {version.id} failed integrity verification.",
                    status=503,
                    details={"version_id": version.id},
                )
            state = version.state
            if not isinstance(state, dict) or state.get("schema_version") != SCHEMA_VERSION:
                raise ContinuityLedgerError(
                    "CONTINUITY_RECORD_CORRUPT",
                    f"Continuity version {version.id} has an unsupported record schema.",
                    status=503,
                    details={"version_id": version.id},
                )
            key = (
                str(state.get("scope_user", "")),
                str(state.get("scope_agent", "")),
                str(state.get("record_id", "")),
            )
            if not all(key):
                raise ContinuityLedgerError(
                    "CONTINUITY_RECORD_CORRUPT",
                    f"Continuity version {version.id} has incomplete identity scope.",
                    status=503,
                    details={"version_id": version.id},
                )
            current = ancestry.get(key)
            revision = state.get("revision")
            expected_revision = current[1]["revision"] + 1 if current else 1
            expected_parent = current[0].id if current else None
            if (type(revision) is not int or revision != expected_revision
                    or state.get("previous_version_id") != expected_parent
                    or version.label != f"continuity:{key[2]}:{revision}"):
                raise ContinuityLedgerError(
                    "CONTINUITY_GENEALOGY_INVALID",
                    f"Continuity revision genealogy invalid at version {version.id}.",
                    status=503, details={"version_id": version.id},
                )
            try:
                updated_at = datetime.fromisoformat(state["updated_at"].replace("Z", "+00:00"))
                if updated_at.tzinfo is None:
                    raise ValueError("timezone required")
            except (KeyError, TypeError, AttributeError, ValueError) as exc:
                raise ContinuityLedgerError("CONTINUITY_RECORD_CORRUPT", "Invalid revision timestamp.", status=503) from exc
            if current and updated_at < datetime.fromisoformat(current[1]["updated_at"].replace("Z", "+00:00")):
                raise ContinuityLedgerError("CONTINUITY_GENEALOGY_INVALID", "Continuity revision genealogy timestamp regressed.", status=503)
            ancestry[key] = (version, state)
            if snapshot_at is None or updated_at <= datetime.fromisoformat(snapshot_at.replace("Z", "+00:00")):
                latest[key] = (version, copy.deepcopy(state))
        return latest

    def record(self, record: Mapping[str, Any], *, require_durable: bool = True) -> dict[str, Any]:
        if not isinstance(record, Mapping):
            raise ContinuityLedgerError("CONTINUITY_RECORD_MUST_BE_OBJECT", "record must be a JSON object.")
        record_id = self._required_text(record, "record_id", 256)
        scope_user = self._required_text(record, "scope_user", 256)
        scope_agent = self._required_text(record, "scope_agent", 128)
        key = (scope_user, scope_agent, record_id)
        with self._lock:
            now = datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")
            persistence = self._memory.describe()
            if require_durable and not persistence.get("persistence_enabled"):
                raise ContinuityLedgerError(
                    "CONTINUITY_PERSISTENCE_NOT_CONFIGURED",
                    "SARA_MEMORY_PERSIST_PATH is required for durable continuity records.",
                    status=503,
                    details={"storage_scope": "PROCESS_LOCAL", "record_written": False},
                )

            latest = self._latest_records().get(key)
            previous = latest[1] if latest else None

            def text_value(field: str, limit: int) -> str:
                if field in record:
                    return self._required_text(record, field, limit)
                if previous and isinstance(previous.get(field), str) and previous[field].strip():
                    return previous[field]
                return self._required_text(record, field, limit)

            title = text_value("title", 1024)
            source = text_value("source", 512)
            next_action = text_value("next_action", 2048)
            completion_condition = text_value("completion_condition", 2048)

            status = str(record.get("status", previous.get("status", "OPEN") if previous else "OPEN")).strip().upper()
            if status not in VALID_STATUSES:
                raise ContinuityLedgerError("CONTINUITY_STATUS_INVALID", f"Unsupported continuity status: {status}.")

            if "last_confirmed_state" in record:
                last_state = record.get("last_confirmed_state")
            elif previous:
                last_state = copy.deepcopy(previous.get("last_confirmed_state"))
            else:
                raise ContinuityLedgerError(
                    "CONTINUITY_LAST_STATE_REQUIRED",
                    "last_confirmed_state must be supplied explicitly; use null only when no state has been observed.",
                )
            try:
                json.dumps(last_state, ensure_ascii=False)
            except (TypeError, ValueError) as exc:
                raise ContinuityLedgerError(
                    "CONTINUITY_LAST_STATE_NOT_JSON",
                    "last_confirmed_state must be JSON-serializable.",
                ) from exc

            relation_context = (
                copy.deepcopy(record.get("relation_context"))
                if "relation_context" in record
                else copy.deepcopy(previous.get("relation_context")) if previous else None
            )
            try:
                json.dumps(relation_context, ensure_ascii=False)
            except (TypeError, ValueError) as exc:
                raise ContinuityLedgerError(
                    "CONTINUITY_RELATION_CONTEXT_NOT_JSON",
                    "relation_context must be JSON-serializable.",
                ) from exc

            def list_value(field: str, *, cumulative: bool = False) -> list[str]:
                incoming = self._string_list(record, field) if field in record else []
                prior = list(previous.get(field, [])) if previous else []
                if cumulative:
                    return list(dict.fromkeys(prior + incoming))
                return incoming if field in record else prior

            evidence_refs = list_value("evidence_refs", cumulative=True)
            dependencies = list_value("dependencies")
            blockers = list_value("blockers")
            closure_evidence = list_value("closure_evidence", cumulative=True)

            closed_by = str(record.get("closed_by", previous.get("closed_by", "") if previous else "")).strip()
            reopen_reason = str(record.get("reopen_reason", "")).strip()
            if status in CLOSED_STATUSES and (not closure_evidence or not closed_by):
                raise ContinuityLedgerError(
                    "CONTINUITY_CLOSURE_EVIDENCE_REQUIRED",
                    "COMPLETED/CANCELLED requires closure_evidence and closed_by.",
                )
            if previous and previous.get("status") in CLOSED_STATUSES and status != previous.get("status") and not reopen_reason:
                raise ContinuityLedgerError(
                    "CONTINUITY_REOPEN_REASON_REQUIRED",
                    "Changing a closed record requires an explicit reopen_reason.",
                )

            def optional_text(field: str) -> str | None:
                if field in record:
                    value = record.get(field)
                    if value is None:
                        return None
                    if not isinstance(value, str):
                        raise ContinuityLedgerError(
                            f"CONTINUITY_{field.upper()}_INVALID",
                            f"'{field}' must be a string or null.",
                        )
                    return value.strip() or None
                if previous:
                    return previous.get(field)
                return None

            revision = int(previous.get("revision", 0)) + 1 if previous else 1
            created_at = previous.get("created_at") if previous else now
            state = {
                "schema_version": SCHEMA_VERSION,
                "record_id": record_id,
                "revision": revision,
                "previous_version_id": latest[0].id if latest else None,
                "scope_user": scope_user,
                "scope_agent": scope_agent,
                "title": title,
                "status": status,
                "source": source,
                "source_ref": optional_text("source_ref"),
                "correlation_id": optional_text("correlation_id"),
                "relation_id": optional_text("relation_id"),
                "relation_context": relation_context,
                "last_confirmed_state": copy.deepcopy(last_state),
                "evidence_refs": evidence_refs,
                "dependencies": dependencies,
                "blockers": blockers,
                "next_action": next_action,
                "completion_condition": completion_condition,
                "closure_evidence": closure_evidence,
                "closed_by": closed_by or None,
                "reopen_reason": reopen_reason or None,
                "created_by": (
                    str(record.get("created_by", previous.get("created_by", scope_agent) if previous else scope_agent)).strip()
                    or scope_agent
                ),
                "updated_by": str(record.get("updated_by", scope_agent)).strip() or scope_agent,
                "created_at": created_at,
                "updated_at": now,
            }
            try:
                json.dumps(state, ensure_ascii=False)
            except (TypeError, ValueError) as exc:
                raise ContinuityLedgerError(
                    "CONTINUITY_RECORD_NOT_JSON",
                    "Continuity record contains non-JSON data.",
                ) from exc

            version = self._memory.store(state, label=f"continuity:{record_id}:{revision}")
            try:
                persisted = self._memory.persist_if_configured()
            except Exception as exc:
                raise ContinuityLedgerError(
                    "CONTINUITY_PERSISTENCE_FAILED",
                    "Record remains process-local; persistent write failed.",
                    status=503,
                    details={"version_id": version.id, "integrity": version.integrity},
                ) from exc
            if require_durable and not persisted:
                raise ContinuityLedgerError(
                    "CONTINUITY_PERSISTENCE_NOT_CONFIGURED",
                    "Persistent write was not available; no durable success is claimed.",
                    status=503,
                    details={"version_id": version.id, "integrity": version.integrity},
                )
            return {
                "record": state,
                "version_id": version.id,
                "integrity": version.integrity,
                "durability_state": "FILE_PERSISTED_NOT_RESTART_VERIFIED" if persisted else "PROCESS_LOCAL_NOT_DURABLE",
                "source_of_truth": "SARA.RegenerativeMemory",
            }

    def recover(
        self,
        *,
        scope_user: str,
        scope_agent: str,
        include_closed: bool = False,
        query: str = "",
        limit: int = 100,
        offset: int = 0,
        snapshot_at: str | None = None,
    ) -> dict[str, Any]:
        scope_user = str(scope_user).strip()
        scope_agent = str(scope_agent).strip()
        if not scope_user or not scope_agent:
            raise ContinuityLedgerError(
                "CONTINUITY_SCOPE_REQUIRED",
                "scope_user and scope_agent are required for isolated recovery.",
            )
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 100:
            raise ContinuityLedgerError("CONTINUITY_LIMIT_INVALID", "limit must be an integer between 1 and 100.")
        if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
            raise ContinuityLedgerError("CONTINUITY_OFFSET_INVALID", "offset must be a non-negative integer.")
        query = str(query).strip().casefold()
        if snapshot_at is None:
            snapshot = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        else:
            if not isinstance(snapshot_at, str) or not snapshot_at.strip():
                raise ContinuityLedgerError("CONTINUITY_SNAPSHOT_INVALID", "snapshot_at must be an ISO-8601 timestamp.")
            try:
                parsed_snapshot = datetime.fromisoformat(snapshot_at.strip().replace("Z", "+00:00"))
            except ValueError as exc:
                raise ContinuityLedgerError("CONTINUITY_SNAPSHOT_INVALID", "snapshot_at must be an ISO-8601 timestamp.") from exc
            if parsed_snapshot.tzinfo is None:
                raise ContinuityLedgerError("CONTINUITY_SNAPSHOT_INVALID", "snapshot_at must include a timezone.")
            snapshot = parsed_snapshot.astimezone(UTC).isoformat().replace("+00:00", "Z")
        with self._lock:
            latest = self._latest_records(snapshot_at=snapshot)
            records = []
            for (user_scope, agent_scope, _), (_, state) in latest.items():
                if user_scope != scope_user or agent_scope != scope_agent:
                    continue
                if not include_closed and state["status"] in CLOSED_STATUSES:
                    continue
                if query:
                    haystack = " ".join([
                        state.get("title", ""),
                        state.get("next_action", ""),
                        state.get("completion_condition", ""),
                        state.get("source", ""),
                        " ".join(state.get("blockers", [])),
                    ]).casefold()
                    if query not in haystack:
                        continue
                records.append(state)
            records.sort(key=lambda item: (datetime.fromisoformat(item["updated_at"].replace("Z", "+00:00")), item["record_id"]), reverse=True)
            page_offset = int(offset)
            selected = records[page_offset:page_offset + int(limit)]
            next_offset = page_offset + len(selected)
            truncated = next_offset < len(records)
            persistence = self._memory.describe()
            return {
                "operation": "sara.continuity.recover",
                "scope": {"scope_user": scope_user, "scope_agent": scope_agent},
                "records": selected,
                "recovered_count": len(selected),
                "total_count": len(records),
                "offset": page_offset,
                "limit": int(limit),
                "snapshot_at": snapshot,
                "truncated": truncated,
                "next_offset": next_offset if truncated else None,
                "integrity_verified": True,
                "durability_state": "FILE_BACKED_LOADED_NOT_RESTART_VERIFIED" if persistence.get("persistence_enabled") and self._loaded_from_persistent_store else (
                    "FILE_BACKED_NOT_RESTART_VERIFIED" if persistence.get("persistence_enabled") else "PROCESS_LOCAL_NOT_DURABLE"
                ),
                "loaded_from_persistent_store": self._loaded_from_persistent_store,
                "source_of_truth": "SARA.RegenerativeMemory",
            }

    def describe(self) -> dict[str, Any]:
        with self._lock:
            latest = self._latest_records()
            states = [item[1]["status"] for item in latest.values()]
            persistence = self._memory.describe()
            return {
                "name": self.NAME,
                "version": self.VERSION,
                "status": self.STATUS.value,
                "role": self.ROLE.value,
                "dependencies": list(self.DEPENDENCIES),
                "phases": [phase.value for phase in self.CYCLE_PHASES],
                "source_of_truth": "SARA.RegenerativeMemory",
                "records": len(latest),
                "open_records": sum(1 for state in states if state in OPEN_STATUSES),
                "closed_records": sum(1 for state in states if state in CLOSED_STATUSES),
                "integrity_valid": True,
                "persistence_enabled": bool(persistence.get("persistence_enabled")),
                "loaded_from_persistent_store": self._loaded_from_persistent_store,
                "durability_state": (
                    "FILE_BACKED_LOADED_NOT_RESTART_VERIFIED"
                    if persistence.get("persistence_enabled") and self._loaded_from_persistent_store
                    else "FILE_BACKED_NOT_RESTART_VERIFIED"
                    if persistence.get("persistence_enabled")
                    else "PROCESS_LOCAL_NOT_DURABLE"
                ),
            }

    def emit_trace(self, ctx: Any) -> None:
        if hasattr(ctx, "record"):
            description = self.describe()
            ctx.record(
                "persistence",
                self.NAME,
                bool(description["integrity_valid"]),
                records=description["records"],
                open_records=description["open_records"],
                durability_state=description["durability_state"],
            )
