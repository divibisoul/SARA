"""Opt-in owner-origin lab proof; no provider or production claims."""
import json,os,uuid,pathlib
from sara.bootstrap import build_default_system
from sara.infra.logical_circulation_source import LogicalSource,LogicalGatewayClient
origin=os.environ.get("SARA_LOGICAL_PROOF_ORIGIN","SARA")
assert origin in ("SARA","CCRO") and os.getenv("SOUL_ORIGIN_CIRCULATION_V3_ENABLED")=="true"
system=build_default_system(fail_closed=True)
assert system.ready
if origin=="CCRO":assert system.components["ccro_domain"].validate(correlation_id=uuid.uuid4().hex)["valid"] is True
client=LogicalGatewayClient(origin,os.environ["SOUL_MESH_N01_URL"],os.environ[f"SOUL_LOGICAL_{origin}_GATEWAY_KEY"])
source=LogicalSource(origin,system.components["vagus_bus"],client.dispatch)
targets=[n for n in ["N01","N02","N03","N04","N05","N06","N07","SARA","CCRO","JEV"] if n!=origin]
if os.getenv("SARA_LOGICAL_PROOF_TARGETS"):targets=os.environ["SARA_LOGICAL_PROOF_TARGETS"].split(",")
rows=[];output=pathlib.Path(os.environ["SARA_LOGICAL_PROOF_OUTPUT"])
def save(target,mechanism,r):
    rows.append({"origin":origin,"target":target,"mechanism":mechanism,**r})
    output.write_text(json.dumps(rows,ensure_ascii=False,indent=2))
    print(target,mechanism,r["state"],flush=True)
pair={"request":{"state":{"fixture":origin+" local contract"},"model":"fixture","questions":{"route":{"type":"choice","instructions":"route","criteria":{"one":"first","two":None}}}},"response":{"model":"fixture","answers":{"route":{"type":"choice","choice":"one","probabilities":{"one":.9,"two":.1}}}}}
try:
    for target in targets:
        corr=uuid.uuid4().hex;p=client.mesh(target,corr,pair if target=="JEV" else {})
        if target=="JEV":
            j=json.loads(p["metadata"]["jev_evidence_json"]);assert j["valid"] is True and j["provider_executed"] is False
        elif target=="SARA":assert p["operation"]=="audit" and p["correlation_id"]==corr
        elif target=="CCRO":assert p["result"]["valid"] is True and p["correlation_id"]==corr
        else:assert p["ok"] is True and (p.get("nucleus")==target or target=="N03" and p.get("handler")=="N03.mesh.ping")
        save(target,"MESH",{"state":"AUTHENTICATED_TRANSPORT_RECEIVED" if target.startswith("N0") else "BOUNDED_NATIVE_OPERATION_VERIFIED","correlationId":corr,"evidence":p})
        e=source.publish(target,{"origin":origin,"fixture":True,"value":17});assert e["state"]=="CONSUMED",e;save(target,"EVENT_BUS",e)
        c=source.regulate(target,.5);assert c["state"]=="APPLIED" and c["evidence"]["before"]==8,c
        admitted=[]
        for i in range(4):
            r=source.publish(target,{"index":i});assert r["state"]=="CONSUMED",r;admitted.append(r["eventId"])
        refused=source.publish(target,{"index":4});assert refused["state"]=="FAILED" and "SOUL_MESH_REMOTE_ERROR" in refused["detail"],refused
        repeat=source.regulate(target,.5);assert repeat["state"]=="NO_EFFECT",repeat
        again=source.publish(target,{"index":5});assert again["state"]=="FAILED" and "SOUL_MESH_REMOTE_ERROR" in again["detail"],again
        save(target,"VAGUS",{**c,"admitted":admitted,"refused":refused,"repeat":repeat,"again":again})
finally:source.close()
