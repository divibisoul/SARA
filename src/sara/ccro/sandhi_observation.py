"""Authenticated owner observations -> canonical Sandhi fruit in SARA memory.

No second ledger/database or inferred external truth: event transport is
authenticated by the caller (OriginCirculationV3), the source attests its
local effect, and the CCRO package evaluates the immutable records.
"""
from __future__ import annotations
import base64
import hashlib
import json
import re
import threading
from copy import deepcopy
from typing import Any
from ccro_cycle.matrix_cycles import make_fact, snapshot_digest
from ccro_cycle.nested_foundations import create_nested_graph
from ccro_cycle.sandhi_fruit import record_sandhi_fruit
from ccro_cycle.sandhi_relations import record_contemporary_relation, project_fruit_network
from ccro_cycle.sandhi_network import make_domain_event,verify_domain_trace
from sara.memory.regenerative_memory import RegenerativeMemory

KIND="ccro.sandhi.observation@1.0.0"
PREFIX="ccro:sandhi:"
OPPOSITE_REVIEW_KIND="ccro.sandhi.opposite-gate.request@1.0.0"
OPPOSITE_REVIEW_PREFIX="ccro:opposite-review:"
IDENTITY_REVIEW_PREFIX="ccro:identity-review:"
INHERITANCE_REVIEW_PREFIX="ccro:fplr-inheritance:"
INHERITANCE_REVIEW_LIMIT=64
IDENTITY_REVIEW_LIMIT=64
OPPOSITE_REVIEW_LIMIT=64
# Preserve the genesis anchor: changing it would invalidate every prior snapshot.
GENESIS_SOURCE="58ed7210cd38af28a7a309a84342eaf651636bd3"
ORIGINS={*(f"N0{i}" for i in range(1,8)),"SARA","CCRO","JEV"}
ID=re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
REF=re.compile(r"^[A-Za-z0-9_.:@-]{1,128}$")
HEX=re.compile(r"^[0-9a-f]{64}$")
PHASES=("BEGINNING","MIDDLE","END")
STATES=("INPUT_RECEIVED","VALIDATED_AND_ROUTED","EFFECT_APPLIED")
def encode(x:Any)->bytes:return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def digest(x:Any)->str:return hashlib.sha256(encode(x)).hexdigest()
def valid_text(s:Any,limit:int)->bool:return isinstance(s,str) and bool(s.strip()) and len(s)<=limit

