from concurrent.futures import ThreadPoolExecutor
import threading
from sara.ccro.domain_adapter import CCRODomainAdapter
from sara.core.provenance import ProvenanceTracker
from sara.monitoring.decision_trace import DecisionTrace


def adapter():
    return CCRODomainAdapter(provenance=ProvenanceTracker(),decision_trace=DecisionTrace())


def test_admission_immutable_static_proof_and_full_explicit_validation(monkeypatch):
    a=adapter()
    full=a.validate(correlation_id="full-before")
    assert full["valid"]
    orig=a._validate_matrix
    count=[]
    monkeypatch.setattr(a,"_validate_matrix",lambda: (count.append(1),orig())[1])
    one=a.admission_validate(correlation_id="admit1")
    assert one["valid"] and one["cache_scope"]=="IMMUTABLE_PINNED_STRUCTURAL_PROOF_ONLY"
    assert one["matrix"]==full["matrix"]
    assert one["structural_proof_sha256"]
    one["matrix"]["valid"]=False
    a.describe()["matrix"]["valid"]=False
    two=a.admission_validate(correlation_id="admit2")
    assert two["valid"] and two["matrix"]==full["matrix"]
    assert one["structural_proof_sha256"]==two["structural_proof_sha256"]
    assert count==[]
    assert a.validate(correlation_id="full-after")["valid"]
    assert count==[1]


def test_admission_model_mutation_blocks_without_refresh():
    a=adapter()
    a._matrix_model["unexpected_tamper"]=True
    r=a.admission_validate(correlation_id="tampered")
    assert not r["valid"] and r["status"]=="BLOCKED"
    assert r["reason"]=="CCRO_IMMUTABLE_PROOF_INPUT_CHANGED"


def test_admission_current_pin_and_manifest_checked(monkeypatch):
    a=adapter()
    monkeypatch.setattr(a,"_read_installed_origin",lambda: ("0"*40,None,True))
    assert not a.admission_validate()["valid"]
    assert not a.validate()["valid"]
    b=adapter()
    monkeypatch.setattr(b,"_distribution_fingerprint",lambda: "0"*64)
    assert not b.admission_validate()["valid"]


def test_admission_live_integrity_each_call_and_parallel_no_alias(monkeypatch):
    a=adapter(); calls=[]; lock=threading.Lock()
    original=a._verify_operation_integrity
    def verify(r):
        with lock:calls.append(1)
        original(r)
    monkeypatch.setattr(a,"_verify_operation_integrity",verify)
    with ThreadPoolExecutor(max_workers=10) as pool:
        results=list(pool.map(lambda i:a.admission_validate(correlation_id=f"parallel-{i}"),range(10)))
    assert len(calls)==10 and all(x["valid"] for x in results)
    assert len({id(x["matrix"]) for x in results})==10
    assert len({x["structural_proof_sha256"] for x in results})==1
    monkeypatch.setattr(a._trace,"verify",lambda:False)
    assert not a.admission_validate()["valid"]
    assert len(calls)==11


def test_admission_rejects_replaced_snapshot_with_same_inputs():
    import json
    a=adapter()
    initial=a.admission_validate()
    assert initial["valid"]
    snapshot=json.loads(a._admission_snapshot)
    snapshot["matrix"]["position_count"]=999
    a._admission_snapshot=a._canonical_bytes(snapshot)
    result=a.admission_validate()
    assert not result["valid"] and result["reason"]=="CCRO_IMMUTABLE_PROOF_CORRUPTED"
    assert "structural_proof_sha256" not in result
    # The explicit audit is a separate full calculation, and must neither
    # adopt the corrupted cache nor silently replace it.
    assert a.validate()["matrix"]["position_count"]==initial["matrix"]["position_count"]
    assert not a.admission_validate()["valid"]


def test_admission_rejects_malformed_snapshot_and_checks_live_integrity(monkeypatch):
    import hashlib
    a=adapter()
    a._admission_snapshot=b"{invalid JSON"
    calls=[]
    original=a._verify_operation_integrity
    monkeypatch.setattr(a,"_verify_operation_integrity",lambda r:(calls.append(1),original(r))[1])
    r=a.admission_validate()
    assert not r["valid"] and r["reason"]=="CCRO_IMMUTABLE_PROOF_CORRUPTED"
    # Defensive parser check even if stored digest were accidentally updated.
    a._admission_snapshot_sha=hashlib.sha256(a._admission_snapshot).hexdigest()
    r=a.admission_validate()
    assert not r["valid"] and r["reason"]=="CCRO_IMMUTABLE_PROOF_CORRUPTED"
    assert len(calls)==2


def test_authenticated_live_integrity_failure_never_yields_receipt(monkeypatch):
    import base64,hashlib,hmac,json,pytest
    from sara.infra.vagus_bus import VagusNerveBus
    from sara.infra.n01_circulation import OriginCirculationV3,CirculationError
    a=adapter()
    key="fixture-ccro-live-integrity-key-0123456789"
    receiver=OriginCirculationV3(VagusNerveBus(),a._trace,a,{("N02","CCRO"):key})
    cap="soul.event.deliver@1.0.0"
    def send(corr):
        p={"origin":"N02","target":"CCRO","eventId":corr,"correlationId":corr,
           "type":"soul.observation","data":{"value":1}}
        b=base64.b64encode(json.dumps(p,separators=(",",":")).encode()).decode()
        def mac(part,value):return hmac.new(key.encode(),f"soul.circulation/3{part}\nN02\nCCRO\n{cap}\n{corr}\n{value}".encode(),hashlib.sha256).hexdigest()
        result=receiver.receive({"source":"N02","gateway":"N01","capability":cap,"correlation_id":corr,
            "payload":{"origin":"N02","target":"CCRO","body_b64":b,"originProof":mac("",b)}},corr)
        assert result["consumerProof"]==mac("/receipt",result["receipt_b64"])
        return json.loads(base64.b64decode(result["receipt_b64"]))
    assert send("integrity-positive")["ccro_validation"] is True
    with monkeypatch.context() as m:
        m.setattr(a._trace,"verify",lambda:False)
        with pytest.raises(CirculationError,match="CCRO_OBSERVATION_NOT_VALIDATED"):send("integrity-trace-failed")
    with monkeypatch.context() as m:
        m.setattr(a._provenance,"verify_integrity",lambda:False)
        with pytest.raises(CirculationError,match="CCRO_OBSERVATION_NOT_VALIDATED"):send("integrity-provenance-failed")
    with monkeypatch.context() as m:
        m.setattr(a._trace,"verify",lambda:None)
        with pytest.raises(CirculationError,match="CCRO_OBSERVATION_NOT_VALIDATED"):send("integrity-trace-unknown")
    with monkeypatch.context() as m:
        m.setattr(a._provenance,"verify_integrity",lambda:None)
        with pytest.raises(CirculationError,match="CCRO_OBSERVATION_NOT_VALIDATED"):send("integrity-provenance-unknown")
    assert send("integrity-restored")["ccro_validation"] is True
