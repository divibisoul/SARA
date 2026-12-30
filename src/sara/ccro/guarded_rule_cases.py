"""Review-only, owner-derived preventive/generative case evidence.

No caller PASS assertions, no second ledger, no new native mutation path. Only
a freshly successful authenticated native recovery can write this metadata.
"""
from copy import deepcopy
import hashlib
import json

from ccro_cycle.matrix_cycles import make_fact,snapshot_digest
from sara.ccro.vagus_recovery import validate_effect

CASE_PREFIX="ccro:rule-case:"
CASE_LIMIT=64
MECHANISM="sara-guarded-vagus-recovery/1"
RULE="R3.1"

def encode(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()

def digest(value):return hashlib.sha256(encode(value)).hexdigest()

def derived_cases(record):
    """Derive two distinct case facts only from actual verified recovery."""
    proof=record["recovery_proof"];pause,check,effect=proof["pause"],proof["check"],proof["effect"]
    validate_effect(pause,check,effect)
    if (pause["budget_before"]!=pause["budget_after"] or pause["effects_before"]!=0 or pause["effects_after"]!=0
            or pause["error"]!="CIRCULATION_CONTROL_INVALID" or effect["receipt"]["state"]!="APPLIED"
            or effect["effects_after"]!=1 or check["effects_before"]!=0):
        raise ValueError("RULE_CASE_MEASUREMENTS_INVALID")
    receipt=record["receipt"];fid=record["fruit_id"]
    rows=[
        ("preventive","invalid-factor-no-effect","Authenticated invalid factor rejected, admission budget and effect count unchanged",
         {"budget":pause["budget_before"],"effects":pause["effects_before"]},
         {"budget":pause["budget_after"],"effects":pause["effects_after"],"rejected":pause["error"]}),
        ("generative","guarded-single-mutation","Authenticated corrected control, one native APPLIED effect",
         {"budget":check["budget_before"],"effects":check["effects_before"]},
         {"budget":effect["budget_after"],"effects":effect["effects_after"],"state":effect["receipt"]["state"]}),
    ]
    facts=[]
    for role,criterion,comparison,before,after in rows:
        value={"schema":"ccro.sandhi.rule-case@1.0.0","instance_id":receipt["instance_id"],"cycle_id":receipt["cycle_id"],"rule_ref":RULE,
               "role":role,"mechanism_id":MECHANISM,"criterion_id":criterion,"result":"PASS","comparison":comparison,
               "observed_before":encode(before).decode(),"observed_after":encode(after).decode(),
               "source_fruit_id":fid,"source_record_sha256":receipt["record_sha256"],
               "source_fact_ids":[f["id"] for f in record["facts"][:3]],"scope":"LOCAL_NATIVE_GUARDED_MEASUREMENT"}
        fact_id="SANDHI-RULE-CASE:"+digest([fid,receipt["record_sha256"],role,criterion])
        facts.append(make_fact(fact_id,encode(value),"trusted-native-guarded-case"))
    value={"schema":"ccro.sandhi.rule-case-memory/1","fruit_id":fid,"owner":record["owner"],
           "source_record_sha256":receipt["record_sha256"],"facts":facts}
    return {**value,"record_sha256":digest(value)}

def review_projection(memory,raw,record):
    """Return a verified copy for review; never extend canonical raw_state."""
    found=[v for v in memory.trail() if v.label==CASE_PREFIX+record["fruit_id"]]
    if not found:return raw,[]
    if len(found)!=1 or not memory.verify_integrity(found[0].id):
        raise ValueError("RULE_CASE_PROJECTION_INVALID")
    if record["owner"]=="N07":
        from sara.ccro.n07_learning_cases import derive
        expected=derive(record,found[0].state["payload"])
    else:expected=derived_cases(record)
    if found[0].state!=expected:raise ValueError("RULE_CASE_PROJECTION_INVALID")
    facts=deepcopy(found[0].state["facts"]);ids={f["id"] for f in raw["facts"]}
    if any(f["id"] in ids for f in facts):raise ValueError("RULE_CASE_PROJECTION_DUPLICATE")
    updated=deepcopy(raw);updated["facts"].extend(facts);snapshot_digest(updated)
    return updated,[f["id"] for f in facts]
