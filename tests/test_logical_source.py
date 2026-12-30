from sara.infra.logical_circulation_source import LogicalSource
from sara.infra.vagus_bus import VagusNerveBus
def test_origin_on_existing_bus_and_distinct_control():
    calls=[]
    def dispatch(cap,p):calls.append((cap,p));return {"state":"FIXTURE_ONLY"}
    s=LogicalSource("SARA",VagusNerveBus(),dispatch)
    try:
        e=s.publish("N02",{"x":1});assert e["sourceSubscriberInvocations"]==1
        assert s.regulate("N01",.5)["state"]=="FIXTURE_ONLY"
        assert [x[0] for x in calls]==["soul.event.deliver@1.0.0","soul.vagus.regulate@1.0.0"]
        assert all(x[1]["origin"]=="SARA" for x in calls)
    finally:s.close()
