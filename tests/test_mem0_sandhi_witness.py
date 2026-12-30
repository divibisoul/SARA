import hashlib,json,os
from pathlib import Path
from sara.memory.regenerative_memory import RegenerativeMemory
from sara.ccro.sandhi_observation import SandhiObservationLedger

def observation(cycle,nxt,prior=None):
    return {"kind":"ccro.sandhi.observation@1.0.0","cycle_id":cycle,"next_cycle_id":nxt,"prior_fruit_id":prior,
        "operation":"soul.vagus.regulate@1.0.0","operation_correlation_id":"corr-"+cycle,
        "fruit_poles":{"structuring":"admission identity","manifesting":"local bounded change"},
        "phases":[{"phase":phase,"outcome":"OBSERVED","evidence":{"artifact_sha256":hashlib.sha256((cycle+phase).encode()).hexdigest(),"scope":"owner-attested test","state":state,"measure":{"value":i}}}
         for i,(phase,state) in enumerate([("BEGINNING","INPUT_RECEIVED"),("MIDDLE","VALIDATED_AND_ROUTED"),("END","EFFECT_APPLIED")])]}

def test_opt_in_native_witness_and_restart_for_sandhi(monkeypatch,tmp_path):
    monkeypatch.setenv("SARA_MEM0_HISTORY_PROJECTION","1")
    p=tmp_path/"memory.json";m=RegenerativeMemory(str(p));ledger=SandhiObservationLedger(m)
    one=ledger.observe("N02","event1","corr1",observation("one","two"))
    assert one["status"]=="SANDHI_COMMIT" and one["appended"]
    assert one["mem0_history_projection"]["status"]=="VERIFIED"
    two=ledger.observe("N02","event2","corr2",observation("two","three",one["fruit_id"]))
    assert two["status"]=="SANDHI_COMMIT" and two["appended"]
    witness=two["mem0_history_projection"]
    assert witness["version_count"]==2 and witness["canonical_storage"]=="READBACK_VERIFIED"
    assert witness["projection_storage"]=="EPHEMERAL_SQLITE_DERIVED_METADATA_ONLY"
    assert witness["source_pin"]=="abb81c88e1f738a8117d8293530fbc31a5ef8fd9"
    before=p.read_bytes();restored=RegenerativeMemory(str(p));assert restored.load_if_configured()
    assert restored.verify_history_integrity() and restored.mem0_history_status()==witness
    assert p.read_bytes()==before and len(restored.trail())==2
    same=SandhiObservationLedger(restored).observe("N02","event3","corr3",observation("two","three",one["fruit_id"]))
    assert same["status"]=="SANDHI_COMMIT" and not same["appended"]
    assert same["mem0_history_projection"]==witness and len(restored.trail())==2

def test_flag_disabled_and_process_only_metadata(monkeypatch,tmp_path):
    monkeypatch.delenv("SARA_MEMORY_PERSIST_PATH",raising=False)
    monkeypatch.delenv("SARA_MEM0_HISTORY_PROJECTION",raising=False)
    m=RegenerativeMemory();m.store({"private":"no raw witness"},"private_label")
    assert m.persist_if_configured() is False
    assert m.mem0_history_status()["status"]=="OPTION_DISABLED"
    monkeypatch.setenv("SARA_MEM0_HISTORY_PROJECTION","1")
    m=RegenerativeMemory();m.store({"private":"no raw witness"},"private_label")
    assert m.persist_if_configured() is False
    w=m.mem0_history_status();assert w["status"]=="VERIFIED" and w["canonical_storage"]=="PROCESS_MEMORY_ONLY"
    assert "no raw witness" not in json.dumps(w) and "private_label" not in json.dumps(w)
    m.store({"more":"data"})
    assert m.mem0_history_status()["status"]=="AWAITING_PROJECTION"

def test_witness_failure_cannot_undo_canonical_store(monkeypatch,tmp_path):
    monkeypatch.setenv("SARA_MEM0_HISTORY_PROJECTION","1")
    from sara.memory import mem0_history
    monkeypatch.setattr(mem0_history,"_original_storage",lambda:(_ for _ in ()).throw(ValueError("MEM0_SOURCE_DIGEST_MISMATCH")))
    p=tmp_path/"memory.json";m=RegenerativeMemory(str(p));ledger=SandhiObservationLedger(m)
    one=ledger.observe("N02","event1","corr1",observation("one","two"))
    assert one["status"]=="SANDHI_COMMIT" and one["appended"] and p.exists()
    assert one["mem0_history_projection"]["status"]=="UNCONFIRMED"
    assert len(m.trail())==1 and m.verify_history_integrity()
