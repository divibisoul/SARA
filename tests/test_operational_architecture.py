"""Operational tests: real bootstrap, invariants, traceability and regeneration."""
from types import SimpleNamespace
from sara.bootstrap import build_default_system
from sara.contracts.invariants import InvariantValidator


def test_bootstrap_is_ready():
    system = build_default_system()
    assert system.ready is True
    assert system.invariant_report["ok"] is True
    assert system.registration_report["failed"] == []


def test_all_pending_modules_are_explicit():
    system = build_default_system()
    pending = set(system.registration_report["pending"])
    assert ("SafeSandbox" in pending) == (not system.components["safe_sandbox"].is_isolation_ready())
    assert ("QuantumCrawler" in pending) == (not system.components["quantum_crawler"].is_backends_ready())
    assert ("QuantumScanner" in pending) == (not system.components["quantum_scanner"].is_target_access_ready())
    assert ("TransystemSARA" in pending) == (not system.components["transystem"].is_credentials_ready())
    assert ("LegalAI" in pending) == (not system.components["legal_ai"].is_patent_oracle_ready())


def test_cycle_has_12_canonical_phases_and_evidence():
    system = build_default_system()
    result = system.sistema_vivo.process("promover autonomia e transparência comunitária")
    report = result.loop_report
    phases = [s["phase"] for s in report.context_steps]
    expected = [
        "ingestion", "audit", "regeneration", "identity", "ethics",
        "strategy", "execution", "validation", "persistence",
        "snapshot", "monitoring", "governance",
    ]
    assert all(p in phases for p in expected)
    assert report.execution_report["trace_integrity"] is True
    assert report.execution_report["trace_integrity_state"] == "VERIFIED"
    assert report.execution_report["evidence_hash"]



def test_cycle_validator_accepts_explicit_nonblocking_infrastructure_state():
    ctx = SimpleNamespace(
        steps=[SimpleNamespace(
            phase="persistence",
            module="RegenerativeMemory",
            ok=False,
            info={
                "canonical_phase": True,
                "iteration": 2,
                "blocking": False,
                "non_blocking_reason": "PERSISTENCE_PENDING_INFRASTRUCTURE",
            },
        )],
        aborted=False,
        abort_reason="",
    )
    cycle = {
        "idx": 2,
        "phases": {"execution": {}, "persistence": {}, "snapshot": {}},
    }

    report = InvariantValidator().validate_cycle(ctx, cycle)

    assert report.ok is True
    assert "failed_step_has_abort_or_explicit_nonblocking" not in report.blocking_failures


def test_cycle_validator_does_not_accept_bare_nonblocking_flag():
    ctx = SimpleNamespace(
        steps=[SimpleNamespace(
            phase="persistence",
            module="RegenerativeMemory",
            ok=False,
            info={"canonical_phase": True, "iteration": 1, "blocking": False},
        )],
        aborted=False,
        abort_reason="",
    )
    cycle = {
        "idx": 1,
        "phases": {"execution": {}, "persistence": {}, "snapshot": {}},
    }

    report = InvariantValidator().validate_cycle(ctx, cycle)

    assert report.ok is False
    assert "failed_step_has_abort_or_explicit_nonblocking" in report.blocking_failures


def test_cycle_validator_ignores_failed_evidence_from_prior_iteration():
    ctx = SimpleNamespace(
        steps=[SimpleNamespace(
            phase="persistence",
            module="RegenerativeMemory",
            ok=False,
            info={
                "canonical_phase": True,
                "iteration": 1,
                "blocking": True,
            },
        )],
        aborted=False,
        abort_reason="",
    )
    cycle = {
        "idx": 2,
        "phases": {"execution": {}, "persistence": {}, "snapshot": {}},
    }

    report = InvariantValidator().validate_cycle(ctx, cycle)

    assert report.ok is True


def test_registry_invariants_are_checked_before_cycle():
    system = build_default_system()
    report = InvariantValidator().validate_registry(system.registry)
    assert report.ok is True
