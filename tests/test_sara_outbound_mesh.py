import json
import pytest
from sara.meta.sara_outbound_mesh import SaraOutboundMesh, MeshTaskError

def test_unconfigured_or_wrong_endpoint_fails_closed(monkeypatch):
    monkeypatch.delenv("SOUL_SARA_OUTBOUND_MESH", raising=False)
    with pytest.raises(MeshTaskError,match="SARA_TASK_DISABLED"):
        SaraOutboundMesh.from_environment()
    monkeypatch.setenv("SOUL_SARA_OUTBOUND_MESH","true")
    monkeypatch.setenv("SOUL_MESH_N01_URL","http://example.com")
    monkeypatch.setenv("SOUL_SARA_OUTBOUND_KEY","fixture-unique-xxxxxxxxxxxxxxxxxxx")
    with pytest.raises(MeshTaskError,match="SARA_TASK_MEDIATOR_INVALID"):
        SaraOutboundMesh.from_environment()

def test_signed_receipt_requires_identity_correlation_and_exact_request_digest():
    c=SaraOutboundMesh("http://127.0.0.1:19701","fixture-unique-xxxxxxxxxxxxxxxxxxx")
    request={"version":"1.0.0","origin":"SARA","target":"N03","capability":"audio.transform","task_id":"task","correlation_id":"corr","issued_at_ms":1,"payload":{}}
    raw=json.dumps(request).encode()
    receipt={"version":"1.0.0","origin":"SARA","mediator":"N01","target":"N03","wire_source":"N01","wire_target":"N03","capability":"audio.transform","task_id":"task","correlation_id":"corr","request_sha256":c.digest(raw),"state":"RECEIPT_VERIFIED","scope":"AUTHENTICATED_MEDIATED_MESH","durability":"PROCESS_LOCAL","response_id":"r","effect":"PCM_TRANSFORMATION_RETURNED","result":{"transformed":True}}
    b=json.dumps(receipt).encode()
    assert c.verify_receipt(request,raw,b,c.sign(b))["result"]["transformed"]
    for change in ({"origin":"JEV"},{"wire_target":"N07"},{"correlation_id":"wrong"},{"request_sha256":"wrong"},{"state":"UNCONFIRMED"}):
        b=json.dumps({**receipt,**change}).encode()
        with pytest.raises(MeshTaskError):
            c.verify_receipt(request,raw,b,c.sign(b))
    with pytest.raises(MeshTaskError):c.verify_receipt(request,raw,b,"0"*64)
