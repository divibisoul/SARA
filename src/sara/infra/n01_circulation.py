"""Typed observation and distinct, bounded control of the existing SARA ingress.
No second event bus, no scheduler/global API throttle, no durable claim.
"""
from __future__ import annotations
import base64
import hashlib
import hmac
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

def _validate_ccro_admission(domain, correlation_id):
    # Older injected adapters keep the full-validation contract; no cached
    # structural proof may be asserted unless the actual adapter supplies it.
    admission = getattr(domain, "admission_validate", None)
    return (admission if callable(admission) else domain.validate)(correlation_id=correlation_id)


class N01CirculationReceiver:
    """Both signals use existing VagusNerveBus transport, differing consumers and effects."""
    def __init__(self,bus,trace,ccro_domain,*,clock=time.monotonic,origin="N01",targets=None):
        self.bus,self.trace,self.ccro_domain,self.clock=bus,trace,ccro_domain,clock
        self.origin=origin;self.targets=set(TARGETS if targets is None else targets)
        self._lock=threading.RLock()
        self._seen={}
        self._budget={target:{"limit":8,"used":0,"expires":0.0} for target in self.targets}
        self._receipts={}
        self._admitted={}
        for target in self.targets:
            bus.subscribe(EVENT,self._consume_observation,target=target)
            bus.subscribe(CONTROL,self._apply_control,target=target)

    def _window(self,target):
        state=self._budget[target]
        if self.clock()>=state["expires"]:
            state.update(limit=8,used=0,expires=self.clock()+10)
        return state

    def _consume_observation(self,event):
        name=event["target_module"]
        if name not in self.targets or event["source_module"]!=self.origin or self._admitted.get(event["event_id"])!=(name,EVENT,event["correlation_id"]): return
        receipt={"state":"CONSUMED","consumer":TARGETS[name],"eventId":event["event_id"],"correlationId":event["correlation_id"],"scope":"PROCESS_LOCAL_SUBSCRIBER"}
        if name=="CCRODomainAdapter":
            result=_validate_ccro_admission(self.ccro_domain,event["correlation_id"])
            if result.get("valid") is not True or result.get("state_mutated") is not False: raise CirculationError("CCRO_OBSERVATION_NOT_VALIDATED",409)
            receipt["ccro_validation"]=True
            if result.get("cache_scope") and result.get("structural_proof_sha256"):
                receipt["ccro_validation_scope"]=result["cache_scope"]
                receipt["ccro_structural_proof_sha256"]=result["structural_proof_sha256"]
            receipt["scope"]="CCRO_NATIVE_VALIDATION_VIA_SARA"
        entry=self.trace.log({"kind":"soul.event.consumed","origin":self.origin,"consumer":receipt["consumer"],"cycle_id":event["correlation_id"],"event_id":event["event_id"]})
        receipt["trace_hash"]=entry.hash
        self._receipts[event["event_id"]]=receipt

    def _apply_control(self,event):
        name=event["target_module"]
        if name not in self.targets or event["source_module"]!=self.origin or self._admitted.get(event["event_id"])!=(name,CONTROL,event["correlation_id"]):return
        state=self._window(name)
        before=state["limit"]
        after=max(1,math.floor(8*event["payload"]["processingRateFactor"]))
        if before!=after:
            state.update(limit=after,used=0,expires=self.clock()+10)
        entry=self.trace.log({"kind":"soul.vagus.regulated","origin":self.origin,"consumer":TARGETS[name],"cycle_id":event["correlation_id"],"command_id":event["event_id"],"before":before,"after":after,"scope":"OBSERVATION_ADMISSION_ONLY"})
        self._receipts[event["event_id"]]={"state":"APPLIED" if before!=after else "NO_EFFECT","target":TARGETS[name],"commandId":event["event_id"],"causationId":event["correlation_id"],"effect":"OBSERVATION_ADMISSION_LIMIT","before":before,"after":after,"ttl_seconds":10,"trace_hash":entry.hash}

    def receive(self,body):
        target=body.get("target");typ=body.get("type");mid=body.get("message_id");corr=body.get("correlation_id");p=body.get("payload")
        if body.get("source")!=self.origin or not isinstance(target,str) or target not in self.targets or typ not in (EVENT,CONTROL) or body.get("vagus_version")!="1.0" or not isinstance(mid,str) or not IDENT.fullmatch(mid) or not isinstance(corr,str) or not IDENT.fullmatch(corr) or not isinstance(p,dict):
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
                event=self.bus.publish_sync(self.origin,target,typ,p,status="EXECUTE",correlation_id=corr,message_id=mid,priority=body["priority"],ttl=body["ttl"],causation_id=corr if typ==CONTROL else None)
                receipt=self._receipts.pop(mid,None)
                if receipt is None:raise CirculationError("CIRCULATION_SUBSCRIBER_UNCONFIRMED",502)
                return {"operation":"vagus","event":event,("event_receipt" if typ==EVENT else "control_receipt"):receipt}
            finally:
                self._receipts.pop(mid,None)
                self._admitted.pop(mid,None)

