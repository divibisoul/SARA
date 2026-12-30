import json
from sara.bootstrap import build_default_system
from sara.meta import octacore_mesh_fusion as module

class Response:
    status=200
    def __init__(self,data): self.data=data
    def __enter__(self): return self
    def __exit__(self,*_): return False
    def read(self,*_): return json.dumps(self.data).encode()

def fixture(monkeypatch,operations,configured=True):
    monkeypatch.setenv("SOUL_MESH_N01_URL","http://127.0.0.1:1")
    health={"protocol":"soul-mesh/1","contractVersion":"1.1.0","nucleus":"N01",
            "peers":[{"id":n} for n in module.SOUL_NUCLEI if n!="N01"]}
    fusion={"federatedProviders":{"SARA":{"owner":"SARA","transport":"HTTP","configured":configured,"operations":operations}}}
    monkeypatch.setattr(module,"urlopen",lambda req,**kw: Response(health if req.full_url.endswith("/mesh/health") else fusion))
    return build_default_system(fail_closed=True).components["octacore_fusion"].probe_mesh()

required=["sara.health","sara.cycle","sara.audit","sara.regenerate","sara.trace"]

def test_configured_is_not_verified_if_operation_contract_is_missing(monkeypatch):
    probe=fixture(monkeypatch,["sara.health"])
    assert probe.status=="BLOCKED"
    assert not probe.sara_federation_ok
    assert probe.sara_federation_configured

def test_current_structured_operations_are_supported_without_claiming_semantic_execution(monkeypatch):
    probe=fixture(monkeypatch,[{"id":x,"owner":"SARA","method":"GET"} for x in required])
    assert probe.status=="VERIFIED"
    assert probe.sara_federation_ok
    assert probe.as_dict()["verification_scope"]=="MEDIATOR_METADATA_CONTRACT_ONLY"
    assert probe.as_dict()["semantic_execution_verified"] is False

def test_operation_owned_by_other_provider_is_not_accepted(monkeypatch):
    ops=[{"id":x,"owner":"SARA"} for x in required]
    ops[-1]["owner"]="N07"
    probe=fixture(monkeypatch,ops)
    assert probe.status=="BLOCKED"
    assert not probe.sara_federation_ok
