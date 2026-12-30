import time
from sara.infra.vagus_bus import VagusNerveBus
from sara.infra.logical_circulation_source import LogicalSource
from sara.ccro.logical_owner_observation import LogicalOwnerObservations

def test_native_owner_submits_only_real_control_effect_and_closes():
    bus=VagusNerveBus();sent=[]
    def make(origin):
        def dispatch(cap,p):
            sent.append((origin,cap,p));return {"state":"CONSUMED","evidence":{"sandhi":{"status":"SANDHI_COMMIT"}}}
        return LogicalSource(origin,bus,dispatch)
    obs=LogicalOwnerObservations(make)
    try:
        for owner in ("SARA","CCRO"):
            raw={"command":"calm","commandId":owner+"-cmd","processingRateFactor":.5}
            r={"state":"APPLIED","before":8,"after":4,"commandId":owner+"-cmd","ttl_seconds":10}
            obs.submit(owner,"N02",owner+"-corr",raw,r)
            obs.submit(owner,"N02",owner+"-corr",raw,r)
            obs.submit(owner,"N02",owner+"-repeat",raw,{**r,"state":"NO_EFFECT"})
        for _ in range(80):
            if len(sent)==2:break
            time.sleep(.025)
        assert len(sent)==2
        for owner,_,packet in sent:
            assert packet["target"]==("CCRO" if owner=="SARA" else "SARA")
            p=packet["data"]
            assert p["kind"]=="ccro.sandhi.observation@1.0.0"
            assert p["phases"][2]["evidence"]["measure"]=={"before":8,"after":4,"ttlSeconds":10}
            assert len({q["evidence"]["artifact_sha256"] for q in p["phases"]})==3
    finally:obs.close()
