"""Read-only native interpretation of previously confirmed guarded B."""
from copy import deepcopy
from ccro_cycle.matrix_cycles import make_fact,snapshot_digest,distill_four_layers
from ccro_cycle.sandhi_relations import project_fruit_network
from ccro_cycle.mirror_review import assess_mirror_review,SCHEMA,MCTR
from sara.ccro.guarded_rule_cases import digest,encode,derived_cases
from sara.ccro.vagus_recovery import validate_effect

MIRROR_KIND='ccro.sandhi.mirror-review.request@1.0.0'

def derive_review(graph,raw,base,record,case_ids):
    """Only actual measured evidence; no fictitious peer or normative option."""
    if (record.get('lineage_reservation',{}).get('role')!='B' or base.get('rule_ref')!='R3.1'
            or len(case_ids)!=2 or set(case_ids)!={f['id'] for f in derived_cases(record)['facts']}):
        raise ValueError('MIRROR_GUARDED_B_EVIDENCE_REQUIRED')
    proof=record['recovery_proof'];pause,check,effect=proof['pause'],proof['check'],proof['effect'];checks=validate_effect(pause,check,effect)
    projected=deepcopy(raw);fid=record['fruit_id'];source=record['receipt']['record_sha256'];ids=[]
    def fact(kind,value):
        item={'source_fruit_id':fid,'source_record_sha256':source,'source_case_fact_ids':list(case_ids),**value}
        f=make_fact('SANDHI-MIRROR:'+digest([fid,source,kind,item]),encode(item),'trusted-native-mirror-review');projected['facts'].append(f);ids.append(f['id']);return {'fact_id':f['id'],'sha256':f['sha256']}
    action_id='INVALID-FACTOR:'+digest([fid,pause]);scope='Previously recorded authenticated invalid factor for this fruit only'
    observed={'budget_before':pause['budget_before'],'budget_after':pause['budget_after'],'effects_before':pause['effects_before'],'effects_after':pause['effects_after'],'error':pause['error']}
    denial=fact('s4-deny',{'schema':'ccro.sandhi.s4-option@1.0.0','action_id':action_id,'scope':scope,'policy_ref':'R3.1','decision':'DENY','reason':'Native invalid factor rejection; budget and effect count unchanged, not an optimization conflict','measured':observed})
    s4={'action_id':action_id,'scope':scope,'options':[{'policy_ref':'R3.1','evidence':denial}],'checkpoint':deepcopy(projected['cursor'])}
    tri={}
    measurements={
        'FIDELITY':('same authenticated correction identity and bounded factor',{'check':checks['fidelity']}),
        'COHERENCE':('invalid operation leaves budget and effect count unchanged',observed),
        'RESPONSIBILITY':('authenticated and unexpired correction, bounded expected limit, exactly one local effect',{'check':checks['responsibility'],'expected_limit':check['expected_limit'],'observed_limit':effect['budget_after']['limit'],'effects_after':effect['effects_after']}),
    }
    for role,(criterion,measure) in measurements.items():
        tri[role]=fact('triune-'+role,{'schema':'ccro.sandhi.triune-validation@1.0.0','subject_fruit_id':fid,'role':role,'result':'PASS','criterion':criterion,'observation':encode(measure).decode(),'scope':'bounded retained native proof only'})
    stage_evidence={'Frutificação':{'fruit_id':fid,'receipt_sha256':source},'Validação':{'checks':checks,'effect_count':effect['effects_after']}}
    stages=[]
    for stage in MCTR:
        if stage not in stage_evidence:stages.append({'stage':stage,'status':'LACUNA','evidence':None,'reopen':'Require distinct owner-backed evidence for this newly named stage'});continue
        ref=fact('mctr-'+stage,{'schema':'ccro.sandhi.mctr-stage@1.0.0','subject_fruit_id':fid,'stage':stage,'status':'LOCAL_RECORDED_OBSERVATION','observation':encode(stage_evidence[stage]).decode()})
        stages.append({'stage':stage,'status':'LOCAL_RECORDED_OBSERVATION','evidence':ref,'reopen':None})
    distilled=distill_four_layers(projected['facts']);tri['reconstruction']={'scope':'EXACT_RETAINED_RAW_BYTES_ONLY','expected_raw_snapshot_sha256':distilled['raw_snapshot_sha256'],'expected_fact_count':len(projected['facts'])}
    partner=base['relacao_parceiro'];net=project_fruit_network(projected)
    con={'ancestrais':partner['ancestral'],'contemporaneos':partner['lateral'],'descendentes':partner['descendant'],'internos':{'pair_edges':base['dual_par']['reciprocal_edge_ids'],'nested_fruit_refs':[],'nested_gap':'No observed child-instance fruit for this pair'},'genealogia_versao':{'version':1,'subject_fruit_id':fid,'network_sha256':net['network_sha256'],'graph_sha256':digest(graph),'review_snapshot_sha256':snapshot_digest(projected),'previous_version_ref':None}}
    review={'schema':SCHEMA,'conexoes_rede':con,'criterio_desempate_S4':s4,'evidencia_validacao_triuna':tri,'mctr_trace':stages,'principle_law':{'principle_ref':'P3.1','law_ref':'L3.1','proportion_evidence':None}}
    return projected,review,ids

def evaluate(graph,raw,base,record,case_ids):
    old=snapshot_digest(raw);projected,review,ids=derive_review(graph,raw,base,record,case_ids);new=snapshot_digest(projected)
    result=assess_mirror_review(graph,projected,base,review)
    if (snapshot_digest(raw)!=old or snapshot_digest(projected)!=new or result.get('source_snapshot_sha256')!=new
            or result.get('status') not in ('BLOCKED','LACUNA') or result.get('state_evolution')!='CANDIDATA'
            or any(result.get(k) is not False for k in ('state_mutated','inherited','canonical_promotion','runtime_activation','external_execution_verified'))
            or result.get('mirror_review_sha256')!=digest({k:v for k,v in result.items() if k!='mirror_review_sha256'})):
        raise ValueError('MIRROR_REVIEW_CONTRACT_INVALID')
    return result,new,ids
