import copy,json
from pathlib import Path
import pytest
from sara.ccro.sandhi_observation import SandhiObservationLedger
from sara.memory.regenerative_memory import RegenerativeMemory
from test_sandhi_observation_ledger import observation
from test_guarded_rule_cases import config,control
from ccro_cycle.matrix_cycles import snapshot_digest

def test_ordinary_identity_one_version_and_legacy_view(tmp_path):
    path=str(tmp_path/"memory.json");mem=RegenerativeMemory(path)
    ledger=SandhiObservationLedger(mem)
    first=ledger.observe("N02","event1","corr1",observation())
    assert first["identity_registration_status"]=="LOCAL_IDENTITY_REGISTERED"
    raw,records=ledger._load();fid=first["fruit_id"];stored=records[fid][1]
    assert len(mem.trail())==1 and len(stored["facts"])==4 and len(raw["facts"])==5
    identity=ledger.identity_view(fid)
    assert identity["identity_id"]==fid and identity["registered"] is True
    assert identity["partner"]["state"]=="LACUNA" and not identity["herdada"]
    assert first["identity_registration_sha256"]==identity["registration_sha256"]
    recovered=RegenerativeMemory(path);assert recovered.load_if_configured()
    again=SandhiObservationLedger(recovered)
    assert again.identity_view(fid)==identity and again._load()[0]==raw
    dup=again.observe("N02","event2","corr2",observation())
    assert not dup["appended"] and dup["identity_registration_sha256"]==first["identity_registration_sha256"]
    assert len(recovered.trail())==1
    # Write old-format state into an isolated fixture, no editing original.
    legacy=RegenerativeMemory();unregistered={k:v for k,v in stored.items() if not k.startswith("identity_registration")}
    legacy.store(unregistered,label="ccro:sandhi:"+fid)
    historical=SandhiObservationLedger(legacy)
    assert historical._load()[0]==raw
    projected=historical.identity_view(fid)
    assert projected["registration_state"]=="LEGACY_REGISTRATION_LACUNA" and projected["registered"] is False
    assert len(legacy.trail())==1
    # Even a new valid storage version hash does not excuse forged identity.
    forged=RegenerativeMemory();bad=copy.deepcopy(stored);bad["identity_registration"]["herdada"]=True
    forged.store(bad,label="ccro:sandhi:"+fid)
    assert SandhiObservationLedger(forged)._load()[0]==raw
    with pytest.raises(ValueError):SandhiObservationLedger(forged).identity_view(fid)

def test_actual_recovery_registered_after_one_native_effect(monkeypatch,tmp_path):
    s,t=config(monkeypatch,tmp_path,False)
    try:
        ledger=s.sandhi_observer;trace=s.sara_system.components["trace"]
        assert control(s,"identity-real",0)[0]==422
        status,out=control(s,"identity-real",.5)
        assert status==200 and [out["before"],out["after"]]==[8,4]
        receipt=out["recovery"];assert receipt["status"]=="SANDHI_COMMIT"
        assert receipt["identity_registration_status"]=="LOCAL_IDENTITY_REGISTERED"
        fid=receipt["fruit_id"];identity=ledger.identity_view(fid);raw,records=ledger._load()
        assert identity["identity_id"]==fid and identity["partner"]["id"]=="N02"
        assert identity["triune_validation"]["checks"]["finite_cases_passed"]==3
        assert identity["fruit_dual_cases"]["preventive"]["state"]=="LACUNA"
        assert identity["review"]["state"]=="LACUNA" and not identity["herdada"]
        assert len(records[fid][1]["facts"])==4 and len(raw["facts"])==5
        assert control(s,"identity-real",.5)[0]==409
        assert len(trace.query({"kind":"soul.vagus.regulated"}))==1 and trace.verify()
        recovered=RegenerativeMemory(str(tmp_path/"memory.json"));assert recovered.load_if_configured()
        r=SandhiObservationLedger(recovered);assert r._load()[0]==raw and r.identity_view(fid)==identity
        (tmp_path/"identity-native-proof.json").write_text(json.dumps({"scope":"ACTUAL_LOCAL_VAGUS_HTTP_HMAC_RECOVERY_NOT_GLOBAL","receipt":out,"identity":identity,"raw_snapshot_sha256":snapshot_digest(raw),"raw_fact_count":len(raw["facts"]),"trace_count":1,"memory_history_verified":recovered.verify_history_integrity()},indent=2))
    finally:s.shutdown();s.server_close();t.join(timeout=5)

