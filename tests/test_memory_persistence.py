import json
from types import SimpleNamespace

import pytest

from sara.memory.regenerative_memory import RegenerativeMemory
from sara.memory.temporal_vector_db import TemporalVectorDB
from sara.regeneration.regenerative_loop import RegenerativeLoop
from sara.security.emergency_rollback import EmergencyRollback


def test_regenerative_memory_round_trip_is_atomic_and_integrity_checked(tmp_path):
    path = tmp_path / "memory.json"
    source = RegenerativeMemory(persist_path=str(path))
    source.store({"cycle": "c1", "state": "alpha"}, label="c1")
    assert source.persist_if_configured() is True
    assert path.exists()

    restored = RegenerativeMemory(persist_path=str(path))
    assert restored.load_if_configured() is True
    assert restored.latest().state == {"cycle": "c1", "state": "alpha"}
    assert restored.verify_integrity() is True


def test_regenerative_memory_rejects_tampered_state(tmp_path):
    path = tmp_path / "memory.json"
    source = RegenerativeMemory()
    source.store({"cycle": "c1", "state": "alpha"})
    source.persist(str(path))
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload[0]["state"]["state"] = "tampered"
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="REGN_MEMORY_INTEGRITY_FAILED"):
        RegenerativeMemory().load(str(path))


def test_temporal_vector_db_round_trip_and_integrity(tmp_path):
    path = tmp_path / "temporal.json"
    source = TemporalVectorDB(persist_path=str(path))
    rid = source.insert({"cycle_id": "c1", "state": "alpha"}, vector=[1.0, 0.0])
    assert source.persist_if_configured() is True

    restored = TemporalVectorDB(persist_path=str(path))
    assert restored.load_if_configured() is True
    record = restored.by_id(rid)
    assert record is not None
    assert restored.verify_record(rid) is True
    assert record.vector == [1.0, 0.0]


def test_temporal_vector_db_rejects_missing_integrity(tmp_path):
    path = tmp_path / "temporal.json"
    path.write_text(json.dumps([{
        "id": "x", "data": {}, "ts": "2026-01-01T00:00:00Z",
        "inserted_at": "2026-01-01T00:00:00Z", "vector": None
    }]), encoding="utf-8")

    with pytest.raises(ValueError, match="TEMPORAL_VECTOR_INTEGRITY_MISSING"):
        TemporalVectorDB().load(str(path))


def _recording_context():
    records = []

    def record(phase, module, success, **info):
        records.append({
            "phase": phase,
            "module": module,
            "success": success,
            **info,
        })

    ctx = SimpleNamespace(
        cycle_id="cycle-durability-test",
        input={"value": "before"},
        current={"value": "after"},
        record=record,
    )
    return ctx, records


def test_regenerative_loop_marks_unconfigured_file_persistence_pending():
    loop = object.__new__(RegenerativeLoop)
    loop._memory = RegenerativeMemory()
    loop._temporal = TemporalVectorDB()
    ctx, records = _recording_context()
    cycle = {"phases": {}}

    loop._phase_persistence(ctx, cycle, 0, SimpleNamespace(metrics={}))

    evidence = cycle["phases"]["persistence"]
    assert evidence["stored_in_memory"] is True
    assert evidence["file_persistence_complete"] is False
    assert evidence["storage_scope"] == "PROCESS_LOCAL"
    assert evidence["persistence_status"] == "PENDING_INFRASTRUCTURE"
    assert evidence["restart_recovery_status"] == "NOT_VERIFIED"
    assert records[-1]["success"] is False


def test_regenerative_loop_reports_partial_file_persistence_without_false_green(tmp_path):
    loop = object.__new__(RegenerativeLoop)
    loop._memory = RegenerativeMemory(persist_path=str(tmp_path / "memory.json"))
    loop._temporal = TemporalVectorDB()
    ctx, records = _recording_context()
    cycle = {"phases": {}}

    loop._phase_persistence(ctx, cycle, 0, SimpleNamespace(metrics={}))

    evidence = cycle["phases"]["persistence"]
    assert evidence["memory_persisted"] is True
    assert evidence["temporal_persisted"] is False
    assert evidence["storage_scope"] == "MIXED"
    assert evidence["persistence_status"] == "PARTIAL"
    assert records[-1]["success"] is False


def test_regenerative_loop_reports_file_writes_and_fresh_instance_reload(tmp_path):
    memory_path = tmp_path / "memory.json"
    temporal_path = tmp_path / "temporal.json"
    loop = object.__new__(RegenerativeLoop)
    loop._memory = RegenerativeMemory(persist_path=str(memory_path))
    loop._temporal = TemporalVectorDB(persist_path=str(temporal_path))
    ctx, records = _recording_context()
    cycle = {"phases": {}}

    loop._phase_persistence(ctx, cycle, 0, SimpleNamespace(metrics={}))

    evidence = cycle["phases"]["persistence"]
    assert evidence["file_persistence_complete"] is True
    assert evidence["storage_scope"] == "FILE_BACKED"
    assert evidence["persistence_status"] == "FILE_PERSISTED"
    assert evidence["restart_recovery_status"] == "NOT_VERIFIED"
    assert records[-1]["success"] is True

    restored_memory = RegenerativeMemory(persist_path=str(memory_path))
    restored_temporal = TemporalVectorDB(persist_path=str(temporal_path))
    assert restored_memory.load_if_configured() is True
    assert restored_temporal.load_if_configured() is True
    assert restored_memory.latest().state["state"] == {"value": "after"}
    assert restored_temporal.count() == 1


def test_regenerative_loop_marks_process_local_snapshot_durability_pending():
    loop = object.__new__(RegenerativeLoop)
    loop._rollback = EmergencyRollback()
    ctx, records = _recording_context()
    cycle = {"phases": {}}

    loop._phase_snapshot(ctx, cycle, 0)

    evidence = cycle["phases"]["snapshot"]
    assert evidence["capture_success"] is True
    assert evidence["durable"] is False
    assert evidence["storage_scope"] == "PROCESS_LOCAL"
    assert evidence["persistence_status"] == "PENDING_INFRASTRUCTURE"
    assert evidence["restart_recovery_status"] == "NOT_IMPLEMENTED"
    restored = loop._rollback.restore(evidence["snapshot_hash"])
    assert restored.restored is True
    assert restored.state["state"] == {"value": "after"}
    assert records[-1]["success"] is True
    assert records[-1]["success_scope"] == "CAPTURE_ONLY"
    assert records[-1]["durability_success"] is False
