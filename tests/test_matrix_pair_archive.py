"""Exact archived real CI evidence; no original operation replayed."""
from pathlib import Path
import pytest
from sara.ccro.sandhi_observation import SandhiObservationLedger
from sara.memory.regenerative_memory import RegenerativeMemory
from test_sandhi_observation_ledger import observation

ARCHIVE=(Path(__file__).parent/"fixtures"/"matrix-attribute-observation-20261231.json").read_bytes()

def test_pair_archive_preserves_raw_facts_and_survives_reload(tmp_path):
    path=str(tmp_path/"memory.json")
    mem=RegenerativeMemory(path);ledger=SandhiObservationLedger(mem)
    owner=ledger.observe("N02","event1","corr1",observation())
    assert owner["status"]=="SANDHI_COMMIT"
    raw=ledger._load();before=mem.trail();old=Path(path).read_bytes()
    preview=ledger.review_matrix_pair_archive(ARCHIVE)
    assert preview["status"]=="PAIR_ARCHIVE_PREVIEW" and mem.trail()==before and Path(path).read_bytes()==old
    out=ledger.review_matrix_pair_archive(ARCHIVE,append=True)
    assert out["status"]=="FILE_PAIR_ARCHIVE_PERSISTED_NOT_RESTART_VERIFIED"
    assert out["appended"] and ledger._load()==raw and mem.trail()[:-1]==before
    record=out["record"]
    assert record["source_withdrawal_enforced"] and not record["eligible_for_reuse"]
    assert not record["new_sandhi_registered"] and not record["independent_hmac_reverification"]
    duplicate=ledger.review_matrix_pair_archive(ARCHIVE,append=True)
    assert not duplicate["appended"] and len(mem.trail())==len(before)+1
    recovered=RegenerativeMemory(path);assert recovered.load_if_configured()
    reopened=SandhiObservationLedger(recovered)
    assert reopened.review_matrix_pair_archive(ARCHIVE)["record"]==record
    assert reopened._load()==raw and recovered.trail()[:-1]==before and recovered.verify_history_integrity()
    print({"scope":"FIXED_RETIRED_MATRIX_PAIR_ARCHIVE_REOPENED",
           "record_sha256":record["record_sha256"],"raw_facts":len(raw[0]["facts"]),
           "native_fruits":len(raw[1]),"previous_versions_preserved":True,
           "source_authenticated_during_test":True,"independent_hmac_reverification":False,
           "training_authorized":False,"eligible_for_reuse":False})

def test_pair_archive_rejects_new_bytes_and_persistence_uncertainty(monkeypatch,tmp_path):
    path=str(tmp_path/"memory.json");mem=RegenerativeMemory(path);ledger=SandhiObservationLedger(mem)
    initial=ledger.observe("N02","event1","corr1",observation())
    before=mem.trail();raw=ledger._load();old=Path(path).read_bytes()
    for changed in (b"",ARCHIVE+b"\n",ARCHIVE.replace(b"LOCAL_STRUCTURAL",b"NATIVE_RUNTIME",1)):
        with pytest.raises(ValueError):
            ledger.review_matrix_pair_archive(changed,append=True)
    assert initial["appended"] and mem.trail()==before
    def fail(): raise OSError("test")
    monkeypatch.setattr(mem,"persist_if_configured",fail)
    out=ledger.review_matrix_pair_archive(ARCHIVE,append=True)
    assert out["status"]=="UNCONFIRMED_PAIR_ARCHIVE_PERSISTENCE" and out["appended"]
    dup=ledger.review_matrix_pair_archive(ARCHIVE,append=True)
    assert not dup["appended"] and mem.trail()[:-1]==before and ledger._load()==raw
    assert Path(path).read_bytes()==old
