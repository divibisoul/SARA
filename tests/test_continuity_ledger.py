import time
import json

import pytest

from sara.memory.continuity_ledger import ContinuityLedger, ContinuityLedgerError
from sara.memory.regenerative_memory import RegenerativeMemory


def _record(**overrides):
    record = {
        "record_id": "task-ccro-001",
        "scope_user": "scope-user-a",
        "scope_agent": "SOUL.N07",
        "title": "Continue federated field integration",
        "status": "OPEN",
        "source": "conversation",
        "source_ref": "turn:current",
        "correlation_id": "corr-continuity-001",
        "last_confirmed_state": {"branch": "feat/soul-field", "stage": "discovery"},
        "evidence_refs": ["github://pull/175"],
        "dependencies": ["SARA continuity contract"],
        "blockers": [],
        "next_action": "connect SARA recovery through N07 proxy",
        "completion_condition": "read-back and regression tests prove recovery",
        "created_by": "SOUL.N07",
        "updated_by": "SOUL.N07",
    }
    record.update(overrides)
    return record


def test_record_requires_durable_storage_by_default():
    memory = RegenerativeMemory()
    ledger = ContinuityLedger(memory)

    with pytest.raises(ContinuityLedgerError, match="SARA_MEMORY_PERSIST_PATH") as exc:
        ledger.record(_record())

    assert exc.value.code == "CONTINUITY_PERSISTENCE_NOT_CONFIGURED"
    assert memory.trail() == []


def test_record_can_explicitly_mark_process_local_state_as_non_durable():
    memory = RegenerativeMemory()
    ledger = ContinuityLedger(memory)

    result = ledger.record(_record(), require_durable=False)

    assert result["durability_state"] == "PROCESS_LOCAL_NOT_DURABLE"
    recovered = ledger.recover(scope_user="scope-user-a", scope_agent="SOUL.N07")
    assert recovered["recovered_count"] == 1
    assert recovered["durability_state"] == "PROCESS_LOCAL_NOT_DURABLE"


def test_append_only_revisions_recover_latest_record_without_losing_history(tmp_path):
    path = tmp_path / "sara-memory.json"
    memory = RegenerativeMemory(persist_path=str(path))
    ledger = ContinuityLedger(memory)

    first = ledger.record(_record())
    second = ledger.record(_record(
        status="IN_PROGRESS",
        last_confirmed_state={"branch": "feat/soul-field", "stage": "sara-api"},
        next_action="add N07 SARAProxy operations",
        evidence_refs=["github://pull/175", "github://sara/continuity-branch"],
    ))
    other_scope = ledger.record(_record(
        record_id="task-other-user",
        scope_user="scope-user-b",
        title="Different user's task",
    ))

    assert first["record"]["revision"] == 1
    assert second["record"]["revision"] == 2
    assert second["record"]["previous_version_id"] == first["version_id"]
    assert other_scope["record"]["scope_user"] == "scope-user-b"
    assert len(memory.trail()) == 3

    recovered = ledger.recover(scope_user="scope-user-a", scope_agent="SOUL.N07")
    assert recovered["recovered_count"] == 1
    assert recovered["records"][0]["record_id"] == "task-ccro-001"
    assert recovered["records"][0]["revision"] == 2
    assert recovered["records"][0]["status"] == "IN_PROGRESS"
    assert recovered["integrity_verified"] is True
    assert recovered["durability_state"] == "FILE_BACKED_NOT_RESTART_VERIFIED"


def test_closed_record_requires_evidence_and_reopening_requires_reason(tmp_path):
    memory = RegenerativeMemory(persist_path=str(tmp_path / "memory.json"))
    ledger = ContinuityLedger(memory)

    with pytest.raises(ContinuityLedgerError) as missing_closure:
        ledger.record(_record(status="COMPLETED"))
    assert missing_closure.value.code == "CONTINUITY_CLOSURE_EVIDENCE_REQUIRED"

    ledger.record(_record())
    ledger.record(_record(
        status="COMPLETED",
        closure_evidence=["test://acceptance-suite-pass"],
        closed_by="SOUL.N07",
    ))
    with pytest.raises(ContinuityLedgerError) as missing_reopen:
        ledger.record(_record(status="OPEN"))
    assert missing_reopen.value.code == "CONTINUITY_REOPEN_REASON_REQUIRED"

    reopened = ledger.record(_record(status="OPEN", reopen_reason="A new dependency reopened the work."))
    assert reopened["record"]["revision"] == 3
    assert reopened["record"]["reopen_reason"]


