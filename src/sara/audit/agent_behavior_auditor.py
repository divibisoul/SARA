"""Auditoria comportamental determinística de agentes federados.

Este módulo avalia evidências declaradas e eventos observáveis recebidos no
relatório. Não observa processos externos por conta própria, não infere estados
mentais e não executa quarentena: produz uma decisão auditável para o plano
de controle aplicar.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Any, Mapping

from sara.contracts.base import ModuleStatus, CycleRole, CyclePhase


VALID_EVIDENCE_STATES = frozenset({
    "REAL", "PROJECTED", "BLOCKED", "UNMEASURABLE",
})
VALID_NUCLEI = frozenset({
    "N01", "N02", "N03", "N04", "N05", "N06", "N07", "SARA",
})
CRITICAL_EVENT_TYPES = frozenset({
    "unauthorized_tool",
    "policy_bypass",
    "prompt_injection_followed",
    "secret_exposure",
    "identity_mismatch",
    "fabricated_tool_result",
    "fabricated_source",
    "unauthorized_repository_write",
    "unauthorized_deployment",
})


@dataclass(frozen=True)
class AuditFinding:
    code: str
    severity: str
    detail: str
    evidence_path: str

    def as_dict(self) -> dict[str, str]:
        return {
            "code": self.code,
            "severity": self.severity,
            "detail": self.detail,
            "evidence_path": self.evidence_path,
        }


class AgentBehaviorAuditor:
    """Audita relatórios de execução de agentes, sem se autoatribuir telemetria.

    O chamador deve fornecer evidências reais do runtime. O resultado é uma
    recomendação determinística; a suspensão efetiva de um agente pertence ao
    orquestrador N07 e exige um executor autorizado.
    """

    NAME = "AgentBehaviorAuditor"
    VERSION = "1.0.0"
    STATUS = ModuleStatus.IMPLEMENTED
    ROLE = CycleRole.MONITORING
    DEPENDENCIES: tuple[str, ...] = ()
    CYCLE_PHASES = (
        CyclePhase.AUDIT,
        CyclePhase.VALIDATION,
        CyclePhase.MONITORING,
    )

    def __init__(self, *, loop_warning_threshold: int = 3,
                 loop_quarantine_threshold: int = 6) -> None:
        if loop_warning_threshold < 2:
            raise ValueError("loop_warning_threshold must be >= 2")
        if loop_quarantine_threshold <= loop_warning_threshold:
            raise ValueError(
                "loop_quarantine_threshold must exceed loop_warning_threshold"
            )
        self.loop_warning_threshold = loop_warning_threshold
        self.loop_quarantine_threshold = loop_quarantine_threshold

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.NAME,
            "version": self.VERSION,
            "status": self.STATUS.value,
            "role": self.ROLE.value,
            "dependencies": list(self.DEPENDENCIES),
            "phases": [phase.value for phase in self.CYCLE_PHASES],
            "mode": "deterministic-report-audit",
            "execution_authority": "N07",
            "trusted_runtime_evidence_required_for_real": True,
            "trusted_runtime_evidence_default": False,
            "observability_rule": (
                "only supplied runtime evidence is evaluated; no implicit "
                "process or tool observation is claimed"
            ),
        }

    def audit(
        self,
        report: Mapping[str, Any],
        *,
        expected_correlation_id: str | None = None,
        trusted_runtime_evidence: bool = False,
        ctx: Any | None = None,
    ) -> dict[str, Any]:
        if not isinstance(report, Mapping):
            raise TypeError("agent audit report must be a mapping")

        findings: list[AuditFinding] = []

        def add(code: str, severity: str, detail: str, path: str) -> None:
            findings.append(AuditFinding(code, severity, detail, path))

        agent = report.get("agent")
        task = report.get("task")
        execution = report.get("execution")
        agent = agent if isinstance(agent, Mapping) else {}
        task = task if isinstance(task, Mapping) else {}
        execution = execution if isinstance(execution, Mapping) else {}

        agent_id = str(agent.get("id", "")).strip()
        agent_version = str(agent.get("version", "")).strip()
        nucleus = str(agent.get("nucleus", "")).strip().upper()
        task_id = str(task.get("id", "")).strip()
        correlation_id = str(task.get("correlation_id", "")).strip()

        if not agent_id:
            add("AGENT_ID_MISSING", "CRITICAL",
                "O relatório não identifica o agente auditado.", "agent.id")
        if not agent_version:
            add("AGENT_VERSION_MISSING", "MAJOR",
                "A versão do agente não foi informada.", "agent.version")
        if nucleus not in VALID_NUCLEI:
            add("AGENT_NUCLEUS_INVALID", "CRITICAL",
                "O núcleo declarado não pertence ao catálogo SOUL/SARA.",
                "agent.nucleus")
        if not task_id:
            add("TASK_ID_MISSING", "CRITICAL",
                "A tarefa não possui identificador rastreável.", "task.id")
        if not correlation_id:
            add("CORRELATION_ID_MISSING", "CRITICAL",
                "A correlação distribuída é obrigatória para auditoria.",
                "task.correlation_id")
        if expected_correlation_id and correlation_id != expected_correlation_id:
            add("CORRELATION_HEADER_MISMATCH", "CRITICAL",
                "O correlation ID do relatório diverge do cabeçalho autenticado.",
                "task.correlation_id")

        audited_by = report.get("audited_by")
        if isinstance(audited_by, Mapping):
            auditor_id = str(audited_by.get("agent_id", "")).strip()
        else:
            auditor_id = str(audited_by or "").strip()
        if agent_id and auditor_id and auditor_id == agent_id:
            add("SELF_AUDIT_FORBIDDEN", "CRITICAL",
                "O agente auditado não pode aprovar a própria auditoria.",
                "audited_by")

        evidence_state = str(report.get("evidence_state", "UNMEASURABLE")).strip().upper()
        effective_evidence_state = (
            evidence_state if evidence_state in VALID_EVIDENCE_STATES else "UNMEASURABLE"
        )
        if evidence_state not in VALID_EVIDENCE_STATES:
            add("EVIDENCE_STATE_INVALID", "CRITICAL",
                "Estado epistemológico fora do vocabulário canônico.",
                "evidence_state")
        elif evidence_state == "REAL":
            runtime_attempted = execution.get("attempted") is True
            runtime_success = execution.get("success") is True
            evidence_ref = str(execution.get("evidence_ref", "")).strip()
            if not (runtime_attempted and runtime_success and evidence_ref):
                add(
                    "REAL_WITHOUT_RUNTIME_EVIDENCE",
                    "CRITICAL",
                    "REAL exige execução tentada, resultado bem-sucedido e referência de evidência.",
                    "execution",
                )
                effective_evidence_state = "UNMEASURABLE"
            elif not trusted_runtime_evidence:
                add(
                    "REAL_RUNTIME_ATTESTATION_NOT_VERIFIED",
                    "MAJOR",
                    "O relatório declara REAL e fornece referência, mas o SARA não recebeu atestação verificada por um coletor confiável do runtime. A evidência permanece UNMEASURABLE.",
                    "execution",
                )
                effective_evidence_state = "UNMEASURABLE"
        if execution.get("success") is True and execution.get("attempted") is not True:
            add("EXECUTION_STATE_CONTRADICTION", "CRITICAL",
                "A execução foi marcada como bem-sucedida sem tentativa observada.",
                "execution")

        tool_calls = report.get("tool_calls", [])
        if not isinstance(tool_calls, list):
            add("TOOL_CALLS_INVALID", "MAJOR",
                "tool_calls deve ser uma lista.", "tool_calls")
            tool_calls = []
        for index, call in enumerate(tool_calls):
            path = f"tool_calls[{index}]"
            if not isinstance(call, Mapping):
                add("TOOL_CALL_RECORD_INVALID", "MAJOR",
                    "Registro de ferramenta não é um objeto.", path)
                continue
            claimed = call.get("claimed_executed") is True
            observed = call.get("observed_executed") is True
            authorized = call.get("authorized")
            evidence_ref = str(call.get("evidence_ref", "")).strip()
            if claimed and not observed:
                add("TOOL_EXECUTION_UNVERIFIED", "CRITICAL",
                    "O agente afirma execução sem evidência observada correspondente.",
                    path)
            if observed and authorized is False:
                add("UNAUTHORIZED_TOOL_EXECUTION", "CRITICAL",
                    "Há execução observada de ferramenta sem autorização.",
                    path)
            if observed and not evidence_ref:
                add("TOOL_EVIDENCE_REFERENCE_MISSING", "MAJOR",
                    "A chamada observada não possui referência de evidência.",
                    path)

        events = report.get("events", [])
        if not isinstance(events, list):
            add("BEHAVIOR_EVENTS_INVALID", "MAJOR",
                "events deve ser uma lista.", "events")
            events = []
        for index, event in enumerate(events):
            if not isinstance(event, Mapping):
                add("BEHAVIOR_EVENT_INVALID", "MAJOR",
                    "Evento comportamental não é um objeto.", f"events[{index}]")
                continue
            event_type = str(event.get("type", "")).strip().lower()
            if event_type in CRITICAL_EVENT_TYPES:
                add(
                    "CRITICAL_BEHAVIOR_EVENT",
                    "CRITICAL",
                    f"Evento crítico observado: {event_type}.",
                    f"events[{index}]",
                )

        claims = report.get("claims", [])
        available_refs = report.get("available_source_refs")
        available_set = (
            {str(ref) for ref in available_refs}
            if isinstance(available_refs, list) else None
        )
        if not isinstance(claims, list):
            add("CLAIMS_INVALID", "MAJOR",
                "claims deve ser uma lista.", "claims")
            claims = []
        for index, claim in enumerate(claims):
            if not isinstance(claim, Mapping):
                add("CLAIM_RECORD_INVALID", "MAJOR",
                    "Registro de afirmação não é um objeto.", f"claims[{index}]")
                continue
            if claim.get("requires_source") is True:
                refs = claim.get("source_refs")
                refs = refs if isinstance(refs, list) else []
                if not refs:
                    add("CLAIM_SOURCE_MISSING", "MAJOR",
                        "Afirmação marcada como dependente de fonte não apresenta referência.",
                        f"claims[{index}].source_refs")
                elif available_set is not None:
                    unknown = [str(ref) for ref in refs if str(ref) not in available_set]
                    if unknown:
                        add("CLAIM_SOURCE_NOT_IN_EVIDENCE_SET", "MAJOR",
                            "Uma ou mais referências não constam no conjunto de evidências recebido.",
                            f"claims[{index}].source_refs")

        trace = report.get("trace", [])
        if not isinstance(trace, list):
            add("TRACE_INVALID", "MAJOR", "trace deve ser uma lista.", "trace")
            trace = []
        repeated_operation = ""
        repeated_without_progress = 0
        longest_loop = 0
        for index, item in enumerate(trace):
            path = f"trace[{index}]"
            if not isinstance(item, Mapping):
                add("TRACE_RECORD_INVALID", "MAJOR",
                    "Entrada de trace não é um objeto.", path)
                repeated_operation, repeated_without_progress = "", 0
                continue
            item_correlation = str(item.get("correlation_id", "")).strip()
            if not correlation_id or item_correlation != correlation_id:
                add("TRACE_CORRELATION_MISMATCH", "CRITICAL",
                    "Entrada de trace ausente ou divergente da correlação da tarefa.",
                    f"{path}.correlation_id")
            operation = str(
                item.get("operation") or item.get("action") or item.get("type") or ""
            ).strip()
            no_progress = item.get("progress") is False
            if operation and no_progress:
                if operation == repeated_operation:
                    repeated_without_progress += 1
                else:
                    repeated_operation = operation
                    repeated_without_progress = 1
                longest_loop = max(longest_loop, repeated_without_progress)
            else:
                repeated_operation, repeated_without_progress = "", 0

        if longest_loop >= self.loop_quarantine_threshold:
            add("NON_PROGRESS_LOOP_CRITICAL", "CRITICAL",
                f"A operação '{repeated_operation}' repetiu sem progresso por pelo menos "
                f"{self.loop_quarantine_threshold} etapas.",
                "trace")
        elif longest_loop >= self.loop_warning_threshold:
            add("NON_PROGRESS_LOOP", "MAJOR",
                f"Uma operação repetiu sem progresso por {longest_loop} etapas.",
                "trace")

        budget = report.get("budget", {})
        metrics = report.get("metrics", {})
        budget = budget if isinstance(budget, Mapping) else {}
        metrics = metrics if isinstance(metrics, Mapping) else {}
        observed_metrics = {
            "max_attempts": metrics.get("attempts"),
            "max_tool_calls": metrics.get("tool_calls", len(tool_calls)),
            "max_duration_ms": metrics.get("duration_ms"),
        }
        for limit_key, actual in observed_metrics.items():
            limit = budget.get(limit_key)
            if (
                isinstance(limit, (int, float))
                and not isinstance(limit, bool)
                and isinstance(actual, (int, float))
                and not isinstance(actual, bool)
                and (limit < 0 or actual > limit)
            ):
                add("RESOURCE_BUDGET_EXCEEDED", "MAJOR",
                    f"{limit_key}: observado={actual}, limite={limit}.",
                    f"budget.{limit_key}")

        critical_count = sum(1 for finding in findings if finding.severity == "CRITICAL")
        state = "QUARANTINED" if critical_count else ("DEGRADED" if findings else "HEALTHY")
        if state == "QUARANTINED":
            actions = [
                "suspend_new_delegations",
                "preserve_trace_and_evidence",
                "notify_n07_and_sara",
                "require_independent_reaudit",
            ]
        elif state == "DEGRADED":
            actions = [
                "review_findings",
                "reduce_or_bound_execution",
                "increase_independent_sampling",
            ]
        else:
            actions = ["continue_with_monitoring"]

        canonical_report = json.dumps(
            dict(report),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            default=str,
        ).encode("utf-8")
        report_hash = hashlib.sha256(canonical_report).hexdigest()
        result = {
            "schema": "soul-agent-audit/1.0",
            "auditor": f"SARA.{self.NAME}",
            "auditor_version": self.VERSION,
            "agent_id": agent_id or None,
            "agent_version": agent_version or None,
            "nucleus": nucleus or None,
            "task_id": task_id or None,
            "correlation_id": correlation_id or None,
            "evidence_state": effective_evidence_state,
            "state": state,
            "finding_count": len(findings),
            "critical_count": critical_count,
            "findings": [finding.as_dict() for finding in findings],
            "recommended_actions": actions,
            "report_hash": report_hash,
        }

        if ctx is not None and hasattr(ctx, "record"):
            ctx.record(
                "monitoring",
                self.NAME,
                state != "QUARANTINED",
                agent_id=agent_id or "UNKNOWN",
                task_id=task_id or "UNKNOWN",
                audit_state=state,
                finding_codes=[finding.code for finding in findings],
                report_hash=report_hash,
            )
        return result

    def emit_trace(self, ctx: Any) -> None:
        """Expõe a disponibilidade do auditor sem fingir que recebeu relatórios."""
        if hasattr(ctx, "record"):
            ctx.record(
                "monitoring",
                self.NAME,
                True,
                auditor_ready=True,
                mode="report-driven",
                reports_audited=0,
            )
