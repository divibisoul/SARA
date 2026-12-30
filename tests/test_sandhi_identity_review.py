import os,json,hashlib,copy,zipfile
from pathlib import Path
import pytest
from sara.memory.regenerative_memory import RegenerativeMemory
from sara.ccro.sandhi_observation import SandhiObservationLedger
from ccro_cycle.matrix_cycles import snapshot_digest
ARCHIVED="sandhi-identity-ten/run-stage10-20261230-194059-2e964336/memory.json"
PREFIX="ccro:identity-review:"
pytestmark=pytest.mark.skipif(not os.getenv("IDENTITY_REVIEW_BUNDLE"),reason="Pinned archive and evidence bundle required; no effects recreated")

def load(tmp):
    root=Path(os.environ["IDENTITY_REVIEW_BUNDLE"])
    with zipfile.ZipFile(root/"ten-run.zip") as z:original=z.read(ARCHIVED)
    assert hashlib.sha256(original).hexdigest()=="1fc7afaf230dc0e5e837508217b5297dcf41677d98873fd4a2c708bb66f05d8d"
    path=tmp/"memory.json";path.write_bytes(original)
    mem=RegenerativeMemory(str(path));assert mem.load_if_configured() and mem.verify_history_integrity()
    return root,path,mem,SandhiObservationLedger(mem),original

def test_archive_review_ten_sidecars_no_effect_and_reload(tmp_path):
    root,path,mem,ledger,original=load(tmp_path)
    raw,recs=ledger._load();assert len(raw["facts"])==41 and len(recs)==10 and len(mem.trail())==10
    old_versions=mem.trail();bound=[];e2=0
    for fid,(_,s) in recs.items():
        v1=s["identity_registration"]["registration_sha256"]
        before_preview=path.read_bytes();before_count=len(mem.trail())
        out=ledger.review_registered_identity(fid,owner=s["owner"],expected_registration_sha256=v1,evidence_dir=root)
        assert out["status"]=="LOCAL_REVIEW_PREVIEW" and not out["appended"] and len(mem.trail())==before_count
        assert path.read_bytes()==before_preview
        out=ledger.review_registered_identity(fid,owner=s["owner"],expected_registration_sha256=v1,evidence_dir=root,append=True)
        assert out["status"]=="FILE_REVIEW_PERSISTED_NOT_RESTART_VERIFIED" and out["appended"]
        review=out["review"];bound.append(review)
        assert review["identity_id"]==fid and review["previous_registration_sha256"]==v1
        if review["evidence_scale"]["E2"]["state"]=="REAL_LOCAL_RECORD":e2+=1
        dup=ledger.review_registered_identity(fid,owner=s["owner"],expected_registration_sha256=v1,evidence_dir=root,append=True)
        assert not dup["appended"] and dup["review"]==review
    assert e2==8 and len(mem.trail())==20 and mem.trail()[:10]==old_versions
    assert ledger._load()[0]==raw and len(ledger._load()[1])==10
    restored=RegenerativeMemory(str(path));assert restored.load_if_configured() and restored.verify_history_integrity()
    after=SandhiObservationLedger(restored);assert after._load()[0]==raw
    for review in bound:assert after.identity_review_view(review["identity_id"],evidence_dir=root)==review
    proof={"scope":"TEN_EXISTING_ARCHIVED_IDENTITIES_READ_ONLY_REVIEW_NO_EFFECT_REEXECUTION","original_file_sha256":hashlib.sha256(original).hexdigest(),"new_file_sha256":hashlib.sha256(path.read_bytes()).hexdigest(),"canonical_snapshot_sha256":snapshot_digest(raw),"original_facts":41,"original_fruits":10,"v2_sidecars":10,"E2":8,"E2_lacuna":2,"reviews":bound,"history_verified":True,"old_versions_unchanged":True}
    (tmp_path/"identity-review-proof.json").write_text(json.dumps(proof,indent=2))

def test_wrong_owner_stale_hash_missing_evidence_and_conflicting_sidecar(tmp_path):
    root,path,mem,ledger,original=load(tmp_path);raw,recs=ledger._load();fid,(_,s)=next(iter(recs.items()))
    v1=s["identity_registration"]["registration_sha256"]
    with pytest.raises(ValueError):ledger.review_registered_identity(fid,owner="WRONG",expected_registration_sha256=v1,evidence_dir=root,append=True)
    with pytest.raises(ValueError):ledger.review_registered_identity(fid,owner=s["owner"],expected_registration_sha256="0"*64,evidence_dir=root,append=True)
    with pytest.raises(ValueError):ledger.review_registered_identity(fid,owner=s["owner"],expected_registration_sha256=v1,append=True)
    assert len(mem.trail())==10 and path.read_bytes()==original
    ledger.review_registered_identity(fid,owner=s["owner"],expected_registration_sha256=v1,evidence_dir=root,append=True)
    old=mem.trail()[-1];bad=copy.deepcopy(old.state);bad["review"]["herdada"]=True
    mem.store(bad,label=old.label)
    with pytest.raises(ValueError):ledger.identity_review_view(fid,evidence_dir=root)
    assert ledger._load()[0]==raw

def test_persistence_uncertainty_preserves_one_sidecar_no_retry(monkeypatch,tmp_path):
    root,path,mem,ledger,original=load(tmp_path);raw,recs=ledger._load();fid,(_,s)=next(iter(recs.items()))
    v1=s["identity_registration"]["registration_sha256"];calls=[]
    def fail():calls.append(1);raise OSError("fixture persistence unavailable")
    monkeypatch.setattr(mem,"persist_if_configured",fail)
    first=ledger.review_registered_identity(fid,owner=s["owner"],expected_registration_sha256=v1,evidence_dir=root,append=True)
    assert first["status"]=="UNCONFIRMED_REVIEW_PERSISTENCE" and first["appended"]
    dup=ledger.review_registered_identity(fid,owner=s["owner"],expected_registration_sha256=v1,evidence_dir=root,append=True)
    assert not dup["appended"] and len(calls)==1 and len(mem.trail())==11
    assert ledger._load()[0]==raw and path.read_bytes()==original
