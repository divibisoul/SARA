import hashlib
from sara.memory.regenerative_memory import RegenerativeMemory
from sara.ccro.sandhi_observation import SandhiObservationLedger

def digest(s):return hashlib.sha256(s.encode()).hexdigest()
def observation(cycle="cycle-1",nxt="cycle-2",prior=None):
    return {"kind":"ccro.sandhi.observation@1.0.0","cycle_id":cycle,"next_cycle_id":nxt,"prior_fruit_id":prior,
        "operation":"soul.vagus.regulate@1.0.0","operation_correlation_id":"corr-"+cycle,
        "fruit_poles":{"structuring":"admission contract","manifesting":"bounded live change"},
        "phases":[{"phase":phase,"outcome":"OBSERVED","evidence":{"artifact_sha256":digest(cycle+phase),"scope":"authenticated owner-attested test","state":state,"measure":{"value":i}}}
         for i,(phase,state) in enumerate([("BEGINNING","INPUT_RECEIVED"),("MIDDLE","VALIDATED_AND_ROUTED"),("END","EFFECT_APPLIED")])]}
def test_sandhi_record_restart_and_idempotent_replay(tmp_path):
    path=str(tmp_path/"sara.json");mem=RegenerativeMemory(persist_path=path);ledger=SandhiObservationLedger(mem)
    data=observation()
    first=ledger.observe("N02","event1","corr1",data)
    assert first["status"]=="SANDHI_COMMIT" and first["appended"] and first["local_record_complete"]
    assert first["external_execution_verified"] is False and first["canonical_promotion"] is False
    assert first["durability_state"]=="FILE_PERSISTED_NOT_RESTART_VERIFIED"
    recovered=RegenerativeMemory(persist_path=path);assert recovered.load_if_configured()
    after=SandhiObservationLedger(recovered)
    same=after.observe("N02","event2","corr2",data)
    assert same["status"]=="SANDHI_COMMIT" and not same["appended"]
    assert same["fruit_id"]==first["fruit_id"] and same["record_sha256"]==first["record_sha256"]
    assert len(recovered.trail())==1 and recovered.verify_history_integrity()
    conflict=observation();conflict["fruit_poles"]["manifesting"]="different"
    assert after.observe("N02","event3","corr3",conflict)["status"]=="REJECTED"
    assert len(recovered.trail())==1
    successor=after.observe("N02","event4","corr4",observation("cycle-2","cycle-3",first["fruit_id"]))
    assert successor["status"]=="SANDHI_COMMIT" and successor["appended"] and len(recovered.trail())==2
def test_sandhi_incomplete_invalid_and_legacy_not_fruit():
    mem=RegenerativeMemory();ledger=SandhiObservationLedger(mem)
    for data in ({}, {"kind":"ccro.sandhi.observation@1.0.0"},observation()):
        if data.get("phases"):data["phases"][2]["outcome"]="FAILED"
        assert ledger.observe("N02","event","corr",data)["status"]=="REJECTED"
    assert not mem.trail()

def test_authenticated_existing_v3_ingress_stores_sandhi_and_returns_signed_receipt(monkeypatch,tmp_path):
    import base64,hmac,json,threading,urllib.request
    from sara.service.http_api import create_server
    key="n02-ccro-fruit-fixture-xxxxxxxxxxxx"; token="sara-fruit-fixture-token-xxxxxxxx"
    monkeypatch.setenv("SARA_API_TOKEN",token)
    monkeypatch.setenv("SOUL_ORIGIN_CIRCULATION_V3_ENABLED","true")
    monkeypatch.setenv("SOUL_CIRCULATION_N02_CCRO_KEY",key)
    monkeypatch.setenv("SOUL_SANDHI_OBSERVATION_ENABLED","true")
    monkeypatch.setenv("SARA_MEMORY_PERSIST_PATH",str(tmp_path/"memory.json"))
    server=create_server("127.0.0.1",0,fail_closed=True)
    t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
    try:
        def post(event_id):
            cap="soul.event.deliver@1.0.0"; corr="corr-"+event_id
            p={"origin":"N02","target":"CCRO","eventId":event_id,"correlationId":corr,"type":"soul.observation","data":observation()}
            raw=json.dumps(p,separators=(",",":")).encode(); b=base64.b64encode(raw).decode()
            def mac(part,body):return hmac.new(key.encode(),f"soul.circulation/3{part}\nN02\nCCRO\n{cap}\n{corr}\n{body}".encode(),hashlib.sha256).hexdigest()
            msg={"source":"N02","gateway":"N01","capability":cap,"correlation_id":corr,"payload":{"origin":"N02","target":"CCRO","body_b64":b,"originProof":mac("",b)}}
            req=urllib.request.Request(f"http://127.0.0.1:{server.server_port}/v1/circulation/v3",data=json.dumps(msg).encode(),method="POST",headers={"Authorization":"Bearer "+token,"X-Correlation-ID":corr,"Content-Type":"application/json"})
            with urllib.request.urlopen(req,timeout=10) as response: out=json.loads(response.read())
            assert out["consumerProof"]==mac("/receipt",out["receipt_b64"])
            rec=json.loads(base64.b64decode(out["receipt_b64"]))
            assert rec["state"]=="CONSUMED" and rec["bodySha256"]==hashlib.sha256(raw).hexdigest()
            return rec["sandhi"]
        first=post("first");second=post("second");assert first["status"]=="SANDHI_COMMIT" and first["appended"] and not second["appended"]
        assert first["fruit_id"]==second["fruit_id"] and first["record_sha256"]==second["record_sha256"]
    finally:
        server.shutdown();server.server_close();t.join(timeout=5)

