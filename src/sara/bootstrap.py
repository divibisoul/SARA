"""SARA — Bootstrap v5.
Builds the complete modular runtime, validates invariants, and fails closed.
"""
from __future__ import annotations
from dataclasses import dataclass, field
import logging

from sara.contracts import ModuleRegistry, ModuleStatus
from sara.ccro import CCRODomainAdapter
from sara.contracts.activation import CANONICAL_ACTIVATION_PLAN
from sara.contracts.invariants import InvariantValidator
from sara.core.ara import ARA
from sara.core.ara_extended import ARA_Extended
from sara.core.etr import ETR
from sara.core.etr_extended import ETR_Extended
from sara.core.itr import ITR
from sara.core.itr_extended import ITR_Extended
from sara.core.trinity_synergy import TrinitySynergy
from sara.core.sistema_vivo import SistemaVivo
from sara.core.connected_runtime import ConnectedRuntime
from sara.core.provenance import ProvenanceTracker
from sara.memory.dna_tags import DNA_Tags
from sara.memory.temporal_vector_db import TemporalVectorDB
from sara.memory.regenerative_memory import RegenerativeMemory
from sara.memory.working_memory import WorkingMemory
from sara.memory.lexical_retrieval import LexicalRetrieval
from sara.memory.continuity_ledger import ContinuityLedger
from sara.security.identity_core import IdentityCore
from sara.security.emergency_rollback import EmergencyRollback
from sara.security.ethical_filter_chain import EthicalFilterChain
from sara.security.safe_sandbox import SafeSandbox
from sara.regeneration.regenerative_loop import RegenerativeLoop
from sara.regeneration.synergy_engine import SynergyEngine
from sara.monitoring.storm_monitor import StormMonitor
from sara.monitoring.decision_trace import DecisionTrace
from sara.monitoring.governance import GovernanceBackend
from sara.governance.ubuntu_ethics import UbuntuEthics
from sara.governance.buen_vivir import BuenVivir
from sara.governance.legal_ai import LegalAI
from sara.governance.legal_compliance import LegalCompliance
from sara.governance.governed_sara import GovernedSARA
from sara.meta.ara_forge import ARAForge
from sara.meta.assimilation_committee import AssimilationReviewCommittee
from sara.meta.quantum_snapshot import QuantumSnapshotSystem
from sara.meta.eru_engine import ERU_Engine
from sara.meta.eru_trinity_bridge import ERUTrinityBridge
from sara.core.trinity_eru_unified import TrinityERUUnified
from sara.meta.transystem_sara import TransystemSARA
from sara.meta.aeternum_chimera import AeternumChimeraBridge
from sara.meta.octacore_kernel import OctaCoreG0Kernel
from sara.meta.octacore_mesh_fusion import OctaCoreMeshFusion
from sara.research.innovation_radar import InnovationRadar
from sara.research.neuro_integrator import NeuroIntegrator
from sara.research.neural_lens import NeuralLens
from sara.research.quantum_crawler import QuantumCrawler
from sara.research.quantum_scanner import QuantumScanner
from sara.audit.cycle_auditor import CycleAuditor
from sara.omega import SoulETROmegaSystem
from sara.rgo.engine import RGOEngine
from sara.rgo.trinity_processor import RGOTrinityProcessor
from sara.infra.activation import docker_backend_from_environment, network_crawler_backends_from_environment, patent_oracle_from_environment, transystem_adapters_from_environment
from sara.infra.nervo_vago import NervoVago
from sara.integrations.superpowers_sara_agent import SuperpowersSaraAgent

logger = logging.getLogger("SARA_BOOTSTRAP")


@dataclass
class SaraSystem:
    registry: ModuleRegistry
    sistema_vivo: SistemaVivo
    components: dict
    registration_report: dict = field(default_factory=dict)
    invariant_report: dict = field(default_factory=dict)
    ready: bool = False


