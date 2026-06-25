"""Analysis and answer-oriented policy verification."""

from __future__ import annotations

from typing import Any, Dict

from newAgent.src.rl.schema import SkillAction, TaskSpec, VerificationResult


class AnalysisVerifier:
    """Verify analysis-only steps and final answer/stop actions."""

    def verify_answer_quality(
        self,
        *,
        task_spec: TaskSpec,
        action: SkillAction,
        result: Dict[str, Any],
        details: Dict[str, Any],
    ) -> VerificationResult:
        expected = str(
            task_spec.ground_truth.get("expected_answer")
            or task_spec.ground_truth.get("answer")
            or ""
        ).strip()
        answer = str(
            action.params.get("answer")
            or (result.get("result") or {}).get("answer")
            or (result.get("result") or {}).get("text")
            or ""
        ).strip()
        if not answer and action.skill == "vision_analyze" and result.get("success"):
            answer = str((result.get("result") or {}).get("summary") or "analysis_completed").strip()

        if expected:
            match_mode = str(task_spec.ground_truth.get("match", "contains")).lower()
            if match_mode == "exact":
                matched = answer.lower() == expected.lower()
            else:
                matched = expected.lower() in answer.lower()
            score = 1.0 if matched else 0.0
            status = "success" if matched else "fail"
        else:
            matched = bool(answer) and bool(result.get("success", action.skill == "stop"))
            score = 0.7 if matched else 0.0
            status = "success" if matched else "fail"

        return VerificationResult(
            status=status,
            score=score,
            details={
                **details,
                "expected_answer": expected,
                "answer": answer,
                "answer_match": matched,
                "answer_match_mode": task_spec.ground_truth.get("match", "contains"),
            },
        )


__all__ = ["AnalysisVerifier"]
