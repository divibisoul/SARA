"""Structural signed ingress tests; native effects independently verified by live harness."""
from copy import deepcopy
import json,base64
from test_opposite_review_runtime import start,send,review_request,KEYS,KIND
from test_sandhi_observation_ledger import observation
from ccro_cycle.matrix_cycles import snapshot_digest

def test_n07_signed_case_scope_and_mirror(monkeypatch,tmp_path):
    monkeypatch.setitem(KEYS,("N07","CCRO"),"fixture-n07-ccro-distinct-key-xxxxxxxx")
    for k in ("SOUL_SANDHI_RULE_CASES_ENABLED","SOUL_SANDHI_LEARNING_CASE_ENABLED","SOUL_SANDHI_MIRROR_REVIEW_ENABLED"):monkeypatch.setenv(k,"true")
    s,t=start(monkeypatch,tmp_path)
    try:
        obs=observation("fresh-n07-fixture","fresh-n07-next");obs["operation"]="neural.learn@1.0.0";obs["operation_correlation_id"]="fresh-n07-local"
        ev=obs["phases"][2]["evidence"];ev["measure"]={"applied":True,"route_attempts":1,"route_weight":.5,"store_configured":False}
        _,reply,_,_=send(s,"N07","CCRO","fixture-fruit",obs);fid=reply["sandhi"]["fruit_id"];record_sha=reply["sandhi"]["record_sha256"]
        ledger=s.sandhi_observer;raw,recs=ledger._load();record=recs[fid][1]
        a={"steps":0,"experiences":0,"supervised":0,"attempts":0,"weight":.5};b={**a,**{k:1 for k in ("steps","experiences","supervised","attempts")}}
        payload={"kind":"ccro.sandhi.learning-case@1.0.0","fruit_id":fid,"record_sha256":record_sha,"measurement":{"cycle_id":obs["cycle_id"],"correlation_id":obs["operation_correlation_id"],"effect_hash":ev["artifact_sha256"],"applied_before":a,"applied_after":b,"replay_before":b,"replay_after":b,"store_configured":False}}
        bad=deepcopy(payload);bad["measurement"]["replay_after"]["attempts"]=2
        _,out,_,_=send(s,"N07","CCRO","bad-case",bad);assert out["learning_case"]["status"]=="BLOCKED"
        _,out,_,_=send(s,"N02","CCRO","wrong-owner",payload);assert out["learning_case"]["status"]=="NOT_ENABLED_OR_WRONG_OWNER"
        _,out,_,_=send(s,"N07","CCRO","case",payload);assert out["learning_case"]["status"]=="CASE_RECORDED" and out["learning_case"]["appended"]
        _,out,_,_=send(s,"N07","CCRO","case-repeat",payload);assert not out["learning_case"]["appended"]
        q=review_request("N07",record)
        q["epistemology"]["mechanism_ref"]="n07-learning-identity-guard/1"
        for f in next(v.state["facts"] for v in ledger.memory.trail() if v.label=="ccro:rule-case:"+fid):
            d=json.loads(base64.b64decode(f["raw_b64"]));q["fruto_dual"][d["role"]]={"mechanism_id":d["mechanism_id"],"criterion_id":d["criterion_id"],"case_fact_id":f["id"],"case_sha256":f["sha256"],"result":"PASS"}
        # Source fixture is not native evidence, hence epistemology remains LACUNA.
        _,out,_,_=send(s,"N07","CCRO","v1",{"kind":KIND,"request":q});assert out["opposite_review"]["status"]=="LACUNA" and out["opposite_review"]["review_only_case_fact_count"]==2
        _,out,_,_=send(s,"N07","CCRO","mirror",{"kind":"ccro.sandhi.mirror-review.request@1.0.0","request":q});r=out["mirror_review"]["review"]
        assert r["status"]=="BLOCKED" and len(r["s4"]["options"])==1 and r["s4"]["options"][0]["decision"]=="DENY"
        assert ledger._load()[0]==raw and not r["runtime_activation"] and not r["inherited"]
    finally:s.shutdown();s.server_close();t.join(timeout=5)
