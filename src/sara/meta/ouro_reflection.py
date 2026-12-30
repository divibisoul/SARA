"""Bounded original Ouro-Loop pattern analysis over real governance outcomes.

F: final governance owns the decision, the committee owns its reflection.
P: repeated observed reversals produce review evidence, not authorization.
L: source identity/correlation/window must be explicit; no cross-proposal mixing.
R: retain bounded metadata, dedup replay, never execute Ouro shell/config paths.
"""
from __future__ import annotations

from collections import OrderedDict, deque
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import threading
from typing import Any

OURO_SOURCE_PIN = "52f97e22dc2a72a45ffa025d452ea02c58cb6b94"
OURO_FRAMEWORK_SHA256 = "d55cbe7228c8f58e54a6f097b9db5a0cbd0505cafa8af2facf9fc1fdef854203"
MAX_PROPOSALS = 64
MAX_HISTORY = 32
MAX_PROPOSAL_BYTES = 256 * 1024


# Verified exact narrow source extract; no dynamic execution or framework import.
OURO_EXCERPT_SHA256 = "a575408a9cd9ee491d3dde87b59c232cdbcdc07b2d33f5bdb6fbc9fa959d84b7"

def _original_pattern_function():
    source=Path(__file__).with_name("_ouro_native_pattern.py")
    if hashlib.sha256(source.read_bytes()).hexdigest()!=OURO_EXCERPT_SHA256:
        raise ValueError("OURO_EXCERPT_DIGEST_MISMATCH")
    from sara.meta._ouro_native_pattern import detect_patterns,MAX_RETRY_BEFORE_ESCALATE
    return detect_patterns,MAX_RETRY_BEFORE_ESCALATE


class OuroGovernanceReflection:
    def __init__(self) -> None:
        self.enabled = os.getenv("SARA_OURO_REFLECTION", "").strip() == "1"
        self._secret = secrets.token_bytes(32)
        self._history: OrderedDict[str, deque[dict]] = OrderedDict()
        self._lock = threading.RLock()
        self._configuration_epoch = 0
        self._evicted_proposals = 0

    def _base(self, status: str) -> dict:
        return {"status": status, "source_pin": OURO_SOURCE_PIN,
                "source_sha256": OURO_FRAMEWORK_SHA256, "excerpt_sha256": OURO_EXCERPT_SHA256,
                "scope": "PROCESS_LOCAL_SAME_PROPOSAL_METADATA_NOT_USER_ISOLATION_OR_AUTHORIZATION",
                "advisory_only": True, "file_gates_evaluated": False,
                "review_recommended": False}

    def describe(self) -> dict:
        with self._lock:
            return {**self._base("CONFIGURED" if self.enabled else "OPTION_DISABLED"),
                    "max_proposals": MAX_PROPOSALS, "max_observations_per_proposal": MAX_HISTORY,
                    "configuration_epoch": self._configuration_epoch,
                    "evicted_proposal_windows": self._evicted_proposals,
                    "durability": "PROCESS_ONLY"}

    def advance_configuration(self) -> None:
        # Member changes open a new comparison epoch; old windows are retained
        # until normal bounded eviction, never silently combined with new votes.
        with self._lock:
            self._configuration_epoch += 1

    def _identity(self, raw: bytes) -> str:
        return hmac.new(self._secret, raw, hashlib.sha256).hexdigest()

    def observe(self, proposal: dict, accepted: bool, reasons: list[str], correlation_id: str | None) -> dict:
        if not self.enabled:
            return self._base("OPTION_DISABLED")
        if not isinstance(correlation_id, str) or not correlation_id.strip() or len(correlation_id) > 512:
            return self._base("UNSCOPED_NO_OBSERVATION")
        try:
            raw = json.dumps(proposal, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode()
            if len(raw) > MAX_PROPOSAL_BYTES:
                return self._base("PROPOSAL_BOUND_EXCEEDED")
            if accepted != (not reasons):
                raise ValueError("OURO_GOVERNANCE_OUTCOME_INCONSISTENT")
            if any(r not in {"committee_rejected", "compliance_rejected", "radar_below_threshold"} for r in reasons):
                raise ValueError("OURO_UNKNOWN_GOVERNANCE_GATE")
            correlation = self._identity(b"correlation\0" + correlation_id.encode())
            verdict = "PASS" if accepted else "FAIL"
            stage = "governance:" + ("accepted" if accepted else "+".join(sorted(reasons)))
            with self._lock:
                epoch = self._configuration_epoch
                key = self._identity(b"proposal\0" + str(epoch).encode() + b"\0" + raw)
                existing = self._history.get(key)
                history = list(existing or ())
                matching = next((e for e in history if e["correlation"] == correlation), None)
                if matching is not None and (matching["stage"] != stage or matching["verdict"] != verdict):
                    return self._base("CORRELATION_CONFLICT_NO_NEW_OBSERVATION")
                if matching is None:
                    history.append({"correlation": correlation, "stage": stage, "verdict": verdict})
                bounded = history[-MAX_HISTORY:]
                # Preserve actual outcome independently of whether the
                # optional observer is currently available. No invented signal.
                if matching is None:
                    self._history[key] = deque(bounded, maxlen=MAX_HISTORY)
                    self._history.move_to_end(key)
                    if len(self._history) > MAX_PROPOSALS:
                        self._history.popitem(last=False)
                        self._evicted_proposals += 1
                receipt = self._base("REPLAY_NO_NEW_OBSERVATION" if matching else "OBSERVED")
                receipt.update({"configuration_epoch": epoch, "observations_in_window": len(bounded),
                                "window_at_capacity": len(bounded) == MAX_HISTORY,
                                "dedup_scope": "retained_window_only"})
                try:
                    detect, escalate_threshold = _original_pattern_function()
                    # Never provide the digests, proposal, user data or synthetic
                    # file gate signals to upstream pattern analysis.
                    projected = [{"stage": e["stage"], "verdict": e["verdict"]} for e in bounded]
                    patterns = detect(projected)
                    review = bool(patterns["stuck_loop"] or patterns["consecutive_failures"] >= escalate_threshold)
                except Exception as exc:
                    receipt.update({"status":"UNCONFIRMED", "failure_type":type(exc).__name__})
                    return receipt
                receipt.update({"observations_in_window": len(bounded),
                                "window_at_capacity": len(bounded) == MAX_HISTORY,
                                "patterns": patterns, "stage": stage,
                                "observed_verdict": verdict, "review_recommended": review,
                                "review_basis": "OURO_RECURRING_FAILURE_PATTERN" if review else "NO_ESCALATION_PATTERN",
                                "dedup_scope": "retained_window_only"})
                return receipt
        except Exception as exc:
            result = self._base("UNCONFIRMED")
            result["failure_type"] = type(exc).__name__
            return result