def test_identity_failure_after_effect_retains_fruit_and_no_retry(monkeypatch,tmp_path):
    import ccro_cycle.sandhi_identity as module
    def fail(*a,**kw):raise OSError("simulated registration failure")
    monkeypatch.setattr(module,"register_identity",fail)
    s,t=config(monkeypatch,tmp_path,False)
    try:
        ledger=s.sandhi_observer;trace=s.sara_system.components["trace"]
        assert control(s,"identity-failure",0)[0]==422
        status,out=control(s,"identity-failure",.5);assert status==200 and out["state"]=="APPLIED"
        receipt=out["recovery"];assert receipt["status"]=="SANDHI_COMMIT"
        assert receipt["identity_registration_status"]=="LAW_REGISTRATION_PENDING"
        raw,records=ledger._load();fid=receipt["fruit_id"]
        assert len(raw["facts"])==5 and len(records[fid][1]["facts"])==4
        assert control(s,"identity-failure",.5)[0]==409
        assert len(trace.query({"kind":"soul.vagus.regulated"}))==1
        restored=RegenerativeMemory(str(tmp_path/"memory.json"));assert restored.load_if_configured()
        assert SandhiObservationLedger(restored)._load()[0]==raw
    finally:s.shutdown();s.server_close();t.join(timeout=5)

def test_rollback_pending_does_not_backfill_or_replay():
    mem=RegenerativeMemory(); ledger=SandhiObservationLedger(mem,identity_registration_enabled=False)
    receipt=ledger.observe("N02","event1","corr1",observation())
    assert receipt["status"]=="SANDHI_COMMIT"
    assert receipt["identity_registration_status"]=="LAW_REGISTRATION_PENDING"
    fid=receipt["fruit_id"];raw,records=ledger._load();assert len(records[fid][1]["facts"])==4
    again=SandhiObservationLedger(mem)
    assert again.identity_view(fid)["pending_reason"]=="ROLLBACK_DISABLED"
    replay=again.observe("N02","event2","corr2",observation())
    assert replay["identity_registration_status"]=="LAW_REGISTRATION_PENDING" and not replay["appended"]
    assert len(mem.trail())==1 and again._load()[0]==raw
    with pytest.raises(ValueError):again.identity_view("unknown")

def test_http_ordinary_observation_bound_to_measured_native_control(monkeypatch,tmp_path):
    import hashlib
    from test_opposite_review_runtime import start,send
    s,t=start(monkeypatch,tmp_path)
    try:
        # A local test driver acts as N02 using disposable keys; not a native
        # N02 process. The SARA control below is an actual measured mutation.
        status,control_receipt,input_bytes,receipt_bytes=send(s,"N02","SARA","identity-ordinary-control",{},control=True)
        assert status==200 and [control_receipt["before"],control_receipt["after"]]==[8,4]
        measure={"before":control_receipt["before"],"after":control_receipt["after"]}
        derived=json.dumps({"scope":"validated signed control receipt","state":control_receipt["state"],"body_sha256":hashlib.sha256(input_bytes).hexdigest()},sort_keys=True).encode()
        data=observation("identity-ordinary","identity-ordinary-next")
        data["operation_correlation_id"]="corr-identity-ordinary-control"
        for phase,artifact in zip(data["phases"],(input_bytes,derived,receipt_bytes)):
            phase["evidence"]["artifact_sha256"]=hashlib.sha256(artifact).hexdigest()
            phase["evidence"]["scope"]="local signed fixture driver, native SARA control"
        data["phases"][-1]["evidence"]["measure"]=measure
        status,reported,_,_=send(s,"N02","CCRO","identity-ordinary-event",data)
        assert status==200 and reported["sandhi"]["identity_registration_status"]=="LOCAL_IDENTITY_REGISTERED"
        first=reported["sandhi"];fid=first["fruit_id"]
        raw,recs=s.sandhi_observer._load();identity=s.sandhi_observer.identity_view(fid)
        assert identity["identity_id"]==fid and identity["partner"]["state"]=="LACUNA"
        assert identity["triune_validation"]["state"]=="LACUNA" and len(recs[fid][1]["facts"])==4
        status,dup,_,_=send(s,"N02","CCRO","identity-ordinary-replay",data)
        assert status==200 and not dup["sandhi"]["appended"] and dup["sandhi"]["identity_registration_sha256"]==first["identity_registration_sha256"]
        assert len(s.sara_system.components["trace"].query({"kind":"soul.vagus.regulated"}))==1
        (tmp_path/"identity-ordinary-proof.json").write_text(json.dumps({"scope":"SIGNED_LOCAL_FIXTURE_DRIVER_AND_ACTUAL_SARA_CONTROL_NOT_NATIVE_N02_PROCESS","native_control":control_receipt,"sandhi":first,"identity":identity,"raw_snapshot_sha256":snapshot_digest(raw),"raw_fact_count":len(raw["facts"])},indent=2))
    finally:s.shutdown();s.server_close();t.join(timeout=5)
