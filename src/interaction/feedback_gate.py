"""Feedback gate for verified interaction refinement."""

from __future__ import annotations

from typing import Any, Dict

from newAgent.src.interaction.models import FeedbackGateResult


class FeedbackGate:
    """Route verification feedback after each executed interaction."""

    def __init__(self, *, max_auto_retries: int = 2, low_confidence_threshold: float = 0.35) -> None:
        self.max_auto_retries = max_auto_retries
        self.low_confidence_threshold = low_confidence_threshold

    def decide(
        self,
        *,
        verification: Dict[str, Any],
        recovery: Dict[str, Any],
        retry_count: int,
    ) -> FeedbackGateResult:
        verification = dict(verification or {})
        recovery = dict(recovery or {})
        status = str(verification.get("status") or "")
        score = self._float(verification.get("score"), default=0.0)
        retry_scope = str(recovery.get("retry_scope") or "")
        if status == "success":
            return FeedbackGateResult(
                decision="success",
                retry_scope="done",
                reason="Verifier reported success.",
                confidence=max(score, 1.0),
                retry_count=retry_count,
                metadata={"source": "FeedbackGate"},
            )
        if retry_scope == "stage1":
            return FeedbackGateResult(
                decision="stage1_replan",
                retry_scope=retry_scope,
                reason="Recovery requested global replanning.",
                confidence=score,
                retry_count=retry_count,
                metadata={"source": "FeedbackGate"},
            )
        if not recovery.get("should_retry"):
            return FeedbackGateResult(
                decision="abort",
                retry_scope=retry_scope,
                reason="Recovery marked the failure as non-retryable.",
                confidence=score,
                retry_count=retry_count,
                metadata={"source": "FeedbackGate"},
            )
        if retry_count >= self.max_auto_retries or score < self.low_confidence_threshold:
            return FeedbackGateResult(
                decision="ask_human",
                retry_scope=retry_scope,
                ask_human=True,
                reason="Low confidence or repeated failure requires human feedback.",
                confidence=score,
                retry_count=retry_count,
                metadata={"source": "FeedbackGate"},
            )
        return FeedbackGateResult(
            decision="auto_retry",
            retry_scope=retry_scope,
            reason="Failure is retryable within the automatic retry budget.",
            confidence=score,
            retry_count=retry_count,
            metadata={"source": "FeedbackGate"},
        )

    def _float(self, value: Any, *, default: float) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return default


__all__ = ["FeedbackGate"]
