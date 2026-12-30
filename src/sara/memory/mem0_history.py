"""Derived version-history witness using exact recovered Mem0 SQLiteManager.

No external memory service, LLM, embedding, telemetry, user content or durable
second database. RegenerativeMemory remains authoritative.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import types
from typing import Any, Sequence

from sara.infra.hashing import hash_json, short_hash

MEM0_SOURCE_PIN = "abb81c88e1f738a8117d8293530fbc31a5ef8fd9"
MEM0_STORAGE_SHA256 = "5f5ecdadd2b260fd14f36a0f338336eb760275465dd1056a99a47e1ef07702bd"
MAX_VERSIONS = 512
_SCOPE = "sara-regenerative-memory-derived-history"


def _original_storage() -> type:
    source = Path(__file__).resolve().parent / "_vendor/mem0_storage.py"
    raw = source.read_bytes()
    if hashlib.sha256(raw).hexdigest() != MEM0_STORAGE_SHA256:
        raise ValueError("MEM0_SOURCE_DIGEST_MISMATCH")
    # Load only the verified original stdlib storage module. Importing the
    # Mem0 package would activate unrelated SDK/embedding dependencies.
    module = types.ModuleType("sara_verified_mem0_storage")
    module.__file__ = str(source)
    exec(compile(raw, str(source), "exec"), module.__dict__)
    return module.SQLiteManager


def project_versions(versions: Sequence[Any], *, durable_readback: bool, target_id: int) -> dict:
    """Witness every retained version, using Mem0's original batch/query/close.

    F-MEM0-01 canonical genealogy is not copied into a second authority.
    P: observe full retained chain by stable metadata. L: exact continuity and
    round-trip correspondence, no implicit truncation. R: reject/mark any
    missing ancestor, wrong hash or mismatched projected record.
    """
    if not versions or len(versions) > MAX_VERSIONS:
        raise ValueError("MEM0_HISTORY_BOUND_OR_EMPTY")
    expected = []
    previous = None
    for index, version in enumerate(versions, 1):
        if type(version.id) is not int or version.id != index or not isinstance(version.state, dict):
            raise ValueError("MEM0_HISTORY_GENEALOGY_INVALID")
        if short_hash(version.state) != version.integrity:
            raise ValueError("MEM0_HISTORY_CANONICAL_INTEGRITY_INVALID")
        # Metadata only: no state, text, label, user/session identity, or payload.
        current = json.dumps({
            "version_id": version.id,
            "legacy_integrity": version.integrity,
            "state_sha256": hash_json(version.state),
            "label_sha256": hash_json(version.label),
            "canonical_timestamp": version.ts,
        }, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
        expected.append({
            "memory_id": _SCOPE,
            "old_memory": previous,
            "new_memory": current,
            "event": "ADD" if index == 1 else "UPDATE",
            "created_at": version.ts,
            "updated_at": version.ts,
            "is_deleted": 0,
            "actor_id": "RegenerativeMemory",
            "role": "system",
        })
        previous = current
    if target_id < 1 or target_id > len(expected):
        raise ValueError("MEM0_HISTORY_TARGET_MISSING")
    storage = _original_storage()(":memory:")
    try:
        storage.batch_add_history(expected)
        actual = storage.get_history(_SCOPE)
        # Physical SQLite UUID and wall-clock tie order are not logical identity.
        # Sort strictly by canonical version ID, then compare every value.
        actual.sort(key=lambda row: json.loads(row["new_memory"])["version_id"])
        if len(actual) != len(expected):
            raise ValueError("MEM0_HISTORY_COUNT_MISMATCH")
        for a, e in zip(actual, expected):
            if any(a.get(key) != value for key, value in e.items()):
                raise ValueError("MEM0_HISTORY_READBACK_MISMATCH")
        if len({row["id"] for row in actual}) != len(actual):
            raise ValueError("MEM0_HISTORY_ROW_ID_MISMATCH")
        return {
            "status": "VERIFIED",
            "source_pin": MEM0_SOURCE_PIN,
            "source_sha256": MEM0_STORAGE_SHA256,
            "mechanism": "Mem0.SQLiteManager.batch_add_history/get_history",
            "version_count": len(actual),
            "target_version_id": target_id,
            "chain_sha256": hash_json(expected),
            "first_version_id": 1,
            "last_version_id": len(actual),
            "canonical_storage": "READBACK_VERIFIED" if durable_readback else "PROCESS_MEMORY_ONLY",
            "projection_storage": "EPHEMERAL_SQLITE_DERIVED_METADATA_ONLY",
            "scope": "CANONICAL_HISTORY_CORRESPONDENCE_NOT_SEMANTIC_MEMORY_OR_AUTHORIZATION",
        }
    finally:
        storage.close()
