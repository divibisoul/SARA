"""Explicit authenticated correction of one safely rejected native control.

No retries, no new control authority, no new bus. The coordinator is only
called from the existing authenticated V3 path; local domain records are
different from transported messages. Pending correction links are bounded
and in-memory until a complete recovery is committed through SARA.
"""
from __future__ import annotations
import base64,hashlib,json,math,threading,time
from copy import deepcopy
from contextlib import nullcontext

def sha(raw):return hashlib.sha256(raw).hexdigest()
def raw_record(raw):
    return {"body_b64":base64.b64encode(raw).decode(),"sha256":sha(raw)}
def body(record):
    raw=base64.b64decode(record["body_b64"],validate=True)
    if len(raw)>8192 or sha(raw)!=record["sha256"]:raise ValueError("RECOVERY_RAW_HASH")
    return json.loads(raw)
def same_control(a,b):
    return all(a.get(k)==b.get(k) for k in ("origin","target","commandId","causationId","command","priority"))
def factor(v):
    return type(v) in (int,float) and math.isfinite(v) and .1<=v<=1
def bad_factor(v):
    return type(v) in (int,float) and math.isfinite(v) and not .1<=v<=1

def measured_checks(pause,check):
    a,b=body(pause["request"]),body(check["request"])
    # Actual finite checks over the recorded data and local state, not global
    # proof or a self-reported percentage. Check evidence preserves both inputs.
    fidelity=(same_control(a,b) and a["command"]=="calm" and bad_factor(a["processingRateFactor"]) and factor(b["processingRateFactor"]))
    coherence=(pause["error"]=="CIRCULATION_CONTROL_INVALID" and pause["budget_before"]==pause["budget_after"]==check["budget_before"]
        and pause["effects_before"]==pause["effects_after"]==check["effects_before"]==0)
    expected=max(1,math.floor(8*b["processingRateFactor"])) if factor(b["processingRateFactor"]) else 0
    responsibility=(check["authenticated_correction"] is True and check["not_expired"] is True
        and 1<=expected<=8 and expected!=check["budget_before"]["limit"] and expected==check["expected_limit"])
    checks={"fidelity":bool(fidelity),"coherence":bool(coherence),"responsibility":bool(responsibility)}
    return {**checks,"finite_cases_passed":sum(checks.values()),"finite_cases_total":3}

def validate_effect(pause,check,effect):
    c=measured_checks(pause,check)
    a,b=body(pause["request"]),body(check["request"])
    receipt=effect["receipt"]
    if (c!=check["checks"] or c["finite_cases_passed"]!=3 or not same_control(a,b)
        or effect["effects_after"]!=1 or effect["budget_after"]["limit"]!=check["expected_limit"]
        or receipt["state"]!="APPLIED" or receipt["before"]!=check["budget_before"]["limit"]
        or receipt["after"]!=check["expected_limit"] or receipt["commandId"]!=b["commandId"]
        or receipt["causationId"]!=b["causationId"] or receipt["target"]!=b["target"]
        or not isinstance(receipt.get("trace_hash"),str) or len(receipt["trace_hash"])!=64):
        raise ValueError("RECOVERY_EVIDENCE_INCOMPLETE")
    return c

class GuardedVagusRecovery:
    """Bounded pair-local links for already authenticated V3 controls."""
    def __init__(self,ledger,lineage_plan=None):
        self.ledger=ledger;self.lock=threading.RLock();self.pending={};self.lineage=None
        if lineage_plan is not None:
            from sara.ccro.guarded_lineage import GuardedLineage
            self.lineage=GuardedLineage(ledger,lineage_plan)
    @staticmethod
    def _count(receiver,mid):
        return len(receiver.trace.query({"kind":"soul.vagus.regulated","origin":receiver.origin,"command_id":mid}))
    def handle(self,receiver,message,p,raw):
        # Receiver lock prevents a competing command/event from altering this
        # pair's admission state while the before/after checks are performed.
        # Invalid identity is not a recovery candidate.
        mid=message["message_id"]; name=message["target"];slot=None
        if self.lineage is not None:
            try:slot=self.lineage.select(p)
            except ValueError as exc:
                from sara.infra.n01_circulation import CirculationError
                raise CirculationError(str(exc),409) from exc
        if (not isinstance(mid,str) or not isinstance(message["correlation_id"],str)
            or p.get("command")!="calm" or type(p.get("processingRateFactor")) not in (int,float)):
            return receiver.receive(message),None
        key=(p["origin"],p["target"],mid,p["causationId"])
        value=p["processingRateFactor"]
        # The finite opt-in pair also holds the existing ledger lock from
        # reservation through commit; other paths retain their prior behavior.
        with self.lock,receiver._lock,(self.ledger.lock if slot is not None else nullcontext()):
            if slot is not None:
                try:self.lineage.ensure_unreserved(slot)
                except ValueError as exc:
                    from sara.infra.n01_circulation import CirculationError
                    raise CirculationError(str(exc),409) from exc
            now=time.monotonic()
            self.pending={k:v for k,v in self.pending.items() if now-v[0]<30}
            before=deepcopy(receiver._budget[name]);count=self._count(receiver,mid)
            if bad_factor(value):
                try: return receiver.receive(message),None
                except Exception as exc:
                    after=deepcopy(receiver._budget[name]);after_count=self._count(receiver,mid)
                    if (getattr(exc,"code",None)=="CIRCULATION_CONTROL_INVALID"
                        and before==after and count==after_count==0 and mid not in receiver._seen
                        and key not in self.pending and len(self.pending)<128):
                        self.pending[key]=(now,{"request":raw_record(raw),"error":exc.code,"budget_before":before,
                            "budget_after":after,"effects_before":count,"effects_after":after_count})
                    raise
            old=self.pending.pop(key,None)
            if old is None or not factor(value):
                if slot is not None:
                    from sara.infra.n01_circulation import CirculationError
                    raise CirculationError("GUARDED_LINEAGE_CORRECTION_REQUIRED",409)
                return receiver.receive(message),None
            pause=old[1]
            check={"request":raw_record(raw),"budget_before":before,"effects_before":count,
                   "authenticated_correction":True,"not_expired":before["expires"]==0 or receiver.clock()<before["expires"],
                   "expected_limit":max(1,math.floor(8*value))}
            check["checks"]=measured_checks(pause,check)
            if check["checks"]["finite_cases_passed"]!=3:
                # Claimed same-identity correction, but checks fail; do not
                # execute. Keep the original rejection unchanged in its bound.
                self.pending[key]=old
                from sara.infra.n01_circulation import CirculationError
                raise CirculationError("RECOVERY_TRIUNE_CHECK_REJECTED",409)
            reservation=None
            if slot is not None:
                try:reservation=self.lineage.reserve(slot,pause,check)
                except Exception as exc:
                    self.pending[key]=old
                    from sara.infra.n01_circulation import CirculationError
                    raise CirculationError("GUARDED_LINEAGE_RESERVATION_BLOCKED",409) from exc
            result=receiver.receive(message) # sole existing mutation call; no retry
            receipt=result["control_receipt"]
            effect={"receipt":deepcopy(receipt),"budget_after":deepcopy(receiver._budget[name]),"effects_after":self._count(receiver,mid)}
            try:
                validate_effect(pause,check,effect)
                if reservation is None:
                    proof=self.ledger.record_guarded_recovery(p["target"],pause,check,effect)
                else:
                    proof=self.ledger.record_guarded_recovery(p["target"],pause,check,effect,reservation=reservation)
            except Exception:
                proof={"status":"UNCONFIRMED","recovery_trace_verified":False,"external_execution_verified":False}
            return result,proof
