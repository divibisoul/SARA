"""Bounded, opt-in SARA-origin requests via canonical N01 mediation.
Transport receipt is not a claim of semantic completion or durable delivery.
"""
from __future__ import annotations
import hashlib
import hmac
import json
import os
import re
import time
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError

BOUND = 64 * 1024
ID = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
POLICY = {
    "N01": "clareira.ingest",
    "N03": "audio.transform",
    "N06": "support.context",
    "N07": "mesh.supergpu.execute@1.0.0",
    "JEV": "jev.guardrail.validate@1.0.0",
}

class MeshTaskError(RuntimeError):
    def __init__(self, code: str, status: int = 502):
        super().__init__(code)
        self.code = code
        self.status = status

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

class SaraOutboundMesh:
    def __init__(self, endpoint: str, key: str):
        try:
            p = urlsplit(endpoint)
            if p.scheme != "http" or p.hostname != "127.0.0.1" or not p.port or p.username or p.password or p.query or p.fragment or p.path not in ("", "/"):
                raise ValueError()
        except ValueError:
            raise MeshTaskError("SARA_TASK_MEDIATOR_INVALID", 503) from None
        if len(key.encode()) < 32:
            raise MeshTaskError("SARA_TASK_KEY_REQUIRED", 503)
        self.endpoint = endpoint.rstrip("/") + "/mesh/sara/task"
        self.key = key.encode()

    @classmethod
    def from_environment(cls):
        if os.getenv("SOUL_SARA_OUTBOUND_MESH") != "true":
            raise MeshTaskError("SARA_TASK_DISABLED", 503)
        key = os.getenv("SOUL_SARA_OUTBOUND_KEY", "")
        known = [os.getenv(k, "") for k in ("SARA_API_TOKEN", "SOUL_MESH_TOKEN", "SOUL_MESH_HMAC_SECRET", "SOUL_MESH_SECRET", "SOUL_MESH_N01_RELAY_TOKEN", "SOUL_CONTINUITY_MESH_KEY")]
        if key in known:
            raise MeshTaskError("SARA_TASK_DISTINCT_KEY_REQUIRED", 503)
        return cls(os.getenv("SOUL_MESH_N01_URL", ""), key)

    @staticmethod
    def digest(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    def sign(self, data: bytes) -> str:
        return hmac.new(self.key, data, hashlib.sha256).hexdigest()

    def verify_receipt(self, request: dict, raw: bytes, body: bytes, signature: str) -> dict:
        if len(body) > 2 * BOUND or not hmac.compare_digest(self.sign(body), signature):
            raise MeshTaskError("SARA_TASK_RECEIPT_AUTH_INVALID")
        try:
            out = json.loads(body)
        except (UnicodeError, ValueError):
            raise MeshTaskError("SARA_TASK_RECEIPT_INVALID") from None
        fixed = {"origin":"SARA", "version":"1.0.0", "mediator":"N01", "wire_source":"N01", "wire_target":"N07" if request["target"]=="JEV" else request["target"], "target":request["target"], "capability":request["capability"], "task_id":request["task_id"], "correlation_id":request["correlation_id"], "request_sha256":self.digest(raw), "durability":"PROCESS_LOCAL", "scope":"LOCAL_N01_INGRESS" if request["target"]=="N01" else "AUTHENTICATED_MEDIATED_MESH"}
        if not isinstance(out, dict) or any(out.get(k)!=v for k,v in fixed.items()) or out.get("state")!="RECEIPT_VERIFIED" or not isinstance(out.get("result"),dict) or not ID.fullmatch(str(out.get("response_id",""))):
            raise MeshTaskError("SARA_TASK_RECEIPT_IDENTITY_OR_STATE_INVALID")
        expected_effect = {"N01":"INGRESS_ACCEPTED_NOT_PROCESSED","N03":"PCM_TRANSFORMATION_RETURNED","N06":"CONTEXT_RECEIVED_NOT_PERSISTED","N07":"CPU_SQUARING_RESULT_VERIFIED","JEV":"JEV_STRUCTURAL_VALIDATION_NOT_PROVIDER_EXECUTION"}[request["target"]]
        if out.get("effect") != expected_effect:
            raise MeshTaskError("SARA_TASK_EFFECT_UNCONFIRMED")
        return out

    def initiate(self, *, target: str, capability: str, task_id: str, correlation_id: str, payload: dict) -> dict:
        if not isinstance(target,str) or not isinstance(capability,str) or target not in POLICY or POLICY[target] != capability or not isinstance(task_id,str) or not ID.fullmatch(task_id) or not isinstance(correlation_id,str) or not ID.fullmatch(correlation_id) or not isinstance(payload,dict):
            raise MeshTaskError("SARA_TASK_POLICY_DENIED", 422)
        req = {"version":"1.0.0","origin":"SARA","target":target,"capability":capability,"task_id":task_id,"correlation_id":correlation_id,"issued_at_ms":int(time.time()*1000),"payload":payload}
        try:
            raw=json.dumps(req, ensure_ascii=False, allow_nan=False, separators=(",",":")).encode()
        except (TypeError, ValueError):
            raise MeshTaskError("SARA_TASK_PAYLOAD_INVALID",422) from None
        if len(raw)>BOUND:
            raise MeshTaskError("SARA_TASK_INPUT_BOUND",413)
        http=Request(self.endpoint,data=raw,headers={"Content-Type":"application/json","X-Sara-Task-Hmac":self.sign(raw)},method="POST")
        try:
            with build_opener(NoRedirect).open(http,timeout=16) as response:
                body=response.read(2*BOUND+1)
                return self.verify_receipt(req,raw,body,response.headers.get("X-Sara-Receipt-Hmac",""))
        except HTTPError as exc:
            # A signed denial is not a successful operation. Never retry an uncertain effect.
            evidence=exc.read(2*BOUND+1)
            if len(evidence)<=2*BOUND and hmac.compare_digest(self.sign(evidence),exc.headers.get("X-Sara-Receipt-Hmac","")):
                raise MeshTaskError("SARA_TASK_GATEWAY_DENIED", exc.code) from None
            raise MeshTaskError("SARA_TASK_UNCONFIRMED") from None
        except (URLError, OSError, TimeoutError):
            raise MeshTaskError("SARA_TASK_UNCONFIRMED") from None
