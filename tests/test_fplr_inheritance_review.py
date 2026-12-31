"""Archive only: no native effect is replayed."""
import copy, hashlib, json
from dataclasses import asdict
import pytest
from test_sandhi_identity_review import load,pytestmark
from sara.ccro.sandhi_observation import SandhiObservationLedger
from sara.memory.regenerative_memory import RegenerativeMemory
from ccro_cycle.matrix_cycles import snapshot_digest

def setup(tmp_path):
    root,path,mem,ledger,original=load(tmp_path)
    raw,records=ledger._load()
    fid,(_,s)=next((f,z) for f,z in records.items() if z[1]['owner']=='N02')
    v1=s['identity_registration'];v2=ledger.review_registered_identity(fid,owner='N02',expected_registration_sha256=v1['registration_sha256'],evidence_dir=root,append=True)['review']
    proposal={'scope':'ARCHIVED_IDENTITY_REVIEW','pair_id':s['receipt']['phase_bindings'][0]['pair_id'],
              'rows':[{'kind':k,'definition':f'pending {k}','justification':'Individual pole evidence unavailable','inputs':[None,None]} for k in 'FPLR']}
    args={'owner':'N02','expected_registration_sha256':v1['registration_sha256'],'expected_review_sha256':v2['review_sha256'],'proposal':proposal,'evidence_dir':root}
    return root,path,mem,ledger,raw,fid,v1,v2,args

def test_archive_certificate_persistence_and_reload(tmp_path):
    root,path,mem,ledger,raw,fid,v1,v2,args=setup(tmp_path)
    before=mem.trail();old_file=path.read_bytes()
    preview=ledger.review_fplr_inheritance(fid,**args)
    assert not preview['appended'] and path.read_bytes()==old_file and mem.trail()==before
    out=ledger.review_fplr_inheritance(fid,append=True,**args)
    c=out['certificate']
    assert out['status']=='FILE_INHERITANCE_PERSISTED_NOT_RESTART_VERIFIED' and out['appended']
    assert c['state']=='LACUNA' and len(c['gaps'])==8 and not c['herdada'] and not c['canonical_promotion']
    assert mem.trail()[:-1]==before and ledger._load()[0]==raw
    assert ledger.identity_view(fid)==v1 and ledger.identity_review_view(fid,evidence_dir=root)==v2
    dup=ledger.review_fplr_inheritance(fid,append=True,**args)
    assert not dup['appended'] and dup['certificate']==c and len(mem.trail())==len(before)+1
    restored=RegenerativeMemory(str(path));assert restored.load_if_configured() and restored.verify_history_integrity()
    after=SandhiObservationLedger(restored)
    assert after._load()[0]==raw and after.identity_view(fid)==v1 and after.identity_review_view(fid,evidence_dir=root)==v2
    assert after.fplr_inheritance_view(fid,args['proposal']['pair_id'],evidence_dir=root)==c
    proof={'scope':'ARCHIVED_N02_ONLY_NO_EFFECT_REPLAY','raw_snapshot_sha256':snapshot_digest(raw),'facts':41,'fruits':10,
           'original_versions_unchanged':restored.trail()[:-1]==before,'memory_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
           'certificate_sha256':c['certificate_sha256'],'certificate':c,'v1':v1,'v2':v2}
    (tmp_path/'inheritance-proof.json').write_text(json.dumps(proof,indent=2))

def test_reject_wrong_scope_owner_predecessor_and_conflicting_duplicate(tmp_path):
    root,path,mem,ledger,raw,fid,v1,v2,args=setup(tmp_path);before=mem.trail()
    for changed in ({'owner':'N03'},{'expected_registration_sha256':'0'*64},{'expected_review_sha256':'0'*64}):
        with pytest.raises(ValueError):ledger.review_fplr_inheritance(fid,append=True,**{**args,**changed})
    p=copy.deepcopy(args['proposal']);p['scope']='ISOLATED_FIXTURE'
    with pytest.raises(ValueError):ledger.review_fplr_inheritance(fid,append=True,**{**args,'proposal':p})
    p=copy.deepcopy(args['proposal']);p['rows'][0]['inputs'][0]={'fact_id':'invented','sha256':'0'*64}
    with pytest.raises(ValueError):ledger.review_fplr_inheritance(fid,append=True,**{**args,'proposal':p})
    assert mem.trail()==before
    ledger.review_fplr_inheritance(fid,append=True,**args)
    p=copy.deepcopy(args['proposal']);p['rows'][0]['definition']='conflicting'
    with pytest.raises(ValueError):ledger.review_fplr_inheritance(fid,append=True,**{**args,'proposal':p})
    old=mem.trail()[-1];mem.store(old.state,label=old.label)
    with pytest.raises(ValueError):ledger.fplr_inheritance_view(fid,args['proposal']['pair_id'],evidence_dir=root)
    assert ledger._load()[0]==raw

def test_persistence_uncertainty_no_reappend(monkeypatch,tmp_path):
    root,path,mem,ledger,raw,fid,v1,v2,args=setup(tmp_path);old=path.read_bytes();calls=[]
    def fail():calls.append(1);raise OSError('fixture')
    monkeypatch.setattr(mem,'persist_if_configured',fail)
    first=ledger.review_fplr_inheritance(fid,append=True,**args)
    assert first['status']=='UNCONFIRMED_INHERITANCE_PERSISTENCE' and first['appended']
    dup=ledger.review_fplr_inheritance(fid,append=True,**args)
    assert not dup['appended'] and len(calls)==1 and path.read_bytes()==old
    assert ledger._load()[0]==raw

def test_capacity_and_missing_v2(monkeypatch,tmp_path):
    root,path,mem,ledger,raw,fid,v1,v2,args=setup(tmp_path)
    monkeypatch.setattr('sara.ccro.sandhi_observation.INHERITANCE_REVIEW_LIMIT',0,raising=False)
    n=len(mem.trail())
    with pytest.raises(ValueError):ledger.review_fplr_inheritance(fid,append=True,**args)
    assert len(mem.trail())==n and ledger._load()[0]==raw
    other=tmp_path/'other';other.mkdir()
    root,path,mem,ledger,_=load(other)
    with pytest.raises(ValueError):ledger.review_fplr_inheritance(fid,append=True,**args)

def test_pin_and_source_evidence_fail_closed(monkeypatch,tmp_path):
    root,path,mem,ledger,raw,fid,v1,v2,args=setup(tmp_path)
    before=mem.trail();old=path.read_bytes()
    from sara.ccro.domain_adapter import CCRODomainAdapter
    monkeypatch.setattr(CCRODomainAdapter,'_read_installed_origin',staticmethod(lambda:('16840cceced78c2b88f45ba78318302a9e7f1584',None,True)))
    with pytest.raises(ValueError,match='INHERITANCE_CCRO_PIN_INVALID'):
        ledger.review_fplr_inheritance(fid,append=True,**args)
    assert mem.trail()==before and path.read_bytes()==old and ledger._load()[0]==raw

def test_existing_certificate_tamper_rejected(tmp_path):
    root,path,mem,ledger,raw,fid,v1,v2,args=setup(tmp_path)
    ledger.review_fplr_inheritance(fid,append=True,**args)
    with mem._lock:
        original=mem._versions[-1]
        original.state['certificate']['herdada']=True
    with pytest.raises(ValueError):ledger.fplr_inheritance_view(fid,args['proposal']['pair_id'],evidence_dir=root)
    assert ledger._load()[0]==raw
