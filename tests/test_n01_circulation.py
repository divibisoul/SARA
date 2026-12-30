import pytest
from sara.infra.vagus_bus import VagusNerveBus
from sara.monitoring.decision_trace import DecisionTrace
from sara.infra.n01_circulation import N01CirculationReceiver, CirculationError

def test_real_bus_subscriber_and_control_changes_admission():
    bus=VagusNerveBus()
    trace=DecisionTrace()
    class CCRO:
        def validate(self,*,correlation_id):
            return {"valid":True,"state_mutated":False}
    now=[100.0]
    r=N01CirculationReceiver(bus,trace,CCRO(),clock=lambda:now[0])
    def body(target,typ,m,p):
        return {"source":"N01","target":target,"type":typ,"message_id":m,"correlation_id":"corr-"+m,"priority":85,"ttl":30000,"vagus_version":"1.0","payload":p}
    e=r.receive(body("SARA","soul.event.observation@1.0.0","event1",{"value":17}))
    assert e["event_receipt"]["consumer"]=="SARA" and trace.verify()
    cr=r.receive(body("CCRODomainAdapter","soul.event.observation@1.0.0","event2",{"value":17}))
    assert cr["event_receipt"]["consumer"]=="CCRO" and cr["event_receipt"]["ccro_validation"] is True
    receipt=r.receive(body("SARA","soul.vagus.calm@1.0.0","command1",{"command":"calm","commandId":"command1","processingRateFactor":.5}))
    assert receipt["control_receipt"]["before"]==8 and receipt["control_receipt"]["after"]==4
    for i in range(4):r.receive(body("SARA","soul.event.observation@1.0.0","regulated"+str(i),{"value":i}))
    with pytest.raises(CirculationError,match="CIRCULATION_RATE_LIMIT"):r.receive(body("SARA","soul.event.observation@1.0.0","regulated4",{"value":4}))
    repeated=r.receive(body("SARA","soul.vagus.calm@1.0.0","command2",{"command":"calm","commandId":"command2","processingRateFactor":.5}))
    assert repeated["control_receipt"]["state"]=="NO_EFFECT"
    with pytest.raises(CirculationError,match="CIRCULATION_RATE_LIMIT"):r.receive(body("SARA","soul.event.observation@1.0.0","after-repeat",{"value":4}))
    with pytest.raises(CirculationError,match="CIRCULATION_DUPLICATE"):r.receive(body("SARA","soul.event.observation@1.0.0","regulated0",{"value":0}))
    # Other local publishers cannot change the command gate by claiming an N01 event.
    bus.publish_sync("N01","SARA","soul.vagus.calm@1.0.0",{"command":"calm","commandId":"local-forgery","processingRateFactor":1},message_id="local-forgery",correlation_id="local-forgery")
    with pytest.raises(CirculationError,match="CIRCULATION_RATE_LIMIT"):r.receive(body("SARA","soul.event.observation@1.0.0","after-local-forgery",{"value":4}))
    now[0]+=11
    for i in range(8):r.receive(body('SARA','soul.event.observation@1.0.0','expired'+str(i),{'value':i}))
    with pytest.raises(CirculationError,match='CIRCULATION_RATE_LIMIT'):r.receive(body('SARA','soul.event.observation@1.0.0','expired8',{'value':8}))
    assert trace.verify()
