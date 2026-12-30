"""Bounded server-owned lineage reservation, before the existing native effect."""
from copy import deepcopy
import re
from ccro_cycle.matrix_cycles import snapshot_digest
from sara.ccro.guarded_rule_cases import digest,encode

PLAN_PREFIX="ccro:lineage-plan:"
COHORT_KIND="ccro.sandhi.cohort-declaration@1.0.0"
ROLES=("A","B","C","X")
REF=re.compile(r"^[A-Za-z0-9_.:@-]{1,128}$")

def sealed(value):return {**value,"record_sha256":digest(value)}
def verified(value):
    return isinstance(value,dict) and value.get("record_sha256")==digest({k:v for k,v in value.items() if k!="record_sha256"})

class GuardedLineage:
    """Exactly four predeclared slots; caller cannot supply lineage or PASS."""
    def __init__(self,ledger,plan):
        from sara.ccro.vagus_recovery import factor
        if not isinstance(plan,dict) or set(plan)!={"plan_id","origin","owner","slots"} or len(encode(plan))>4096:
            raise ValueError("GUARDED_LINEAGE_PLAN_SHAPE")
        if (not isinstance(plan["plan_id"],str) or not REF.fullmatch(plan["plan_id"]) or plan["owner"] not in ("SARA","CCRO")
                or not isinstance(plan["origin"],str) or not REF.fullmatch(plan["origin"]) or plan["origin"]==plan["owner"]):
            raise ValueError("GUARDED_LINEAGE_OWNER")
        slots=plan["slots"]
        if (not isinstance(slots,list) or len(slots)!=4 or
                any(not isinstance(s,dict) or set(s)!={"role","command_id","correlation_id","factor"}
                    or not all(isinstance(s[k],str) and REF.fullmatch(s[k]) for k in ("command_id","correlation_id"))
                    or not factor(s["factor"]) for s in slots)
                or tuple(s["role"] for s in slots)!=ROLES or len({s["command_id"] for s in slots})!=4
                or len({s["correlation_id"] for s in slots})!=4 or slots[1]["factor"]!=.5):
            raise ValueError("GUARDED_LINEAGE_SLOTS")
        self.ledger=ledger;self.plan=deepcopy(plan);self.plan_sha=digest(plan)

    def cycle(self,role):return digest(["GUARDED-LINEAGE/1",self.plan_sha,role])
    def fruit(self,role):return "SANDHI-FRUIT:"+digest([self.plan["owner"].lower(),self.cycle(role)])
    def label(self,role):return PLAN_PREFIX+self.plan_sha+":"+role

    def select(self,p):
        match_pair=p.get("origin")==self.plan["origin"] and p.get("target")==self.plan["owner"]
        overlap=[s for s in self.plan["slots"] if s["command_id"]==p.get("commandId") or s["correlation_id"]==p.get("causationId")]
        if not match_pair and not overlap:return None
        if (not match_pair or len(overlap)!=1 or overlap[0]["command_id"]!=p.get("commandId")
                or overlap[0]["correlation_id"]!=p.get("causationId")):
            raise ValueError("GUARDED_LINEAGE_IDENTITY")
        return deepcopy(overlap[0])

    def ensure_unreserved(self,slot):
        with self.ledger.lock:
            if not self.ledger.memory.verify_history_integrity():raise ValueError("GUARDED_LINEAGE_MEMORY_INTEGRITY")
            for v in self.ledger.memory.trail():
                if not v.label.startswith(PLAN_PREFIX):continue
                record=v.state
                if not verified(record) or record.get("schema")!="ccro.sandhi.lineage-reservation/1":
                    raise ValueError("GUARDED_LINEAGE_RESERVATION_INVALID")
                # A different plan digest cannot renew the same command/correlation.
                # Reservation never retried, including post-crash uncertain effect.
                if v.label==self.label(slot["role"]) or (
                        record.get("owner")==self.plan["owner"] and record.get("origin")==self.plan["origin"] and
                        (record.get("command_id")==slot["command_id"] or record.get("correlation_id")==slot["correlation_id"])):
                    raise ValueError("GUARDED_LINEAGE_ALREADY_RESERVED")

    def reserve(self,slot,pause,check):
        from sara.ccro.vagus_recovery import body
        role=slot["role"];index=ROLES.index(role);actual=body(check["request"])
        if (actual["origin"],actual["target"],actual["commandId"],actual["causationId"],actual["processingRateFactor"])!=(self.plan["origin"],self.plan["owner"],slot["command_id"],slot["correlation_id"],slot["factor"]):
            raise ValueError("GUARDED_LINEAGE_INTENT_MISMATCH")
        with self.ledger.lock:
            self.ensure_unreserved(slot)
            raw,records=self.ledger._load()
            if len(records)>=128 or len(self.ledger.memory.trail())>=384:raise ValueError("GUARDED_LINEAGE_CAPACITY")
            for earlier in ROLES[:index]:
                found=records.get(self.fruit(earlier))
                if found is None or found[1].get("lineage_reservation",{}).get("plan_sha256")!=self.plan_sha:
                    raise ValueError("GUARDED_LINEAGE_PREDECESSOR_UNCONFIRMED")
            # X executes after C in the fixture but is expressly an independent root.
            prior=self.fruit(ROLES[index-1]) if role in ("B","C") else None
            if prior is not None and records[prior][1]["receipt"]["next_cycle_id"]!=self.cycle(role):
                raise ValueError("GUARDED_LINEAGE_NEXT_MISMATCH")
            nxt=self.cycle(ROLES[index+1]) if role in ("A","B") else self.cycle(role+"-next")
            reservation=sealed({"schema":"ccro.sandhi.lineage-reservation/1","plan_id":self.plan["plan_id"],"plan_sha256":self.plan_sha,
                    "role":role,"owner":self.plan["owner"],"origin":self.plan["origin"],"command_id":slot["command_id"],
                    "correlation_id":slot["correlation_id"],"factor":slot["factor"],"cycle_id":self.cycle(role),
                    "next_cycle_id":nxt,"prior_fruit_id":prior,"pause_sha256":digest(pause),"check_sha256":digest(check),
                    "source_snapshot_sha256":snapshot_digest(raw)})
            self.ledger.memory.store(reservation,label=self.label(role))
            if not self.ledger.memory.persist_if_configured():raise ValueError("GUARDED_LINEAGE_RESERVATION_NOT_DURABLE")
            return reservation

def verify_reservation(memory,reservation,owner,pause,check):
    from sara.ccro.vagus_recovery import body
    if (not verified(reservation) or reservation.get("schema")!="ccro.sandhi.lineage-reservation/1"
            or reservation.get("role") not in ROLES or reservation["owner"]!=owner
            or reservation["pause_sha256"]!=digest(pause) or reservation["check_sha256"]!=digest(check)):
        raise ValueError("GUARDED_LINEAGE_RESERVATION_INVALID")
    p=body(check["request"])
    if (p["origin"],p["target"],p["commandId"],p["causationId"],p["processingRateFactor"])!=(reservation["origin"],owner,reservation["command_id"],reservation["correlation_id"],reservation["factor"]):
        raise ValueError("GUARDED_LINEAGE_RESERVATION_IDENTITY")
    label=PLAN_PREFIX+reservation["plan_sha256"]+":"+reservation["role"]
    found=[v for v in memory.trail() if v.label==label]
    if len(found)!=1 or found[0].state!=reservation or not memory.verify_integrity(found[0].id):
        raise ValueError("GUARDED_LINEAGE_RESERVATION_NOT_FOUND")
