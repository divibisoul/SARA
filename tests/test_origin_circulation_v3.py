import base64,hashlib,hmac,json,pytest
from sara.infra.vagus_bus import VagusNerveBus
from sara.monitoring.decision_trace import DecisionTrace
from sara.infra.n01_circulation import N01CirculationReceiver,OriginCirculationV3,CirculationError
def test_v3_origin_and_dual_target():
    class CCRO:
        def validate(self,*,correlation_id):return {"valid":True,"state_mutated":False}
    bus=VagusNerveBus();trace=DecisionTrace();key="n02-sara-test-xxxxxxxxxxxxxxxxxxxxxxxx";other="n02-ccro-test-xxxxxxxxxxxxxxxxxxxxxxxx"
    legacy=N01CirculationReceiver(bus,trace,CCRO())
    r=OriginCirculationV3(bus,trace,CCRO(),{("N02","SARA"):key,("N02","CCRO"):other})
    def call(target,cap,i,bad=False):
        corr=f"corr-{target}-{i}";p={"origin":"N02","target":target}
        p.update({"eventId":corr,"correlationId":corr,"type":"soul.observation","data":{"value":i}} if cap=="soul.event.deliver@1.0.0" else {"commandId":corr,"causationId":corr,"command":"calm","processingRateFactor":.5,"priority":.85})
        raw=json.dumps(p,separators=(",",":")).encode();b=base64.b64encode(raw).decode();k=key if target=="SARA" else other
        def mac(part,body):return hmac.new(k.encode(),f"soul.circulation/3{part}\nN02\n{target}\n{cap}\n{corr}\n{body}".encode(),hashlib.sha256).hexdigest()
        out=r.receive({"source":"N02","gateway":"N01","capability":cap,"correlation_id":corr,"payload":{"origin":"N02","target":target,"body_b64":b,"originProof":"0"*64 if bad else mac("",b)}},corr)
        assert out["consumerProof"]==mac("/receipt",out["receipt_b64"])
        receipt=json.loads(base64.b64decode(out["receipt_b64"]))
        assert receipt["origin"]=="N02" and receipt["bodySha256"]==hashlib.sha256(raw).hexdigest()
        return receipt
    event="soul.event.deliver@1.0.0";control="soul.vagus.regulate@1.0.0"
    for target in ["SARA","CCRO"]:
        with pytest.raises(CirculationError,match="CIRCULATION_AUTH_REQUIRED"):call(target,event,0,True)
        assert call(target,event,1)["consumer"]==target
        assert call(target,control,2)["after"]==4
        for i in range(3,7):assert call(target,event,i)["state"]=="CONSUMED"
        with pytest.raises(CirculationError,match="CIRCULATION_RATE_LIMIT"):call(target,event,7)
        assert call(target,control,8)["state"]=="NO_EFFECT"
        with pytest.raises(CirculationError,match="CIRCULATION_RATE_LIMIT"):call(target,event,9)
    assert trace.verify()
    assert legacy.receive({"source":"N01","target":"SARA","type":"soul.event.observation@1.0.0","message_id":"legacy","correlation_id":"legacy","priority":50,"ttl":30000,"vagus_version":"1.0","payload":{"x":1}})["event_receipt"]["state"]=="CONSUMED"
