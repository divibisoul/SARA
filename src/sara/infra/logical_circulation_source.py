"""Native SARA/CCRO logical source with existing VagusBus observation subscriber.
A bounded control queue is separate from the observation channel; no paid provider."""
from __future__ import annotations
import base64
import hashlib
import hmac
import json
import os
import queue
import threading
import time
import uuid
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError

EVENT="soul.event.deliver@1.0.0"
CONTROL="soul.vagus.regulate@1.0.0"
DOMAINS={"N01","N02","N03","N04","N05","N06","N07","SARA","CCRO","JEV"}
TOPIC="soul.observation.outbound@1.0.0"
def encode(x):return json.dumps(x,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
def digest(x):return hashlib.sha256(x).hexdigest()
def sign(key,b):return hmac.new(key.encode(),b,hashlib.sha256).hexdigest()
def pair_proof(key,origin,target,cap,corr,body,part=""):
    return sign(key,f"soul.circulation/3{part}\n{origin}\n{target}\n{cap}\n{corr}\n{body}".encode())
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

class LogicalGatewayClient:
    def __init__(self,origin,endpoint,key):
        u=urlsplit(endpoint)
        a={"SARA","CCRO"}
        if origin not in a or u.scheme!="http" or u.hostname!="127.0.0.1" or not u.port or u.username or u.password or u.query or u.fragment or u.path not in ("","/") or len(key.encode())<32:raise ValueError("LOGICAL_GATEWAY_CONFIG")
        self.origin,self.key=origin,key;self.endpoint=endpoint.rstrip("/")+"/mesh/origin/circulation"
    def _request(self,target,cap,corr,payload):
        m={"origin":self.origin,"target":target,"capability":cap,"correlation_id":corr,"issued_at_ms":int(time.time()*1000),"id":uuid.uuid4().hex,"payload":payload}
        raw=encode(m)
        req=Request(self.endpoint,data=raw,method="POST",headers={"Content-Type":"application/json","X-Logical-Origin-Hmac":sign(self.key,raw)})
        try:r=build_opener(NoRedirect).open(req,timeout=12)
        except HTTPError as err:r=err
        with r:
            data=r.read(65537);status=r.code;proof=r.headers.get("X-Logical-Receipt-Hmac","")
        if len(data)>65536 or not hmac.compare_digest(sign(self.key,b"soul.logical.gateway/1/receipt\n"+data),proof):raise RuntimeError("GATEWAY_RECEIPT_AUTH_INVALID")
        result=json.loads(data)
        if any(result.get(k)!=v for k,v in {"origin":self.origin,"target":target,"capability":cap,"correlationId":corr,"gateway":"N01","requestSha256":digest(raw)}.items()):raise RuntimeError("GATEWAY_RECEIPT_IDENTITY")
        if status!=200 or result.get("state")!="RECEIPT_RECEIVED":raise RuntimeError(f"SOUL_MESH_REMOTE_ERROR:{target}:{status}:{result.get('code','UNKNOWN')}")
        return result["payload"]
    def mesh(self,target,corr,payload):return self._request(target,"mesh.ping",corr,payload)
    def dispatch(self,cap,p):
        origin=self.origin;target=p["target"];corr=p.get("correlationId",p.get("causationId"));key=os.getenv(f"SOUL_CIRCULATION_{origin}_{target}_KEY","")
        if len(key.encode())<32 or key==self.key or p["origin"]!=origin:raise RuntimeError("CIRCULATION_PAIR_AUTH_REQUIRED")
        raw=encode(p);b=base64.b64encode(raw).decode()
        result=self._request(target,cap,corr,{"origin":origin,"target":target,"body_b64":b,"originProof":pair_proof(key,origin,target,cap,corr,b)})
        if not isinstance(result,dict) or set(result)!={"receipt_b64","consumerProof"}:raise RuntimeError("CIRCULATION_RECEIPT_INVALID")
        out=result["receipt_b64"]
        if not isinstance(out,str) or len(out)>10924 or not hmac.compare_digest(pair_proof(key,origin,target,cap,corr,out,"/receipt"),result["consumerProof"]):raise RuntimeError("CIRCULATION_RECEIPT_AUTH")
        receipt=json.loads(base64.b64decode(out,validate=True))
        if receipt.get("origin")!=origin or (receipt.get("consumer")!=target and receipt.get("target")!=target) or (receipt.get("correlationId")!=corr and receipt.get("causationId")!=corr):raise RuntimeError("CIRCULATION_RECEIPT_IDENTITY")
        if target in ("N07","SARA","CCRO","JEV"):
            if receipt.get("bodySha256")!=digest(raw):raise RuntimeError("OWNER_BODY_HASH")
        elif cap==EVENT and receipt.get("dataSha256")!=digest(encode(p["data"])):raise RuntimeError("OWNER_DATA_HASH")
        if cap==EVENT:
            if receipt.get("state")!="CONSUMED" or receipt.get("eventId")!=p["eventId"]:raise RuntimeError("OWNER_CONSUMPTION_INVALID")
            if target=="CCRO" and receipt.get("ccro_validation") is not True:raise RuntimeError("CCRO_VALIDATION_INVALID")
        elif receipt.get("state") not in ("APPLIED","NO_EFFECT") or receipt.get("commandId")!=p["commandId"] or receipt.get("after")!=max(1,int(8*p["processingRateFactor"])):raise RuntimeError("OWNER_CONTROL_INVALID")
        if target=="JEV" and receipt.get("provider_executed") is not False:raise RuntimeError("JEV_PROVIDER")
        return {"state":receipt["state"],"evidence":receipt}
class LogicalSource:
    def __init__(self,origin,bus,dispatch):
        if origin not in ("SARA","CCRO"):raise ValueError("LOGICAL_SOURCE_INVALID")
        self.origin,self.bus,self.dispatch=origin,bus,dispatch
        self.pending={};self.lock=threading.RLock();self.closed=False;self.controls=queue.PriorityQueue(32);self.workers=[]
        bus.subscribe(TOPIC,self._consume)
        for _ in range(3):
            t=threading.Thread(target=self._control,daemon=True);t.start();self.workers.append(t)
    def _consume(self,event):
        p=event["payload"];eid=p.get("eventId")
        with self.lock:
            x=self.pending.get(eid)
            if self.closed or event["source_module"]!=self.origin or not x or x["invoked"] or x["p"]!=p:return
            x["invoked"]=1
        try:x["receipt"]=self.dispatch(EVENT,p)
        except Exception as exc:x["receipt"]={"state":"FAILED","detail":str(exc)}
    def publish(self,target,data):
        if self.closed or target not in DOMAINS or target==self.origin:raise ValueError("CIRCULATION_IDENTITY")
        raw=encode(data)
        if len(raw)>4096:raise ValueError("CIRCULATION_PAYLOAD_BOUND")
        eid,corr=uuid.uuid4().hex,uuid.uuid4().hex;p={"origin":self.origin,"target":target,"eventId":eid,"correlationId":corr,"type":"soul.observation","data":json.loads(raw)}
        x={"p":p,"invoked":0}
        with self.lock:
            if len(self.pending)>=32:raise RuntimeError("CIRCULATION_CAPACITY")
            self.pending[eid]=x
        try:
            self.bus.publish_sync(self.origin,target,TOPIC,p,message_id=eid,correlation_id=corr,ttl=30000,priority=50)
            if x["invoked"]!=1 or "receipt" not in x:raise RuntimeError("SOURCE_SUBSCRIBER_UNCONFIRMED")
            return {"eventId":eid,"correlationId":corr,"sourceSubscriberInvocations":1,**x["receipt"]}
        finally:
            with self.lock:self.pending.pop(eid,None)
    def _control(self):
        while not self.closed:
            try:_,_,deadline,p,out=self.controls.get(timeout=.1)
            except queue.Empty:continue
            try:
                if self.closed or time.monotonic()>deadline:out.put({"state":"REJECTED","detail":"CIRCULATION_EXPIRED_OR_DISABLED"})
                else:out.put(self.dispatch(CONTROL,p))
            except Exception as exc:out.put({"state":"UNCONFIRMED","detail":str(exc)})
            finally:self.controls.task_done()
    def regulate(self,target,factor,priority=.85):
        if self.closed or target not in DOMAINS or target==self.origin or not .1<=factor<=1 or not 0<=priority<=1:return {"state":"REJECTED","detail":"CIRCULATION_CONTROL_INVALID"}
        p={"origin":self.origin,"target":target,"commandId":uuid.uuid4().hex,"causationId":uuid.uuid4().hex,"command":"calm","processingRateFactor":factor,"priority":priority};out=queue.Queue(1)
        try:self.controls.put_nowait((-priority,time.monotonic_ns(),time.monotonic()+15,p,out))
        except queue.Full:return {"state":"REJECTED","detail":"CIRCULATION_CAPACITY"}
        try:return out.get(timeout=15)
        except queue.Empty:return {"state":"UNCONFIRMED","detail":"CIRCULATION_EFFECT_TIMEOUT"}
    def close(self):
        self.closed=True
        for t in self.workers:t.join(.2)
