"""Read-only authenticated review of archived local B; no historical control replay."""
import base64,hashlib,json,os,shutil
from copy import deepcopy
from pathlib import Path
import pytest
from ccro_cycle.matrix_cycles import snapshot_digest
from ccro_cycle.sandhi_relations import project_fruit_network
from test_opposite_review_runtime import start,send,review_request,KIND
MIRROR='ccro.sandhi.mirror-review.request@1.0.0'

@pytest.mark.skipif(not os.getenv('SARA_MIRROR_ARCHIVED_B'),reason='explicit verified archived B fixture required; no historical effects recreated')
def test_archived_b_mirror_signed_read_only(monkeypatch,tmp_path):
    source=Path(os.environ['SARA_MIRROR_ARCHIVED_B']);shutil.copyfile(source,tmp_path/'memory.json')
    assert hashlib.sha256(source.read_bytes()).hexdigest()=='1193f4716616dc3dbfda2d32e598135a74ec25c5767f35c794dd792add1a0e35'
    monkeypatch.setenv('SOUL_SANDHI_MIRROR_REVIEW_ENABLED','true');monkeypatch.setenv('SOUL_SANDHI_RULE_CASES_ENABLED','true')
    s,t=start(monkeypatch,tmp_path)
    try:
        ledger=s.sandhi_observer;raw,recs=ledger._load();fid=next(k for k,(_,r) in recs.items() if r['lineage_reservation']['role']=='B');record=recs[fid][1]
        base=review_request('SARA',record);base['comprehension']['meaning']='Archive review of previously measured native B';base['epistemology'].update(state='REAL',claim_scope='bounded native observations only',mechanism_ref='sara-guarded-vagus-recovery/1')
        edges={v:[e['edge_id'] for e in project_fruit_network(raw)['edges'] if e['send']==fid and e['temporal_view']==v] for v in ('ANCESTOR','CONTEMPORARY','DESCENDANT')};base['relacao_parceiro'].update(ancestral=edges['ANCESTOR'],lateral=edges['CONTEMPORARY'],descendant=edges['DESCENDANT'],lacunas=[])
        for f in next(v.state['facts'] for v in ledger.memory.trail() if v.label=='ccro:rule-case:'+fid):
            d=json.loads(base64.b64decode(f['raw_b64']));base['fruto_dual'][d['role']]={'mechanism_id':d['mechanism_id'],'criterion_id':d['criterion_id'],'case_fact_id':f['id'],'case_sha256':f['sha256'],'result':'PASS'}
        payload={'kind':MIRROR,'request':base}
        _,before,_,_=send(s,'SARA','CCRO','archived-v1-before',{'kind':KIND,'request':base});assert before['opposite_review']['status']=='LOCAL_RECORD_LINKAGE_VERIFIED'
        _,out,_,_=send(s,'SARA','CCRO','archived-mirror',payload);v=out['mirror_review'];assert v['status']=='BLOCKED';r=v['review'];assert r['schema']=='ccro.sandhi.opposite-gate@1.1.0' and len(r['view_10'])==10
        assert r['s4']['status']=='PAUSED_CONFLICT_OR_REVIEW' and len(r['s4']['options'])==1 and r['s4']['options'][0]['decision']=='DENY';assert 'S4_NORMATIVE_COVERAGE' in r['gaps'] and 'INTERNAL_CHILD_FRUIT_LACUNA' in r['gaps'];assert not r['runtime_activation'] and not r['inherited'];assert v['canonical_source_snapshot_sha256']==snapshot_digest(raw) and not v['review_record_appended']
        assert send(s,'SARA','CCRO','archived-bad-mac',payload,bad=True)[0]==403
        _,foreign,_,_=send(s,'N02','CCRO','archived-foreign',payload);assert foreign['mirror_review']['status']=='BLOCKED'
        _,fabricated,_,_=send(s,'SARA','CCRO','archived-fabricated',{**payload,'review':{'result':'PASS'}});assert fabricated['mirror_review']['status']=='BLOCKED'
        _,again,_,_=send(s,'SARA','CCRO','archived-mirror-second',payload);assert again['mirror_review']['review_id']==v['review_id'] and not again['mirror_review']['review_record_appended']
        _,after,_,_=send(s,'SARA','CCRO','archived-v1-after',{'kind':KIND,'request':base});assert after['opposite_review']['review']==before['opposite_review']['review']
        assert ledger._load()[0]==raw and not s.sara_system.components['trace'].query({'kind':'soul.vagus.regulated'})
        assert hashlib.sha256(source.read_bytes()).hexdigest()=='1193f4716616dc3dbfda2d32e598135a74ec25c5767f35c794dd792add1a0e35'
        s.origin_circulation.mirror_review_enabled=False
        _,off,_,_=send(s,'SARA','CCRO','archived-mirror-disabled',payload);assert off['mirror_review']['status']=='NOT_ENABLED_OR_WRONG_OWNER'
        (tmp_path/'mirror-proof.json').write_text(json.dumps({'scope':'READ_ONLY_ARCHIVED_B_NATIVE_HTTP_REVIEW_NO_HISTORICAL_EFFECT_REPLAY','raw_snapshot':snapshot_digest(raw),'mirror':v,'base_v1':before['opposite_review'],'native_control_effects':0,'trace_integrity':s.sara_system.components['trace'].verify(),'provenance_integrity':s.sara_system.components['provenance'].verify_integrity()},indent=2))
    finally:s.shutdown();s.server_close();t.join(timeout=5)


def test_mirror_missing_case_and_off_no_control_effect(monkeypatch,tmp_path):
    from test_sandhi_observation_ledger import observation
    monkeypatch.setenv('SOUL_SANDHI_MIRROR_REVIEW_ENABLED','true')
    monkeypatch.setenv('SOUL_SANDHI_RULE_CASES_ENABLED','true')
    s,t=start(monkeypatch,tmp_path)
    try:
        # Structural owner fixture only; never presented as native operation.
        _,out,_,_=send(s,'SARA','CCRO','fixture-observation',observation('mirror-gap','mirror-next'))
        ledger=s.sandhi_observer;raw,recs=ledger._load();record=recs[out['sandhi']['fruit_id']][1]
        payload={'kind':MIRROR,'request':review_request('SARA',record)}
        _,res,_,_=send(s,'SARA','CCRO','missing-case',payload)
        assert res['mirror_review']['status']=='LACUNA' and res['mirror_review']['reason']=='MIRROR_NATIVE_CASE_EVIDENCE_REQUIRED'
        s.origin_circulation.mirror_review_enabled=False
        _,res,_,_=send(s,'SARA','CCRO','disabled',payload)
        assert res['mirror_review']['status']=='NOT_ENABLED_OR_WRONG_OWNER'
        assert ledger._load()[0]==raw and not s.sara_system.components['trace'].query({'kind':'soul.vagus.regulated'})
    finally:s.shutdown();s.server_close();t.join(timeout=5)
