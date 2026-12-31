"""Actual frozen published-head proof, retrospective review only."""
import os,json,hashlib,copy,zipfile
from pathlib import Path
import pytest
from sara.memory.regenerative_memory import RegenerativeMemory
from sara.ccro.sandhi_observation import SandhiObservationLedger
from ccro_cycle.matrix_cycles import snapshot_digest
pytestmark=pytest.mark.skipif(not os.getenv("LOGICAL_IDENTITY_REVIEW_BUNDLE"),reason="Exact frozen logical archive required; no native replay")
def load(tmp):
    root=Path(os.environ["LOGICAL_IDENTITY_REVIEW_BUNDLE"])
    archive=root/"logical-two-run.zip"
    with zipfile.ZipFile(archive) as z:original=z.read("run-569157a5133d/memory.json")
    assert hashlib.sha256(original).hexdigest()=="25bfbd1e63490d2bc8afaca149ecbd52f843f7529c7a59bcfbd64d67dff41e5d"
    path=tmp/"memory.json";path.write_bytes(original)
    m=RegenerativeMemory(str(path));assert m.load_if_configured() and m.verify_history_integrity()
    return root,path,m,SandhiObservationLedger(m),original
def test_exact_two_new_v2_sidecars_and_reopen(tmp_path):
    root,path,m,ledger,original=load(tmp_path);raw,records=ledger._load()
    assert len(raw["facts"])==9 and len(records)==2 and len(m.trail())==2
    originals=m.trail();reviews=[]
    for fid,(_,s) in records.items():
        v1=s["identity_registration"]["registration_sha256"];before=path.read_bytes()
        preview=ledger.review_registered_identity(fid,owner=s["owner"],expected_registration_sha256=v1,evidence_dir=root)
        assert preview["status"]=="LOCAL_REVIEW_PREVIEW" and not preview["appended"] and path.read_bytes()==before
        out=ledger.review_registered_identity(fid,owner=s["owner"],expected_registration_sha256=v1,evidence_dir=root,append=True)
        assert out["status"]=="FILE_REVIEW_PERSISTED_NOT_RESTART_VERIFIED" and out["appended"]
        r=out["review"];reviews.append(r)
        assert r["evidence_scale"]["E2"]["state"]=="REAL_LOCAL_RECORD"
        assert r["evidence_scale"]["E2"]["runtime_host"]=="divibisoul/SARA" and not r["evidence_scale"]["E2"]["standalone_ccro_runtime"]
        assert r["previous_registration_sha256"]==v1 and not r["herdada"] and all(r["evidence_scale"][x]["state"]=="LACUNA" for x in ("E3","E4","E5"))
        b=path.read_bytes();again=ledger.review_registered_identity(fid,owner=s["owner"],expected_registration_sha256=v1,evidence_dir=root,append=True)
        assert not again["appended"] and again["review"]==r and path.read_bytes()==b
    assert len(m.trail())==4 and m.trail()[:2]==originals and ledger._load()[0]==raw
    restored=RegenerativeMemory(str(path));assert restored.load_if_configured() and restored.verify_history_integrity()
    after=SandhiObservationLedger(restored)
    assert after._load()[0]==raw and len(after._load()[1])==2
    for r in reviews:assert after.identity_review_view(r["identity_id"],evidence_dir=root)==r
    proof={"scope":"FROZEN_TWO_LOGICAL_OWNER_REVIEW_SIDE_CARS_NO_EFFECT_REPLAY","old_file_sha256":hashlib.sha256(original).hexdigest(),
           "new_file_sha256":hashlib.sha256(path.read_bytes()).hexdigest(),"snapshot_sha256":snapshot_digest(raw),"raw_facts":9,"raw_fruits":2,"sidecars":2,"E2":2,
           "old_versions_unchanged":True,"history_verified":True,"reviews":reviews}
    (tmp_path/"logical-review-proof.json").write_text(json.dumps(proof,indent=2))

def test_bad_identity_or_missing_evidence_no_write(tmp_path):
    root,path,m,ledger,original=load(tmp_path)
    fid,(_,s)=next(iter(ledger._load()[1].items()));v1=s["identity_registration"]["registration_sha256"]
    with pytest.raises(ValueError):ledger.review_registered_identity(fid,owner="N02",expected_registration_sha256=v1,evidence_dir=root,append=True)
    with pytest.raises(ValueError):ledger.review_registered_identity(fid,owner=s["owner"],expected_registration_sha256="0"*64,evidence_dir=root,append=True)
    with pytest.raises(ValueError):ledger.review_registered_identity(fid,owner=s["owner"],expected_registration_sha256=v1,append=True)
    with pytest.raises(ValueError):ledger.review_registered_identity(fid,owner=s["owner"],expected_registration_sha256=v1,evidence_dir=tmp_path,append=True)
    assert len(m.trail())==2 and path.read_bytes()==original
