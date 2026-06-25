"""Control and meta-action policy verification."""

from __future__ import annotations

from typing import Any, Dict

from newAgent.src.rl.schema import SkillAction, TaskSpec, VerificationResult


class ControlVerifier:
    """Verify stop and unsupported/capability meta-actions."""

    CAPABILITY_AWARE_META = {
        "request_capability",
        "unsupported",
        "propose_new_skill",
        "decompose_task",
        "ask_human",
        "stage1_replan",
    }

    def verify_stop(
        self,
        *,
        task_spec: TaskSpec,
        action: SkillAction,
        result: Dict[str, Any],
        details: Dict[str, Any],
    ) -> VerificationResult:
        has_answer_requirement = task_spec.success_type == "answer_quality" or bool(
            task_spec.ground_truth.get("expected_answer") or task_spec.ground_truth.get("answer")
        )
        answer = str(action.params.get("answer") or (result.get("result") or {}).get("answer") or "").strip()
        stop_signal = bool((result.get("result") or {}).get("stop") or result.get("success"))
        reasonable = stop_signal and (bool(answer) if has_answer_requirement else True)
        return VerificationResult(
            status="success" if reasonable else "partial" if stop_signal else "fail",
            score=1.0 if reasonable else 0.35 if stop_signal else 0.0,
            details={
                **details,
                "stop_signal": stop_signal,
                "stop_reasonable": reasonable,
                "answer_required": has_answer_requirement,
                "answer": answer,
            },
        )

    def verify_meta_action(
        self,
        *,
        task_spec: TaskSpec,
        action: SkillAction,
        result: Dict[str, Any],
        details: Dict[str, Any],
    ) -> VerificationResult:
        expected_missing = str(task_spec.ground_truth.get("missing_capability") or "").lower()
        provided_missing = str(
            action.params.get("missing_capability")
            or action.params.get("capability")
            or action.params.get("reason")
            or ""
        ).lower()
        capability_awareness = action.skill in self.CAPABILITY_AWARE_META
        if action.skill == "ask_human":
            has_question = bool(str(action.params.get("question") or "").strip())
            return VerificationResult(
                status="partial" if has_question else "fail",
                score=0.5 if has_question else 0.0,
                details={
                    **details,
                    "capability_awareness": True,
                    "human_feedback_requested": has_question,
                    "meta_action_match": has_question,
                },
            )
        if action.skill == "stage1_replan":
            has_summary = bool(str(action.params.get("failure_summary") or "").strip())
            return VerificationResult(
                status="partial" if has_summary else "fail",
                score=0.55 if has_summary else 0.0,
                details={
                    **details,
                    "capability_awareness": True,
                    "global_replan_requested": has_summary,
                    "meta_action_match": has_summary,
                },
            )
        if expected_missing:
            matched = expected_missing in provided_missing
            score = 0.65 if matched else 0.2
            status = "partial" if matched else "fail"
        else:
            matched = capability_awareness
            score = 0.45 if capability_awareness else 0.1
            status = "partial" if capability_awareness else "fail"
        return VerificationResult(
            status=status,
            score=score,
            details={
                **details,
                "capability_awareness": capability_awareness,
                "expected_missing_capability": expected_missing,
                "meta_action_match": matched,
            },
        )


__all__ = ["ControlVerifier"]
