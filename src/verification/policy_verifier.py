"""Policy action verification for training traces."""

from __future__ import annotations

import os
from typing import Any, Callable, Dict, Optional

from newAgent.src.policy import validate_skill_params
from newAgent.src.rl.schema import SkillAction, TaskSpec, VerificationResult, is_meta_action, skill_group
from newAgent.src.utils.vlm_client import VLMClient
from newAgent.src.verification.analysis_verifier import AnalysisVerifier
from newAgent.src.verification.control_verifier import ControlVerifier
from newAgent.src.verification.element_verifier import ElementVerifier
from newAgent.src.verification.region_verifier import RegionVerifier
from newAgent.src.verification.view_verifier import ViewVerifier


LLMCriticCallable = Callable[[Dict[str, Any]], Dict[str, Any]]


class PolicyVerifier:
    """Verify one parsed policy action and its execution result."""

    CAPABILITY_AWARE_META = {"request_capability", "unsupported", "propose_new_skill", "decompose_task"}

    def __init__(
        self,
        *,
        use_llm: Optional[bool] = None,
        llm_client: Optional[Any] = None,
        llm_fn: Optional[LLMCriticCallable] = None,
        override_confidence_threshold: float = 0.75,
    ) -> None:
        self.analysis_verifier = AnalysisVerifier()
        self.control_verifier = ControlVerifier()
        self.element_verifier = ElementVerifier()
        self.region_verifier = RegionVerifier()
        self.view_verifier = ViewVerifier()
        self.use_llm = self._resolve_use_llm(use_llm)
        self.llm_client = llm_client
        self.llm_fn = llm_fn
        self.override_confidence_threshold = override_confidence_threshold

    def verify(
        self,
        *,
        task_spec: TaskSpec,
        action: SkillAction,
        result: Optional[Dict[str, Any]] = None,
        state_diff: Optional[Dict[str, Any]] = None,
        step_index: int = 0,
    ) -> VerificationResult:
        rule_result = self._rule_verify(
            task_spec=task_spec,
            action=action,
            result=result,
            state_diff=state_diff,
            step_index=step_index,
        )
        return self._apply_llm_critic(
            rule_result,
            task_spec=task_spec,
            action=action,
            result=result,
            state_diff=state_diff,
            step_index=step_index,
        )

    def _rule_verify(
        self,
        *,
        task_spec: TaskSpec,
        action: SkillAction,
        result: Optional[Dict[str, Any]] = None,
        state_diff: Optional[Dict[str, Any]] = None,
        step_index: int = 0,
    ) -> VerificationResult:
        result = dict(result or {})
        state_diff_payload = dict(state_diff or {})
        contract_check = validate_skill_params(action.skill, action.params)
        details = {
            "task_id": task_spec.task_id,
            "task_level": task_spec.task_level,
            "success_type": task_spec.success_type,
            "step_index": step_index,
            "skill": action.skill,
            "action_params": dict(action.params or {}),
            "action_group": skill_group(action.skill),
            "is_meta_action": is_meta_action(action.skill),
            "action_validity": bool(contract_check["valid"]),
            "contract_errors": list(contract_check.get("errors") or []),
            "execution_success": bool(result.get("success")),
            "state_diff": state_diff_payload,
            "state_changed": bool(state_diff_payload.get("changed")),
            "capability_awareness": action.skill in self.CAPABILITY_AWARE_META,
            "result_error": result.get("error"),
        }

        if not contract_check["valid"]:
            return VerificationResult(status="fail", score=0.0, details=details)

        if action.skill == "invalid_action":
            return VerificationResult(status="fail", score=0.0, details=details)

        if is_meta_action(action.skill):
            return self.control_verifier.verify_meta_action(
                task_spec=task_spec,
                action=action,
                result=result,
                details=details,
            )

        if action.skill == "stop":
            if task_spec.success_type == "answer_quality":
                return self.analysis_verifier.verify_answer_quality(
                    task_spec=task_spec,
                    action=action,
                    result=result,
                    details=details,
                )
            return self.control_verifier.verify_stop(
                task_spec=task_spec,
                action=action,
                result=result,
                details=details,
            )

        if task_spec.success_type == "answer_quality" and action.skill == "vision_analyze":
            return self.analysis_verifier.verify_answer_quality(
                task_spec=task_spec,
                action=action,
                result=result,
                details=details,
            )

        if task_spec.success_type == "click_hit" and action.skill == "click":
            return self.element_verifier.verify_click_hit(
                task_spec=task_spec,
                action=action,
                result=result,
                details=details,
            )

        if task_spec.success_type == "tooltip_visible" and action.skill == "hover":
            return self.element_verifier.verify_tooltip_visible(
                task_spec=task_spec,
                action=action,
                result=result,
                details=details,
            )

        if task_spec.success_type == "ui_state_change" and action.skill in {"click", "hover", "drag_control"}:
            return self.element_verifier.verify_ui_state_change(
                task_spec=task_spec,
                action=action,
                result=result,
                details=details,
            )

        if task_spec.success_type == "region_iou" and action.skill == "vision_brush":
            return self.region_verifier.verify_region_iou(
                task_spec=task_spec,
                action=action,
                result=result,
                details=details,
            )

        if task_spec.success_type == "target_visible":
            return self.view_verifier.verify_target_visible(
                task_spec=task_spec,
                action=action,
                result=result,
                details=details,
            )

        if task_spec.success_type == "view_state" and action.skill in {"scroll", "zoom", "pan", "drag_control", "vision_brush"}:
            return self.view_verifier.verify_view_state(
                task_spec=task_spec,
                action=action,
                result=result,
                details=details,
            )

        if task_spec.success_type == "view_state":
            return VerificationResult(
                status="fail",
                score=0.0,
                details={
                    **details,
                    "failure_type": "view_state_unsupported_action",
                    "expected_success_type": "view_state",
                    "view_changed": False,
                },
            )

        partial = self._verify_intermediate_action(
            task_spec=task_spec,
            action=action,
            result=result,
            details=details,
        )
        if partial is not None:
            return partial

        if result.get("success"):
            return VerificationResult(status="success", score=1.0, details=details)

        return VerificationResult(status="fail", score=0.0, details=details)

    def _resolve_use_llm(self, use_llm: Optional[bool]) -> bool:
        if use_llm is not None:
            return bool(use_llm)
        value = os.getenv("NEWAGENT_VERIFIER_LLM", "").strip().lower()
        return value in {"1", "true", "yes", "on"}

    def _apply_llm_critic(
        self,
        rule_result: VerificationResult,
        *,
        task_spec: TaskSpec,
        action: SkillAction,
        result: Optional[Dict[str, Any]],
        state_diff: Optional[Dict[str, Any]],
        step_index: int,
    ) -> VerificationResult:
        if not self.use_llm:
            return rule_result

        payload = {
            "role": "Verifier/Critic Agent",
            "task_spec": task_spec.to_dict(),
            "action": action.to_dict(),
            "execution_result": dict(result or {}),
            "state_diff": dict(state_diff or {}),
            "rule_verification": rule_result.to_dict(),
            "step_index": step_index,
            "instruction": (
                "Judge whether the chart interaction achieved the task. "
                "Return JSON with status, score, confidence, failure_type, rationale, "
                "and optional recovery_hints. Prefer concrete DOM/state/screenshot evidence."
            ),
        }
        try:
            if self.llm_fn is not None:
                critic = self.llm_fn(payload)
            else:
                client = self.llm_client or VLMClient()
                critic = client.chat(
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                "You are a verifier/critic for an interactive chart agent. "
                                "Return only a compact JSON object. "
                                "Allowed status values: success, partial, fail, unknown."
                            ),
                        },
                        {"role": "user", "content": str(payload)},
                    ],
                    response_format="json",
                )
        except Exception as exc:
            critic = {"error": str(exc), "source": "llm_exception"}

        merged_details = dict(rule_result.details)
        merged_details["rule_verification"] = rule_result.to_dict()
        merged_details["llm_critic"] = critic
        if not isinstance(critic, dict) or critic.get("error"):
            return VerificationResult(status=rule_result.status, score=rule_result.score, details=merged_details)

        confidence = self._coerce_float(critic.get("confidence"), default=0.0)
        status = str(critic.get("status") or "").strip().lower()
        if status not in {"success", "partial", "fail", "unknown"}:
            return VerificationResult(status=rule_result.status, score=rule_result.score, details=merged_details)

        should_override = confidence >= self.override_confidence_threshold or bool(critic.get("override_rule_result"))
        if not should_override:
            return VerificationResult(status=rule_result.status, score=rule_result.score, details=merged_details)

        score = self._coerce_float(critic.get("score"), default=rule_result.score)
        return VerificationResult(status=status, score=score, details=merged_details)

    def _coerce_float(self, value: Any, *, default: float) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return default

    def _verify_intermediate_action(
        self,
        *,
        task_spec: TaskSpec,
        action: SkillAction,
        result: Dict[str, Any],
        details: Dict[str, Any],
    ) -> Optional[VerificationResult]:
        if not task_spec.ground_truth:
            return None
        expected_final_skills = {
            "tooltip_visible": {"hover"},
            "click_hit": {"click"},
            "ui_state_change": {"click", "hover", "drag_control"},
            "region_iou": {"vision_brush"},
            "view_state": {"scroll", "zoom", "pan", "drag_control"},
            "target_visible": {"scroll", "zoom", "pan", "locate_region", "vision_analyze"},
        }
        final_skills = expected_final_skills.get(task_spec.success_type)
        if not final_skills or action.skill in final_skills:
            return None
        score = 0.35 if result.get("success") else 0.0
        status = "partial" if result.get("success") else "fail"
        return VerificationResult(
            status=status,
            score=score,
            details={
                **details,
                "intermediate_action": True,
                "expected_final_skills": sorted(final_skills),
            },
        )


__all__ = ["PolicyVerifier"]