class OriginCirculationV3:
    """End-to-end origin proof, one receiver and admission window per configured pair."""
    def __init__(self,bus,trace,ccro_domain,keys,fruit_observer=None,logical_owner_observer=None,recovery_enabled=False,opposite_review_enabled=False,guarded_lineage_plan=None,mirror_review_enabled=False,learning_case_enabled=False,training_permit_policy=None,regenerative_review_policy=None):
        self.keys=dict(keys)
        self.fruit_observer=fruit_observer
        self.ccro_domain=ccro_domain
        self.logical_owner_observer=logical_owner_observer
        self.opposite_review_enabled=opposite_review_enabled
        self.mirror_review_enabled=mirror_review_enabled
        self.learning_case_enabled=learning_case_enabled
        self.regenerative_review=None
        if regenerative_review_policy is not None:
            if ("N07","CCRO") not in self.keys:raise ValueError("DATA_ENG_PAIR_REQUIRED")
            from sara.ccro.regenerative_review import RegenerativeReview
            self.regenerative_review=RegenerativeReview(ccro_domain,regenerative_review_policy)
        self.training_permit_review=None
        if training_permit_policy is not None:
            if fruit_observer is None or not callable(getattr(ccro_domain,"admission_validate",None)):raise ValueError("TRAINING_REQUIRES_EXISTING_LEDGER")
            from sara.ccro.training_permit import TrainingPermitReview
            self.training_permit_review=TrainingPermitReview(fruit_observer,ccro_domain,training_permit_policy)
        if learning_case_enabled and (fruit_observer is None or not fruit_observer.rule_cases_enabled or not callable(getattr(ccro_domain,"admission_validate",None))):raise ValueError("N07_CASE_REQUIRES_ADMISSION")
        if mirror_review_enabled and (not opposite_review_enabled or fruit_observer is None or not fruit_observer.rule_cases_enabled or not callable(getattr(ccro_domain,"admission_validate",None))):
            raise ValueError("MIRROR_REQUIRES_OPPOSITE_AND_CASES")
        self.recovery=None
        if guarded_lineage_plan is not None and (not recovery_enabled or not opposite_review_enabled or fruit_observer is None
                or not fruit_observer.rule_cases_enabled or not callable(getattr(ccro_domain,"admission_validate",None))):
            raise ValueError("GUARDED_LINEAGE_REQUIRES_RECOVERY_CASES_AND_REVIEW")
        if recovery_enabled and fruit_observer is not None:
            from sara.ccro.vagus_recovery import GuardedVagusRecovery
            self.recovery=GuardedVagusRecovery(fruit_observer,guarded_lineage_plan)
            if self.recovery.lineage is not None and (self.recovery.lineage.plan["origin"],self.recovery.lineage.plan["owner"]) not in self.keys:
                raise ValueError("GUARDED_LINEAGE_PAIR_NOT_CONFIGURED")
        self.receivers={}
        for (origin,target),key in self.keys.items():
            if not (re.fullmatch(r"N0[2-7]",origin) or origin in ("SARA","CCRO","JEV")) or origin==target or target not in TARGETS.values() or len(key.encode())<32 or list(self.keys.values()).count(key)!=1:
                raise ValueError("CIRCULATION_CONFIG_INVALID")
            name=next(n for n,t in TARGETS.items() if t==target)
            self.receivers[(origin,target)]=N01CirculationReceiver(bus,trace,ccro_domain,origin=origin,targets=[name])
    def receive(self,body,corr):
        if not isinstance(body,dict) or set(body)!={"source","gateway","capability","correlation_id","payload"} or body["gateway"]!="N01" or body["correlation_id"]!=corr or not isinstance(corr,str) or not IDENT.fullmatch(corr):
            raise CirculationError("CIRCULATION_IDENTITY")
        origin=body["source"];cap=body["capability"];outer=body["payload"]
        if not isinstance(origin,str) or not (re.fullmatch(r"N0[2-7]",origin) or origin in ("SARA","CCRO","JEV")) or cap not in ("soul.event.deliver@1.0.0","soul.vagus.regulate@1.0.0") or not isinstance(outer,dict) or set(outer)!={"origin","target","body_b64","originProof"} or outer["origin"]!=origin or not isinstance(outer["target"],str):
            raise CirculationError("CIRCULATION_IDENTITY")
        target=outer["target"];key=self.keys.get((origin,target));b64=outer["body_b64"]
        if not key:raise CirculationError("CIRCULATION_CONFIG_INVALID",503)
        def proof(part,b):
            return hmac.new(key.encode(),("soul.circulation/3"+part+"\n"+origin+"\n"+target+"\n"+cap+"\n"+corr+"\n"+b).encode(),hashlib.sha256).hexdigest()
        if not isinstance(b64,str) or len(b64)>10924 or not isinstance(outer["originProof"],str) or not hmac.compare_digest(proof("",b64),outer["originProof"]):
            raise CirculationError("CIRCULATION_AUTH_REQUIRED",403)
        def unique(items):
            d={}
            for k,v in items:
                if k in d:raise ValueError("duplicate")
                d[k]=v
            return d
        try:
            raw=base64.b64decode(b64,validate=True)
            if len(raw)>8192 or base64.b64encode(raw).decode()!=b64:raise ValueError()
            p=json.loads(raw.decode("utf-8"),object_pairs_hook=unique,parse_constant=lambda _:(_ for _ in ()).throw(ValueError()))
        except (ValueError,UnicodeError):raise CirculationError("CIRCULATION_PAYLOAD_INVALID") from None
        if not isinstance(p,dict) or p.get("origin")!=origin or p.get("target")!=target:raise CirculationError("CIRCULATION_IDENTITY")
        if cap=="soul.event.deliver@1.0.0":
            if set(p)!={"origin","target","eventId","correlationId","type","data"} or p["correlationId"]!=corr or p["type"]!="soul.observation" or not isinstance(p["data"],dict):raise CirculationError("CIRCULATION_EVENT_INVALID")
            mid=p["eventId"];typ=EVENT;payload=p["data"];priority=50
        else:
            if set(p)!={"origin","target","commandId","causationId","command","processingRateFactor","priority"} or p["causationId"]!=corr or type(p["priority"]) not in (int,float) or not 0<=p["priority"]<=1:raise CirculationError("CIRCULATION_CONTROL_INVALID")
            mid=p["commandId"];typ=CONTROL;payload={k:p[k] for k in ("command","commandId","processingRateFactor")};priority=round(p["priority"]*100)
        name=next(n for n,t in TARGETS.items() if t==target)
        receiver=self.receivers[(origin,target)]
        message={"source":origin,"target":name,"type":typ,"message_id":mid,"correlation_id":corr,"priority":priority,"ttl":30000,"vagus_version":"1.0","payload":payload}
        regenerative=None
        if typ==EVENT and payload.get("kind")=="ccro.sandhi.regenerative-contract.request@1.0.0":
            if origin!="N07" or target!="CCRO" or self.regenerative_review is None:
                raise CirculationError("DATA_ENG_NOT_ENABLED_OR_WRONG_OWNER",403)
            try:regenerative=self.regenerative_review.prepare(origin,mid,corr,payload)
            except (ValueError,TypeError,KeyError,UnicodeError) as exc:
                # Never publish malformed domain requests or export raw bytes.
                raise CirculationError("DATA_ENG_REVIEW_REJECTED",422) from None
        recovery=None
        if typ==CONTROL and self.recovery is not None:
            if self.recovery.lineage is not None:
                try:slot=self.recovery.lineage.select(p)
                except ValueError as exc:raise CirculationError(str(exc),409) from exc
                if slot is not None:
                    admission=self.ccro_domain.admission_validate(correlation_id=corr)
                    if (admission.get("valid") is not True or admission.get("state_mutated") is not False
                            or admission.get("trace_integrity") is not True or admission.get("provenance_integrity") is not True):
                        raise CirculationError("GUARDED_LINEAGE_CCRO_NOT_VALIDATED",409)
            result,recovery=self.recovery.handle(receiver,message,p,raw)
        else:
            result=receiver.receive(message)
        receipt=result["event_receipt" if typ==EVENT else "control_receipt"]
        receipt.update(origin=origin,bodySha256=hashlib.sha256(raw).hexdigest())
        if regenerative is not None:
            if receipt.get("state")!="CONSUMED" or receipt.get("ccro_validation") is not True:
                raise CirculationError("DATA_ENG_CONSUMPTION_UNCONFIRMED",502)
            receipt["regenerative_review"],receipt["regenerative_contract"]=regenerative
        # This is a distinct authenticated domain observation, not any generic
        # event consumption. Do not replay the source operation when the
        # optional fruit record cannot be confirmed.
        if typ==EVENT and payload.get("kind")=="ccro.sandhi.observation@1.0.0":
            allowed=target=="CCRO"
            if origin=="CCRO" and target=="SARA" and self.logical_owner_observer is not None:
                gate=_validate_ccro_admission(self.ccro_domain,corr)
                allowed=gate.get("valid") is True and gate.get("state_mutated") is False
            if not allowed or self.fruit_observer is None:
                receipt["sandhi"]={"status":"NOT_ENABLED_OR_WRONG_OWNER","appended":False,"local_record_complete":False}
            else:
                receipt["sandhi"]=self.fruit_observer.observe(origin,mid,corr,payload)
        # Separate review kind, never mutate/retry the original v1 effect.
        if typ==EVENT and payload.get("kind")=="ccro.sandhi.opposite-gate.request@1.0.0":
            allowed=target=="CCRO" and receipt.get("ccro_validation") is True
            if origin=="CCRO" and target=="SARA" and self.logical_owner_observer is not None:
                gate=_validate_ccro_admission(self.ccro_domain,corr)
                allowed=gate.get("valid") is True and gate.get("state_mutated") is False
            if not allowed or not self.opposite_review_enabled or self.fruit_observer is None:
                receipt["opposite_review"]={"status":"NOT_ENABLED_OR_WRONG_OWNER","review_record_appended":False,
                    "state_mutated":False,"inherited":False,"canonical_promotion":False,"native_effect_replayed":False}
            else:
                receipt["opposite_review"]=self.fruit_observer.review_opposite(origin,mid,corr,payload)
        if typ==EVENT and payload.get("kind")=="ccro.training.permit.request@1.0.0":
            from sara.ccro.training_permit import denied
            if target=="CCRO" and receipt.get("ccro_validation") is True and self.training_permit_review is not None:
                receipt["training_permit"]=self.training_permit_review.review(origin,mid,corr,payload)
            else:receipt["training_permit"]=denied("TRAINING_POLICY_DISABLED_OR_WRONG_DESTINATION")
        if typ==EVENT and payload.get("kind")=="ccro.sandhi.learning-case@1.0.0":
            allowed=target=="CCRO" and origin=="N07" and receipt.get("ccro_validation") is True and self.learning_case_enabled
            if allowed:
                gate=self.ccro_domain.admission_validate(correlation_id=corr)
                allowed=gate.get("valid") is True and gate.get("state_mutated") is False and gate.get("trace_integrity") is True and gate.get("provenance_integrity") is True
            if allowed:
                from sara.ccro.n07_learning_cases import record_case
                receipt["learning_case"]=record_case(self.fruit_observer,origin,payload)
            else:receipt["learning_case"]={"status":"NOT_ENABLED_OR_WRONG_OWNER","appended":False,"state_mutated":False,"inherited":False}
        if typ==EVENT and payload.get("kind")=="ccro.sandhi.mirror-review.request@1.0.0":
            allowed=target=="CCRO" and receipt.get("ccro_validation") is True
            if allowed and self.mirror_review_enabled and self.fruit_observer is not None:
                gate=self.ccro_domain.admission_validate(correlation_id=corr)
                allowed=gate.get("valid") is True and gate.get("state_mutated") is False and gate.get("trace_integrity") is True and gate.get("provenance_integrity") is True
            if not allowed or not self.mirror_review_enabled or self.fruit_observer is None:
                receipt["mirror_review"]={"status":"NOT_ENABLED_OR_WRONG_OWNER","review_record_appended":False,"state_mutated":False,"inherited":False,"canonical_promotion":False,"native_effect_replayed":False}
            else:
                receipt["mirror_review"]=self.fruit_observer.review_opposite(origin,mid,corr,payload,mirror=True)
        if typ==EVENT and payload.get("kind")=="ccro.sandhi.cohort-declaration@1.0.0":
            allowed=target=="CCRO" and receipt.get("ccro_validation") is True
            if origin=="CCRO" and target=="SARA" and self.logical_owner_observer is not None:
                gate=_validate_ccro_admission(self.ccro_domain,corr)
                allowed=gate.get("valid") is True and gate.get("state_mutated") is False
            if allowed and self.recovery is not None and self.recovery.lineage is not None and origin==self.recovery.lineage.plan["owner"]:
                receipt["sandhi_cohort"]=self.fruit_observer.declare_guarded_cohort(origin,mid,corr,payload,hashlib.sha256(raw).hexdigest(),self.recovery.lineage.plan_sha)
            else:receipt["sandhi_cohort"]={"status":"NOT_ENABLED_OR_WRONG_OWNER","appended":False}
        if recovery is not None:receipt["recovery"]=recovery
        if typ==CONTROL and recovery is None and self.logical_owner_observer is not None and receipt.get("state")=="APPLIED":
            try:self.logical_owner_observer.submit(target,origin,corr,payload,receipt)
            except Exception:pass  # Native control outcome is already confirmed.
        receipt_bytes=json.dumps(receipt,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
        if regenerative is not None and len(receipt_bytes)>8192:
            raise CirculationError("DATA_ENG_RECEIPT_BOUND",502)
        out=base64.b64encode(receipt_bytes).decode()
        return {"receipt_b64":out,"consumerProof":proof("/receipt",out)}
