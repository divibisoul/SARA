"""SARA — Memória: RegenerativeMemory (versionada).
Status: IMPLEMENTED
"""
from __future__ import annotations
import copy
import json
import os
import threading
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import Any, Optional
from sara.contracts.base import ModuleStatus, CycleRole, CyclePhase
from sara.infra.hashing import short_hash
from sara.infra.clock import now_iso
from sara.memory.mem0_history import MEM0_SOURCE_PIN, MAX_VERSIONS, project_versions


@dataclass
class VersionRecord:
    id: int
    label: str
    state: dict
    ts: str
    integrity: str


class RegenerativeMemory:
    NAME = "RegenerativeMemory"
    VERSION = "2.0"
    STATUS = ModuleStatus.IMPLEMENTED
    ROLE = CycleRole.MEMORY
    DEPENDENCIES = ()
    CYCLE_PHASES = (CyclePhase.PERSISTENCE,)

    def __init__(self, persist_path: str | None = None) -> None:
        self._versions: list[VersionRecord] = []
        self._counter = 0
        self._persist_path = (persist_path or os.getenv("SARA_MEMORY_PERSIST_PATH", "")).strip() or None
        self._lock = threading.RLock()
        self._mem0_enabled = os.getenv("SARA_MEM0_HISTORY_PROJECTION", "").strip() == "1"
        self._mem0_receipt = self._projection_status("AWAITING_PROJECTION" if self._mem0_enabled else "OPTION_DISABLED")

    def describe(self) -> dict:
        return {
            "name": self.NAME, "version": self.VERSION,
            "status": self.STATUS.value, "role": self.ROLE.value,
            "dependencies": list(self.DEPENDENCIES),
            "phases": [p.value for p in self.CYCLE_PHASES],
            "versions": len(self._versions),
            "latest_integrity": self._versions[-1].integrity if self._versions else None,
            "integrity_valid": self.verify_integrity(),
            "history_integrity_valid": self.verify_history_integrity(),
            "mem0_history_projection": self.mem0_history_status(),
            "persistence_enabled": self._persist_path is not None,
            "persistence_path": self._persist_path,
        }

    def store(self, state: dict, label: str = "") -> VersionRecord:
        with self._lock:
            if not isinstance(state, dict):
                raise ValueError("REGN_MEMORY_STATE_INVALID")
            snapshot = copy.deepcopy(state)
            integrity = short_hash(snapshot)
            self._counter += 1
            v = VersionRecord(
                id=self._counter,
                label=label,
                state=snapshot,
                ts=now_iso(),
                integrity=integrity,
            )
            self._versions.append(v)
            self._invalidate_projection()
            return copy.deepcopy(v)

    def get(self, version_id: int) -> Optional[VersionRecord]:
        with self._lock:
            for v in self._versions:
                if v.id == version_id:
                    return copy.deepcopy(v)
            return None

    def latest(self) -> Optional[VersionRecord]:
        with self._lock:
            return copy.deepcopy(self._versions[-1]) if self._versions else None

    def diff(self, v1_id: int, v2_id: int) -> dict:
        v1 = self.get(v1_id)
        v2 = self.get(v2_id)
        if not v1 or not v2:
            return {"error": "version_not_found"}
        paths1 = self._flatten(v1.state)
        paths2 = self._flatten(v2.state)
        keys1, keys2 = set(paths1), set(paths2)
        changed = sorted(k for k in keys1 & keys2 if paths1[k] != paths2[k])
        return {
            "same_integrity": v1.integrity == v2.integrity,
            "v1_len": len(str(v1.state)),
            "v2_len": len(str(v2.state)),
            "lost": sorted(keys1 - keys2),
            "added": sorted(keys2 - keys1),
            "changed": changed,
            "kept": sorted((keys1 & keys2) - set(changed)),
        }

    @staticmethod
    def _flatten(obj: Any, prefix: str = "") -> dict[str, Any]:
        out: dict[str, Any] = {}
        if isinstance(obj, dict):
            for key, value in obj.items():
                path = f"{prefix}.{key}" if prefix else str(key)
                if isinstance(value, (dict, list)):
                    out.update(RegenerativeMemory._flatten(value, path))
                else:
                    out[path] = value
        elif isinstance(obj, list):
            for idx, value in enumerate(obj):
                path = f"{prefix}[{idx}]"
                if isinstance(value, (dict, list)):
                    out.update(RegenerativeMemory._flatten(value, path))
                else:
                    out[path] = value
        else:
            out[prefix or "$"] = obj
        return out

    def verify_integrity(self, version_id: int | None = None) -> bool:
        target = self.get(version_id) if version_id is not None else self.latest()
        if target is None:
            return False
        return short_hash(target.state) == target.integrity

    def trail(self) -> list[VersionRecord]:
        with self._lock:
            return copy.deepcopy(self._versions)

    def persist(self, path: str) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        # Snapshot, write and replace must remain one critical section in a
        # single process, otherwise an older writer may overwrite a later one.
        with self._lock:
            payload = [asdict(v) for v in self._versions]
            tmp = target.with_name(target.name + ".tmp")
            with tmp.open("w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, target)

    def persist_if_configured(self) -> bool:
        # Optional witness never writes or replaces canonical history. Serialize
        # readback with existing store/persist lock so a newer version cannot
        # be confused with the file snapshot that was actually written.
        if not self._mem0_enabled:
            if not self._persist_path:
                return False
            self.persist(self._persist_path)
            return True
        with self._lock:
            persisted = bool(self._persist_path)
            if persisted:
                self.persist(self._persist_path)
            if self._versions:
                self.mem0_history_receipt(self._versions[-1].id, canonical_persisted=persisted)
            return persisted

    @staticmethod
    def _decode_versions(payload: Any) -> list[VersionRecord]:
        if not isinstance(payload, list):
            raise ValueError("REGN_MEMORY_GENEALOGY_INVALID")
        loaded = [VersionRecord(**p) for p in payload]
        if any(not isinstance(v.state, dict) or short_hash(v.state) != v.integrity for v in loaded):
            raise ValueError("REGN_MEMORY_INTEGRITY_FAILED")
        if any(type(v.id) is not int or v.id != index for index, v in enumerate(loaded, 1)):
            raise ValueError("REGN_MEMORY_GENEALOGY_INVALID")
        return loaded

    @staticmethod
    def _projection_status(status: str) -> dict:
        return {"status": status, "source_pin": MEM0_SOURCE_PIN,
                "scope": "CANONICAL_HISTORY_CORRESPONDENCE_NOT_SEMANTIC_MEMORY_OR_AUTHORIZATION"}

    def _invalidate_projection(self) -> None:
        if self._mem0_enabled:
            self._mem0_receipt = self._projection_status("AWAITING_PROJECTION")

    def mem0_history_status(self) -> dict:
        with self._lock:
            return copy.deepcopy(self._mem0_receipt)

    def mem0_history_receipt(self, target_id: int, *, canonical_persisted: bool = False) -> dict:
        """Metadata-only ephemeral witness, independent of canonical success."""
        with self._lock:
            if not self._mem0_enabled:
                return self.mem0_history_status()
            if not self._versions or len(self._versions) > MAX_VERSIONS:
                self._mem0_receipt = self._projection_status("BOUND_EXCEEDED" if self._versions else "AWAITING_PROJECTION")
                return self.mem0_history_status()
            try:
                if canonical_persisted:
                    if not self._persist_path:
                        raise ValueError("CANONICAL_PATH_UNAVAILABLE")
                    with open(self._persist_path, "rb") as f:
                        raw = f.read((16 << 20) + 1)
                    if len(raw) > 16 << 20:
                        raise ValueError("CANONICAL_READBACK_BOUND_EXCEEDED")
                    if self._decode_versions(json.loads(raw)) != self._versions:
                        raise ValueError("CANONICAL_READBACK_MISMATCH")
                else:
                    # Bound the proof of process-local records as well; no
                    # raw content leaves SARA and no derived database persists.
                    budget = 16 << 20
                    for v in self._versions:
                        budget -= len(json.dumps(v.state, sort_keys=True, default=str).encode("utf-8"))
                        if budget < 0:
                            raise ValueError("CANONICAL_PROJECTION_BOUND_EXCEEDED")
                self._mem0_receipt = project_versions(self._versions, durable_readback=canonical_persisted, target_id=target_id)
            except Exception as exc:
                self._mem0_receipt = self._projection_status("UNCONFIRMED")
                self._mem0_receipt["failure_type"] = type(exc).__name__
            return self.mem0_history_status()

    def load(self, path: str) -> None:
        with open(path, "r", encoding="utf-8") as f:
            payload = json.load(f)
        loaded = self._decode_versions(payload)
        with self._lock:
            self._versions = loaded
            self._counter = len(loaded)
            self._invalidate_projection()

    def verify_history_integrity(self) -> bool:
        with self._lock:
            return all(type(v.id) is int and v.id == index and isinstance(v.state, dict)
                       and short_hash(v.state) == v.integrity
                       for index, v in enumerate(self._versions, 1))

    def load_if_configured(self) -> bool:
        if not self._persist_path or not Path(self._persist_path).exists():
            return False
        if not self._mem0_enabled:
            self.load(self._persist_path)
            return True
        with self._lock:
            self.load(self._persist_path)
            if self._versions:
                self.mem0_history_receipt(self._versions[-1].id, canonical_persisted=True)
            return True

    def emit_trace(self, ctx) -> None:
        if hasattr(ctx, "record"):
            ctx.record("persistence", self.NAME, True,
                       total_versions=len(self._versions))