def test_fresh_memory_instance_reloads_open_tasks_with_integrity(tmp_path):
    path = tmp_path / "sara-memory.json"
    source_memory = RegenerativeMemory(persist_path=str(path))
    source_ledger = ContinuityLedger(source_memory)
    source_ledger.record(_record())

    restored_memory = RegenerativeMemory(persist_path=str(path))
    assert restored_memory.load_if_configured() is True
    restored_ledger = ContinuityLedger(restored_memory, loaded_from_persistent_store=True)

    recovered = restored_ledger.recover(scope_user="scope-user-a", scope_agent="SOUL.N07")
    assert recovered["recovered_count"] == 1
    assert recovered["records"][0]["record_id"] == "task-ccro-001"
    assert recovered["loaded_from_persistent_store"] is True
    assert recovered["durability_state"] == "FILE_BACKED_LOADED_NOT_RESTART_VERIFIED"


def test_tampered_continuity_version_fails_closed(tmp_path):
    memory = RegenerativeMemory(persist_path=str(tmp_path / "memory.json"))
    ledger = ContinuityLedger(memory)
    ledger.record(_record())

    # The current memory authority deliberately returns detached snapshots.
    # An attempted alias mutation must not change the original.
    memory.trail()[0].state["title"] = "tampered"
    assert ledger.recover(scope_user="scope-user-a", scope_agent="SOUL.N07")["records"][0]["title"] == _record()["title"]
    # Corrupt actual persisted bytes; a fresh memory cannot accept them.
    path = tmp_path / "memory.json"
    payload = json.loads(path.read_text())
    payload[0]["state"]["title"] = "tampered"
    path.write_text(json.dumps(payload))
    restored = RegenerativeMemory(persist_path=str(path))
    with pytest.raises(ValueError, match="REGN_MEMORY_INTEGRITY_FAILED"):
        restored.load_if_configured()
    assert restored.trail() == []


def test_last_confirmed_state_must_be_explicit(tmp_path):
    ledger = ContinuityLedger(RegenerativeMemory(persist_path=str(tmp_path / "memory.json")))
    record = _record()
    record.pop("last_confirmed_state")

    with pytest.raises(ContinuityLedgerError) as exc:
        ledger.record(record)
    assert exc.value.code == "CONTINUITY_LAST_STATE_REQUIRED"


def test_update_preserves_omitted_fields_and_accumulates_evidence(tmp_path):
    ledger = ContinuityLedger(RegenerativeMemory(persist_path=str(tmp_path / "memory.json")))
    first = ledger.record(_record(
        status="BLOCKED",
        evidence_refs=["evidence-1"],
        dependencies=["dependency-1"],
        blockers=["waiting-for-peer"],
        source_ref="source-ref-1",
        correlation_id="correlation-1",
        relation_id="relation-user-agent-field-1",
        relation_context={
            "participants": ["scope-user-a", "SOUL.N07"],
            "field_snapshot": {"peers": ["N01", "N02"]},
            "fruit": "shared understanding",
        },
    ))
    second = ledger.record({
        "record_id": "task-ccro-001",
        "scope_user": "scope-user-a",
        "scope_agent": "SOUL.N07",
        "status": "IN_PROGRESS",
        "last_confirmed_state": {"stage": "peer-recovered"},
        "evidence_refs": ["evidence-2"],
        "blockers": [],
        "next_action": "continue after peer recovery",
    })

    assert second["record"]["revision"] == 2
    assert second["record"]["title"] == first["record"]["title"]
    assert second["record"]["source"] == first["record"]["source"]
    assert second["record"]["source_ref"] == "source-ref-1"
    assert second["record"]["correlation_id"] == "correlation-1"
    assert second["record"]["relation_id"] == "relation-user-agent-field-1"
    assert second["record"]["relation_context"] == first["record"]["relation_context"]
    assert second["record"]["completion_condition"] == first["record"]["completion_condition"]
    assert second["record"]["dependencies"] == ["dependency-1"]
    assert second["record"]["blockers"] == []
    assert second["record"]["evidence_refs"] == ["evidence-1", "evidence-2"]
    assert second["record"]["last_confirmed_state"] == {"stage": "peer-recovered"}


