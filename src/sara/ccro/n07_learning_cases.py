"""Authenticated N07 measured case sidecar; no canonical fact or effect rewrite."""
import base64,json,math,re
from ccro_cycle.matrix_cycles import make_fact
from sara.ccro.guarded_rule_cases import encode,digest,CASE_PREFIX,CASE_LIMIT
KIND="ccro.sandhi.learning-case@1.0.0"
MECHANISM="n07-learning-identity-guard/1"
FIELDS={"steps","experiences","supervised","attempts","weight"}

def derive(record,payload):
    m=payload["measurement"];r=record["receipt"];fid=record["fruit_id"]
    if (set(payload)!={"kind","fruit_id","record_sha256","measurement"} or payload["kind"]!=KIND or record["owner"]!="N07"
            or payload["fruit_id"]!=fid or payload["record_sha256"]!=r["record_sha256"]
            or set(m)!={"cycle_id","correlation_id","effect_hash","applied_before","applied_after","replay_before","replay_after","store_configured"}
            or m["cycle_id"]!=r["cycle_id"] or type(m["store_configured"]) is not bool):
        raise ValueError("N07_CASE_IDENTITY")
    phase=json.loads(base64.b64decode(record["facts"][2]["raw_b64"],validate=True));ev=phase["phase"]["evidence"];measure=ev["measure"]
    if (phase["origin"]!="N07" or phase["operation"]!="neural.learn@1.0.0" or phase["operation_correlation_id"]!=m["correlation_id"]
            or m["effect_hash"]!=ev["artifact_sha256"] or measure.get("applied") is not True or measure.get("store_configured")!=m["store_configured"]):
        raise ValueError("N07_CASE_EFFECT_MISMATCH")
    a,b,c,d=[m[x] for x in ("applied_before","applied_after","replay_before","replay_after")]
    for x in (a,b,c,d):
        if not isinstance(x,dict) or set(x)!=FIELDS or any(type(x[k]) is not int or not 0<=x[k]<2**53 for k in FIELDS-{"weight"}) or type(x["weight"]) not in (int,float) or not math.isfinite(x["weight"]) or not 0<=x["weight"]<=1:
            raise ValueError("N07_CASE_MEASURE_SHAPE")
    if (any(b[k]!=a[k]+1 for k in FIELDS-{"weight"}) or b!=c or c!=d or b["attempts"]!=measure.get("route_attempts") or b["weight"]!=measure.get("route_weight")):
        raise ValueError("N07_CASE_DELTA")
    facts=[]
    for role,criterion,before,after in (("preventive","same-identity-no-effect",c,{**d,"guard":"NO_EFFECT"}),("generative","one-supervised-native-effect",a,{**b,"state":"APPLIED"})):
        val={"schema":"ccro.sandhi.rule-case@1.0.0","instance_id":r["instance_id"],"cycle_id":r["cycle_id"],"rule_ref":"R3.1","role":role,"mechanism_id":MECHANISM,"criterion_id":criterion,"result":"PASS","comparison":"Authenticated N07 reported measured process-local learning identity delta; not independently reproduced by SARA","observed_before":encode(before).decode(),"observed_after":encode(after).decode(),"source_fruit_id":fid,"source_record_sha256":r["record_sha256"],"source_fact_ids":[f["id"] for f in record["facts"][:3]],"scope":"AUTHENTICATED_OWNER_LOCAL_MEASUREMENT_LINKAGE"}
        facts.append(make_fact("SANDHI-RULE-CASE:"+digest([fid,r["record_sha256"],role,criterion]),encode(val),"n07-authenticated-native-learning-case"))
    value={"schema":"ccro.sandhi.n07-case-memory/1","fruit_id":fid,"owner":"N07","source_record_sha256":r["record_sha256"],"payload":payload,"facts":facts}
    return {**value,"record_sha256":digest(value)}

def record_case(ledger,origin,data):
    reject=lambda reason:{"status":"BLOCKED","reason":reason,"appended":False,"state_mutated":False,"inherited":False}
    try:
        if origin!="N07" or not isinstance(data,dict) or len(encode(data))>4096:return reject("N07_CASE_OWNER_OR_BOUND")
        with ledger.lock:
            if not ledger.memory.verify_history_integrity():return reject("N07_CASE_MEMORY_INTEGRITY")
            raw,records=ledger._load();record=records[data["fruit_id"]][1];value=derive(record,data);label=CASE_PREFIX+record["fruit_id"];trail=ledger.memory.trail();old=[v for v in trail if v.label==label]
            if old:
                if len(old)!=1 or not ledger.memory.verify_integrity(old[0].id) or old[0].state!=value:return reject("N07_CASE_IDENTITY_CONFLICT")
                v=old[0]
            else:
                if sum(x.label.startswith(CASE_PREFIX) for x in trail)>=CASE_LIMIT or len(trail)>=384:return reject("N07_CASE_CAPACITY")
                v=ledger.memory.store(value,label=label)
            try:persisted=ledger.memory.persist_if_configured()
            except Exception:persisted=False
            return {"status":"CASE_RECORDED" if persisted else "CASE_DURABILITY_UNCONFIRMED","appended":not old,"state_mutated":False,"inherited":False,"fruit_id":record["fruit_id"],"case_record_sha256":value["record_sha256"],"case_fact_count":2,"scope":"AUTHENTICATED_OWNER_LOCAL_MEASUREMENT_LINKAGE"}
    except (ValueError,TypeError,KeyError,AttributeError):return reject("N07_CASE_EVIDENCE_INVALID")
