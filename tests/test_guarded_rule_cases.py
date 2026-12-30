import base64,hashlib,hmac,json,threading,urllib.request,urllib.error,uuid
from copy import deepcopy
from ccro_cycle.matrix_cycles import snapshot_digest
from ccro_cycle.sandhi_relations import project_fruit_network
from sara.ccro.sandhi_observation import SandhiObservationLedger
from sara.memory.regenerative_memory import RegenerativeMemory
from sara.service.http_api import create_server
from test_opposite_review_runtime import KEYS,TOKEN,send,review_request,KIND

def control(s,role,value,priority=.8):
    mid="plan-"+role;corr="corr-"+mid;cap="soul.vagus.regulate@1.0.0";a,b="N02","SARA"
    p={"origin":a,"target":b,"commandId":mid,"causationId":corr,"command":"calm","processingRateFactor":value,"priority":priority}
    raw=json.dumps(p,separators=(",",":")).encode();b64=base64.b64encode(raw).decode()
    def mac(part,v):return hmac.new(KEYS[(a,b)].encode(),f"soul.circulation/3{part}\n{a}\n{b}\n{cap}\n{corr}\n{v}".encode(),hashlib.sha256).hexdigest()
    packet={"source":a,"gateway":"N01","capability":cap,"correlation_id":corr,"payload":{"origin":a,"target":b,"body_b64":b64,"originProof":mac("",b64)}}
    req=urllib.request.Request(f"http://127.0.0.1:{s.server_port}/v1/circulation/v3",data=json.dumps(packet).encode(),method="POST",headers={"Authorization":"Bearer "+TOKEN,"X-Correlation-ID":corr,"Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(req,timeout=10) as r:out=json.loads(r.read())
    except urllib.error.HTTPError as e:return e.code,json.loads(e.read())
    assert hmac.compare_digest(out["consumerProof"],mac("/receipt",out["receipt_b64"]))
    return 200,json.loads(base64.b64decode(out["receipt_b64"],validate=True))

def config(monkeypatch,tmp_path,enabled=True):
    env={"SARA_API_TOKEN":TOKEN,"SOUL_ORIGIN_CIRCULATION_V3_ENABLED":"true","SOUL_N01_CIRCULATION_ENABLED":"false","SOUL_SANDHI_OBSERVATION_ENABLED":"true","SOUL_SANDHI_OPPOSITE_REVIEW_ENABLED":"true","SOUL_SANDHI_LOGICAL_OWNERS_ENABLED":"false","SOUL_SANDHI_RECOVERY_ENABLED":"true","SOUL_SANDHI_RULE_CASES_ENABLED":"true" if enabled else "false","SARA_MEM0_HISTORY_PROJECTION":"0","SARA_MEMORY_PERSIST_PATH":str(tmp_path/"memory.json")}
    env.update({f"SOUL_CIRCULATION_{a}_{b}_KEY":k for (a,b),k in KEYS.items()})
    for k,v in env.items():monkeypatch.setenv(k,v)
    s=create_server("127.0.0.1",0,fail_closed=True);t=threading.Thread(target=s.serve_forever,daemon=True);t.start();return s,t

def test_guarded_actual_preventive_generative_cases_review_lacuna(monkeypatch,tmp_path):
    s,t=config(monkeypatch,tmp_path)
    try:
        ledger=s.sandhi_observer;trace=s.sara_system.components["trace"]
        role="fresh-"+uuid.uuid4().hex
        assert control(s,role,0)[0]==422
        assert not trace.query({"kind":"soul.vagus.regulated"})
        assert control(s,role,.5,priority=.3)[0]==409
        status,out=control(s,role,.5);assert status==200
        assert [out["state"],out["before"],out["after"]]==["APPLIED",8,4]
        assert out["recovery"]["status"]=="SANDHI_COMMIT" and out["recovery"]["recovery_trace_verified"]
        native_result=deepcopy(out)
        assert control(s,role,.5)[0]==409
        assert len(trace.query({"kind":"soul.vagus.regulated"}))==1 and trace.verify()
        raw,records=ledger._load();assert len(records)==1 and len(raw["facts"])==5
        fid=out["recovery"]["fruit_id"];record=records[fid][1]
        cases=[v.state for v in ledger.memory.trail() if v.label.startswith("ccro:rule-case:")]
        assert len(cases)==1  # RED: #72 lacks an actual typed-case producer
        facts=cases[0]["facts"];assert len(facts)==2 and not ({f["id"] for f in facts}&{f["id"] for f in raw["facts"]})
        request=review_request("SARA",record)
        request["epistemology"].update(state="REAL",claim_scope="Actual bounded native guarded cases only",mechanism_ref="sara-guarded-vagus-recovery/1")
        request["comprehension"]["meaning"]="Actual invalid-factor rejection and one native corrected effect; no genealogy evidence."
        for fact in facts:
            decoded=json.loads(base64.b64decode(fact["raw_b64"]))
            request["fruto_dual"][decoded["role"]]={"mechanism_id":decoded["mechanism_id"],"criterion_id":decoded["criterion_id"],"case_fact_id":fact["id"],"case_sha256":fact["sha256"],"result":"PASS"}
            before=json.loads(decoded["observed_before"]);after=json.loads(decoded["observed_after"])
            if decoded["role"]=="preventive":assert before["budget"]==after["budget"] and before["effects"]==after["effects"]==0
            else:assert before["budget"]["limit"]==8 and after["budget"]["limit"]==4 and before["effects"]==0 and after["effects"]==1
        payload={"kind":KIND,"request":request};before=snapshot_digest(raw)
        _,out,_,_=send(s,"SARA","CCRO","typed-review",payload);v=out["opposite_review"]
        assert v["status"]=="LACUNA" and v["review_only_case_fact_count"]==2
        assert v["canonical_source_snapshot_sha256"]==before and v["review_projection_sha256"]!=before
        assert v["review"]["gaps"]==["PARTNER_ANCESTRAL_LACUNA","PARTNER_LATERAL_LACUNA","PARTNER_DESCENDANT_LACUNA"]
        assert not v["review"]["inherited"] and not v["review"]["canonical_promotion"]
        _,dup,_,_=send(s,"SARA","CCRO","typed-review-2",payload);assert dup["opposite_review"]["review_id"]==v["review_id"] and not dup["opposite_review"]["review_record_appended"]
        assert ledger._load()[0]==raw and len(trace.query({"kind":"soul.vagus.regulated"}))==1
        restored=RegenerativeMemory(str(tmp_path/"memory.json"));assert restored.load_if_configured() and restored.verify_history_integrity()
        assert SandhiObservationLedger(restored)._load()[0]==raw
        # Neither older loader nor disabled mode produces a case from a
        # historical recovery, nor pulls case metadata into raw snapshots.
        assert len(project_fruit_network(raw)["edges"])==0
        assert s.sara_system.components["provenance"].verify_integrity()
        from dataclasses import asdict
        (tmp_path/"fixture-proof.json").write_text(json.dumps({"scope":"FRESH_LOCAL_NATIVE_GUARDED_CASE_FIXTURE_NOT_EXTERNAL_OR_INHERITED","native_receipt":native_result,"review":v,"raw_snapshot_sha256":before,
            "case_metadata":cases[0],"native_trace":[asdict(x) for x in trace.query({"kind":"soul.vagus.regulated"})],
            "trace_integrity":True,"provenance_integrity":True,"raw_fact_count":len(raw["facts"]),"owner_fruit_count":len(records)},indent=2))
        # Memory structurally valid but duplicate case metadata is not evidence.
        label="ccro:rule-case:"+fid
        ledger.memory.store(deepcopy(cases[0]),label=label)
        assert ledger.memory.verify_history_integrity()
        _,bad,_,_=send(s,"SARA","CCRO","typed-review-corrupt",payload)
        assert bad["opposite_review"]["status"]=="BLOCKED" and not bad["opposite_review"]["review_record_appended"]
        assert ledger._load()[0]==raw and len(trace.query({"kind":"soul.vagus.regulated"}))==1
    finally:s.shutdown();s.server_close();t.join(timeout=5)

def test_rule_case_flag_off_preserves_previous_shape(monkeypatch,tmp_path):
    s,t=config(monkeypatch,tmp_path,False)
    try:
        assert control(s,"ordinary-recovery",0)[0]==422
        status,out=control(s,"ordinary-recovery",.5);assert status==200 and out["recovery"]["status"]=="SANDHI_COMMIT"
        ledger=s.sandhi_observer;assert len(ledger._load()[0]["facts"])==5
        assert not any(v.label.startswith("ccro:rule-case:") for v in ledger.memory.trail())
    finally:s.shutdown();s.server_close();t.join(timeout=5)

def test_optional_case_store_failure_preserves_native_fruit(monkeypatch,tmp_path):
    s,t=config(monkeypatch,tmp_path)
    try:
        mem=s.sandhi_observer.memory;original=mem.store
        def store(state,label=""):
            if label.startswith("ccro:rule-case:"):raise OSError("fixture optional metadata write")
            return original(state,label)
        monkeypatch.setattr(mem,"store",store)
        role="case-failure-"+uuid.uuid4().hex[:12]
        assert control(s,role,0)[0]==422
        status,out=control(s,role,.5)
        assert status==200 and out["state"]=="APPLIED" and out["recovery"]["status"]=="SANDHI_COMMIT"
        assert out["recovery"]["rule_cases_status"]=="UNCONFIRMED_CASE_METADATA"
        assert len(s.sandhi_observer._load()[0]["facts"])==5 and len(s.sara_system.components["trace"].query({"kind":"soul.vagus.regulated"}))==1
        assert not any(v.label.startswith("ccro:rule-case:") for v in mem.trail())
        restored=RegenerativeMemory(str(tmp_path/"memory.json"));assert restored.load_if_configured()
        assert len(SandhiObservationLedger(restored)._load()[0]["facts"])==5
    finally:s.shutdown();s.server_close();t.join(timeout=5)
