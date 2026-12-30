"""Explicit operator-scoped disposable review, not a structural PASS or executor."""
import json,hashlib,re,time
from copy import deepcopy
from sara.ccro.domain_adapter import CCRO_SOURCE_COMMIT
from sara.ccro.guarded_rule_cases import encode,digest
KIND="ccro.training.permit.request@1.0.0"
PREFIX="ccro:training-permit:"
FIELDS=("schema","origin","target","operation","correlation_id","purpose","vector_sha256","dimension","model_sha256","matrix_sha256","ccro_pin")
REF=re.compile(r"^[A-Za-z0-9_.:@-]{1,128}$")
HEX=re.compile(r"^[a-f0-9]{64}$")
def shape(a):
    return isinstance(a,dict) and set(a)==set(FIELDS) and (a["schema"],a["origin"],a["target"],a["operation"],a["ccro_pin"])==("soul.training.action/1","N06","N07","neural.learn@1.0.0",CCRO_SOURCE_COMMIT) and type(a["dimension"]) is int and 1<=a["dimension"]<=4096 and all(isinstance(a[k],str) and REF.fullmatch(a[k]) for k in ("correlation_id","purpose")) and all(isinstance(a[k],str) and HEX.fullmatch(a[k]) for k in ("vector_sha256","model_sha256","matrix_sha256"))
def action_sha(a):
    if not shape(a):raise ValueError("TRAINING_ACTION_SHAPE")
    return hashlib.sha256("\n".join(str(a[k]) for k in FIELDS).encode()).hexdigest()
def denied(reason):return {"status":"DENIED","reason":reason,"action_authorized":False,"state_mutated":False,"inherited":False}
class TrainingPermitReview:
    def __init__(self,ledger,domain,policy):
        if not isinstance(policy,dict) or set(policy)!={"policy_id","action","expires_at_ms","max_effects"} or not isinstance(policy["policy_id"],str) or not REF.fullmatch(policy["policy_id"]) or not shape(policy["action"]) or type(policy["expires_at_ms"]) is not int or type(policy["max_effects"]) is not int or policy["max_effects"]!=1 or len(encode(policy))>4096:raise ValueError("TRAINING_POLICY_SHAPE")
        self.ledger=ledger;self.domain=domain;self.policy=deepcopy(policy)
    def review(self,origin,event_id,corr,payload):
        try:
            if origin!="N07" or not isinstance(payload,dict) or set(payload)!={"kind","action"} or payload["kind"]!=KIND or not shape(payload["action"]):return denied("TRAINING_OWNER_OR_SHAPE")
            a=payload["action"];now=int(time.time()*1000);p=self.policy
            if a!=p["action"] or not now<p["expires_at_ms"]<=now+300000:return denied("TRAINING_POLICY_MISMATCH_OR_EXPIRED")
            gate=self.domain.admission_validate(correlation_id=corr)
            if (gate.get("valid") is not True or gate.get("state_mutated") is not False or gate.get("trace_integrity") is not True or gate.get("provenance_integrity") is not True or gate.get("dependency_pin_valid") is not True or gate.get("package_record_valid") is not True or gate.get("model_hash_sha256")!=a["model_sha256"] or gate.get("matrix",{}).get("model_hash_sha256")!=a["matrix_sha256"]):return denied("TRAINING_STRUCTURAL_OR_LIVE_INTEGRITY")
            sha=action_sha(a);label=PREFIX+sha
            with self.ledger.lock:
                if not self.ledger.memory.verify_history_integrity() or self.ledger.review_trace is None or self.ledger.review_trace.verify() is not True:return denied("TRAINING_HISTORY_INTEGRITY")
                trail=self.ledger.memory.trail()
                if any(v.label==label for v in trail):return denied("TRAINING_REVIEW_ALREADY_RESERVED")
                if len(trail)>=384 or sum(v.label.startswith(PREFIX) for v in trail)>=64:return denied("TRAINING_POLICY_CAPACITY")
                now=int(time.time()*1000)
                if now>=p["expires_at_ms"]:return denied("TRAINING_POLICY_EXPIRED")
                receipt={"schema":"ccro.training.permit.review/1","status":"AUTHORIZED_LOCAL_FIXTURE_POLICY","action_authorized":True,"action":deepcopy(a),"action_sha256":sha,"policy_id":p["policy_id"],"policy_sha256":digest(p),"issued_at_ms":now,"expires_at_ms":min(now+15000,p["expires_at_ms"]),"max_effects":1,"scope":"EXPLICIT_OPERATOR_DECLARED_DISPOSABLE_POLICY_ONLY","state_mutated":False,"inherited":False}
                receipt["review_sha256"]=digest(receipt)
                record={"receipt":receipt,"authenticated_origin":origin,"event_id":event_id,"transport_correlation_id":corr}
                self.ledger.memory.store(record,label=label)
                if not self.ledger.memory.persist_if_configured():return denied("TRAINING_REVIEW_DURABILITY_UNCONFIRMED")
                self.ledger.review_trace.log({"event":"ccro.training.review","action_sha256":sha,"review_sha256":receipt["review_sha256"],"correlation_id":corr})
                if self.ledger.review_trace.verify() is not True:return denied("TRAINING_TRACE_INTEGRITY")
                return receipt
        except (ValueError,TypeError,KeyError,AttributeError,OSError):return denied("TRAINING_REVIEW_UNCONFIRMED")

def verify_manifested_action(memory,origin,data,records):
    """Validate only a linked learning observation; never reissue a permit."""
    measure=data["phases"][2]["evidence"]["measure"]
    sha=measure.get("training_action_sha256");review=measure.get("training_sara_review_sha256")
    if sha is None and review is None:return
    if origin!="N07" or not isinstance(sha,str) or not HEX.fullmatch(sha) or not isinstance(review,str) or not HEX.fullmatch(review) or data["operation"]!="neural.learn@1.0.0":raise ValueError("TRAINING_MANIFESTATION_IDENTITY")
    import base64
    for _,record in records.values():
        if record["owner"]!="N07":continue
        previous=json.loads(base64.b64decode(record["facts"][2]["raw_b64"],validate=True))
        old=previous.get("phase",{}).get("evidence",{}).get("measure",{})
        if old.get("training_action_sha256")==sha and record["receipt"]["cycle_id"]!=data["cycle_id"]:raise ValueError("TRAINING_MANIFESTATION_DUPLICATE_ACTION")
    rows=[v for v in memory.trail() if v.label==PREFIX+sha]
    if len(rows)!=1 or not memory.verify_integrity(rows[0].id):raise ValueError("TRAINING_REVIEW_NOT_FOUND")
    r=rows[0].state["receipt"];a=r["action"]
    if (r["review_sha256"]!=review or digest({k:v for k,v in r.items() if k!="review_sha256"})!=review or action_sha(a)!=sha or a["correlation_id"]!=data["operation_correlation_id"] or r["status"]!="AUTHORIZED_LOCAL_FIXTURE_POLICY" or measure.get("applied") is not True):raise ValueError("TRAINING_MANIFESTATION_LINKAGE")
