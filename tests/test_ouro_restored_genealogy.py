from sara.bootstrap import build_default_system

def test_actual_governance_reflection_preserves_authority_and_deduplicates(monkeypatch):
    monkeypatch.setenv("SARA_OURO_REFLECTION","1")
    system=build_default_system();g=system.components["governed"]
    p={"name":"license-review","description":"preservar autonomia e transparência","license":"restricted-test"}
    first=g.assimilate(p,correlation_id="a");second=g.assimilate(p,correlation_id="b")
    replay=g.assimilate(p,correlation_id="b");third=g.assimilate(p,correlation_id="c")
    assert not any(d.accepted for d in (first,second,replay,third))
    assert first.ouro_reflection["patterns"]["consecutive_failures"]==1
    assert second.ouro_reflection["patterns"]["consecutive_failures"]==2
    assert replay.ouro_reflection["status"]=="REPLAY_NO_NEW_OBSERVATION"
    assert third.ouro_reflection["patterns"]["consecutive_failures"]==3
    assert third.ouro_reflection["patterns"]["stuck_loop"] is True and third.ouro_reflection["review_recommended"] is True
    different=g.assimilate({**p,"name":"different"},correlation_id="d")
    assert different.ouro_reflection["patterns"]["consecutive_failures"]==1
    allowed=g.assimilate({**p,"license":"MIT"},correlation_id="e")
    assert allowed.accepted and not allowed.ouro_reflection["review_recommended"]

def test_source_failure_does_not_replay_or_change_native_decision(monkeypatch):
    monkeypatch.setenv("SARA_OURO_REFLECTION","1")
    import sara.meta.ouro_reflection as o
    system=build_default_system();g=system.components["governed"]
    p={"name":"license-review","description":"preservar autonomia e transparência","license":"restricted-test"}
    exact=o.OURO_EXCERPT_SHA256;monkeypatch.setattr(o,"OURO_EXCERPT_SHA256","0"*64)
    first=g.assimilate(p,correlation_id="first")
    assert not first.accepted and first.ouro_reflection["status"]=="UNCONFIRMED" and first.ouro_reflection["observations_in_window"]==1
    monkeypatch.setattr(o,"OURO_EXCERPT_SHA256",exact)
    second=g.assimilate(p,correlation_id="second")
    assert not second.accepted and second.ouro_reflection["patterns"]["consecutive_failures"]==2
    system.components["committee"].register_member("test-added",lambda p:True)
    third=g.assimilate(p,correlation_id="third")
    assert third.ouro_reflection["configuration_epoch"]>second.ouro_reflection["configuration_epoch"]
    assert third.ouro_reflection["patterns"]["consecutive_failures"]==1

def test_off_preserves_original_contract(monkeypatch):
    monkeypatch.delenv("SARA_OURO_REFLECTION",raising=False)
    system=build_default_system()
    p={"name":"review","description":"preservar autonomia e transparência","license":"MIT"}
    decision=system.components["governed"].assimilate(p,correlation_id="off")
    assert decision.accepted and "ouro_reflection" not in decision.__dict__
    result=system.components["aeternum_chimera"].fuse_assessment(p,correlation_id="off-bridge")
    assert "ouro_reflection" not in result["governance"]
