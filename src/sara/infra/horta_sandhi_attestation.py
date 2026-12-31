"""Bounded optional reference from already authenticated SARA V3 commit.

No owner key exported, no new ledger, no re-execution or independent N01
owner verification. Call only after successful OriginCirculationV3.receive.
"""
import base64,hashlib,hmac,json,os,re,time

FLAG="SOUL_HORTACORE_V3_ATTESTATION_ENABLED"
KEY="SOUL_SARA_N01_SANDHI_ATTESTATION_KEY"
HEADER="X-SARA-N01-Sandhi-Attestation"
DOMAIN=b"soul.horta.sandhi.attestation/1\n"
EVENT="soul.event.deliver@1.0.0"
SCHEMA="soul.horta.sandhi.attestation/1"
TTL_MS=10000
OWNERS={*(f"N0{i}" for i in range(2,8)),"SARA","CCRO","JEV"}
SAFE=re.compile(r"^[A-Za-z0-9_.:@-]{1,128}$")
HEX=re.compile(r"^[a-f0-9]{64}$")
def sha(raw):return hashlib.sha256(raw).hexdigest()
def encode(v):return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def safe(v):return isinstance(v,str) and SAFE.fullmatch(v) is not None
def hexdigest(v):return isinstance(v,str) and HEX.fullmatch(v) is not None
def b64decode(v,limit=10924):
    if not isinstance(v,str) or len(v)>limit:raise ValueError("ATTESTATION_BOUND")
    result=base64.b64decode(v,validate=True)
    if base64.b64encode(result).decode()!=v:raise ValueError("ATTESTATION_BASE64")
    return result

def configured_key(address,receiver,ledger):
    if os.getenv(FLAG)!="true":return None
    key=os.getenv(KEY,"")
    collisions=[v for n,v in os.environ.items() if n!=KEY and any(t in n for t in ("KEY","TOKEN","SECRET"))]
    if address!="127.0.0.1" or receiver is None or ledger is None or not 32<=len(key.encode())<=256 or key in collisions:
        raise ValueError("HORTA_ATTESTATION_REQUIRES_DISTINCT_KEY_AND_V3")
    return key

def make_headers(key,body,request_raw,response_raw,result,clock=lambda:int(time.time()*1000)):
    try:
        if not key or body.get("capability")!=EVENT or len(request_raw)>16384 or len(response_raw)>16384:return {}
        packet=body["payload"];owner,target=packet["origin"],packet["target"]
        if owner not in OWNERS or body["source"]!=owner or body["gateway"]!="N01" or target!=("SARA" if owner=="CCRO" else "CCRO"):return {}
        corr=body["correlation_id"];raw=b64decode(packet["body_b64"]);p=json.loads(raw);data=p["data"]
        if p["origin"]!=owner or p["target"]!=target or p["correlationId"]!=corr or data.get("kind")!="ccro.sandhi.observation@1.0.0":return {}
        rraw=b64decode(result["receipt_b64"]);r=json.loads(rraw);fruit=r.get("sandhi",{})
        event=p["eventId"];cycle=data["cycle_id"];opcorr=data["operation_correlation_id"]
        if not all(safe(v) for v in (corr,event,cycle,opcorr)) or type(fruit.get("version_id")) is not int or not 0<fruit["version_id"]<2**53:return {}
        if r.get("origin")!=owner or r.get("consumer")!=target or r.get("correlationId")!=corr or r.get("eventId")!=event or r.get("bodySha256")!=sha(raw) or r.get("state")!="CONSUMED":return {}
        # CCRO→SARA has its own successful admission gate in receive; other
        # observation routes additionally expose ccro_validation on receipt.
        if target=="CCRO" and r.get("ccro_validation") is not True:return {}
        if (fruit.get("status")!="SANDHI_COMMIT" or fruit.get("appended") is not True or fruit.get("local_record_complete") is not True
                or fruit.get("owner_attested") is not True or fruit.get("external_execution_verified") is not False
                or fruit.get("canonical_promotion") is not False or fruit.get("recovery_trace_verified") is not False
                or fruit.get("identity_registration_status")!="LOCAL_IDENTITY_REGISTERED"
                or fruit.get("fruit_id")!="SANDHI-FRUIT:"+sha(encode([owner.lower(),cycle]))
                or fruit.get("durability_state") not in ("FILE_PERSISTED_NOT_RESTART_VERIFIED","PROCESS_LOCAL_NOT_DURABLE")
                or not all(hexdigest(fruit.get(k)) for k in ("record_sha256","snapshot_sha256","identity_registration_sha256"))
                or not hexdigest(result.get("consumerProof"))):return {}
        event_proof=fruit.get("domain_event",{})
        if any(event_proof.get(k)!=v for k,v in {"event_type":"SANDHI_COMMIT","cycle_id":cycle,"origin":owner,"target":target,"fruit_id":fruit["fruit_id"]}.items()):return {}
        issued=clock()
        value={"schema":SCHEMA,"issuer":"SARA","audience":"N01","owner":owner,"target":target,"capability":EVENT,
            "event_id":event,"event_correlation_id":corr,"cycle_id":cycle,"operation_correlation_id":opcorr,
            "request_sha256":sha(request_raw),"response_sha256":sha(response_raw),"owner_body_sha256":sha(raw),
            "owner_receipt_sha256":sha(rraw),"consumer_proof_sha256":sha(result["consumerProof"].encode()),
            "fruit_id":fruit["fruit_id"],"record_sha256":fruit["record_sha256"],"snapshot_sha256":fruit["snapshot_sha256"],
            "identity_registration_sha256":fruit["identity_registration_sha256"],"version_id":fruit["version_id"],
            "status":"SANDHI_COMMIT","durability_state":fruit["durability_state"],"issued_at_ms":issued,"expires_at_ms":issued+TTL_MS}
        encoded=base64.b64encode(encode(value)).decode()
        if len(encoded)>4096:return {}
        return {HEADER:encoded,HEADER+"-Hmac":hmac.new(key.encode(),DOMAIN+encoded.encode(),hashlib.sha256).hexdigest()}
    except (ValueError,TypeError,KeyError,AttributeError,UnicodeError):
        return {}  # An optional witness must never invalidate or retry the original receipt.