class SandhiObservationLedger:
    """One append-only projection over the already-owned RegenerativeMemory."""
    def __init__(self,memory:RegenerativeMemory,review_trace=None,rule_cases_enabled=False,identity_registration_enabled=True):
        self.memory=memory;self.lock=threading.RLock();self.review_trace=review_trace
        self.rule_cases_enabled=rule_cases_enabled
        self.identity_registration_enabled=identity_registration_enabled
    @staticmethod
    def _input(origin,event_id,corr,data):
        if origin not in ORIGINS or not isinstance(event_id,str) or not REF.fullmatch(event_id) or not isinstance(corr,str) or not REF.fullmatch(corr) or not isinstance(data,dict) or len(encode(data))>4096:raise ValueError("IDENTITY_OR_BOUND")
        if set(data)!={"kind","cycle_id","next_cycle_id","prior_fruit_id","operation","operation_correlation_id","fruit_poles","phases"} or data["kind"]!=KIND:raise ValueError("SCHEMA")
        if not all(isinstance(data[k],str) and ID.fullmatch(data[k]) for k in ("cycle_id","next_cycle_id")) or data["cycle_id"]==data["next_cycle_id"]:raise ValueError("CYCLE_IDENTITY")
        if data["prior_fruit_id"] is not None and (not isinstance(data["prior_fruit_id"],str) or not re.fullmatch("SANDHI-FRUIT:[0-9a-f]{64}",data["prior_fruit_id"])):raise ValueError("PREDECESSOR")
        if not all(isinstance(data[k],str) and REF.fullmatch(data[k]) for k in ("operation","operation_correlation_id")):raise ValueError("OPERATION")
        poles=data["fruit_poles"]
        if not isinstance(poles,dict) or set(poles)!={"structuring","manifesting"} or not all(valid_text(v,256) for v in poles.values()) or poles["structuring"]==poles["manifesting"]:raise ValueError("POLES")
        phases=data["phases"]
        if not isinstance(phases,list) or len(phases)!=3:raise ValueError("PHASES")
        hashes=[]
        for phase,name,state in zip(phases,PHASES,STATES):
            if not isinstance(phase,dict) or set(phase)!={"phase","outcome","evidence"} or phase["phase"]!=name or phase["outcome"]!="OBSERVED":raise ValueError("INCOMPLETE_PHASE")
            ev=phase["evidence"]
            if not isinstance(ev,dict) or set(ev)!={"artifact_sha256","scope","state","measure"} or not isinstance(ev["artifact_sha256"],str) or not HEX.fullmatch(ev["artifact_sha256"]) or not valid_text(ev["scope"],160) or ev["state"]!=state or not isinstance(ev["measure"],dict) or len(encode(ev["measure"]))>512:raise ValueError("EVIDENCE")
            hashes.append(ev["artifact_sha256"])
        if len(set(hashes))!=3:raise ValueError("REPEATED_ARTIFACT")
    @staticmethod
    def _raw():
        # A declared constitution anchor is a record of the source reference only.
        return {"facts":[make_fact("SANDHI-ROOT-ANCHOR",encode({"ccro_commit":GENESIS_SOURCE,"scope":"constitution reference"}),"constitution-anchor")],
            "interpretations":[],"links":[],"cursor":{"position":27,"step_id":"return","offset":0}}
    def _load(self):
        records={};raw=self._raw()
        for v in self.memory.trail():
            if not v.label.startswith(PREFIX):continue
            s=v.state
            if v.label.startswith(PREFIX+"cohort:"):
                if not self.memory.verify_integrity(v.id) or not isinstance(s,dict) or s.get("schema")!="ccro.sandhi.cohort-memory/1" or v.label!=PREFIX+"cohort:"+s.get("relation_id",""):raise ValueError("INVALID_COHORT_GENEALOGY")
                added=s.get("facts")
                if not isinstance(added,list) or len(added)!=2 or added[-1].get("id")!=s["relation_id"] or json.loads(base64.b64decode(added[-1]["raw_b64"]))!=s.get("receipt"):raise ValueError("INVALID_COHORT_RECORD")
                raw["facts"].extend(deepcopy(added))
                if snapshot_digest(raw)!=s["snapshot_sha256"]:raise ValueError("COHORT_SNAPSHOT_HASH_MISMATCH")
                continue
            if not self.memory.verify_integrity(v.id) or not isinstance(s,dict) or s.get("schema")!="ccro.sandhi.memory/1" or v.label!=PREFIX+s.get("fruit_id","") or s["fruit_id"] in records:raise ValueError("INVALID_GENEALOGY")
            added=s.get("facts")
            if not isinstance(added,list) or len(added)!=4 or added[-1].get("id")!=s["fruit_id"] or json.loads(base64.b64decode(added[-1]["raw_b64"]))!=s.get("receipt"):raise ValueError("INVALID_RECORD")
            if "lineage_reservation" in s:
                from sara.ccro.guarded_lineage import verify_reservation
                reservation=s["lineage_reservation"];p=s["recovery_proof"];r=s["receipt"]
                verify_reservation(self.memory,reservation,s["owner"],p["pause"],p["check"])
                if (reservation["source_snapshot_sha256"]!=snapshot_digest(raw)
                        or any(reservation[k]!=r[k] for k in ("cycle_id","next_cycle_id","prior_fruit_id"))):
                    raise ValueError("LINEAGE_RESERVATION_GENEALOGY_MISMATCH")
            raw["facts"].extend(deepcopy(added))
            if snapshot_digest(raw)!=s["snapshot_sha256"]:raise ValueError("SNAPSHOT_HASH_MISMATCH")
            if "recovery_trace" in s:
                self._verify_recovery_record(s,raw)
            records[s["fruit_id"]]=(v,s)
        project_fruit_network(raw)
        return raw,records
    def _prepare_identity(self,s,raw):
        # The native fruit already exists. Metadata failure must never hide or
        # repeat its effect. Store one version, with an explicit pending gap.
        if not self.identity_registration_enabled:
            s["identity_registration_status"]="LAW_REGISTRATION_PENDING"
            s["identity_registration_reason"]="ROLLBACK_DISABLED"
            return
        try:
            from ccro_cycle.sandhi_identity import register_identity
            record=register_identity(raw,s["receipt"],owner=s["owner"],domain_events=s.get("domain_events"))
            s["identity_registration"]=record
            s["identity_registration_status"]="LOCAL_IDENTITY_REGISTERED"
        except Exception:
            s["identity_registration_status"]="LAW_REGISTRATION_PENDING"
            s["identity_registration_reason"]="REGISTRATION_DERIVATION_UNCONFIRMED"

    @staticmethod
    def _identity_view_record(raw,s):
        from ccro_cycle.sandhi_identity import verify_identity,project_identity
        status=s.get("identity_registration_status")
        if status=="LOCAL_IDENTITY_REGISTERED":
            return verify_identity(raw,s["receipt"],s.get("identity_registration"),owner=s["owner"],domain_events=s.get("domain_events"))
        if "identity_registration" in s:
            raise ValueError("UNEXPECTED_IDENTITY_METADATA")
        if status not in (None,"LAW_REGISTRATION_PENDING"):
            raise ValueError("UNKNOWN_IDENTITY_REGISTRATION_STATE")
        result=project_identity(raw,s["receipt"],owner=s["owner"],domain_events=s.get("domain_events"))
        if status=="LAW_REGISTRATION_PENDING":
            if s.get("identity_registration_reason") not in ("ROLLBACK_DISABLED","REGISTRATION_DERIVATION_UNCONFIRMED"):
                raise ValueError("INVALID_IDENTITY_PENDING_REASON")
            result["registration_state"]="LAW_REGISTRATION_PENDING"
            result["pending_reason"]=s["identity_registration_reason"]
        return result

    def identity_view(self,fruit_id):
        """Read-only; never backfill historical records or reapply an effect."""
        with self.lock:
            raw,records=self._load()
            if fruit_id not in records:raise ValueError("UNKNOWN_IDENTITY_FRUIT")
            return self._identity_view_record(raw,records[fruit_id][1])

    def _identity_review_existing(self,fruit_id):
        # The fixed pilot has only v2. More versions require a separately
        # reviewed evidence contract. Never reinterpret or replace v1.
        label=IDENTITY_REVIEW_PREFIX+fruit_id+":2"
        matches=[v for v in self.memory.trail() if v.label==label]
        if len(matches)>1:raise ValueError("DUPLICATE_IDENTITY_REVIEW_VERSION")
        if not matches:return None
        version=matches[0];state=version.state
        if (not self.memory.verify_integrity(version.id) or not isinstance(state,dict) or set(state)!={"schema","fruit_id","version","previous_registration_sha256","review"}
            or state["schema"]!="ccro.sandhi.identity-review-memory/2" or state["fruit_id"]!=fruit_id or state["version"]!=2):
            raise ValueError("INVALID_IDENTITY_REVIEW_SIDECAR")
        return version,state

    def identity_review_view(self,fruit_id,*,evidence_dir):
        """Trusted local read-only review view; no public path or endpoint."""
        from ccro_cycle.sandhi_identity_review import verify_review
        with self.lock:
            raw,records=self._load()
            if fruit_id not in records:raise ValueError("UNKNOWN_IDENTITY_FRUIT")
            existing=self._identity_review_existing(fruit_id)
            if existing is None:return None
            _,s=records[fruit_id];_,stored=existing
            v1=self._identity_view_record(raw,s)
            if not v1["registered"] or stored["previous_registration_sha256"]!=v1["registration_sha256"]:
                raise ValueError("IDENTITY_REVIEW_PREDECESSOR_MISMATCH")
            return verify_review(raw,s["receipt"],v1,stored["review"],owner=s["owner"],evidence_dir=evidence_dir)

    def review_registered_identity(self,fruit_id,*,owner,expected_registration_sha256,evidence_dir=None,append=False):
        """Explicit local operator pilot over the pinned archive, no control.
        Review is re-derived by CCRO; SARA only owns sidecar persistence.
        """
        from ccro_cycle.sandhi_identity_review import review_identity,verify_review
        with self.lock:
            raw,records=self._load()
            if fruit_id not in records:raise ValueError("UNKNOWN_IDENTITY_FRUIT")
            _,s=records[fruit_id];v1=self._identity_view_record(raw,s)
            if s["owner"]!=owner or not v1["registered"] or v1["registration_sha256"]!=expected_registration_sha256:
                raise ValueError("IDENTITY_REVIEW_OWNER_OR_PREDECESSOR_MISMATCH")
            if append and evidence_dir is None:raise ValueError("IDENTITY_REVIEW_APPEND_EVIDENCE_REQUIRED")
            reviewed=review_identity(raw,s["receipt"],v1,owner=owner,evidence_dir=evidence_dir)
            if not append:return {"status":"LOCAL_REVIEW_PREVIEW","appended":False,"review":reviewed}
            existing=self._identity_review_existing(fruit_id)
            if existing is not None:
                version,stored=existing
                if stored["previous_registration_sha256"]!=expected_registration_sha256:
                    raise ValueError("IDENTITY_REVIEW_PREDECESSOR_MISMATCH")
                observed=verify_review(raw,s["receipt"],v1,stored["review"],owner=owner,evidence_dir=evidence_dir)
                if observed!=reviewed:raise ValueError("IDENTITY_REVIEW_CONFLICT")
                return {"status":"REVIEW_ALREADY_RECORDED_DURABILITY_NOT_RECHECKED","appended":False,"review":observed,"version_id":version.id}
            all_versions=self.memory.trail()
            if len(all_versions)>=384 or sum(v.label.startswith(IDENTITY_REVIEW_PREFIX) for v in all_versions)>=IDENTITY_REVIEW_LIMIT:
                raise ValueError("IDENTITY_REVIEW_SCOPE_CAPACITY")
            state={"schema":"ccro.sandhi.identity-review-memory/2","fruit_id":fruit_id,"version":2,
                   "previous_registration_sha256":expected_registration_sha256,"review":reviewed}
            version=self.memory.store(state,label=IDENTITY_REVIEW_PREFIX+fruit_id+":2")
            try:
                persisted=self.memory.persist_if_configured()
                status="FILE_REVIEW_PERSISTED_NOT_RESTART_VERIFIED" if persisted else "LOCAL_REVIEW_PROCESS_ONLY"
            except Exception:
                status="UNCONFIRMED_REVIEW_PERSISTENCE"
            return {"status":status,"appended":True,"review":reviewed,"version_id":version.id}

    @staticmethod
    def _inheritance_pin():
        # Only a verified installed CCRO distribution may issue this review.
        from sara.ccro.domain_adapter import CCRODomainAdapter,CCRO_SOURCE_COMMIT,CCRO_WHEEL_SHA256
        commit,artifact,record=CCRODomainAdapter._read_installed_origin()
        if not record or not (commit==CCRO_SOURCE_COMMIT or (commit is None and artifact==CCRO_WHEEL_SHA256)):
            raise ValueError("INHERITANCE_CCRO_PIN_INVALID")
        return CCRO_SOURCE_COMMIT

    def _inheritance_label(self,fruit_id,pair_id):
        if not isinstance(fruit_id,str) or not re.fullmatch("SANDHI-FRUIT:[0-9a-f]{64}",fruit_id) or not valid_text(pair_id,128):
            raise ValueError("INHERITANCE_IDENTITY_OR_BOUND")
        return INHERITANCE_REVIEW_PREFIX+digest([fruit_id,pair_id])+":1"

    def _inheritance_existing(self,fruit_id,pair_id):
        label=self._inheritance_label(fruit_id,pair_id)
        matches=[v for v in self.memory.trail() if v.label==label]
        if len(matches)>1:raise ValueError("DUPLICATE_INHERITANCE_REVIEW")
        if not matches:return None
        version=matches[0];s=version.state
        if (not self.memory.verify_integrity(version.id) or not isinstance(s,dict)
            or set(s)!={"schema","fruit_id","pair_id","version","ccro_pin","proposal","certificate"}
            or s["schema"]!="ccro.sandhi.fplr-inheritance-memory/1" or s["fruit_id"]!=fruit_id
            or s["pair_id"]!=pair_id or s["version"]!=1 or s["ccro_pin"]!=self._inheritance_pin()):
            raise ValueError("INVALID_INHERITANCE_SIDECAR")
        return version,s

    def _derive_inheritance(self,fruit_id,*,owner,expected_registration_sha256,expected_review_sha256,proposal,evidence_dir):
        from ccro_cycle.fplr_inheritance import assess_inheritance
        self._inheritance_pin()
        if (evidence_dir is None or not isinstance(proposal,dict) or len(encode(proposal))>8192
                or proposal.get("scope")!="ARCHIVED_IDENTITY_REVIEW"
                or not self.memory.verify_history_integrity()):
            raise ValueError("INHERITANCE_SCOPE_OR_HISTORY")
        raw,records=self._load()
        if fruit_id not in records:raise ValueError("UNKNOWN_INHERITANCE_FRUIT")
        _,s=records[fruit_id];v1=self._identity_view_record(raw,s)
        if s["owner"]!=owner or not v1["registered"] or expected_registration_sha256!=v1["registration_sha256"]:
            raise ValueError("INHERITANCE_OWNER_OR_PREDECESSOR")
        v2=self.identity_review_view(fruit_id,evidence_dir=evidence_dir)
        if v2 is None or v2["review_sha256"]!=expected_review_sha256:
            raise ValueError("INHERITANCE_VERIFIED_V2_REQUIRED")
        g=create_nested_graph(s["receipt"]["instance_id"],"MESO",owner)
        c=assess_inheritance(g,raw,s["receipt"],v1,owner=owner,proposal=proposal,
            domain_events=s.get("domain_events"),prior_identity_review=v2,evidence_dir=evidence_dir)
        if c["state"]!="LACUNA" or c["herdada"] or c["canonical_promotion"] or c["runtime_activation"]:
            raise ValueError("INHERITANCE_ARCHIVE_GAP_REQUIRED")
        return c

    def fplr_inheritance_view(self,fruit_id,pair_id,*,evidence_dir):
        """Trusted local read-only verification; no runtime endpoint."""
        with self.lock:
            existing=self._inheritance_existing(fruit_id,pair_id)
            if existing is None:return None
            _,s=existing;c=s["certificate"]
            actual=self._derive_inheritance(fruit_id,owner=c["owner"],expected_registration_sha256=c["registration_sha256"],
                expected_review_sha256=c["prior_identity_review_sha256"],proposal=s["proposal"],evidence_dir=evidence_dir)
            if actual!=c:raise ValueError("INHERITANCE_CERTIFICATE_CONFLICT")
            return actual

    def review_fplr_inheritance(self,fruit_id,*,owner,expected_registration_sha256,expected_review_sha256,proposal,evidence_dir,append=False):
        """Append only a bounded archive review to existing memory, never a fact."""
        with self.lock:
            c=self._derive_inheritance(fruit_id,owner=owner,expected_registration_sha256=expected_registration_sha256,
                expected_review_sha256=expected_review_sha256,proposal=proposal,evidence_dir=evidence_dir)
            if not append:return {"status":"LOCAL_INHERITANCE_PREVIEW","appended":False,"certificate":c}
            pair_id=c["pair_id"]
            existing=self._inheritance_existing(fruit_id,pair_id)
            if existing is not None:
                version,s=existing
                actual=self.fplr_inheritance_view(fruit_id,pair_id,evidence_dir=evidence_dir)
                if actual!=c or s["proposal"]!=proposal:raise ValueError("INHERITANCE_CERTIFICATE_CONFLICT")
                return {"status":"INHERITANCE_ALREADY_RECORDED_DURABILITY_NOT_RECHECKED","appended":False,"certificate":actual,"version_id":version.id}
            trail=self.memory.trail()
            if len(trail)>=384 or sum(v.label.startswith(INHERITANCE_REVIEW_PREFIX) for v in trail)>=INHERITANCE_REVIEW_LIMIT:
                raise ValueError("INHERITANCE_REVIEW_SCOPE_CAPACITY")
            pin=self._inheritance_pin()
            version=self.memory.store({"schema":"ccro.sandhi.fplr-inheritance-memory/1","fruit_id":fruit_id,
                "pair_id":pair_id,"version":1,"ccro_pin":pin,"proposal":deepcopy(proposal),"certificate":c},
                label=self._inheritance_label(fruit_id,pair_id))
            try:
                persisted=self.memory.persist_if_configured()
                status="FILE_INHERITANCE_PERSISTED_NOT_RESTART_VERIFIED" if persisted else "LOCAL_INHERITANCE_PROCESS_ONLY"
            except Exception:
                status="UNCONFIRMED_INHERITANCE_PERSISTENCE"
            return {"status":status,"appended":True,"certificate":c,"version_id":version.id}

    def review_matrix_pair_archive(self, archive, *, append=False):
        """Preserve one retired Matrix review in existing memory, not raw Sandhi facts."""
        from .matrix_pair_archive import derive, PREFIX, LIMIT
        record=derive(archive)
        label=PREFIX+record["review_id"]+":1"
        with self.lock:
            if not self.memory.verify_history_integrity():
                raise ValueError("PAIR_ARCHIVE_MEMORY_INTEGRITY")
            trail=self.memory.trail()
            matches=[v for v in trail if v.label==label]
            if len(matches)>1:
                raise ValueError("PAIR_ARCHIVE_DUPLICATE_RECORD")
            if matches:
                v=matches[0]
                if not self.memory.verify_integrity(v.id) or v.state!=record:
                    raise ValueError("PAIR_ARCHIVE_RECORD_CONFLICT")
                return {"status":"PAIR_ARCHIVE_EXISTING_HISTORY_ONLY", "appended":False,
                        "record":record, "version_id":v.id}
            if not append:
                return {"status":"PAIR_ARCHIVE_PREVIEW", "appended":False,"record":record}
            if len(trail)>=384 or sum(v.label.startswith(PREFIX) for v in trail)>=LIMIT:
                raise ValueError("PAIR_ARCHIVE_CAPACITY")
            version=self.memory.store(record,label=label)
            try:
                durable=self.memory.persist_if_configured()
                status="FILE_PAIR_ARCHIVE_PERSISTED_NOT_RESTART_VERIFIED" if durable else "LOCAL_PAIR_ARCHIVE_PROCESS_ONLY"
            except Exception:
                status="UNCONFIRMED_PAIR_ARCHIVE_PERSISTENCE"
            return {"status":status,"appended":True,"record":record,"version_id":version.id}

    def relate_contemporaries(self,a,b,cohort_id,scope_id,foundation_refs,proof):
        """Explicit trusted in-process declaration only; never infer from time.
        No public endpoint, no implication of distributed transport or causality.
        """
        with self.lock:
            raw,records=self._load()
            if a==b or a not in records or b not in records or not isinstance(proof,dict) or len(encode(proof))>2048:
                raise ValueError("COHORT_EVIDENCE")
            if (proof.get("receipt_a")!=records[a][1]["receipt"]["record_sha256"] or proof.get("receipt_b")!=records[b][1]["receipt"]["record_sha256"]
                    or not valid_text(proof.get("scope"),512)):
                raise ValueError("COHORT_RECEIPT_BINDING")
            relation_key=digest([*sorted((a,b)),cohort_id])
            evidence_id="SANDHI-COHORT-EVIDENCE:"+relation_key
            fact=make_fact(evidence_id,encode(proof),"trusted-explicit-cohort")
            existing=next((f for f in raw["facts"] if f["id"]==evidence_id),None)
            if existing is not None and existing!=fact:raise ValueError("COHORT_IDENTITY_CONFLICT")
            if existing is None:raw["facts"].append(fact)
            result=record_contemporary_relation(raw,fruit_a=a,fruit_b=b,cohort_id=cohort_id,scope_id=scope_id,evidence_fact_id=evidence_id,evidence_sha256=fact["sha256"],foundation_refs=foundation_refs)
            receipt=result["receipt"]
            if result["appended"]:
                if len(self.memory.trail())>=512:raise ValueError("COHORT_SCOPE_CAPACITY")
                self.memory.store({"schema":"ccro.sandhi.cohort-memory/1","relation_id":receipt["relation_id"],"facts":[fact,result["state"]["facts"][-1]],"receipt":receipt,"snapshot_sha256":snapshot_digest(result["state"])},label=PREFIX+"cohort:"+receipt["relation_id"])
            self.memory.persist_if_configured()
            return {"appended":result["appended"],"receipt":receipt,"network":project_fruit_network(result["state"])}
    def declare_guarded_cohort(self,origin,event_id,corr,data,body_sha256,plan_sha):
        """Existing cohort authority, invoked after explicit owner HMAC only."""
        from sara.ccro.guarded_lineage import COHORT_KIND
        try:
            if (not isinstance(data,dict) or set(data)!={"kind","fruit_a","fruit_b","cohort_id","scope_id","foundation_refs","receipt_a","receipt_b","scope"}
                    or data["kind"]!=COHORT_KIND or len(encode(data))>4096 or not valid_text(data["scope"],512)
                    or not isinstance(body_sha256,str) or not HEX.fullmatch(body_sha256)):
                raise ValueError("COHORT_DECLARATION_INVALID")
            with self.lock:
                if self.review_trace is None or self.review_trace.verify() is not True or not self.memory.verify_history_integrity():
                    raise ValueError("COHORT_INTEGRITY_REQUIRED")
                raw,records=self._load()
                a,b=(records.get(data[key]) for key in ("fruit_a","fruit_b"))
                if a is None or b is None or a[1]["owner"]!=origin or b[1]["owner"]!=origin:raise ValueError("COHORT_FRUIT_NOT_AUTHORIZED")
                ra=a[1].get("lineage_reservation",{});rb=b[1].get("lineage_reservation",{})
                if {ra.get("role"),rb.get("role")}!={"B","X"} or ra.get("plan_sha256")!=plan_sha or rb.get("plan_sha256")!=plan_sha:raise ValueError("COHORT_PLAN_SCOPE")
                proof={"scope":data["scope"],"receipt_a":data["receipt_a"],"receipt_b":data["receipt_b"],
                       "authenticated_origin":origin,"declaration_sha256":digest(data)}
                self.review_trace.log({"event":"ccro.sandhi.signed-cohort-declaration","owner":origin,"event_id":event_id,
                    "correlation_id":corr,"signed_body_sha256":body_sha256,"declaration_sha256":digest(data)})
                if self.review_trace.verify() is not True:raise ValueError("COHORT_TRACE_INVALID")
                result=self.relate_contemporaries(data["fruit_a"],data["fruit_b"],data["cohort_id"],data["scope_id"],data["foundation_refs"],proof)
                return {"status":"COHORT_RECORDED","appended":result["appended"],"relation_id":result["receipt"]["relation_id"],
                        "record_sha256":result["receipt"]["record_sha256"],"snapshot_sha256":result["network"]["snapshot_sha256"],
                        "external_execution_verified":False,"canonical_promotion":False}
        except (ValueError,TypeError,KeyError,AttributeError):
            return {"status":"BLOCKED","appended":False,"external_execution_verified":False,"canonical_promotion":False}
        except Exception:
            return {"status":"UNCONFIRMED","external_execution_verified":False,"canonical_promotion":False}

    @staticmethod
    def _verify_recovery_record(s,raw):
        from sara.ccro.vagus_recovery import validate_effect
        proof=s["recovery_proof"];checks=validate_effect(proof["pause"],proof["check"],proof["effect"])
        if len(s["facts"])!=4:raise ValueError("RECOVERY_FACT_COUNT")
        for fact,item,label in zip(s["facts"][:3],(proof["pause"],proof["check"],proof["effect"]),("SPANDA_PULSE","DHARMA_CHECK","SANDHI_COMMIT")):
            if json.loads(base64.b64decode(fact["raw_b64"]))!={"kind":label,"proof":item}:raise ValueError("RECOVERY_EVIDENCE_MISMATCH")
        if s["domain_events"][1]["checks"]!=checks:raise ValueError("RECOVERY_CHECK_MISMATCH")
        r=s["receipt"];graph=create_nested_graph(r["instance_id"],"MESO",s["owner"])
        result=verify_domain_trace(graph,raw,s["domain_events"])
        if result!=s["recovery_trace"] or not result["local_record_complete"]:raise ValueError("RECOVERY_TRACE_INVALID")
        return result

    def record_guarded_recovery(self,owner,pause,check,effect,reservation=None):
        """Trusted native receiver only; no external observation can call this path."""
        from sara.ccro.vagus_recovery import validate_effect,body
        checks=validate_effect(pause,check,effect)
        corrected=body(check["request"]);original=body(pause["request"])
        if owner not in ("SARA","CCRO") or corrected["target"]!=owner:raise ValueError("RECOVERY_OWNER")
        cycle=digest(["VAGUS-RECOVERY/1",owner,original["origin"],original["commandId"],original["causationId"],pause["request"]["sha256"]])
        with self.lock:
            raw,records=self._load()
            prior=None;next_cycle=digest(["next",cycle])
            if reservation is not None:
                from sara.ccro.guarded_lineage import verify_reservation
                verify_reservation(self.memory,reservation,owner,pause,check)
                if reservation["source_snapshot_sha256"]!=snapshot_digest(raw):raise ValueError("LINEAGE_SNAPSHOT_CHANGED")
                cycle=reservation["cycle_id"];next_cycle=reservation["next_cycle_id"];prior=reservation["prior_fruit_id"]
            instance=owner.lower();fid="SANDHI-FRUIT:"+digest([instance,cycle])
            incoming=digest([pause,check,effect] if reservation is None else [pause,check,effect,reservation])
            if fid in records:
                v,old=records[fid]
                if old["observation_sha256"]!=incoming or "recovery_trace" not in old:raise ValueError("RECOVERY_IDENTITY_CONFLICT")
                return self._receipt(v,old,False,raw)
            if len(records)>=128:raise ValueError("FRUIT_SCOPE_CAPACITY")
            graph=create_nested_graph(instance,"MESO",owner)
            added=[];phases=[];prev=None
            labels=("SPANDA_PULSE","DHARMA_CHECK","SANDHI_COMMIT")
            for i,item in enumerate((pause,check,effect)):
                fact_id=f"SANDHI-RECOVERY:{owner}:{cycle}:{i}"
                fact=make_fact(fact_id,encode({"kind":labels[i],"proof":item}),f"{owner}:native-vagus-recovery")
                added.append(fact);phases.append({"phase":PHASES[i],"evidence_fact_id":fact_id,"evidence_sha256":fact["sha256"],"outcome":"OBSERVED","previous_evidence_fact_id":prev});prev=fact_id
            raw["facts"].extend(added)
            result=record_sandhi_fruit(graph,raw,instance_id=instance,cycle_id=cycle,next_cycle_id=next_cycle,prior_fruit_id=prior,
                fruit_poles={"structuring":"Authenticated correction with measured guard","manifesting":"Single native Vagus admission mutation"},phases=phases)
            if not result["appended"] or result["receipt"]["fruit_id"]!=fid:raise ValueError("RECOVERY_FRUIT_NOT_APPENDED")
            events=[make_domain_event(event_type=labels[i],cycle_id=cycle,instance_id=instance,sequence=i,origin=owner,target="CCRO" if owner=="SARA" else "SARA",direction="INTERNAL",scale="MESO",evidence_fact_id=fact["id"],evidence_sha256=fact["sha256"],checks=checks if i==1 else None,fruit_id=fid if i==2 else None) for i,fact in enumerate(added)]
            trace=verify_domain_trace(graph,result["state"],events)
            if not trace["local_record_complete"]:raise ValueError("RECOVERY_NOT_COMPLETE")
            added.append(result["state"]["facts"][-1])
            s={"schema":"ccro.sandhi.memory/1","owner":owner,"fruit_id":fid,"observation_sha256":incoming,
                "event_id":corrected["commandId"],"event_correlation_id":corrected["causationId"],"facts":added,
                "receipt":result["receipt"],"snapshot_sha256":snapshot_digest(result["state"]),
                "recovery_proof":{"pause":pause,"check":check,"effect":effect},"domain_events":events,"recovery_trace":trace}
            self._verify_recovery_record(s,result["state"])
            if reservation is not None:s["lineage_reservation"]=deepcopy(reservation)
            self._prepare_identity(s,result["state"])
            v=self.memory.store(s,label=PREFIX+fid)
            case_state=None
            if self.rule_cases_enabled and (reservation is None or reservation["role"]=="B"):
                from sara.ccro.guarded_rule_cases import CASE_PREFIX,CASE_LIMIT,derived_cases
                # Effects are already complete; never suppress their existing fruit
                # because optional case metadata failed or capacity is exhausted.
                versions=self.memory.trail()
                if len(versions)<384 and sum(v.label.startswith(CASE_PREFIX) for v in versions)<CASE_LIMIT:
                    try:
                        cases=derived_cases(s)
                    except Exception:
                        case_state="LACUNA_CASE_DERIVATION"
                    else:
                        try:
                            self.memory.store(cases,label=CASE_PREFIX+fid)
                            case_state="LOCAL_MEASURED_CASES_RECORDED"
                        except Exception:
                            # Metadata write may be uncertain. Do not downgrade
                            # the native effect or retry it; preserve its fruit.
                            case_state="UNCONFIRMED_CASE_METADATA"
                else:case_state="LACUNA_CASE_CAPACITY"
            receipt=self._receipt(v,s,True,result["state"])
            if case_state is not None:
                receipt["rule_cases_status"]=case_state if receipt["status"]=="SANDHI_COMMIT" else "UNCONFIRMED_PERSISTENCE"
            return receipt

    def _receipt(self,v,s,appended,raw):
        r=s["receipt"]
        result={"status":"SANDHI_COMMIT","domain_events":["DHARMA_CHECK","SANDHI_COMMIT"],"appended":appended,"local_record_complete":True,"owner_attested":True,
            "fruit_id":s["fruit_id"],"record_sha256":r["record_sha256"],"snapshot_sha256":s["snapshot_sha256"],"version_id":v.id,
            "external_execution_verified":False,"canonical_promotion":False}
        # The commit event is evidence-bound; a complete recovery trace is not
        # claimed without an observed pause and bounded triune checks.
        result["recovery_trace_verified"]=False
        result["domain_events_scope"]="SEMANTIC_LABELS_NOT_PROVEN_RECOVERY_TRACE"
        if "recovery_trace" in s:
            result.update(recovery_trace_verified=True,domain_events=[e["event_type"] for e in s["domain_events"]],
                domain_events_scope="LOCAL_TYPED_RECOVERY_BUNDLE_NOT_SEPARATE_TRANSPORT",domain_trace_sha256=s["recovery_trace"]["domain_trace_sha256"])
        result["domain_event"]=make_domain_event(event_type="SANDHI_COMMIT",cycle_id=r["cycle_id"],instance_id=r["instance_id"],sequence=2,origin=s["owner"],target="CCRO" if s["owner"]!="CCRO" else "SARA",direction="INTERNAL",scale="MESO",evidence_fact_id=s["facts"][2]["id"],evidence_sha256=s["facts"][2]["sha256"],fruit_id=s["fruit_id"])
        try:
            persisted=self.memory.persist_if_configured()
            result["durability_state"]="FILE_PERSISTED_NOT_RESTART_VERIFIED" if persisted else "PROCESS_LOCAL_NOT_DURABLE"
        except Exception:
            result.update(status="UNCONFIRMED",durability_state="PERSISTENCE_UNCONFIRMED",local_record_complete=True)
            if "recovery_trace" not in s:result["domain_events"]=["DHARMA_CHECK","SPANDA_PULSE"]
        # Signed existing receipt carries a compact status; no raw data or
        # new capability is exported. Invalid metadata does not erase facts.
        try:
            identity=self._identity_view_record(raw,s)
            state=s.get("identity_registration_status","LEGACY_REGISTRATION_LACUNA")
            result["identity_registration_status"]=state if result["status"]=="SANDHI_COMMIT" else "LAW_REGISTRATION_PENDING"
            if identity["registered"] and result["status"]=="SANDHI_COMMIT":
                result["identity_registration_sha256"]=identity["registration_sha256"]
        except Exception:
            result["identity_registration_status"]="LAW_REGISTRATION_PENDING"
        witness=self.memory.mem0_history_status()
        if witness["status"]!="OPTION_DISABLED":
            result["mem0_history_projection"]=witness
        return result
    @staticmethod
    def opposite_rejected(status,reason):
        return {"status":status,"reason":reason,"review_record_appended":False,
                "state_mutated":False,"inherited":False,"canonical_promotion":False,
                "external_execution_verified":False,"native_effect_replayed":False}

    @staticmethod
    def _opposite_fact_refs(request):
        """Collect only typed references; canonical gate checks actual shape."""
        refs=[]
        def one(value):
            if isinstance(value,dict) and isinstance(value.get("fact_id"),str):
                refs.append(value["fact_id"])
        one(request.get("factual_anchor"))
        comp=request.get("comprehension")
        if isinstance(comp,dict):one(comp.get("previous_layer"))
        ep=request.get("epistemology")
        if isinstance(ep,dict) and isinstance(ep.get("source_refs"),list):
            for value in ep["source_refs"]:one(value)
        fruit=request.get("fruto_dual")
        if isinstance(fruit,dict):
            for item in fruit.values():
                if isinstance(item,dict) and isinstance(item.get("case_fact_id"),str):refs.append(item["case_fact_id"])
        return refs

    def review_opposite(self,origin,event_id,corr,data,*,mirror=False):
        """Trusted ingress after owner authentication; review, never redo the effect.

        The canonical raw state is reloaded from this ledger, not the caller.
        Opposite review metadata shares RegenerativeMemory but is intentionally
        outside PREFIX, so no review can become a Sandhi fact or predecessor.
        """
        reject=self.opposite_rejected
        try:
            from ccro_cycle.opposite_gate import assess_opposite_gate,SCHEMA
            from sara.ccro.domain_adapter import CCRO_SOURCE_COMMIT
            expected_kind=OPPOSITE_REVIEW_KIND
            if mirror:
                from sara.ccro.mirror_review_runtime import MIRROR_KIND
                expected_kind=MIRROR_KIND
            if (origin not in ORIGINS or not isinstance(event_id,str) or not REF.fullmatch(event_id)
                    or not isinstance(corr,str) or not REF.fullmatch(corr) or not isinstance(data,dict)
                    or set(data)!={"kind","request"} or data["kind"]!=expected_kind or len(encode(data))>4096
                    or not isinstance(data["request"],dict)):
                return reject("BLOCKED","INVALID_REVIEW_REQUEST")
            request=deepcopy(data["request"])
            if request.get("schema")!=SCHEMA or not isinstance(request.get("local_fruit_id"),str):
                return reject("BLOCKED","INVALID_REVIEW_REQUEST")
            with self.lock:
                if self.review_trace is None or self.review_trace.verify() is not True or not self.memory.verify_history_integrity():
                    return reject("BLOCKED","REVIEW_RUNTIME_INTEGRITY_REQUIRED")
                raw,records=self._load();snapshot=snapshot_digest(raw);fid=request["local_fruit_id"]
                known=records.get(fid)
                if known is None or known[1]["owner"]!=origin:
                    return reject("BLOCKED","FRUIT_NOT_AUTHORIZED_OR_UNKNOWN")
                _,state=known;r=state["receipt"]
                if request.get("instance_id")!=r["instance_id"] or request.get("cycle_id")!=r["cycle_id"]:
                    return reject("BLOCKED","REVIEW_FRUIT_IDENTITY_MISMATCH")
                # No authority to read another owner's private fact by guessing its
                # hash; typed cohort evidence is permitted only for this fruit.
                review_raw,case_ids=raw,[]
                if self.rule_cases_enabled:
                    from sara.ccro.guarded_rule_cases import review_projection
                    review_raw,case_ids=review_projection(self.memory,raw,state)
                projection_hash=snapshot_digest(review_raw)
                allowed={f["id"] for _,s in records.values() if s["owner"]==origin for f in s["facts"]}
                allowed.update(case_ids)
                for fact in raw["facts"]:
                    if fact["id"].startswith("SANDHI-COHORT:"):
                        relation=json.loads(base64.b64decode(fact["raw_b64"],validate=True))
                        if fid in (relation["fruit_a"],relation["fruit_b"]):allowed.update((fact["id"],relation["evidence_fact_id"]))
                if any(ref not in allowed for ref in self._opposite_fact_refs(request)):
                    return reject("BLOCKED","REVIEW_FACT_SCOPE_NOT_AUTHORIZED")
                graph=create_nested_graph(r["instance_id"],"MESO" if "recovery_trace" in state else "component",origin)
                if mirror:
                    from sara.ccro.mirror_review_runtime import evaluate
                    if not case_ids or (origin!="N07" and ("recovery_proof" not in state or state.get("lineage_reservation",{}).get("role")!="B")):
                        return reject("LACUNA","MIRROR_NATIVE_CASE_EVIDENCE_REQUIRED")
                    result,mirror_hash,mirror_ids=evaluate(graph,review_raw,request,state,case_ids)
                    if snapshot_digest(raw)!=snapshot or snapshot_digest(review_raw)!=projection_hash:
                        return reject("BLOCKED","MIRROR_REVIEW_MUTATED_STATE")
                    review_id="MIRROR-REVIEW:"+digest([origin,fid,digest(request),snapshot,mirror_hash,CCRO_SOURCE_COMMIT])
                    entry=self.review_trace.log({"event":"ccro.mirror.review","correlation_id":corr,"event_id":event_id,
                        "owner":origin,"fruit_id":fid,"review_id":review_id,"status":result["status"],
                        "review_sha256":result["mirror_review_sha256"],"source_snapshot_sha256":snapshot,"ccro_commit":CCRO_SOURCE_COMMIT})
                    if self.review_trace.verify() is not True:return reject("BLOCKED","REVIEW_RUNTIME_INTEGRITY_REQUIRED")
                    return {"status":result["status"],"review":result,"review_id":review_id,"review_record_appended":False,
                        "state_mutated":False,"inherited":False,"canonical_promotion":False,"external_execution_verified":False,
                        "native_effect_replayed":False,"canonical_source_snapshot_sha256":snapshot,"review_projection_sha256":mirror_hash,
                        "review_only_case_fact_count":len(case_ids),"review_only_mirror_fact_count":len(mirror_ids),"trace_hash":entry.hash,
                        "trace_scope":"PROCESS_LOCAL","durability_state":"TRACE_ONLY_NOT_DURABLE"}
                result=assess_opposite_gate(graph,review_raw,request)
                if (snapshot_digest(raw)!=snapshot or snapshot_digest(review_raw)!=projection_hash or not isinstance(result,dict)
                        or result.get("source_snapshot_sha256")!=projection_hash or result.get("state_mutated") is not False
                        or result.get("inherited") is not False or result.get("canonical_promotion") is not False
                        or result.get("external_execution_verified") is not False or result.get("runtime_activation") is not False
                        or result.get("state_evolution")!="CANDIDATA" or result.get("status") not in ("LACUNA","BLOCKED","LOCAL_RECORD_LINKAGE_VERIFIED")
                        or result.get("review_sha256")!=digest({k:value for k,value in result.items() if k!="review_sha256"})):
                    return reject("BLOCKED","REVIEW_CONTRACT_INVALID")
                request_hash=digest(request);graph_hash=digest(graph)
                key=[origin,fid,request_hash,snapshot,graph_hash,CCRO_SOURCE_COMMIT]
                if case_ids:key.append(projection_hash)
                review_id="OPPOSITE-REVIEW:"+digest(key)
                label=OPPOSITE_REVIEW_PREFIX+review_id
                reply={"status":result["status"],"review":result,"review_id":review_id,
                       "review_record_appended":False,"state_mutated":False,"inherited":False,
                       "canonical_promotion":False,"external_execution_verified":False,"native_effect_replayed":False}
                if case_ids:reply.update(canonical_source_snapshot_sha256=snapshot,review_projection_sha256=projection_hash,review_only_case_fact_count=len(case_ids))
                trace_entry=self.review_trace.log({"event":"ccro.opposite.review","correlation_id":corr,"event_id":event_id,
                         "owner":origin,"fruit_id":fid,"review_id":review_id,"status":result["status"],
                         "review_sha256":result["review_sha256"],"source_snapshot_sha256":snapshot,"ccro_commit":CCRO_SOURCE_COMMIT})
                if self.review_trace.verify() is not True:return reject("BLOCKED","REVIEW_RUNTIME_INTEGRITY_REQUIRED")
                # A canonical blocked review is recorded in DecisionTrace only.
                # Malformed/unauthorized attempts never enter persisted review metadata.
                if result["status"]=="BLOCKED":return reply
                versions=self.memory.trail()
                existing=[v for v in versions if v.label==label]
                stable={"schema":"ccro.sandhi.opposite-review-memory/1","review_id":review_id,"owner":origin,
                        "fruit_id":fid,"request":request,"request_sha256":request_hash,"graph_sha256":graph_hash,
                        "source_snapshot_sha256":snapshot,"ccro_commit":CCRO_SOURCE_COMMIT,"review":result}
                if case_ids:stable.update(review_projection_sha256=projection_hash,review_only_case_fact_ids=case_ids)
                if existing:
                    if len(existing)!=1:raise ValueError("REVIEW_IDENTITY_CONFLICT")
                    v=existing[0];prior=v.state
                    if (not self.memory.verify_integrity(v.id) or not isinstance(prior,dict)
                            or any(prior.get(k)!=value for k,value in stable.items())
                            or prior.get("record_sha256")!=digest({k:value for k,value in prior.items() if k!="record_sha256"})):
                        raise ValueError("REVIEW_IDENTITY_CONFLICT")
                else:
                    reviews=sum(v.label.startswith(OPPOSITE_REVIEW_PREFIX) for v in versions)
                    if reviews>=OPPOSITE_REVIEW_LIMIT or len(versions)>=384:
                        return reject("BLOCKED","REVIEW_SCOPE_CAPACITY")
                    state_out={**stable,"initial_event_id":event_id,"initial_event_correlation_id":corr,
                               "trace_hash":trace_entry.hash,"trace_scope":"PROCESS_LOCAL"}
                    state_out["record_sha256"]=digest(state_out)
                    v=self.memory.store(state_out,label=label);reply["review_record_appended"]=True
                reply["review_version_id"]=v.id;reply["review_record_sha256"]=v.state["record_sha256"]
                try:
                    persisted=self.memory.persist_if_configured()
                    reply["durability_state"]="FILE_PERSISTED_NOT_RESTART_VERIFIED" if persisted else "PROCESS_LOCAL_NOT_DURABLE"
                except Exception:
                    reply.update(status="UNCONFIRMED",durability_state="PERSISTENCE_UNCONFIRMED")
                return reply
        except (ValueError,TypeError,KeyError,AttributeError,ImportError):
            return reject("BLOCKED","INVALID_OR_UNAVAILABLE_REVIEW")

    def observe(self,origin,event_id,corr,data):
        try:
            self._input(origin,event_id,corr,data)
            with self.lock:
                raw,records=self._load()
                from sara.ccro.training_permit import verify_manifested_action
                verify_manifested_action(self.memory,origin,data,records)
                instance=origin.lower()
                fid="SANDHI-FRUIT:"+digest([instance,data["cycle_id"]])
                incoming=digest({"origin":origin,"data":data})
                if fid in records:
                    v,old=records[fid]
                    if incoming!=old["observation_sha256"]:raise ValueError("FRUIT_IDENTITY_CONFLICT")
                    return self._receipt(v,old,False,raw)
                if len(records)>=128:raise ValueError("FRUIT_SCOPE_CAPACITY")
                graph=create_nested_graph(instance,"component",origin)
                prev=None;phases=[];added=[]
                for i,phase in enumerate(data["phases"]):
                    fact_id=f"SANDHI-OBS:{origin}:{data['cycle_id']}:{i}"
                    # Evidence is the authenticated owner's scoped declaration,
                    # not reconstructed raw payload or external verification.
                    fact=make_fact(fact_id,encode({"origin":origin,"operation":data["operation"],"operation_correlation_id":data["operation_correlation_id"],"phase":phase}),f"{origin}:{data['operation']}")
                    added.append(fact)
                    phases.append({"phase":phase["phase"],"evidence_fact_id":fact_id,"evidence_sha256":fact["sha256"],"outcome":"OBSERVED","previous_evidence_fact_id":prev})
                    prev=fact_id
                raw["facts"].extend(added)
                result=record_sandhi_fruit(graph,raw,instance_id=instance,cycle_id=data["cycle_id"],next_cycle_id=data["next_cycle_id"],prior_fruit_id=data["prior_fruit_id"],fruit_poles=data["fruit_poles"],phases=phases)
                if not result["appended"] or result["receipt"]["fruit_id"]!=fid:raise ValueError("FRUIT_RECORD_NOT_APPENDED")
                added.append(result["state"]["facts"][-1])
                s={"schema":"ccro.sandhi.memory/1","owner":origin,"fruit_id":fid,"observation_sha256":incoming,"event_id":event_id,"event_correlation_id":corr,
                   "facts":added,"receipt":result["receipt"],"snapshot_sha256":snapshot_digest(result["state"])}
                self._prepare_identity(s,result["state"])
                v=self.memory.store(s,label=PREFIX+fid)
                return self._receipt(v,s,True,result["state"])
        except (ValueError,TypeError,KeyError,AttributeError) as exc:
            return {"status":"REJECTED","domain_events":["SPANDA_PULSE"],"appended":False,"local_record_complete":False,"reason":str(exc)[:128],"external_execution_verified":False}
