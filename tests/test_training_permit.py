"""Independent explicitly configured disposable SARA authorization policy."""
import time,json
from test_opposite_review_runtime import start,send,KEYS
KIND="ccro.training.permit.request@1.0.0"
def action():
    return {"schema":"soul.training.action/1","origin":"N06","target":"N07","operation":"neural.learn@1.0.0","correlation_id":"fixture-training-001","purpose":"isolated-authorization-test","vector_sha256":"a"*64,"dimension":8,"model_sha256":"e455cd1f1bfde592d47080a15272a2aefebf929969b0dd3f65585c4f4b0fee30","matrix_sha256":"df35fbb77422eed73919850893af4d6abf0d017f8f63c8fe3c622c0ac5efdce0","ccro_pin":"cb07e57e14d0b6d9bfda76025a8c4284bfb3fe57"}
def test_action_bound_review_once(monkeypatch,tmp_path):
    monkeypatch.setitem(KEYS,("N07","CCRO"),"fixture-n07-sara-policy-key-xxxxxxxx")
    a=action()
    monkeypatch.setenv("SOUL_TRAINING_PERMIT_FIXTURE_ONLY","true")
    monkeypatch.setenv("SOUL_SARA_TRAINING_POLICY_JSON",json.dumps({"policy_id":"fixture-review-policy","action":a,"expires_at_ms":int(time.time()*1000)+60000,"max_effects":1}))
    s,t=start(monkeypatch,tmp_path)
    try:
        payload={"kind":KIND,"action":a};before=s.sandhi_observer._load()[0]
        bad={"kind":KIND,"action":{**a,"vector_sha256":"b"*64}}
        _,out,_,_=send(s,"N07","CCRO","bad-action",bad);assert out["training_permit"]["status"]=="DENIED"
        _,out,_,_=send(s,"N02","CCRO","wrong-owner",payload);assert out["training_permit"]["status"]=="DENIED"
        _,out,_,_=send(s,"N07","CCRO","review-action",payload);v=out["training_permit"];assert v["status"]=="AUTHORIZED_LOCAL_FIXTURE_POLICY" and v["action"]==a and v["max_effects"]==1
        _,out,_,_=send(s,"N07","CCRO","same-action",payload);assert out["training_permit"]["status"]=="DENIED"
        assert s.sandhi_observer._load()[0]==before
        assert s.sara_system.components["trace"].verify() and s.sara_system.components["provenance"].verify_integrity()
    finally:s.shutdown();s.server_close();t.join(timeout=5)

def test_permit_restart_denies_reissue_and_fruit_linkage(monkeypatch,tmp_path):
    from test_sandhi_observation_ledger import observation
    monkeypatch.setitem(KEYS,("N07","CCRO"),"fixture-n07-sara-policy-key-xxxxxxxx")
    a=action();monkeypatch.setenv("SOUL_TRAINING_PERMIT_FIXTURE_ONLY","true")
    monkeypatch.setenv("SOUL_SARA_TRAINING_POLICY_JSON",json.dumps({"policy_id":"fixture-review-policy","action":a,"expires_at_ms":int(time.time()*1000)+60000,"max_effects":1}))
    s,t=start(monkeypatch,tmp_path)
    try:
        payload={"kind":KIND,"action":a};_,reply,_,_=send(s,"N07","CCRO","permit",payload);r=reply["training_permit"];assert r["status"]=="AUTHORIZED_LOCAL_FIXTURE_POLICY"
        obs=observation("fixture-training-fruit","fixture-training-next");obs["operation"]="neural.learn@1.0.0";obs["operation_correlation_id"]=a["correlation_id"];measure=obs["phases"][2]["evidence"]["measure"];measure.update(applied=True,training_action_sha256=r["action_sha256"],training_sara_review_sha256="0"*64)
        _,out,_,_=send(s,"N07","CCRO","bad-link",obs);assert out["sandhi"]["status"]=="REJECTED"
        measure["training_sara_review_sha256"]=r["review_sha256"]
        _,out,_,_=send(s,"N07","CCRO","linked-fixture",obs);v=out["sandhi"];assert v["status"]=="SANDHI_COMMIT" and v["identity_registration_status"]=="LOCAL_IDENTITY_REGISTERED"
        obs["cycle_id"]="fixture-training-other";_,out,_,_=send(s,"N07","CCRO","duplicate-action",obs);assert out["sandhi"]["status"]=="REJECTED"
        raw=s.sandhi_observer._load()[0]
    finally:s.shutdown();s.server_close();t.join(timeout=5)
    s,t=start(monkeypatch,tmp_path)
    try:
        _,out,_,_=send(s,"N07","CCRO","permit-restart",payload);assert out["training_permit"]["status"]=="DENIED"
        assert s.sandhi_observer._load()[0]==raw
    finally:s.shutdown();s.server_close();t.join(timeout=5)

def test_prior_pin_cannot_authorize_under_new_exact_pin(monkeypatch,tmp_path):
    from sara.ccro.training_permit import shape
    monkeypatch.setitem(KEYS,("N07","CCRO"),"fixture-n07-sara-policy-key-xxxxxxxx")
    a=action();old={**a,"ccro_pin":"1970edd66bace521fd2124730ea642ad53af5b5b"}
    old67={**a,"ccro_pin":"16840cceced78c2b88f45ba78318302a9e7f1584"}
    assert shape(a) and not shape(old) and not shape(old67)
    monkeypatch.setenv("SOUL_TRAINING_PERMIT_FIXTURE_ONLY","true")
    monkeypatch.setenv("SOUL_SARA_TRAINING_POLICY_JSON",json.dumps({"policy_id":"fixture-new-pin-policy","action":a,"expires_at_ms":int(time.time()*1000)+60000,"max_effects":1}))
    s,t=start(monkeypatch,tmp_path)
    try:
        before=s.sandhi_observer._load()[0];versions=s.sandhi_observer.memory.trail()
        _,reply,_,_=send(s,"N07","CCRO","prior-pin-rejected",{"kind":KIND,"action":old})
        denied=reply["training_permit"]
        assert denied["status"]=="DENIED" and denied["action_authorized"] is False
        _,reply,_,_=send(s,"N07","CCRO","prior67-pin-rejected",{"kind":KIND,"action":old67})
        assert reply["training_permit"]["status"]=="DENIED" and reply["training_permit"]["action_authorized"] is False
        assert s.sandhi_observer._load()[0]==before and s.sandhi_observer.memory.trail()==versions
    finally:s.shutdown();s.server_close();t.join(timeout=5)
