import base64,hashlib,hmac,json,threading,urllib.request,urllib.error
from copy import deepcopy
from sara.ccro.sandhi_observation import SandhiObservationLedger
from sara.memory.regenerative_memory import RegenerativeMemory
from sara.service.http_api import create_server
from ccro_cycle.matrix_cycles import snapshot_digest
from test_sandhi_observation_ledger import observation
TOKEN="fixture-sara-opposite-auth-xxxxxxxx"
KEYS={("N02","SARA"):"fixture-n02-sara-owner-key-xxxxxxxxxx",("N02","CCRO"):"fixture-n02-ccro-owner-key-xxxxxxxxxx",("SARA","CCRO"):"fixture-sara-ccro-owner-key-xxxxxxxxx"}
N01="fixture-n01-owner-legacy-key-xxxxxxxx"
KIND="ccro.sandhi.opposite-gate.request@1.0.0"
sha=lambda x:hashlib.sha256(x).hexdigest()

def start(monkeypatch,tmp_path):
    env={"SARA_API_TOKEN":TOKEN,"SOUL_ORIGIN_CIRCULATION_V3_ENABLED":"true","SOUL_N01_CIRCULATION_ENABLED":"true","SOUL_N01_CIRCULATION_KEY":N01,"SOUL_SANDHI_OBSERVATION_ENABLED":"true","SOUL_SANDHI_OPPOSITE_REVIEW_ENABLED":"true","SOUL_SANDHI_LOGICAL_OWNERS_ENABLED":"false","SOUL_SANDHI_RECOVERY_ENABLED":"false","SARA_MEM0_HISTORY_PROJECTION":"0","SARA_MEMORY_PERSIST_PATH":str(tmp_path/"memory.json")}
    env.update({f"SOUL_CIRCULATION_{a}_{b}_KEY":k for (a,b),k in KEYS.items()})
    for k,v in env.items():monkeypatch.setenv(k,v)
    s=create_server("127.0.0.1",0,fail_closed=True);t=threading.Thread(target=s.serve_forever,daemon=True);t.start();return s,t

