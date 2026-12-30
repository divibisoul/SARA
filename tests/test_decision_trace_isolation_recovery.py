from sara.monitoring.decision_trace import DecisionTrace

def test_log_result_is_isolated():
    t=DecisionTrace(); source={'cycle_id':'a','nested':{'state':'before'}}; returned=t.log(source)
    source['nested']['state']='changed-input'; returned.decision['nested']['state']='changed-output'
    assert t.query()[0].decision['nested']['state']=='before' and t.verify()

def test_filtered_and_unfiltered_query_results_are_isolated():
    t=DecisionTrace(); t.log({'cycle_id':'a','nested':{'state':'before'}})
    for result in (t.query(),t.query({'cycle_id':'a'})):
        result[0].decision['nested']['state']='altered'; result[0].index=99; result[0].prev_hash='foreign'
    got=t.query()[0]
    assert got.decision['nested']['state']=='before' and got.index==0 and got.prev_hash=='GENESIS' and t.verify()

def test_internal_metadata_tamper_is_detected():
    t=DecisionTrace(); t.log({'cycle_id':'a'}); t._entries[0].index=99; assert not t.verify()
    u=DecisionTrace(); u.log({'cycle_id':'a'}); u._entries[0].prev_hash='foreign'; assert not u.verify()

def test_legacy_content_hashes_unchanged():
    t=DecisionTrace(); a=t.log({'cycle_id':'audit'}); b=t.log({'cycle_id':'audit','stage':'second'})
    assert [a.hash,b.hash]==['3c13a6c2ff31c69735124c807e5dedafda4ab9ed4b9e2981072d677323169feb','72f4057e00dcf97a50bfa459519f8f310114017dc26da10d051b16dfc6a48d73']
    assert b.index==1 and b.prev_hash==a.hash and t.verify()
