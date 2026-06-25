"""Rule-based recovery controller for failed chart interactions."""

from __future__ import annotations

import os
from typing import Any, Callable, Dict, Optional

from newAgent.src.utils.vlm_client import VLMClient


LLMRecoveryCallable = Callable[[Dict[str, Any]], Dict[str, Any]]


class RecoveryController:
    """Create retry hints from verifier feedback without being trainable."""

    def __init__(
        self,
        *,
        use_llm: Optional[bool] = None,
        llm_client: Optional[Any] = None,
        llm_fn: Optional[LLMRecoveryCallable] = None,
        override_confidence_threshold: float = 0.7,
    ) -> None:
        self.use_llm = self._resolve_use_llm(use_llm)
        self.llm_client = llm_client
        self.llm_fn = llm_fn
        self.override_confidence_threshold = override_confidence_threshold

    def suggest(
        self,
        verification: Optional[Dict[str, Any]],
        *,
        action: Optional[Dict[str, Any]] = None,
        execution_result: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        rule_recovery = self._rule_suggest(
            verification,
            action=action,
            execution_result=execution_result,
        )
        return self._apply_llm_recovery(
            rule_recovery,
            verification=verification,
            action=action,
            execution_result=execution_result,
        )

    def _rule_suggest(
        self,
        verification: Optional[Dict[str, Any]],
        *,
        action: Optional[Dict[str, Any]] = None,
        execution_result: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        verification = dict(verification or {})
        details = dict(verification.get("details") or {})
        if verification.get("status") == "success":
            return {
                "should_retry": False,
                "strategy": "none",
                "retry_scope": "done",
                "hints": [],
            }

        hints: list[str] = []
        strategy = "retry_with_feedback"
        failure_type = "verification_failed"
        retry_scope = "policy"
        action_payload = dict(action or {})
        action_params = dict(details.get("action_params") or action_payload.get("params") or {})
        target_selection_failure = str(action_params.get("target_selection_failure") or "")
        if target_selection_failure == "no_compatible_candidate":
            return {
                "should_retry": True,
                "strategy": "stage1_replan_for_missing_affordance",
                "retry_scope": "stage1",
                "preserve_skill": False,
                "preserve_target": False,
                "hints": [
                    "No compatible target candidate exists for the selected tool; revisit Stage 1 chart understanding, tool choice, or interaction plan."
                ],
                "previous_action": dict(action or {}),
                "verification_status": verification.get("status", "unknown"),
                "verification_score": verification.get("score", 0.0),
                "failure_type": "no_compatible_candidate",
            }
        if details.get("contract_errors"):
            strategy = "repair_action_contract"
            failure_type = "invalid_action_contract"
            retry_scope = "resolver"
            hints.extend(details.get("contract_errors") or [])
        if details.get("result_error") or (execution_result or {}).get("error"):
            strategy = "executor_failure_recovery"
            failure_type = "executor_failure"
            retry_scope = "executor"
            hints.append(str(details.get("result_error") or (execution_result or {}).get("error")))
        overlap_iou = details.get("overlap_iou")
        if overlap_iou is None:
            overlap_iou = details.get("iou")
        if overlap_iou is not None and float(overlap_iou or 0.0) < 0.2:
            strategy = "reground_region"
            failure_type = "low_region_iou"
            retry_scope = "grounding"
            hints.append("Brush overlap is too low; re-run grounding with a larger or shifted bbox.")
        if details.get("success_type") == "tooltip_visible":
            strategy = "reground_hover_point"
            retry_scope = "grounding"
            if details.get("tooltip_visible") and details.get("tooltip_text_match") is False:
                failure_type = "tooltip_wrong_text"
                hints.append("Tooltip appeared but text does not match ground truth; retry on the intended mark or series.")
            else:
                failure_type = "tooltip_not_visible"
                hints.append("Tooltip was not visible; retry with bbox center or nearest mark center.")
        if details.get("success_type") == "click_hit":
            strategy = "reground_click_target"
            retry_scope = "grounding"
            if details.get("click_hit") and details.get("click_executed") is False:
                failure_type = "click_execution_failed"
                retry_scope = "executor"
                hints.append("Click point hit the target bbox but execution failed; retry with a real browser click backend.")
            else:
                failure_type = "click_missed_target"
                hints.append("Click point missed the target bbox; retry with the grounded element bbox center.")
        if details.get("success_type") == "ui_state_change":
            action_payload = dict(action or {})
            is_drag_control = action_payload.get("skill") == "drag_control"
            strategy = "reground_control_drag" if is_drag_control else "reground_click_target"
            retry_scope = "grounding"
            if details.get("ui_state_changed") and details.get("control_state_match") is False:
                failure_type = "wrong_ui_state"
                retry_scope = "policy"
                hints.append("UI state changed but does not match ground truth; clear unexpected controls before retrying target click.")
            else:
                failure_type = "no_ui_state_change"
                if is_drag_control:
                    hints.append("Control drag did not change UI state; recompute slider handle and target end point before retrying.")
                else:
                    hints.append("UI state did not change; retry with the grounded control or legend bbox center.")
        if details.get("success_type") == "region_iou":
            strategy = "reground_region"
            retry_scope = "grounding"
            if details.get("region_state_signal_missing"):
                strategy = "improve_region_state_observation"
                retry_scope = "policy"
                failure_type = "region_state_signal_missing"
                hints.append(
                    "Next observation has no brush extent or selected-count signal; use an adapter/backend that exposes selection state before treating the brush as successful."
                )
            elif details.get("selected_count_match") is False:
                failure_type = "wrong_selected_count"
                hints.append("Selection count does not match ground truth; tighten or shift the brush region.")
            elif details.get("state_diff_state_change_supported") is False:
                failure_type = "no_region_state_change"
            elif failure_type == "verification_failed":
                failure_type = "region_iou_failed"
            if failure_type != "region_state_signal_missing":
                hints.append("Region verifier failed; prefer dense-cluster bbox and add padding.")
        if details.get("success_type") == "target_visible":
            strategy = "adjust_view_navigation"
            failure_type = "target_not_visible"
            retry_scope = "policy"
            hints.append("Target was not visible in the next observation; continue view navigation and verify target_visible_after.")
        if details.get("success_type") == "view_state":
            strategy = "adjust_view_navigation"
            retry_scope = "policy"
            if details.get("failure_type") == "view_state_evidence_missing":
                strategy = "improve_view_state_observation"
                failure_type = "view_state_evidence_missing"
                hints.append(
                    "Action did not produce viewport, axis domain, or view-state evidence; choose a view-capable chart/tool or expose axis domain state before retrying."
                )
            elif details.get("view_changed") and details.get("view_state_match") is False:
                failure_type = "wrong_view_state"
                hints.append("View changed but does not match the expected state; adjust zoom or pan direction.")
            else:
                failure_type = "no_view_state_change"
                hints.append("View state did not change; retry navigation with a stronger or alternative view action.")
        if not hints:
            hints.append("Use verifier feedback and previous action to choose a safer target.")

        return {
            "should_retry": True,
            "strategy": strategy,
            "retry_scope": retry_scope,
            "preserve_skill": retry_scope in {"grounding", "resolver", "executor"},
            "preserve_target": retry_scope in {"grounding", "resolver"},
            "hints": hints,
            "previous_action": dict(action or {}),
            "verification_status": verification.get("status", "unknown"),
            "verification_score": verification.get("score", 0.0),
            "failure_type": failure_type,
        }

    def _resolve_use_llm(self, use_llm: Optional[bool]) -> bool:
        if use_llm is not None:
            return bool(use_llm)
        value = os.getenv("NEWAGENT_RECOVERY_LLM", "").strip().lower()
        return value in {"1", "true", "yes", "on"}

    def _apply_llm_recovery(
        self,
        rule_recovery: Dict[str, Any],
        *,
        verification: Optional[Dict[str, Any]],
        action: Optional[Dict[str, Any]],
        execution_result: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        if not self.use_llm or not rule_recovery.get("should_retry"):
            return rule_recovery

        payload = {
            "role": "Recovery Controller",
            "verification": dict(verification or {}),
            "previous_action": dict(action or {}),
            "execution_result": dict(execution_result or {}),
            "rule_recovery": dict(rule_recovery),
            "instruction": (
                "Diagnose the failure and produce a retry strategy for an interactive chart agent. "
                "Return JSON with failure_type, retry_scope, strategy, preserve_skill, "
                "preserve_target, hints, confidence, and rationale."
            ),
        }
        try:
            if self.llm_fn is not None:
                recovery = self.llm_fn(payload)
            else:
                client = self.llm_client or VLMClient()
                recovery = client.chat(
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                "You are a recovery critic for chart interactions. "
                                "Return only JSON. retry_scope must be one of: policy, grounding, resolver, executor, observer, backend, stage1, done."
                            ),
                        },
                        {"role": "user", "content": str(payload)},
                    ],
                    response_format="json",
                )
        except Exception as exc:
            recovery = {"error": str(exc), "source": "llm_exception"}

        merged = dict(rule_recovery)
        merged["rule_recovery"] = dict(rule_recovery)
        merged["llm_recovery"] = recovery
        if not isinstance(recovery, dict) or recovery.get("error"):
            return merged

        confidence = self._coerce_float(recovery.get("confidence"), default=0.0)
        if confidence < self.override_confidence_threshold and not recovery.get("override_rule_recovery"):
            return merged

        retry_scope = str(recovery.get("retry_scope") or "").strip().lower()
        if retry_scope in {"policy", "grounding", "resolver", "executor", "observer", "backend", "stage1", "done"}:
            merged["retry_scope"] = retry_scope
        for key in ("strategy", "failure_type", "rationale"):
            if recovery.get(key):
                merged[key] = str(recovery.get(key))
        if isinstance(recovery.get("hints"), list):
            merged["hints"] = [str(item) for item in recovery.get("hints") if str(item).strip()]
        for key in ("preserve_skill", "preserve_target"):
            if key in recovery:
                merged[key] = bool(recovery.get(key))
        merged["should_retry"] = retry_scope != "done"
        return merged

    def _coerce_float(self, value: Any, *, default: float) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return default


__all__ = ["RecoveryController"]