def test_recover_paginates_without_silently_omitting_open_records(tmp_path):
    ledger = ContinuityLedger(RegenerativeMemory(persist_path=str(tmp_path / "memory.json")))
    for index in range(3):
        ledger.record(_record(record_id=f"task-page-{index}"))

    first = ledger.recover(
        scope_user="scope-user-a",
        scope_agent="SOUL.N07",
        limit=2,
        offset=0,
    )
    snapshot_at = first["snapshot_at"]
    time.sleep(0.002)
    ledger.record(_record(record_id="task-created-after-snapshot"))
    second = ledger.recover(
        scope_user="scope-user-a",
        scope_agent="SOUL.N07",
        limit=2,
        offset=first["next_offset"],
        snapshot_at=snapshot_at,
    )

    assert first["total_count"] == 3
    assert first["recovered_count"] == 2
    assert first["truncated"] is True
    assert first["next_offset"] == 2
    assert second["total_count"] == 3
    assert second["recovered_count"] == 1
    assert second["truncated"] is False
    assert second["next_offset"] is None
    recovered_ids = {item["record_id"] for item in first["records"] + second["records"]}
    assert len(recovered_ids) == 3
    assert "task-created-after-snapshot" not in recovered_ids


def test_recover_rejects_boolean_offset(tmp_path):
    ledger = ContinuityLedger(RegenerativeMemory(persist_path=str(tmp_path / "memory.json")))
    with pytest.raises(ContinuityLedgerError) as exc:
        ledger.recover(scope_user="scope-user-a", scope_agent="SOUL.N07", offset=True)
    assert exc.value.code == "CONTINUITY_OFFSET_INVALID"

def test_revision_genealogy_rejects_valid_hash_with_broken_parent(tmp_path):
    memory = RegenerativeMemory(persist_path=str(tmp_path / "memory.json"))
    ledger = ContinuityLedger(memory)
    first = ledger.record(_record())["record"]
    forged = dict(first, revision=2, previous_version_id=999)
    memory.store(forged, label="continuity:task-ccro-001:2")
    assert memory.verify_history_integrity()
    with pytest.raises(ContinuityLedgerError, match="revision genealogy") as exc:
        ledger.recover(scope_user="scope-user-a", scope_agent="SOUL.N07")
    assert exc.value.code == "CONTINUITY_GENEALOGY_INVALID"


def test_concurrent_continuity_and_cycle_persistence_preserves_all_versions(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    path = tmp_path / "memory.json"
    memory = RegenerativeMemory(persist_path=str(path))
    ledger = ContinuityLedger(memory)

    def write(i):
        if i % 2:
            ledger.record(_record(record_id=f"task-{i}"))
        else:
            memory.store({"cycle_id": f"cycle-{i}"}, label=f"cycle-{i}")
            assert memory.persist_if_configured()

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(write, range(40)))
    restored = RegenerativeMemory(persist_path=str(path))
    assert restored.load_if_configured()
    assert restored.trail() == memory.trail()
    assert restored.verify_history_integrity()
    recovered = ContinuityLedger(restored).recover(scope_user="scope-user-a", scope_agent="SOUL.N07")
    assert recovered["recovered_count"] == 20


def test_memory_returns_detached_views_and_rejects_duplicate_version_ids(tmp_path):
    path = tmp_path / "memory.json"
    memory = RegenerativeMemory(persist_path=str(path))
    first = memory.store({"nested": {"value": "original"}}, "one")
    first.state["nested"]["value"] = "changed"
    memory.get(first.id).state["nested"]["value"] = "changed"
    memory.latest().state["nested"]["value"] = "changed"
    assert memory.get(first.id).state["nested"]["value"] == "original"
    memory.store({"value": "next"}, "two")
    assert memory.persist_if_configured()
    payload = json.loads(path.read_text())
    payload[1]["id"] = payload[0]["id"]
    path.write_text(json.dumps(payload))
    restored = RegenerativeMemory(persist_path=str(path))
    with pytest.raises(ValueError, match="REGN_MEMORY_GENEALOGY_INVALID"):
        restored.load_if_configured()
    assert restored.trail() == []
