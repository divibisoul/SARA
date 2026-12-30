"""Typed observation and distinct, bounded control of the existing SARA ingress.
No second event bus, no scheduler/global API throttle, no durable claim.
"""
from __future__ import annotations
import json
import math
import re
import threading
import time

EVENT="soul.event.observation@1.0.0"
CONTROL="soul.vagus.calm@1.0.0"
TARGETS={"SARA":"SARA","CCRODomainAdapter":"CCRO"}
IDENT=re.compile(r"^[A-Za-z0-9._:-]{1,128}$")

class CirculationError(RuntimeError):
    def __init__(self, code, status=422):
        super().__init__(code)
        self.code=code
        self.status=status

class N01CirculationReceiver:
    """Both signals use existing VagusNerveBus transport, differing consumers and effects."""
    def __init__(self,bus,trace,ccro_domain,*,clock=time.monotonic):
        self.bus,self.trace,self.ccro_domain,self.clock=bus,trace,ccro_domain,clock
        self._lock=threading.RLock()
        self._seen={}
        self._budget={target:{"limit":8,"used":0,"expires":0.0} for target in TARGETS}
        self._receipts={}
        self._admitted={}
        for target in TARGETS:
            bus.subscribe(EVENT,self._consume_observation,target=target)
            bus.subscribe(CONTROL,self._apply_control,target=target)

    def _window(self,target):
        state=self._budget[target]
        if self.clock()>=state["expires"]:
            state.update(limit=8,used=0,expires=self.clock()+10)
        return state

    def _consume_observation(self,event):
        name=event["target_module"]
        if name not in TARGETS or event["source_module"]!="N01" or self._admitted.get(event["event_id"])!=(name,EVENT,event["correlation_id"]): return
        receipt={"state":"CONSUMED","consumer":TARGETS[name],"eventId":event["event_id"],"correlationId":event["correlation_id"],"scope":"PROCESS_LOCAL_SUBSCRIBER"}
        if name=="CCRODomainAdapter":
            result=self.ccro_domain.validate(correlation_id=event["correlation_id"])
            if result.get("valid") is not True or result.get("state_mutated") is not False: raise CirculationError("CCRO_OBSERVATION_NOT_VALIDATED",409)
            receipt["ccro_validation"]=True
            receipt["scope"]="CCRO_NATIVE_VALIDATION_VIA_SARA"
        entry=self.trace.log({"kind":"soul.event.consumed","consumer":receipt["consumer"],"cycle_id":event["correlation_id"],"event_id":event["event_id"]})
        receipt["trace_hash"]=entry.hash
        self._receipts[event["event_id"]]=receipt

    def _apply_control(self,event):
        name=event["target_module"]
        if name not in TARGETS or event["source_module"]!="N01" or self._admitted.get(event["event_id"])!=(name,CONTROL,event["correlation_id"]):return
        state=self._window(name)
        before=state["limit"]
        after=max(1,math.floor(8*event["payload"]["processingRateFactor"]))
        if before!=after:
            state.update(limit=after,used=0,expires=self.clock()+10)
        entry=self.trace.log({"kind":"soul.vagus.regulated","consumer":TARGETS[name],"cycle_id":event["correlation_id"],"command_id":event["event_id"],"before":before,"after":after,"scope":"OBSERVATION_ADMISSION_ONLY"})
        self._receipts[event["event_id"]]={"state":"APPLIED" if before!=after else "NO_EFFECT","target":TARGETS[name],"commandId":event["event_id"],"causationId":event["correlation_id"],"effect":"OBSERVATION_ADMISSION_LIMIT","before":before,"after":after,"ttl_seconds":10,"trace_hash":entry.hash}

    def receive(self,body):
        target=body.get("target");typ=body.get("type");mid=body.get("message_id");corr=body.get("correlation_id");p=body.get("payload")
        if body.get("source")!="N01" or not isinstance(target,str) or target not in TARGETS or typ not in (EVENT,CONTROL) or body.get("vagus_version")!="1.0" or not isinstance(mid,str) or not IDENT.fullmatch(mid) or not isinstance(corr,str) or not IDENT.fullmatch(corr) or not isinstance(p,dict):
            raise CirculationError("CIRCULATION_IDENTITY_OR_CONTRACT")
        if not isinstance(body.get("priority"),int) or isinstance(body["priority"],bool) or not 0<=body["priority"]<=100 or not isinstance(body.get("ttl"),int) or not 0<body["ttl"]<=30000:raise CirculationError("CIRCULATION_PRIORITY_TTL")
        try:
            if len(json.dumps(p,allow_nan=False).encode())>4096:raise ValueError()
        except (TypeError,ValueError):raise CirculationError("CIRCULATION_PAYLOAD_BOUND",413) from None
        if typ==CONTROL:
            v=p.get("processingRateFactor")
            if set(p)!={"command","commandId","processingRateFactor"} or p.get("command")!="calm" or p.get("commandId")!=mid or type(v) not in (int,float) or not math.isfinite(v) or not .1<=v<=1:raise CirculationError("CIRCULATION_CONTROL_INVALID")
        with self._lock:
            now=self.clock()
            self._seen={k:t for k,t in self._seen.items() if now-t<120}
            if mid in self._seen:raise CirculationError("CIRCULATION_DUPLICATE",409)
            if len(self._seen)>=4096:raise CirculationError("CIRCULATION_CAPACITY",429)
            self._seen[mid]=now
            if typ==EVENT:
                state=self._window(target)
                if state["used"]>=state["limit"]:raise CirculationError("CIRCULATION_RATE_LIMIT",429)
                state["used"]+=1
            self._admitted[mid]=(target,typ,corr)
            try:
                event=self.bus.publish_sync("N01",target,typ,p,status="EXECUTE",correlation_id=corr,message_id=mid,priority=body["priority"],ttl=body["ttl"],causation_id=corr if typ==CONTROL else None)
                receipt=self._receipts.pop(mid,None)
                if receipt is None:raise CirculationError("CIRCULATION_SUBSCRIBER_UNCONFIRMED",502)
                return {"operation":"vagus","event":event,("event_receipt" if typ==EVENT else "control_receipt"):receipt}
            finally:
                self._receipts.pop(mid,None)
                self._admitted.pop(mid,None)