def build_default_system(*, fail_closed: bool = True) -> SaraSystem:
    registry = ModuleRegistry()
    report = {"registered": [], "failed": [], "pending": [], "memory_loaded": False, "temporal_loaded": False, "vagus_binding": {}}
    vagus_bus = NervoVago()

    prov = ProvenanceTracker()
    dna = DNA_Tags()
    temporal = TemporalVectorDB()
    memory = RegenerativeMemory()
    working_memory = WorkingMemory()
    lexical_retrieval = LexicalRetrieval()
    loaded_memory = memory.load_if_configured()
    loaded_temporal = temporal.load_if_configured()
    continuity = ContinuityLedger(memory, loaded_from_persistent_store=loaded_memory)
    rollback = EmergencyRollback()
    report["memory_loaded"] = loaded_memory
    report["temporal_loaded"] = loaded_temporal
    trace = DecisionTrace()
    memory_description = memory.describe()
    temporal_description = temporal.describe()
    report["storage_evidence"] = {
        "regenerative_memory": {
            "configured": memory_description["persistence_enabled"],
            "loaded": loaded_memory,
            "storage_scope": "FILE_BACKED_CONFIGURED" if memory_description["persistence_enabled"] else "PROCESS_LOCAL",
            "status": "CONFIGURED_NOT_RESTART_VERIFIED" if memory_description["persistence_enabled"] else "PENDING_INFRASTRUCTURE",
        },
        "temporal_vector_db": {
            "configured": temporal_description["persistence_enabled"],
            "loaded": loaded_temporal,
            "storage_scope": "FILE_BACKED_CONFIGURED" if temporal_description["persistence_enabled"] else "PROCESS_LOCAL",
            "status": "CONFIGURED_NOT_RESTART_VERIFIED" if temporal_description["persistence_enabled"] else "PENDING_INFRASTRUCTURE",
        },
        "emergency_rollback": {
            "storage_scope": "PROCESS_LOCAL",
            "durable": False,
            "restart_recovery": "NOT_IMPLEMENTED",
        },
        "decision_trace": {
            "storage_scope": "PROCESS_LOCAL",
            "ipfs_ready": trace.is_ipfs_ready(),
            "external_publication_status": "NOT_PERFORMED",
        },
    }
    ccro_domain = CCRODomainAdapter(provenance=prov, decision_trace=trace)
    report["ccro_domain"] = ccro_domain.describe()

    ara = ARA(dna, temporal, prov)
    ara_extended = ARA_Extended(dna, temporal, prov)
    identity = IdentityCore(prov)
    ubuntu = UbuntuEthics()
    buen = BuenVivir()
    etr = ETR(identity, ubuntu, buen, prov)
    etr_extended = ETR_Extended(identity, ubuntu, buen, prov)
    safe_sandbox_backend = docker_backend_from_environment()
    safe_sandbox = SafeSandbox(isolation_backend=safe_sandbox_backend)
    if safe_sandbox_backend is not None:
        safe_sandbox.STATUS = ModuleStatus.IMPLEMENTED
    itr = ITR(prov, safe_sandbox=safe_sandbox)
    itr_extended = ITR_Extended(prov, safe_sandbox=safe_sandbox)

    filters = EthicalFilterChain()
    filters.register(ubuntu)
    filters.register(buen)

    legal_compliance = LegalCompliance()
    legal_ai = LegalAI(allowed_licenses={"MIT", "Apache-2.0", "BSD-3-Clause"}, patent_oracle=patent_oracle_from_environment())
    if legal_ai.is_patent_oracle_ready():
        legal_ai.STATUS = ModuleStatus.IMPLEMENTED
    committee = AssimilationReviewCommittee(quorum=0.75)
    committee.register_member("etr", lambda p: etr.validate(str(p.get("description", ""))).approved)
    committee.register_member("identity", lambda p: identity.validate(str(p.get("description", ""))).approved)
    def _itr_member(proposal: dict) -> bool:
        strategy = itr.generate(str(proposal.get("description", "")), context=proposal)
        return bool(strategy.objective.strip() and strategy.plan and strategy.analysis)

    committee.register_member("itr", _itr_member)

    radar = InnovationRadar(etr, itr, identity)
    governed = GovernedSARA(committee, legal_compliance, radar=radar)
    ara_forge = ARAForge()
    quantum_snapshot = QuantumSnapshotSystem()
    eru = ERU_Engine(provenance=prov, temporal=temporal)

    neuro = NeuroIntegrator(rollback, memory, registry=registry)
    neural_lens = NeuralLens()
    synergy_engine = SynergyEngine()
    quantum_crawler_backends = network_crawler_backends_from_environment()
    quantum_crawler = QuantumCrawler(backends=quantum_crawler_backends)
    if quantum_crawler_backends:
        quantum_crawler.STATUS = ModuleStatus.IMPLEMENTED
    quantum_scanner = QuantumScanner()
    if quantum_scanner.is_target_access_ready():
        quantum_scanner.STATUS = ModuleStatus.IMPLEMENTED
    transystem = TransystemSARA(adapters=transystem_adapters_from_environment())
    if transystem.is_credentials_ready():
        transystem.STATUS = ModuleStatus.IMPLEMENTED

    storm = StormMonitor(interval_s=0.1)
    governance_backend = GovernanceBackend(module_status={})
    auditor = CycleAuditor()
    trinity = TrinitySynergy(ara_extended, etr_extended, itr_extended, eru=eru)
    eru_bridge = ERUTrinityBridge(eru)
    eru_bridge.register_trinity(ara_extended, etr_extended, itr_extended)
    trinity_eru = TrinityERUUnified(
        ara_extended, etr_extended, itr_extended, eru=eru, bridge=eru_bridge, trinity=trinity
    )
    connected_runtime = ConnectedRuntime(registry, vagus_bus=vagus_bus)
    aeternum_chimera = AeternumChimeraBridge(governed, eru, quantum_crawler, vagus_bus=vagus_bus)
    omega = SoulETROmegaSystem(safe_sandbox=safe_sandbox)
    mmd = omega.micro_macro
    rgo = RGOEngine(provenance=prov, vagus_bus=vagus_bus, ccro_domain=ccro_domain)

    def _horta_stage_sink(stage):
        return vagus_bus.publish_sync(
            source="RGOTrinityProcessor",
            target="HortaCore",
            event_type="rgo.hortacore.store",
            payload=stage.as_dict(),
            status="OBSERVE",
            correlation_id=stage.cycle_id,
            phase=stage.stage,
            provenance="RGOTrinityProcessor",
        )

    trinity_rgo = RGOTrinityProcessor(rgo=rgo, trinity=trinity_eru, mmd=mmd, vagus_bus=vagus_bus, eru=eru, eru_bridge=eru_bridge, horta_sink=_horta_stage_sink)
    octacore_g0 = OctaCoreG0Kernel(vagus_bus=vagus_bus)
    superpowers_sara_agent = SuperpowersSaraAgent()
    superpowers_sara_agent.bind(ara=ara_extended, etr=etr_extended, itr=itr_extended, rgo=rgo, mmd=mmd)

    loop = RegenerativeLoop(
        ara=ara_extended, etr=etr_extended, itr=itr_extended,
        identity=identity, memory=memory, temporal=temporal, dna=dna,
        filters=filters, rollback=rollback, decision_trace=trace,
        provenance=prov, registry=registry, governance_backend=governance_backend,
        cycle_auditor=auditor, max_cycles=3,
        connected_runtime=connected_runtime,
        trinity=trinity_eru,
        working_memory=working_memory,
        vagus_bus=vagus_bus,
        ccro_domain=ccro_domain,
    )
    sistema = SistemaVivo(
        loop, storm, trace, registry=registry, provenance=prov,
        connected_runtime=connected_runtime,
    )
    octacore_g0.bind(sistema).set_vagus_bus(vagus_bus).bind_vagus(vagus_bus)
    octacore_fusion = OctaCoreMeshFusion(
        registry,
        vagus_bus=vagus_bus,
        provenance=prov,
        trace=trace,
        g0=octacore_g0,
        horta=aeternum_chimera,
        trinity=trinity_eru,
    )
    candidates = [
        prov, dna, temporal, memory, continuity, working_memory, lexical_retrieval, rollback, trace,
        ccro_domain,
        ara, ara_extended, identity, ubuntu, buen, etr, etr_extended,
        safe_sandbox, itr, itr_extended, filters,
        legal_compliance, legal_ai, committee, radar, governed,
        ara_forge, quantum_snapshot, eru, eru_bridge, trinity_eru,
        neuro, neural_lens,
        synergy_engine, quantum_crawler, quantum_scanner, transystem,
        storm, governance_backend, auditor, loop, trinity, sistema,
        aeternum_chimera, omega, mmd, rgo, trinity_rgo,
        octacore_g0, octacore_fusion, superpowers_sara_agent,
    ]

    for module in candidates:
        name = getattr(module, "NAME", type(module).__name__)
        try:
            registry.register(module)
            report["registered"].append(name)
            if getattr(module, "STATUS", None) is not None and module.STATUS.value == "PENDING_INFRASTRUCTURE":
                report["pending"].append(name)
        except Exception as exc:
            logger.error("[bootstrap] registro falhou: %s: %s", name, exc)
            report["failed"].append({"module": name, "reason": str(exc)})

    # A camada conectiva entra por último: assim seu contrato pode depender
    # de todo o inventário já registrado, sem criar ciclo de dependências.
    try:
        connected_runtime.DEPENDENCIES = tuple(
            n for n in registry.snapshot()["modules"] if n != connected_runtime.NAME
        )
        registry.register(connected_runtime)
        report["registered"].append(connected_runtime.NAME)
    except Exception as exc:
        logger.error("[bootstrap] registro do ConnectedRuntime falhou: %s", exc)
        report["failed"].append({
            "module": connected_runtime.NAME,
            "reason": str(exc),
        })

    # Bind the complete registered runtime inventory to the single transversal Vagus control plane.
    # This is observational/control-plane instrumentation; it does not replace module logic or ownership.
    try:
        report["vagus_binding"] = vagus_bus.bind_registry(registry)
        report["vagus_forensic_audit"] = vagus_bus.forensic_audit(registry)
    except Exception as exc:
        logger.error("[bootstrap] auditoria transversal Vagus falhou: %s", exc)
        report["vagus_binding"] = {"status": "BLOCKED", "reason": str(exc)}
        report["vagus_forensic_audit"] = {"status": "BLOCKED", "reason": str(exc)}

    invariant_report = InvariantValidator().validate_registry(registry).as_dict()
    if fail_closed and (report["failed"] or not invariant_report["ok"]):
        raise RuntimeError({
            "message": "SARA bootstrap fail-closed: invariantes não satisfeitas",
            "registration_report": report,
            "invariant_report": invariant_report,
        })

    return SaraSystem(
        registry=registry,
        sistema_vivo=sistema,
        registration_report=report,
        invariant_report=invariant_report,
        ready=not bool(report["failed"]) and invariant_report["ok"],
        components={
            "ara": ara, "ara_extended": ara_extended,
            "etr": etr, "etr_extended": etr_extended,
            "itr": itr, "itr_extended": itr_extended,
            "trinity": trinity, "trinity_eru": trinity_eru,
            "eru_bridge": eru_bridge, "identity": identity,
            "memory": memory, "continuity": continuity, "working_memory": working_memory,
            "temporal": temporal, "dna": dna,
            "filters": filters, "rollback": rollback, "trace": trace,
            "loop": loop, "sistema_vivo": sistema, "governed": governed,
            "radar": radar, "eru": eru, "neuro": neuro,
            "synergy": synergy_engine, "ubuntu": ubuntu, "buen": buen,
            "legal": legal_compliance, "legal_ai": legal_ai,
            "committee": committee, "storm": storm, "governance": governance_backend,
            "ara_forge": ara_forge, "snapshot": quantum_snapshot,
            "neural_lens": neural_lens, "quantum_crawler": quantum_crawler,
            "quantum_scanner": quantum_scanner, "safe_sandbox": safe_sandbox,
            "transystem": transystem, "auditor": auditor, "provenance": prov,
            "decision_trace": trace, "activation_plan": CANONICAL_ACTIVATION_PLAN,
            "connected_runtime": connected_runtime,
            "aeternum_chimera": aeternum_chimera,
            "omega": omega,
            "mmd": mmd,
            "rgo": rgo,
            "trinity_rgo": trinity_rgo,
            "vagus_bus": vagus_bus,
            "ccro_domain": ccro_domain,
            "vagus_bindings": vagus_bus.module_bindings(),
            "vagus_forensic_audit": report.get("vagus_forensic_audit", {}),
            "octacore_g0": octacore_g0,
            "octacore_fusion": octacore_fusion,
            "superpowers_sara_agent": superpowers_sara_agent,
        },
    )
