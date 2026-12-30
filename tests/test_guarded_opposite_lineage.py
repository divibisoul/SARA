import base64,hashlib,hmac,json,threading,urllib.request,urllib.error,uuid
from copy import deepcopy
from ccro_cycle.matrix_cycles import snapshot_digest
from ccro_cycle.sandhi_relations import project_fruit_network
from sara.ccro.sandhi_observation import SandhiObservationLedger
from sara.memory.regenerative_memory import RegenerativeMemory
from sara.service.http_api import create_server
from test_opposite_review_runtime import KEYS,TOKEN,send,review_request,KIND

def fixture_plan():
    nonce=uuid.uuid4().hex[:16]
    return {"plan_id":"fresh-"+nonce,"origin":"N02","owner":"SARA",
            "slots":[{"role":r,"command_id":nonce+"-"+r,"correlation_id":"corr-"+nonce+"-"+r,"factor":f}
                     for r,f in zip("ABCX",(.75,.5,1,.75))]}
COHORT_KIND="ccro.sandhi.cohort-declaration@1.0.0"

def control(s,role,value,priority=.8):
    slot=next(v for v in s.fixture_plan["slots"] if v["role"]==role);mid=slot["command_id"];corr=slot["correlation_id"];cap="soul.vagus.regulate@1.0.0";a,b="N02","SARA"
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

def config(monkeypatch,tmp_path,plan=None):
    plan=plan or fixture_plan()
    env={"SARA_API_TOKEN":TOKEN,"SOUL_ORIGIN_CIRCULATION_V3_ENABLED":"true","SOUL_N01_CIRCULATION_ENABLED":"false","SOUL_SANDHI_OBSERVATION_ENABLED":"true","SOUL_SANDHI_OPPOSITE_REVIEW_ENABLED":"true","SOUL_SANDHI_LOGICAL_OWNERS_ENABLED":"false","SOUL_SANDHI_RECOVERY_ENABLED":"true","SOUL_SANDHI_GUARDED_LINEAGE_ENABLED":"true","SOUL_SANDHI_RULE_CASES_ENABLED":"true","SOUL_SANDHI_GUARDED_LINEAGE_PLAN":json.dumps(plan),"SARA_MEM0_HISTORY_PROJECTION":"0","SARA_MEMORY_PERSIST_PATH":str(tmp_path/"memory.json")}
    env.update({f"SOUL_CIRCULATION_{a}_{b}_KEY":k for (a,b),k in KEYS.items()})
    for k,v in env.items():monkeypatch.setenv(k,v)
    s=create_server("127.0.0.1",0,fail_closed=True);s.fixture_plan=plan;t=threading.Thread(target=s.serve_forever,daemon=True);t.start();return s,t

