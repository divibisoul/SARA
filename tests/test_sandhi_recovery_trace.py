import base64,hashlib,hmac,json
import pytest
from sara.infra.vagus_bus import VagusNerveBus
from sara.monitoring.decision_trace import DecisionTrace
from sara.infra.n01_circulation import OriginCirculationV3,CirculationError
from sara.ccro.sandhi_observation import SandhiObservationLedger
from sara.memory.regenerative_memory import RegenerativeMemory

KEY="fixture-only-N02-CCRO-key-0123456789"
CAP="soul.vagus.regulate@1.0.0"
class CCRO:
    def validate(self,*,correlation_id):return {"valid":True,"state_mutated":False}
def wire(factor,*,corr="correction-1",mid="cmd-1",priority=.8,sign=KEY):
    p={"origin":"N02","target":"CCRO","commandId":mid,"causationId":corr,"command":"calm","processingRateFactor":factor,"priority":priority}
    raw=json.dumps(p,separators=(",",":")).encode(); b=base64.b64encode(raw).decode()
    proof=hmac.new(sign.encode(),f"soul.circulation/3\nN02\nCCRO\n{CAP}\n{corr}\n{b}".encode(),hashlib.sha256).hexdigest()
    return {"source":"N02","gateway":"N01","capability":CAP,"correlation_id":corr,"payload":{"origin":"N02","target":"CCRO","body_b64":b,"originProof":proof}}
def call(r,factor,**kw):
    body=wire(factor,**kw);corr=body["correlation_id"]
    output=r.receive(body,corr)
    expected=hmac.new(KEY.encode(),f"soul.circulation/3/receipt\nN02\nCCRO\n{CAP}\n{corr}\n{output['receipt_b64']}".encode(),hashlib.sha256).hexdigest()
    assert hmac.compare_digest(expected,output["consumerProof"])
    return json.loads(base64.b64decode(output["receipt_b64"]))
def setup(tmp_path,enabled=True):
    mem=RegenerativeMemory(persist_path=str(tmp_path/"mem.json"))
    ledger=SandhiObservationLedger(mem)
    trace=DecisionTrace();bus=VagusNerveBus()
    r=OriginCirculationV3(bus,trace,CCRO(),{("N02","CCRO"):KEY},fruit_observer=ledger,recovery_enabled=enabled)
    return r,mem,ledger,trace

def test_actual_recovery_single_mutation_and_reload(tmp_path):
    r,mem,ledger,trace=setup(tmp_path)
    with pytest.raises(CirculationError,match="CIRCULATION_CONTROL_INVALID"):call(r,0)
    assert not trace.query({"kind":"soul.vagus.regulated"})
    first=call(r,.5)
    assert first["state"]=="APPLIED" and first["before"]==8 and first["after"]==4
    recovery=first["recovery"]
    assert recovery["status"]=="SANDHI_COMMIT" and recovery["recovery_trace_verified"] is True
    assert recovery["domain_events"]==["SPANDA_PULSE","DHARMA_CHECK","SANDHI_COMMIT"]
    assert recovery["external_execution_verified"] is False
    with pytest.raises(CirculationError,match="CIRCULATION_DUPLICATE"):call(r,.5)
    assert len(trace.query({"kind":"soul.vagus.regulated"}))==1
    assert trace.verify()
    fresh=RegenerativeMemory(persist_path=str(tmp_path/"mem.json"));assert fresh.load_if_configured()
    raw,records=SandhiObservationLedger(fresh)._load()
    assert len(records)==1
    saved=records[recovery["fruit_id"]][1];assert saved["recovery_trace"]["local_record_complete"]
    assert len(saved["domain_events"])==3

def test_recovery_not_enabled_not_authorized_or_wrong_causation(tmp_path):
    r,mem,ledger,trace=setup(tmp_path,False)
    with pytest.raises(CirculationError):call(r,0)
    assert "recovery" not in call(r,.5)
    assert not ledger._load()[1]
    r,mem,ledger,trace=setup(tmp_path)
    with pytest.raises(CirculationError,match="CIRCULATION_AUTH_REQUIRED"):call(r,0,sign="wrong")
    assert "recovery" not in call(r,.5)
    assert not ledger._load()[1]
    r,mem,ledger,trace=setup(tmp_path)
    with pytest.raises(CirculationError):call(r,0)
    assert "recovery" not in call(r,.5,corr="unrelated")
    assert not ledger._load()[1]

def test_failed_checks_never_mutate_and_original_rejection_survives(tmp_path):
    r,mem,ledger,trace=setup(tmp_path)
    with pytest.raises(CirculationError):call(r,0)
    with pytest.raises(CirculationError,match="RECOVERY_TRIUNE_CHECK_REJECTED"):call(r,.5,priority=.3)
    with pytest.raises(CirculationError,match="RECOVERY_TRIUNE_CHECK_REJECTED"):call(r,1)
    assert not trace.query({"kind":"soul.vagus.regulated"})
    assert not ledger._load()[1]
    assert call(r,.5)["recovery"]["recovery_trace_verified"]
    assert len(trace.query({"kind":"soul.vagus.regulated"}))==1

def test_ordinary_success_does_not_claim_recovery(tmp_path):
    r,mem,ledger,trace=setup(tmp_path)
    assert "recovery" not in call(r,.5)
    assert not ledger._load()[1]
