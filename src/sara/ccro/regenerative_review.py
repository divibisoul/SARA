"""Bounded, opt-in V3 structural DATA×ENG review. No executor or ledger."""
from __future__ import annotations
import base64,hashlib,json,re,os,subprocess,sys,threading
from pathlib import Path
from .regenerative_worker import SOURCE_COMMIT,SOURCE_TREE,TESTED_CODE_TREE,WHEEL_SHA256,MAX_INPUT,MAX_OUTPUT,canonical
from copy import deepcopy
KIND="ccro.sandhi.regenerative-contract.request@1.0.0"
FIELDS={"owner","operation","source_commit","artifact_sha256","action_sha256"}
SHA=re.compile(r"[0-9a-f]{64}")
GIT=re.compile(r"[0-9a-f]{40}")


def _strict_json(raw):
    def unique(items):
        d={}
        for k,v in items:
            if k in d:raise ValueError("DATA_ENG_DUPLICATE_KEY")
            d[k]=v
        return d
    return json.loads(raw,object_pairs_hook=unique,parse_constant=lambda _:(_ for _ in ()).throw(ValueError("DATA_ENG_NONFINITE")))


def parse_policy(config):
    if not isinstance(config,str) or not 0<len(config.encode())<=4096:raise ValueError("DATA_ENG_POLICY_BOUND")
    return _strict_json(config)


_WORKERS=threading.BoundedSemaphore(2)

def isolated_evaluation(wheel,request,context,action_b64):
    data=canonical({"request":request,"context":context,"action_b64":action_b64})
    if len(data)>MAX_INPUT or not _WORKERS.acquire(blocking=False):
        raise ValueError("DATA_ENG_WORKER_BOUND")
    try:
        try:
            run=subprocess.run([sys.executable,"-I","-S",str(Path(__file__).with_name("regenerative_worker.py")),wheel],
                               input=data,capture_output=True,timeout=3,env={},check=False)
        except (OSError,subprocess.TimeoutExpired) as exc:
            raise ValueError("DATA_ENG_WORKER_UNAVAILABLE") from exc
        if run.returncode or run.stderr or not 0<len(run.stdout)<=MAX_OUTPUT:
            raise ValueError("DATA_ENG_WORKER_REJECTED")
        result=_strict_json(run.stdout)
        expected={"source_commit":SOURCE_COMMIT,"source_tree":SOURCE_TREE,
                  "tested_code_tree":TESTED_CODE_TREE,"wheel_sha256":WHEEL_SHA256,"record_valid":True}
        if (not isinstance(result,dict) or set(result)!={"receipt","policy","origin"}
                or result["origin"]!=expected or canonical(result)!=run.stdout):
            raise ValueError("DATA_ENG_WORKER_ORIGIN")
        return result["receipt"],result["policy"]
    finally:_WORKERS.release()

class RegenerativeReview:
    def __init__(self,domain,policy):
        if (not isinstance(policy,dict) or set(policy)!=FIELDS or policy["owner"]!="N07"
                or policy["operation"]!="neural.learn@1.0.0"
                or not isinstance(policy["source_commit"],str) or not GIT.fullmatch(policy["source_commit"])
                or not all(isinstance(policy[k],str) and SHA.fullmatch(policy[k]) for k in ("artifact_sha256","action_sha256"))
                or not callable(getattr(domain,"admission_validate",None))):
            raise ValueError("DATA_ENG_POLICY_SHAPE")
        self.domain=domain;self.policy=deepcopy(policy)
        self.wheel=os.getenv("SOUL_SARA_DATA_ENG_WHEEL","")
        if not Path(self.wheel).is_absolute():raise ValueError("DATA_ENG_WHEEL_REQUIRED")

    def prepare(self,origin,mid,corr,payload):
        if (origin!="N07" or not isinstance(payload,dict) or set(payload)!={"kind","request","action_b64"}
                or payload["kind"]!=KIND or not isinstance(payload["request"],dict)
                or not isinstance(payload["action_b64"],str) or len(payload["action_b64"])>1368
                or len(json.dumps(payload,allow_nan=False).encode())>4096):
            raise ValueError("DATA_ENG_PAYLOAD_SHAPE")
        s=payload["action_b64"];action=base64.b64decode(s,validate=True)
        if not 1<=len(action)<=1024 or base64.b64encode(action).decode()!=s:
            raise ValueError("DATA_ENG_ACTION_BOUND")
        if hashlib.sha256(action).hexdigest()!=self.policy["action_sha256"]:raise ValueError("DATA_ENG_ACTION_POLICY_MISMATCH")
        descriptor=_strict_json(action.decode("utf-8"))
        if descriptor!={"operation":self.policy["operation"],"scope":"READ_ONLY_FIXTURE"}:
            raise ValueError("DATA_ENG_DESCRIPTOR")
        request=payload["request"]
        if (not isinstance(request.get("data_refs"),list) or not isinstance(request.get("eng_refs"),list)
                or len(request["data_refs"])+len(request["eng_refs"])>4):
            raise ValueError("DATA_ENG_REFERENCE_BOUND")
        receipt,policy=isolated_evaluation(self.wheel,request,{"expected_owner":origin,
            "expected_operation":self.policy["operation"],"expected_correlation_id":corr,"expected_trace_id":mid,
            "expected_source_commit":self.policy["source_commit"],"expected_artifact_sha256":self.policy["artifact_sha256"]},s)
        gate=self.domain.admission_validate(correlation_id=corr)
        if (gate.get("valid") is not True or gate.get("state_mutated") is not False
                or not all(gate.get(k) is True for k in ("trace_integrity","provenance_integrity","dependency_pin_valid","package_record_valid"))
                or gate.get("matrix",{}).get("model_hash_sha256")!=receipt["matrix_sha256"]):
            raise ValueError("DATA_ENG_ADMISSION_BLOCKED")
        context={"contract_sha256":policy["contract_sha256"],"matrix_sha256":policy["matrix_sha256"],
            "phase_order":policy["phase_order"],"matrix_projection":policy["matrix_projection"],
            "projection_scope":policy["projection_scope"],"dispatch_order_changed":False,
            "scope":"AUTHENTICATED_TRANSPORT_ONLY_NOT_OPERATION_AUTHORIZATION",
            "native_effect_executed":False}
        # Leave room for existing transport receipt, bodySha and trace metadata.
        if len(json.dumps({"regenerative_review":receipt,"regenerative_contract":context},ensure_ascii=False,separators=(",",":"),allow_nan=False).encode())>7000:
            raise ValueError("DATA_ENG_RECEIPT_BOUND")
        return receipt,context
