"""SARA ↔ SOUL federation contract.

This module does not create a second transport or a second capability implementation.
It describes how SOUL nuclei may consume the already-existing SARA HTTP operations.
Ownership remains with SARA; nucleus affinity is guidance for composition only.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final


SARA_FEDERATION_CONTRACT_VERSION: Final[str] = "1.0.0"

# SARA consumes these N07-owned capabilities; it does not own or duplicate them.
N07_ORBITAL_CONSUMER_OPERATIONS: Final[dict[str, dict]] = {
    "prefrontal.orbital.evaluate@1.0.0": {
        "owner": "N07",
        "purpose": "combinar evidência de simulação TCE com admissão Prefrontal",
        "consumer": "SARA",
    },
    "transcendental.estimate@1.0.0": {
        "owner": "N07",
        "purpose": "estimar custo/latência/memória em simulação determinística",
        "consumer": "SARA",
    },
}

SARA_OPERATIONS: Final[dict[str, dict]] = {
    "sara.external.capability": {
        "version": "1.0.0",
        "endpoint": "/v1/external/capability",
        "method": "POST",
        "phases": ["audit", "strategy", "execution", "validation", "monitoring"],
        "purpose": "delegar capability externa ao owner canônico via N07 cooperation.exchange",
        "requires_auth": True,
    },
    "sara.health": {
        "version": "1.0.0",
        "endpoint": "/health",
        "method": "GET",
        "phases": ["monitoring"],
        "purpose": "consultar prontidão e integridade operacional do SARA",
        "requires_auth": False,
    },
    "sara.cycle": {
        "version": "1.0.0",
        "endpoint": "/v1/cycle",
        "method": "POST",
        "phases": ["ingestion", "audit", "regeneration", "identity", "ethics",
                   "strategy", "execution", "validation", "persistence",
                   "snapshot", "monitoring", "governance"],
        "purpose": "executar o ciclo regenerativo completo",
        "requires_auth": True,
    },
    "sara.audit": {
        "version": "1.0.0",
        "endpoint": "/v1/audit",
        "method": "POST",
        "phases": ["audit", "ethics", "validation"],
        "purpose": "auditar entrada sem solicitar regeneração",
        "requires_auth": True,
    },
    "sara.regenerate": {
        "version": "1.0.0",
        "endpoint": "/v1/regenerate",
        "method": "POST",
        "phases": ["audit", "regeneration", "ethics", "validation"],
        "purpose": "regenerar preservando a entrada e retornar evidência",
        "requires_auth": True,
    },
    "sara.hortacore.assess": {
        "version": "1.0.0",
        "endpoint": "/v1/hortacore/assess",
        "method": "POST",
        "phases": ["governance", "persistence", "monitoring"],
        "purpose": "executar a avaliação meta do AeternumChimeraBridge/HortaCore",
        "requires_auth": True,
    },
    "sara.state": {
        "version": "1.0.0",
        "endpoint": "/v1/state",
        "method": "GET",
        "phases": [],
        "purpose": "consultar estado operacional do SARA",
        "requires_auth": True,
    },
    "sara.capabilities": {
        "version": "1.0.0",
        "endpoint": "/v1/capabilities",
        "method": "GET",
        "phases": ["persistence"],
        "purpose": "descobrir contratos e capacidades do SARA",
        "requires_auth": True,
    },
    "sara.trace": {
        "version": "1.0.0",
        "endpoint": "/v1/trace/{cycle_id}",
        "method": "GET",
        "phases": ["persistence", "monitoring"],
        "purpose": "recuperar evidência correlacionada de um ciclo",
        "requires_auth": True,
    },
    "sara.continuity.record": {
        "version": "1.0.0",
        "endpoint": "/v1/continuity/record",
        "method": "POST",
        "phases": ["persistence"],
        "purpose": "registrar nova revisão append-only de tarefa com escopo, proveniência, evidência e estado",
        "requires_auth": True,
    },
    "sara.continuity.recover": {
        "version": "1.0.0",
        "endpoint": "/v1/continuity/recover",
        "method": "POST",
        "phases": ["persistence", "monitoring"],
        "purpose": "recuperar tarefas abertas por escopo e verificar integridade antes de uma nova ação",
        "requires_auth": True,
    },
    "sara.continuity.status": {
        "version": "1.0.0",
        "endpoint": "/v1/continuity/status",
        "method": "GET",
        "phases": ["persistence", "monitoring"],
        "purpose": "inspecionar cobertura, integridade e estado de durabilidade da memória de continuidade",
        "requires_auth": True,
    },
    "sara.ccro.describe": {
        "version": "1.0.0",
        "endpoint": "/v1/ccro/state",
        "method": "GET",
        "phases": ["governance", "persistence", "monitoring"],
        "purpose": "consultar contrato CC–RO, cobertura e bloqueios sem inferir completude",
        "requires_auth": True,
    },
    "sara.ccro.validate": {
        "version": "1.0.0",
        "endpoint": "/v1/ccro/validate",
        "method": "POST",
        "phases": ["audit", "validation", "governance", "persistence"],
        "purpose": "validar estruturalmente o contrato CC–RO canônico e registrar evidência",
        "requires_auth": True,
    },
    "sara.ccro.transition": {
        "version": "1.0.0",
        "endpoint": "/v1/ccro/transition",
        "method": "POST",
        "phases": ["audit", "validation", "governance", "persistence"],
        "purpose": "validar transição epistemológica adjacente sem mutar estado",
        "requires_auth": True,
    },
    "sara.ccro.reopen": {
        "version": "1.0.0",
        "endpoint": "/v1/ccro/reopen",
        "method": "POST",
        "phases": ["audit", "validation", "governance", "persistence"],
        "purpose": "validar reabertura com motivo e proveniência preservando histórico append-only",
        "requires_auth": True,
    },
    "rgo.ingest": {
        "version": "1.0.0",
        "endpoint": "/v1/rgo/ingest",
        "method": "POST",
        "phases": ["governance", "persistence", "monitoring"],
        "purpose": "ingerir finding RGO com evidência e proveniência",
        "requires_auth": True,
    },
    "rgo.state": {
        "version": "1.0.0",
        "endpoint": "/v1/rgo/state",
        "method": "GET",
        "phases": ["persistence", "monitoring"],
        "purpose": "consultar integridade do ledger RGO",
        "requires_auth": True,
    },
    "rgo.trinity.process": {
        "version": "1.0.0",
        "endpoint": "/v1/rgo/trinity",
        "method": "POST",
        "phases": ["ingestion", "audit", "strategy", "ethics", "regeneration", "execution", "persistence", "monitoring"],
        "purpose": "processar RGO por ARA/ITR/ETR/ERU/MMD mantendo herança por hash",
        "requires_auth": True,
    },
}



@dataclass(frozen=True)
class NucleusAffinity:
    nucleus: str
    role: str
    preferred_operations: tuple[str, ...]
    complementary_sara_modules: tuple[str, ...]
    connection_mode: str
    rationale: str

    def as_dict(self) -> dict:
        return {
            "nucleus": self.nucleus,
            "role": self.role,
            "preferred_operations": list(self.preferred_operations),
            "complementary_sara_modules": list(self.complementary_sara_modules),
            "connection_mode": self.connection_mode,
            "rationale": self.rationale,
        }


SOUL_NUCLEUS_AFFINITIES: Final[tuple[NucleusAffinity, ...]] = (
    NucleusAffinity(
        "N01",
        "host-reference-gateway / Android",
        ("sara.capabilities", "sara.state", "sara.trace", "sara.cycle", "sara.ccro.describe", "sara.ccro.validate", "sara.ccro.transition", "sara.ccro.reopen"),
        ("ConnectedRuntime", "DecisionTrace", "GovernanceBackend", "SoulETROmegaSystem", "AeternumChimeraBridge"),
        "gateway-mediated",
        "N01 expõe o ponto de entrada do SOUL; SARA adiciona auditoria, estado e rastreabilidade ao fluxo sem assumir capacidades Android.",
    ),
    NucleusAffinity(
        "N02",
        "conversation / interaction",
        ("sara.audit", "sara.cycle", "sara.regenerate", "sara.trace", "sara.ccro.describe", "sara.ccro.validate", "sara.ccro.transition", "sara.ccro.reopen"),
        ("ARA_Extended", "ETR_Extended", "ITR_Extended", "ETR_AnalysisNucleus", "ETR_RealityFilterNucleus"),
        "context-enrichment",
        "N02 pode usar SARA para transformar entrada conversacional em contexto regenerativo verificável; a geração cognitiva continua N02.",
    ),
    NucleusAffinity(
        "N03",
        "perception / voice / multimodal",
        ("sara.audit", "sara.regenerate", "sara.trace", "sara.ccro.describe", "sara.ccro.validate", "sara.ccro.transition", "sara.ccro.reopen"),
        ("ARA_Extended", "ETR_Extended", "SafeSandbox", "ETR_EntropyNucleus", "ETR_AsymmetryNucleus"),
        "content-validation",
        "N03 mantém áudio, fala e multimodalidade; SARA complementa com auditoria/regeneração do conteúdo textual ou metadados produzidos.",
    ),
    NucleusAffinity(
        "N04",
        "tools / documents / artifacts",
        ("sara.audit", "sara.regenerate", "sara.cycle", "sara.trace", "sara.ccro.describe", "sara.ccro.validate", "sara.ccro.transition", "sara.ccro.reopen"),
        ("ARA_Extended", "ETR_Extended", "LegalAI", "ProvenanceTracker", "ETR_PrioritizationNucleus", "ETR_SymbiosisHostNucleus"),
        "artifact-governance",
        "N04 pode passar contexto e resultados de ferramentas/documentos pelo ciclo SARA sem duplicar seus executores.",
    ),
    NucleusAffinity(
        "N05",
        "orchestration / dispatch / execution",
        ("sara.cycle", "sara.audit", "sara.regenerate", "sara.trace", "sara.ccro.describe", "sara.ccro.validate", "sara.ccro.transition", "sara.ccro.reopen"),
        ("TrinityERUUnified", "ConnectedRuntime", "CycleAuditor", "ETR_ReverseExecutionNucleus", "ETR_NeuralAdaptiveDirector"),
        "orchestration-support",
        "N05 pode usar SARA como camada de validação/regeneração dentro da coordenação; a propriedade do despacho continua N05.",
    ),
    NucleusAffinity(
        "N07",
        "federation / discovery / compute / storage",
        ("sara.capabilities", "sara.state", "sara.audit", "sara.trace", "sara.ccro.describe", "sara.ccro.validate", "sara.ccro.transition", "sara.ccro.reopen"),
        ("QuantumCrawler", "TransystemSARA", "DecisionTrace", "ProvenanceTracker", "DeviceAdapter", "HabitLearningEngine", "AnticipationEngine", "AeternumChimeraBridge"),
        "federated-governance",
        "N07 opera na federação, descoberta, compute/storage e roteamento; SARA fornece governança, auditoria e evidência sem assumir a autoridade de execução federada.",
    ),
    NucleusAffinity(
        "N06",
        "cognition / synthesis / audit / governance",
        ("sara.audit", "sara.state", "sara.trace", "sara.regenerate", "sara.cycle", "sara.ccro.describe", "sara.ccro.validate", "sara.ccro.transition", "sara.ccro.reopen"),
        ("ERU_Engine", "GovernedSARA", "DecisionTrace", "ProvenanceTracker", "SoulETROmegaSystem", "MicroMacroManager"),
        "cognitive-governance",
        "N06 é complementar aos mecanismos de auditoria e governança do SARA; nenhuma função cognitiva N06 é absorvida pelo SARA.",
    ),
)


def federation_manifest() -> dict:
    """Retorna um manifesto determinístico e serializável da federação."""
    return {
        "system": "SOUL↔SARA",
        "contract_version": SARA_FEDERATION_CONTRACT_VERSION,
        "ownership": "SARA-owns-SARA-operations; SOUL-nuclei-consume-through-composition",
        "non_destructive": True,
        "operations": {
            name: dict(spec) for name, spec in SARA_OPERATIONS.items()
        },
        "n07_orbital_consumer_operations": {
            name: dict(spec) for name, spec in N07_ORBITAL_CONSUMER_OPERATIONS.items()
        },
        "nucleus_affinities": [item.as_dict() for item in SOUL_NUCLEUS_AFFINITIES],
        "proof_rule": {
            "declared": "manifest-only",
            "configured": "URL + credential available",
            "connected": "real request + valid correlated response",
            "failed": "explicit error; never synthetic success",
        },
    }


def affinity_for(nucleus: str) -> NucleusAffinity | None:
    target = str(nucleus).strip().upper()
    return next((item for item in SOUL_NUCLEUS_AFFINITIES if item.nucleus == target), None)