def test_guarded_four_new_native_cycles_positive_gate(monkeypatch,tmp_path):
    s,t=config(monkeypatch,tmp_path)
    try:
        trace=s.sara_system.components["trace"];ledger=s.sandhi_observer
        # A correction must never produce a fresh effect without its declared
        # pause and predecessor. This fails RED on unmodified #72.
        status,_=control(s,"B",.5);assert status==409
        assert not trace.query({"kind":"soul.vagus.regulated"})
        receipts={}
        expected=[(8,6),(6,4),(4,8),(8,6)]
        for slot,(before,after) in zip(s.fixture_plan["slots"],expected):
            role=slot["role"];assert control(s,role,0)[0]==422
            if role=="B":assert control(s,role,.5,priority=.3)[0]==409
            status,out=control(s,role,slot["factor"]);assert status==200
            assert [out["state"],out["before"],out["after"]]==["APPLIED",before,after]
            r=out["recovery"];assert r["status"]=="SANDHI_COMMIT" and r["recovery_trace_verified"]
            receipts[role]=r
            if role=="B":assert control(s,role,.5)[0]==409
        assert len(trace.query({"kind":"soul.vagus.regulated"}))==4 and trace.verify()
        raw,records=ledger._load();assert len(records)==4 and len(raw["facts"])==17
        ids={r:rec["fruit_id"] for r,rec in receipts.items()}
        records_by_role={r:records[fid][1] for r,fid in ids.items()}
        assert records_by_role["B"]["receipt"]["prior_fruit_id"]==ids["A"]
        assert records_by_role["C"]["receipt"]["prior_fruit_id"]==ids["B"]
        assert records_by_role["X"]["receipt"]["prior_fruit_id"] is None
        cohort={"kind":COHORT_KIND,"fruit_a":ids["B"],"fruit_b":ids["X"],"cohort_id":"explicit-fixture-cohort","scope_id":"native-local-fixture",
                "foundation_refs":["F1.E"],"receipt_a":receipts["B"]["record_sha256"],"receipt_b":receipts["X"]["record_sha256"],"scope":"Explicit owner declaration for distinct measured local cycles"}
        _,res,_,_=send(s,"SARA","CCRO","cohort",cohort);assert res["sandhi_cohort"]["status"]=="COHORT_RECORDED"
        raw,records=ledger._load();assert len(raw["facts"])==19
        net=project_fruit_network(raw);edges={view:[e["edge_id"] for e in net["edges"] if e["send"]==ids["B"] and e["temporal_view"]==view] for view in ("ANCESTOR","CONTEMPORARY","DESCENDANT")}
        assert all(len(v)==1 for v in edges.values())
        cases=[v.state for v in ledger.memory.trail() if v.label.startswith("ccro:rule-case:")];assert len(cases)==1
        fact_cases=cases[0]["facts"];assert len(fact_cases)==2 and not ({f["id"] for f in fact_cases}&{f["id"] for f in raw["facts"]})
        request=review_request("SARA",records[ids["B"]][1])
        request["comprehension"]["meaning"]="Observed invalid-factor prevention and one native guarded correction in B; review local rule linkage."
        request["epistemology"].update(state="REAL",claim_scope="bounded native observations only",mechanism_ref="sara-guarded-vagus-recovery/1")
        request["relacao_parceiro"].update(ancestral=edges["ANCESTOR"],lateral=edges["CONTEMPORARY"],descendant=edges["DESCENDANT"],lacunas=[])
        for fact in fact_cases:
            decoded=json.loads(base64.b64decode(fact["raw_b64"]))
            request["fruto_dual"][decoded["role"]]={"mechanism_id":decoded["mechanism_id"],"criterion_id":decoded["criterion_id"],"case_fact_id":fact["id"],"case_sha256":fact["sha256"],"result":"PASS"}
        payload={"kind":KIND,"request":request};before=snapshot_digest(raw)
        _,out,_,_=send(s,"SARA","CCRO","opposite-B",payload);review=out["opposite_review"]
        assert review["status"]=="LOCAL_RECORD_LINKAGE_VERIFIED" and review["review"]["eligible_for_owner_review"]
        assert review["canonical_source_snapshot_sha256"]==before and review["review_projection_sha256"]!=before and review["review_only_case_fact_count"]==2
        assert not review["review"]["inherited"] and not review["review"]["canonical_promotion"] and not review["review"]["external_execution_verified"]
        _,dup,_,_=send(s,"SARA","CCRO","opposite-B-dup",payload);assert dup["opposite_review"]["review_id"]==review["review_id"] and not dup["opposite_review"]["review_record_appended"]
        assert ledger._load()[0]==raw and len(trace.query({"kind":"soul.vagus.regulated"}))==4
        from_disk=RegenerativeMemory(str(tmp_path/"memory.json"));assert from_disk.load_if_configured() and from_disk.verify_history_integrity()
        assert SandhiObservationLedger(from_disk)._load()[0]==raw
        assert len([v for v in ledger.memory.trail() if v.label.startswith("ccro:lineage-plan:")])==4
        from dataclasses import asdict
        (tmp_path/"guarded-lineage-proof.json").write_text(json.dumps({"scope":"FRESH_LOCAL_NATIVE_GUARDED_LINEAGE_FIXTURE_NOT_EXTERNAL_OR_HERDADA","plan":s.fixture_plan,"native_receipts":receipts,
            "review":review,"cohort":res["sandhi_cohort"],"raw_snapshot_sha256":before,
            "native_trace":[asdict(x) for x in trace.query({"kind":"soul.vagus.regulated"})],"trace_integrity":trace.verify(),
            "provenance_integrity":s.sara_system.components["provenance"].verify_integrity(),
            "raw_fact_count":len(raw["facts"]),"owner_fruit_count":len(records)},indent=2))
        plan=deepcopy(s.fixture_plan)
    finally:s.shutdown();s.server_close();t.join(timeout=5)
    # Restart clears in-memory receiver seen cache, not the durable reservation.
    reopened,t=config(monkeypatch,tmp_path,plan)
    try:
        assert control(reopened,"B",.5)[0]==409
        assert control(reopened,"A",0)[0]==409
        assert not reopened.sara_system.components["trace"].query({"kind":"soul.vagus.regulated"})
        assert reopened.sandhi_observer._load()[0]==raw
    finally:reopened.shutdown();reopened.server_close();t.join(timeout=5)


def test_reservation_persistence_failure_prevents_native_effect(monkeypatch,tmp_path):
    s,t=config(monkeypatch,tmp_path)
    try:
        assert control(s,"A",0)[0]==422
        monkeypatch.setattr(s.sandhi_observer.memory,"persist_if_configured",lambda:False)
        assert control(s,"A",.75)[0]==409
        assert not s.sara_system.components["trace"].query({"kind":"soul.vagus.regulated"})
        assert not s.sandhi_observer._load()[1]
        assert len([v for v in s.sandhi_observer.memory.trail() if v.label.startswith("ccro:lineage-plan:")])==1
        assert control(s,"A",.75)[0]==409
    finally:s.shutdown();s.server_close();t.join(timeout=5)


def test_changed_plan_cannot_reuse_durable_command_identity(monkeypatch,tmp_path):
    s,t=config(monkeypatch,tmp_path)
    try:
        assert control(s,"A",0)[0]==422
        assert control(s,"A",.75)[0]==200
        raw=s.sandhi_observer._load()[0]
        plan=deepcopy(s.fixture_plan);plan["plan_id"]+="-replacement"
    finally:s.shutdown();s.server_close();t.join(timeout=5)
    reopened,t=config(monkeypatch,tmp_path,plan)
    try:
        # A changed plan digest is not a new identity or authority to replay.
        assert control(reopened,"A",0)[0]==409
        assert control(reopened,"A",.75)[0]==409
        assert not reopened.sara_system.components["trace"].query({"kind":"soul.vagus.regulated"})
        assert reopened.sandhi_observer._load()[0]==raw
    finally:reopened.shutdown();reopened.server_close();t.join(timeout=5)
