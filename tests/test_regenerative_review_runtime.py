import base64,copy,hashlib,json
import pytest,os
from pathlib import Path
from test_opposite_review_runtime import start,send,KEYS

KIND="ccro.sandhi.regenerative-contract.request@1.0.0"
ACTION=b'{"operation":"neural.learn@1.0.0","scope":"READ_ONLY_FIXTURE"}'
SOURCE="a"*40;ARTIFACT="b"*64
def setup(monkeypatch,tmp_path,enabled=True):
    monkeypatch.setitem(KEYS,("N07","CCRO"),"fixture-n07-ccro-regenerative-key-xxxxxxxx")
    if enabled:
        wheel=os.environ.get("SARA_TEST_DATA_ENG_WHEEL")
        if not wheel:pytest.skip("Exact #69 artifact not supplied; native DATA review proof not executed")
        monkeypatch.setenv("SOUL_SARA_DATA_ENG_WHEEL",wheel)
        monkeypatch.setenv("SOUL_SARA_DATA_ENG_REVIEW_JSON",json.dumps({"owner":"N07","operation":"neural.learn@1.0.0","source_commit":SOURCE,"artifact_sha256":ARTIFACT,"action_sha256":hashlib.sha256(ACTION).hexdigest()}))
    return start(monkeypatch,tmp_path)

def payload(mid):
    p={"schema":"ccro.sandhi.regenerative-contract@1.0.0","contract_sha256":"d5c5fa143a4087e45df68d4453960e20c79af9593295cd73c7223c8577489273","matrix_sha256":"df35fbb77422eed73919850893af4d6abf0d017f8f63c8fe3c622c0ac5efdce0"}
    return {"kind":KIND,"action_b64":base64.b64encode(ACTION).decode(),"request":{
        "schema":p["schema"],"owner":"N07","operation":"neural.learn@1.0.0","correlation_id":"corr-"+mid,"trace_id":mid,
        "action_sha256":hashlib.sha256(ACTION).hexdigest(),"source_commit":SOURCE,"artifact_sha256":ARTIFACT,
        "contract_sha256":p["contract_sha256"],"matrix_sha256":p["matrix_sha256"],"degree":1,"positions":[24],
        "data_refs":[],"eng_refs":[{"position":24,"kind":"NEGATIVE_TEST","ref_id":"declared-only","sha256":"c"*64}]}}

def test_signed_review_is_not_permit(monkeypatch,tmp_path):
    s,t=setup(monkeypatch,tmp_path)
    try:
        ledger=s.sandhi_observer;before=ledger._load()[0];trail=ledger.memory.trail()
        rx=s.origin_circulation.receivers[("N07","CCRO")];limit=rx._budget["CCRODomainAdapter"]["limit"]
        # malformed request must not enter receiver.
        p=payload("bad");p["request"]["action_sha256"]="0"*64
        assert send(s,"N07","CCRO","bad",p)[0]==422
        assert "bad" not in rx._seen
        code,out,_,_=send(s,"N07","CCRO","ok",payload("ok"));assert code==200
        v=out["regenerative_review"];assert out["state"]=="CONSUMED" and v["state"]=="STRUCTURAL_CHECKED_ONLY" and v["decision"]=="NOT_AUTHORIZED"
        assert len(v["positions"])==27 and v["positions"][23]["gap"]=="NO_VERIFIED_ANTI_REPETITION"
        assert not v["action_authorized"] and not v["authentication_verified"] and not v["state_mutated"]
        assert len(rx._seen)==1 and rx._budget["CCRODomainAdapter"]["used"]==1 and rx._budget["CCRODomainAdapter"]["limit"]==limit
        assert send(s,"N07","CCRO","ok",payload("ok"))[0]==409
        assert ledger._load()[0]==before and ledger.memory.trail()==trail
    finally:s.shutdown();s.server_close();t.join(timeout=5)

@pytest.mark.parametrize("field,val",[("owner","N02"),("trace_id","wrong"),("correlation_id","wrong"),("matrix_sha256","0"*64),("source_commit","0"*40),("artifact_sha256","0"*64),("score",100),("permit",True),("E2",True)])
def test_mismatch_before_dispatch(monkeypatch,tmp_path,field,val):
    s,t=setup(monkeypatch,tmp_path)
    try:
        p=payload("bad");p["request"][field]=val
        assert send(s,"N07","CCRO","bad",p)[0]==422
        assert not s.origin_circulation.receivers[("N07","CCRO")]._seen
        assert len(s.sandhi_observer._load()[0]["facts"])==1
    finally:s.shutdown();s.server_close();t.join(timeout=5)