def test_explicit_cohort_reciprocity_and_reload(tmp_path):
    from ccro_cycle.sandhi_relations import project_fruit_network
    path=str(tmp_path/"cohort.json"); mem=RegenerativeMemory(persist_path=path)
    ledger=SandhiObservationLedger(mem)
    a=ledger.observe("N02","event1","corr1",observation("cycle-a","cycle-c"))
    b=ledger.observe("N03","event2","corr2",observation("cycle-b","cycle-d"))
    raw,records=ledger._load()
    assert project_fruit_network(raw)["edges"]==[]
    common=sorted(set(records[a["fruit_id"]][1]["receipt"]["foundation_refs"]) & set(records[b["fruit_id"]][1]["receipt"]["foundation_refs"]))
    proof={"scope":"same explicitly declared test run","receipt_a":a["record_sha256"],"receipt_b":b["record_sha256"]}
    first=ledger.relate_contemporaries(a["fruit_id"],b["fruit_id"],"test-cohort","local-test",common,proof)
    assert first["appended"] and len(first["network"]["edges"])==2
    assert all(not e["transport_observed"] for e in first["network"]["edges"])
    assert first["network"]["edges"][0]["reciprocal_id"]==first["network"]["edges"][1]["edge_id"]
    recovered=RegenerativeMemory(persist_path=path);assert recovered.load_if_configured()
    after=SandhiObservationLedger(recovered)
    second=after.relate_contemporaries(a["fruit_id"],b["fruit_id"],"test-cohort","local-test",common,proof)
    assert not second["appended"] and second["network"]==first["network"]
    assert recovered.verify_history_integrity() and len(recovered.trail())==3
    import pytest
    with pytest.raises(ValueError):
        after.relate_contemporaries(a["fruit_id"],b["fruit_id"],"test-cohort","local-test",common,{**proof,"scope":"different"})

def test_n01_legacy_observation_uses_shared_authority_and_signed_reply(monkeypatch,tmp_path):
    import hmac,json,threading,urllib.request,urllib.error
    from sara.service.http_api import create_server
    key="local-n01-owner-fixture-key-xxxxxxxx";token="local-sara-owner-fixture-token-xxxx"
    monkeypatch.setenv("SARA_API_TOKEN",token)
    monkeypatch.setenv("SOUL_N01_CIRCULATION_ENABLED","true")
    monkeypatch.setenv("SOUL_N01_CIRCULATION_KEY",key)
    monkeypatch.setenv("SOUL_ORIGIN_CIRCULATION_V3_ENABLED","true")
    monkeypatch.setenv("SOUL_CIRCULATION_N02_CCRO_KEY","independent-n02-fixture-key-xxxxxxxx")
    monkeypatch.setenv("SOUL_SANDHI_OBSERVATION_ENABLED","true")
    monkeypatch.setenv("SARA_MEMORY_PERSIST_PATH",str(tmp_path/"memory.json"))
    server=create_server("127.0.0.1",0,fail_closed=True)
    t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
    try:
        def post(mid,target="CCRODomainAdapter",sign=key):
            corr="corr-"+mid
            body={"source":"N01","target":target,"type":"soul.event.observation@1.0.0","message_id":mid,"correlation_id":corr,"priority":85,"ttl":30000,"vagus_version":"1.0","payload":observation("n01cycle","n01next")}
            raw=json.dumps(body,separators=(",",":")).encode()
            mac=hmac.new(sign.encode(),raw,hashlib.sha256).hexdigest()
            req=urllib.request.Request(f"http://127.0.0.1:{server.server_port}/v1/vagus",data=raw,method="POST",headers={"Authorization":"Bearer "+token,"X-Correlation-ID":corr,"Content-Type":"application/json","X-N01-Circulation-Hmac":mac})
            try:
                with urllib.request.urlopen(req,timeout=20) as response:
                    data=response.read()
                    expected=hmac.new(key.encode(),("receipt:"+hashlib.sha256(raw).hexdigest()+":").encode()+data,hashlib.sha256).hexdigest()
                    assert response.headers["X-N01-Circulation-Receipt-Hmac"]==expected
                    return response.status,json.loads(data)
            except urllib.error.HTTPError as err:return err.code,json.loads(err.read())
        assert post("badkey",sign="not-the-key")[0]==403
        wrong=post("wrong-target",target="SARA")[1]["event_receipt"]
        assert wrong["sandhi"]["status"]=="NOT_ENABLED_OR_WRONG_OWNER"
        first=post("first")[1]["event_receipt"]["sandhi"]
        assert first["status"]=="SANDHI_COMMIT" and first["appended"]
        second=post("second")[1]["event_receipt"]["sandhi"]
        assert second["status"]=="SANDHI_COMMIT" and not second["appended"]
        assert first["fruit_id"]==second["fruit_id"]
        assert server.origin_circulation.fruit_observer is server.sandhi_observer
        assert len(server.sandhi_observer._load()[1])==1
    finally:
        server.shutdown();server.server_close();t.join(timeout=5)