def send(s,a,b,mid,data,control=False,bad=False):
    corr="corr-"+mid;cap="soul.vagus.regulate@1.0.0" if control else "soul.event.deliver@1.0.0"
    p={"origin":a,"target":b}
    p.update({"commandId":mid,"causationId":corr,"command":"calm","processingRateFactor":.5,"priority":.8} if control else {"eventId":mid,"correlationId":corr,"type":"soul.observation","data":data})
    raw=json.dumps(p,separators=(",",":")).encode();b64=base64.b64encode(raw).decode()
    def mac(part,x):return hmac.new(KEYS[(a,b)].encode(),f"soul.circulation/3{part}\n{a}\n{b}\n{cap}\n{corr}\n{x}".encode(),hashlib.sha256).hexdigest()
    msg={"source":a,"gateway":"N01","capability":cap,"correlation_id":corr,"payload":{"origin":a,"target":b,"body_b64":b64,"originProof":"0"*64 if bad else mac("",b64)}}
    req=urllib.request.Request(f"http://127.0.0.1:{s.server_port}/v1/circulation/v3",data=json.dumps(msg).encode(),method="POST",headers={"Authorization":"Bearer "+TOKEN,"X-Correlation-ID":corr,"Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(req,timeout=10) as r:out=json.loads(r.read())
    except urllib.error.HTTPError as e:return e.code,json.loads(e.read()),raw,None
    assert hmac.compare_digest(out["consumerProof"],mac("/receipt",out["receipt_b64"]))
    recraw=base64.b64decode(out["receipt_b64"],validate=True);result=json.loads(recraw);assert result["bodySha256"]==sha(raw)
    return 200,result,raw,recraw

def legacy(s,mid,data):
    corr="corr-"+mid
    body={"source":"N01","target":"CCRODomainAdapter","type":"soul.event.observation@1.0.0","message_id":mid,"correlation_id":corr,"priority":85,"ttl":30000,"vagus_version":"1.0","payload":data}
    raw=json.dumps(body,separators=(",",":")).encode()
    sig=hmac.new(N01.encode(),raw,hashlib.sha256).hexdigest()
    req=urllib.request.Request(f"http://127.0.0.1:{s.server_port}/v1/vagus",data=raw,method="POST",headers={"Authorization":"Bearer "+TOKEN,"X-Correlation-ID":corr,"Content-Type":"application/json","X-N01-Circulation-Hmac":sig})
    with urllib.request.urlopen(req,timeout=10) as r:
        data=r.read();assert r.headers["X-N01-Circulation-Receipt-Hmac"]==hmac.new(N01.encode(),("receipt:"+sha(raw)+":").encode()+data,hashlib.sha256).hexdigest()
    return json.loads(data)["event_receipt"]

def review_request(owner,record):
    i=owner.lower();r=record["receipt"];f=record["facts"]
    def ref(x):return {"fact_id":x["id"],"sha256":x["sha256"]}
    return {"schema":"ccro.sandhi.opposite-gate@1.0.0","instance_id":i,"pair_id":i+"/PAIR/SHIVA_SHAKTI","cycle_id":r["cycle_id"],"rule_ref":"R3.1","factual_anchor":ref(f[0]),"comprehension":{"version":1,"meaning":"Candidate review; cases and genealogy absent.","previous_layer":None},
       "dual_par":{"kind":"ENVIA_RECEBE","left":{"identity_ref":i+"/SHIVA","role":"ENVIA"},"right":{"identity_ref":i+"/SHAKTI","role":"RECEBE"},"reciprocal_edge_ids":["EDGE:"+i+"/SHIVA->"+i+"/SHAKTI","EDGE:"+i+"/SHAKTI->"+i+"/SHIVA"],"relation_ref":"REL:"+i+"/PAIR/SHIVA_SHAKTI"},
       "stage":{"predominant":"S–S","simultaneous":["B–S","V–L","S–S"],"phase_anchor":"END"},"fruto_dual":{"preventive":None,"generative":None},
       "relacao_parceiro":{"complementary_rule_ref":"R3.3","ancestral":[],"lateral":[],"descendant":[],"lacunas":[{"direction":d,"reason":"No recorded relation","reopen":"Owner-backed evidence"} for d in ("ancestral","lateral","descendant")]},
       "infinito_finito":{"finite_instance_id":i,"cycle_position":19,"dimension":"HEIGHT","scope":"local review","iterations_used":1,"max_iterations":3,"frontier":[],"infinite_execution":False},
       "epistemology":{"state":"LACUNA","claim_scope":"Recorded owner observation, not proved rule-case","source_refs":[ref(f[2])],"mechanism_ref":"sara-vagus-admission","reopen":{"trigger":"Actual distinct case evidence","owner":owner}},"local_fruit_id":r["fruit_id"],"requested_evolution_state":"CANDIDATA"}

def test_native_vagus_http_signed_review_lacuna_dedup_and_owner_guard(monkeypatch,tmp_path):
    s,t=start(monkeypatch,tmp_path)
    try:
        status,ctrl,raw,recraw=send(s,"N02","SARA","control",{},control=True)
        assert status==200 and [ctrl["state"],ctrl["before"],ctrl["after"]]==["APPLIED",8,4]
        obs=observation("native-fixture","native-next");obs["operation_correlation_id"]="corr-control"
        # Explicit fixture attestation tied to actual local native and signed receipts.
        for p,h,m in zip(obs["phases"],(sha(raw),sha(json.dumps({"trace_hash":ctrl["trace_hash"]}).encode()),sha(recraw)),({"scope":"local"},{"verified_receipt":True},{"before":8,"after":4})):
            p["evidence"].update(artifact_sha256=h,scope="actual native SARA fixture",measure=m)
        _,reply,_,_=send(s,"SARA","CCRO","fruit",obs);assert reply["sandhi"]["status"]=="SANDHI_COMMIT" and "opposite_review" not in reply
        ledger=s.sandhi_observer;before,records=ledger._load();fid=reply["sandhi"]["fruit_id"]
        payload={"kind":KIND,"request":review_request("SARA",records[fid][1])}
        _,reply,_,_=send(s,"SARA","CCRO","review-a",payload);v=reply["opposite_review"]
        assert v["status"]=="LACUNA" and v["review"]["source_snapshot_sha256"]==snapshot_digest(before)
        assert not v["review"]["inherited"] and not v["review"]["canonical_promotion"] and v["review_record_appended"]
        assert {"FRUIT_PREVENTIVE_LACUNA","FRUIT_GENERATIVE_LACUNA","PARTNER_ANCESTRAL_LACUNA","PARTNER_LATERAL_LACUNA","PARTNER_DESCENDANT_LACUNA"}<=set(v["review"]["gaps"])
        _,again,_,_=send(s,"SARA","CCRO","review-b",payload);assert again["opposite_review"]["review_id"]==v["review_id"] and not again["opposite_review"]["review_record_appended"]
        assert send(s,"N02","CCRO","forged",payload,bad=True)[0]==403
        _,cross,_,_=send(s,"N02","CCRO","cross",payload);assert cross["opposite_review"]["status"]=="BLOCKED" and not cross["opposite_review"]["review_record_appended"]
        _,bad,_,_=send(s,"SARA","CCRO","malformed",{"kind":KIND,"request":[]});assert bad["opposite_review"]["status"]=="BLOCKED" and not bad["opposite_review"]["review_record_appended"]
        changed=deepcopy(payload);changed["request"]["requested_evolution_state"]="HERDADA"
        _,blocked,_,_=send(s,"SARA","CCRO","herdada",changed);assert blocked["opposite_review"]["status"]=="BLOCKED" and not blocked["opposite_review"]["review_record_appended"]
        assert ledger._load()[0]==before and len(ledger._load()[1])==1
        assert len([v for v in ledger.memory.trail() if v.label.startswith("ccro:opposite-review:")])==1
        restored=RegenerativeMemory(str(tmp_path/"memory.json"));assert restored.load_if_configured() and restored.verify_history_integrity()
        assert SandhiObservationLedger(restored)._load()[0]==before
        assert s.sara_system.components["trace"].verify() and s.sara_system.components["provenance"].verify_integrity()
    finally:s.shutdown();s.server_close();t.join(timeout=5)

def test_legacy_n01_signed_review_and_flag_off(monkeypatch,tmp_path):
    s,t=start(monkeypatch,tmp_path)
    try:
        first=legacy(s,"legacy-fruit",observation("n01-cycle","n01-next"))
        ledger=s.sandhi_observer;raw,records=ledger._load()
        payload={"kind":KIND,"request":review_request("N01",records[first["sandhi"]["fruit_id"]][1])}
        assert legacy(s,"legacy-review",payload)["opposite_review"]["status"]=="LACUNA"
        s.opposite_review_enabled=False
        d=legacy(s,"legacy-disabled",payload)["opposite_review"]
        assert d["status"]=="NOT_ENABLED_OR_WRONG_OWNER" and not d["review_record_appended"]
        assert ledger._load()[0]==raw
    finally:s.shutdown();s.server_close();t.join(timeout=5)

def test_review_scope_capacity_and_persistence_uncertainty(tmp_path,monkeypatch):
    import sara.ccro.sandhi_observation as mod
    from sara.monitoring.decision_trace import DecisionTrace
    mem=RegenerativeMemory(str(tmp_path/"scope.json"));ledger=SandhiObservationLedger(mem,review_trace=DecisionTrace())
    # Trusted fixture only: no transport or external effect asserted here.
    a=ledger.observe("SARA","one","one-corr",observation("scope-a","scope-a-next"))
    b=ledger.observe("N02","two","two-corr",observation("scope-b","scope-b-next"))
    raw,records=ledger._load()
    p={"kind":KIND,"request":review_request("SARA",records[a["fruit_id"]][1])}
    other=records[b["fruit_id"]][1]["facts"][0]
    foreign=deepcopy(p);foreign["request"]["factual_anchor"]={"fact_id":other["id"],"sha256":other["sha256"]}
    d=ledger.review_opposite("SARA","foreign","corr-foreign",foreign)
    assert d["reason"]=="REVIEW_FACT_SCOPE_NOT_AUTHORIZED" and not d["review_record_appended"]
    bad_hash=deepcopy(p);bad_hash["request"]["factual_anchor"]["sha256"]="0"*64
    d=ledger.review_opposite("SARA","bad-hash","corr-bad-hash",bad_hash)
    assert d["status"]=="BLOCKED" and "FACTUAL_ANCHOR_MISMATCH" in d["review"]["findings"] and not d["review_record_appended"]
    with monkeypatch.context() as m:
        def failed():raise OSError("fixture store error")
        m.setattr(mem,"persist_if_configured",failed)
        d=ledger.review_opposite("SARA","review-failed","corr-review-failed",p)
        assert d["status"]=="UNCONFIRMED" and d["review_record_appended"]
        rid=d["review_id"]
    monkeypatch.setattr(mod,"OPPOSITE_REVIEW_LIMIT",1)
    repeat=ledger.review_opposite("SARA","review-confirm","corr-review-confirm",p)
    assert repeat["review_id"]==rid and repeat["status"]=="LACUNA" and not repeat["review_record_appended"]
    assert repeat["durability_state"]=="FILE_PERSISTED_NOT_RESTART_VERIFIED"
    new=deepcopy(p);new["request"]["comprehension"]["meaning"]="distinct new request"
    denied=ledger.review_opposite("SARA","review-new","corr-review-new",new)
    assert denied["reason"]=="REVIEW_SCOPE_CAPACITY" and not denied["review_record_appended"]
    assert ledger._load()[0]==raw and len([v for v in mem.trail() if v.label.startswith("ccro:opposite-review:")])==1
    # Tamper review metadata only; native facts remain unchanged, but new
    # review admission fails closed at whole-memory integrity.
    version=next(v for v in mem._versions if v.label.startswith("ccro:opposite-review:"))
    version.state["review"]["status"]="LOCAL_RECORD_LINKAGE_VERIFIED"
    assert ledger.review_opposite("SARA","tampered","corr-tampered",p)["reason"]=="REVIEW_RUNTIME_INTEGRITY_REQUIRED"
    assert ledger._load()[0]==raw