def test_disabled_wrong_owner_and_bad_auth(monkeypatch,tmp_path):
    s,t=setup(monkeypatch,tmp_path,False)
    try:
        assert send(s,"N07","CCRO","off",payload("off"))[0]==403
        assert send(s,"N07","CCRO","auth",payload("auth"),bad=True)[0]==403
        assert send(s,"N02","CCRO","wrong",payload("wrong"))[0]==403
        assert not s.origin_circulation.receivers[("N07","CCRO")]._seen
    finally:s.shutdown();s.server_close();t.join(timeout=5)

def test_same_runtime_keeps_authority68_and_denies_69_training(monkeypatch,tmp_path):
    import time
    from test_training_permit import action
    a=action(); assert a["ccro_pin"]=="cb07e57e14d0b6d9bfda76025a8c4284bfb3fe57"
    monkeypatch.setenv("SOUL_TRAINING_PERMIT_FIXTURE_ONLY","true")
    monkeypatch.setenv("SOUL_SARA_TRAINING_POLICY_JSON",json.dumps({"policy_id":"fixture-dual-pin","action":a,"expires_at_ms":int(time.time()*1000)+60000,"max_effects":1}))
    s,t=setup(monkeypatch,tmp_path)
    try:
        before=s.sandhi_observer._load()[0]
        code,review,_,_=send(s,"N07","CCRO","isolated-review",payload("isolated-review"))
        assert code==200 and review["regenerative_review"]["decision"]=="NOT_AUTHORIZED"
        kind="ccro.training.permit.request@1.0.0"
        bad={**a,"ccro_pin":"f2be2d1372e4b7f20a75aefe5656463c99c74104"}
        _,deny,_,_=send(s,"N07","CCRO","bad69",{"kind":kind,"action":bad})
        assert deny["training_permit"]["status"]=="DENIED"
        _,allow,_,_=send(s,"N07","CCRO","allow68",{"kind":kind,"action":a})
        assert allow["training_permit"]["status"]=="AUTHORIZED_LOCAL_FIXTURE_POLICY"
        _,again,_,_=send(s,"N07","CCRO","repeat68",{"kind":kind,"action":a})
        assert again["training_permit"]["status"]=="DENIED"
        assert s.sandhi_observer._load()[0]==before
    finally:s.shutdown();s.server_close();t.join(timeout=5)

def test_tampered_or_missing_worker_artifact_blocks_before_dispatch(monkeypatch,tmp_path):
    s,t=setup(monkeypatch,tmp_path)
    try:
        review=s.origin_circulation.regenerative_review
        archive=Path(os.environ["SARA_TEST_DATA_ENG_WHEEL"]).read_bytes()
        bad=tmp_path/"tampered.whl";bad.write_bytes(archive+b"x")
        rx=s.origin_circulation.receivers[("N07","CCRO")]
        before=s.sandhi_observer._load()[0]
        for mid,p in (("tamper",bad),("missing",tmp_path/"absent.whl")):
            review.wheel=str(p)
            assert send(s,"N07","CCRO",mid,payload(mid))[0]==422
            assert not rx._seen
        assert s.sandhi_observer._load()[0]==before
    finally:s.shutdown();s.server_close();t.join(timeout=5)

def test_wrong_authority_wheel_rejected(tmp_path):
    from sara.ccro.regenerative_worker import verified_archive
    from importlib import metadata
    origin=json.loads(metadata.distribution("ccro-cycle-engine").read_text("direct_url.json"))
    if "archive_info" not in origin:pytest.skip("authority wheel unavailable; VCS origin")
    from urllib.parse import urlparse,unquote
    path=unquote(urlparse(origin["url"]).path)
    if not Path(path).is_file():pytest.skip("authority archive not local")
    with pytest.raises(ValueError,match="wheel mismatch"):verified_archive(path)

def test_bounded_worker_timeout_and_no_environment_inheritance(monkeypatch):
    import subprocess
    from sara.ccro import regenerative_review as rr
    def timeout(*args,**kwargs):
        assert kwargs["env"]=={} and kwargs["timeout"]==3
        assert args[0][1:3]==["-I","-S"]
        raise subprocess.TimeoutExpired(args[0],3)
    monkeypatch.setattr(rr.subprocess,"run",timeout)
    for _ in range(3):  # semaphore released even after timeout
        with pytest.raises(ValueError,match="DATA_ENG_WORKER_UNAVAILABLE"):
            rr.isolated_evaluation("/fixture.whl",{},{},"eA==")

def test_saturated_worker_cannot_launch(monkeypatch):
    from sara.ccro import regenerative_review as rr
    assert rr._WORKERS.acquire(blocking=False) and rr._WORKERS.acquire(blocking=False)
    try:
        with pytest.raises(ValueError,match="DATA_ENG_WORKER_BOUND"):
            rr.isolated_evaluation("/fixture.whl",{},{},"eA==")
    finally:
        rr._WORKERS.release();rr._WORKERS.release()
