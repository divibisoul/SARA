"""Actual signed SARA HTTP V3 fixture; source driver is not native N02."""
import base64,hashlib,hmac,json,urllib.request,urllib.error
from test_opposite_review_runtime import start,KEYS,TOKEN
from test_sandhi_observation_ledger import observation
KEY="local-horta-attestation-fixture-xxxxxxxxxxxxxx"
H1="X-SARA-N01-Sandhi-Attestation";H2=H1+"-Hmac"
sha=lambda raw:hashlib.sha256(raw).hexdigest()
def send(s,event_id,data=None,*,control=False,bad=False):
    origin,target="N02","CCRO";corr="corr-"+event_id
    cap="soul.vagus.regulate@1.0.0" if control else "soul.event.deliver@1.0.0"
    p={"origin":origin,"target":target}
    p.update({"commandId":event_id,"causationId":corr,"command":"calm","processingRateFactor":.5,"priority":.8} if control else {"eventId":event_id,"correlationId":corr,"type":"soul.observation","data":data})
    payload=json.dumps(p,separators=(",",":")).encode();b=base64.b64encode(payload).decode()
    def sign(part,b64):return hmac.new(KEYS[(origin,target)].encode(),f"soul.circulation/3{part}\n{origin}\n{target}\n{cap}\n{corr}\n{b64}".encode(),hashlib.sha256).hexdigest()
    req_body=json.dumps({"source":origin,"gateway":"N01","capability":cap,"correlation_id":corr,"payload":{"origin":origin,"target":target,"body_b64":b,"originProof":"0"*64 if bad else sign("",b)}}).encode()
    req=urllib.request.Request(f"http://127.0.0.1:{s.server_port}/v1/circulation/v3",data=req_body,method="POST",headers={"Authorization":"Bearer "+TOKEN,"X-Correlation-ID":corr,"Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(req,timeout=10) as r:status,raw,headers=r.status,r.read(),r.headers
    except urllib.error.HTTPError as e:return e.code,e.headers,None,None,None
    outer=json.loads(raw)
    assert outer["consumerProof"]==sign("/receipt",outer["receipt_b64"])
    receipt=json.loads(base64.b64decode(outer["receipt_b64"],validate=True))
    assert receipt["bodySha256"]==sha(payload)
    return status,headers,receipt,req_body,raw

def test_v3_attestation_bound_to_fresh_registered_commit_only(monkeypatch,tmp_path):
    monkeypatch.setenv("SOUL_HORTACORE_V3_ATTESTATION_ENABLED","true")
    monkeypatch.setenv("SOUL_SARA_N01_SANDHI_ATTESTATION_KEY",KEY)
    s,t=start(monkeypatch,tmp_path)
    try:
        status,headers,r,req,raw=send(s,"new",observation("actual","next"))
        assert status==200 and r["sandhi"]["appended"] and r["sandhi"]["identity_registration_status"]=="LOCAL_IDENTITY_REGISTERED"
        header=headers[H1];assert header and headers[H2]
        a=json.loads(base64.b64decode(header,validate=True))
        assert hmac.compare_digest(headers[H2],hmac.new(KEY.encode(),("soul.horta.sandhi.attestation/1\n"+header).encode(),hashlib.sha256).hexdigest())
        assert a["request_sha256"]==sha(req) and a["response_sha256"]==sha(raw)
        assert a["owner"]=="N02" and a["target"]=="CCRO" and a["event_id"]=="new" and a["event_correlation_id"]=="corr-new"
        assert a["cycle_id"]=="actual" and a["operation_correlation_id"]=="corr-actual"
        for k in ["fruit_id","record_sha256","snapshot_sha256","identity_registration_sha256"]:assert a[k]==r["sandhi"][k]
        assert a["expires_at_ms"]-a["issued_at_ms"]==10000
        assert KEY.encode() not in raw and KEY not in header
        # A different event but same observation confirms no second fruit; no header.
        _,h,dup,_,_=send(s,"dup",observation("actual","next"));assert not dup["sandhi"]["appended"] and h[H1] is None
        assert send(s,"generic",{"value":1})[1][H1] is None
        assert send(s,"forged",observation("bad","next2"),bad=True)[0]==403
        assert send(s,"control",control=True)[1][H1] is None
        _,h,no_effect,_,_=send(s,"same-control",control=True);assert no_effect["state"]=="NO_EFFECT" and h[H1] is None
        assert len(s.sandhi_observer._load()[1])==1
    finally:s.shutdown();s.server_close();t.join(5)

def test_v3_attestation_rollback_and_registration_pending(monkeypatch,tmp_path):
    monkeypatch.setenv("SOUL_HORTACORE_V3_ATTESTATION_ENABLED","false")
    monkeypatch.setenv("SOUL_SARA_N01_SANDHI_ATTESTATION_KEY",KEY)
    s,t=start(monkeypatch,tmp_path)
    try:
        _,h,r,_,_=send(s,"off",observation("off","off-next"))
        assert r["sandhi"]["status"]=="SANDHI_COMMIT" and h[H1] is None and h[H2] is None
    finally:s.shutdown();s.server_close();t.join(5)

def test_pending_identity_and_optional_attestation_failure_keep_original_receipt(monkeypatch,tmp_path):
    import sara.infra.horta_sandhi_attestation as module
    monkeypatch.setenv("SOUL_HORTACORE_V3_ATTESTATION_ENABLED","true")
    monkeypatch.setenv("SOUL_SARA_N01_SANDHI_ATTESTATION_KEY",KEY)
    monkeypatch.setenv("SOUL_SANDHI_IDENTITY_REGISTRATION_ENABLED","false")
    s,t=start(monkeypatch,tmp_path)
    try:
        _,h,r,_,_=send(s,"pending",observation("pending","pending-next"))
        assert r["sandhi"]["identity_registration_status"]=="LAW_REGISTRATION_PENDING" and h[H1] is None
        assert len(s.sandhi_observer._load()[1])==1
    finally:s.shutdown();s.server_close();t.join(5)
    monkeypatch.setenv("SOUL_SANDHI_IDENTITY_REGISTRATION_ENABLED","true")
    def fail(*a,**kw):raise RuntimeError("optional fixture witness failure")
    monkeypatch.setattr(module,"make_headers",fail)
    s,t=start(monkeypatch,tmp_path)
    try:
        _,h,r,_,_=send(s,"fresh",observation("fresh","fresh-next"))
        assert r["sandhi"]["status"]=="SANDHI_COMMIT" and r["sandhi"]["appended"] and h[H1] is None
        assert len(s.sandhi_observer._load()[1])==2
    finally:s.shutdown();s.server_close();t.join(5)

def test_key_config_rejects_collision_and_missing_gate(monkeypatch):
    from sara.infra.horta_sandhi_attestation import configured_key
    import pytest
    monkeypatch.setenv("SOUL_HORTACORE_V3_ATTESTATION_ENABLED","true")
    monkeypatch.setenv("SOUL_SARA_N01_SANDHI_ATTESTATION_KEY",KEY)
    monkeypatch.setenv("SOUL_CIRCULATION_N02_CCRO_KEY",KEY)
    with pytest.raises(ValueError):configured_key("127.0.0.1",object(),object())
    monkeypatch.delenv("SOUL_CIRCULATION_N02_CCRO_KEY")
    with pytest.raises(ValueError):configured_key("127.0.0.1",None,object())
    with pytest.raises(ValueError):configured_key("0.0.0.0",object(),object())
    assert configured_key("127.0.0.1",object(),object())==KEY

def test_legacy_call_never_invokes_v3_signer_even_when_enabled(monkeypatch,tmp_path):
    import sara.infra.horta_sandhi_attestation as module
    from test_opposite_review_runtime import legacy
    called=[]
    def forbidden(*a,**kw):
        called.append(True)
        raise AssertionError("legacy must never invoke V3 signer")
    monkeypatch.setattr(module,"make_headers",forbidden)
    monkeypatch.setenv("SOUL_HORTACORE_V3_ATTESTATION_ENABLED","true")
    monkeypatch.setenv("SOUL_SARA_N01_SANDHI_ATTESTATION_KEY",KEY)
    s,t=start(monkeypatch,tmp_path)
    try:
        r=legacy(s,"legacy-v3-flag",observation("legacy-cycle","legacy-next"))
        assert r["sandhi"]["status"]=="SANDHI_COMMIT" and called==[]
    finally:s.shutdown();s.server_close();t.join(5)
