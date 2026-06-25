"""Element-level policy verification."""

from __future__ import annotations

from typing import Any, Dict

from newAgent.src.rl.schema import SkillAction, TaskSpec, VerificationResult
from newAgent.src.verification.base import (
    action_point,
    executed_point_from_result,
    point_in_bbox,
    target_bbox_from_ground_truth,
)


class ElementVerifier:
    """Verify element-centric actions such as clicks."""

    def verify_click_hit(
        self,
        *,
        task_spec: TaskSpec,
        action: SkillAction,
        result: Dict[str, Any],
        details: Dict[str, Any],
    ) -> VerificationResult:
        target_bbox = target_bbox_from_ground_truth(task_spec.ground_truth)
        requested_click_point = action_point(action.params)
        executed_click_point = executed_point_from_result(result)
        click_point = executed_click_point or requested_click_point
        click_point_source = "execution_result" if executed_click_point else "action_params"
        hit = bool(target_bbox and click_point and point_in_bbox(click_point, target_bbox))
        click_executed = bool(result.get("success"))
        success = hit and click_executed
        merged_details = {
            **details,
            "target_bbox": target_bbox,
            "click_point": click_point,
            "requested_click_point": requested_click_point,
            "executed_click_point": executed_click_point,
            "click_point_source": click_point_source if click_point else None,
            "click_hit": hit,
            "click_executed": click_executed,
            "click_hit_success": success,
            "success_strength": "strong" if success else "none",
        }
        if success:
            score = 1.0
            return VerificationResult(status="success", score=score, details=merged_details)
        score = 0.25 if hit else 0.0
        return VerificationResult(status="fail", score=score, details=merged_details)

    def verify_tooltip_visible(
        self,
        *,
        task_spec: TaskSpec,
        action: SkillAction,
        result: Dict[str, Any],
        details: Dict[str, Any],
    ) -> VerificationResult:
        target_bbox = target_bbox_from_ground_truth(task_spec.ground_truth)
        requested_hover_point = action_point(action.params)
        executed_hover_point = executed_point_from_result(result)
        hover_point = executed_hover_point or requested_hover_point
        hover_point_source = "execution_result" if executed_hover_point else "action_params"
        target_hit = bool(target_bbox and hover_point and point_in_bbox(hover_point, target_bbox))
        result_payload = result.get("result") or {}
        state_diff = dict(details.get("state_diff") or {})
        tooltip_after = dict(state_diff.get("tooltip_after") or {})
        explicit_next = bool((state_diff.get("metadata") or {}).get("explicit_next_observation"))
        tooltip_source = "execution_result"
        if explicit_next:
            visible = tooltip_after.get("visible") if tooltip_after else False
            text = str(tooltip_after.get("text") or "") if tooltip_after else ""
            tooltip_source = "state_diff.tooltip_after"
        else:
            visible = result_payload.get("tooltip_visible")
            if visible is None:
                visible = result_payload.get("visible")
            text = str(result_payload.get("tooltip_text") or result_payload.get("text") or "")
        if visible is None and tooltip_after:
            visible = tooltip_after.get("visible")
            tooltip_source = "state_diff.tooltip_after"
        if not text and tooltip_after:
            text = str(tooltip_after.get("text") or "")
            tooltip_source = "state_diff.tooltip_after"
        expected_text = str(task_spec.ground_truth.get("tooltip_text") or task_spec.ground_truth.get("expected_tooltip") or "")
        text_match = expected_text.lower() in text.lower() if expected_text else bool(text) or bool(visible)
        target_requirement_satisfied = target_hit if target_bbox else True
        success = bool(visible) and text_match and target_requirement_satisfied
        return VerificationResult(
            status="success" if success else "fail",
            score=1.0 if success else 0.0,
            details={
                **details,
                "target_bbox": target_bbox,
                "hover_point": hover_point,
                "requested_hover_point": requested_hover_point,
                "executed_hover_point": executed_hover_point,
                "hover_point_source": hover_point_source if hover_point else None,
                "hover_target_hit": target_hit if target_bbox else None,
                "tooltip_visible": bool(visible),
                "tooltip_text": text,
                "tooltip_source": tooltip_source,
                "expected_tooltip": expected_text,
                "tooltip_text_match": text_match,
                "success_strength": "strong" if success else "none",
            },
        )

    def verify_ui_state_change(
        self,
        *,
        task_spec: TaskSpec,
        action: SkillAction,
        result: Dict[str, Any],
        details: Dict[str, Any],
    ) -> VerificationResult:
        result_payload = result.get("result") or {}
        state_diff = dict(details.get("state_diff") or {})
        explicit_next = bool((state_diff.get("metadata") or {}).get("explicit_next_observation"))
        ui_state_source = "execution_result"
        if explicit_next:
            changed = self._ui_state_changed_from_diff(state_diff)
            ui_state_source = "state_diff"
        else:
            changed = result_payload.get("ui_state_changed")
            if changed is None:
                changed = result_payload.get("state_changed")
            if changed is None and state_diff:
                changed = self._ui_state_changed_from_diff(state_diff) or state_diff.get("changed")
                ui_state_source = "state_diff"
        if changed is None:
            changed = False
        changed = bool(changed)
        expected_control_state = task_spec.ground_truth.get("control_state")
        if explicit_next:
            actual_control_state = state_diff.get("control_state_after")
            control_state_source = "state_diff.control_state_after"
        else:
            actual_control_state = (
                result_payload.get("control_state")
                or result_payload.get("ui_state")
                or state_diff.get("control_state_after")
            )
            control_state_source = "execution_result" if result_payload.get("control_state") or result_payload.get("ui_state") else "state_diff.control_state_after"
        control_state_match = True
        if isinstance(expected_control_state, dict):
            control_state_match = self._matches_expected_state(actual_control_state, expected_control_state)
        execution_fallback = (
            not task_spec.ground_truth
            and bool(result.get("success"))
            and control_state_match
        )
        strong_success = changed and control_state_match
        weak_success = bool(execution_fallback)
        success_strength = "strong" if strong_success else ("weak" if weak_success else "none")
        if strong_success:
            status = "success"
            score = 1.0
        elif weak_success:
            status = "partial"
            score = 0.45
        else:
            status = "fail"
            score = 0.0
        return VerificationResult(
            status=status,
            score=score,
            details={
                **details,
                "ui_state_changed": changed,
                "ui_state_source": ui_state_source,
                "ui_state_execution_fallback": execution_fallback,
                "expected_control_state": expected_control_state,
                "actual_control_state": actual_control_state,
                "control_state_source": control_state_source,
                "control_state_match": control_state_match,
                "success_strength": success_strength,
            },
        )

    def _ui_state_changed_from_diff(self, state_diff: Dict[str, Any]) -> bool:
        return any(
            [
                state_diff.get("selected_count_changed"),
                state_diff.get("control_state_changed"),
                state_diff.get("mark_state_changed"),
            ]
        )

    def _matches_expected_state(self, actual: Any, expected: Dict[str, Any]) -> bool:
        if not isinstance(actual, dict):
            return False
        for key, expected_value in expected.items():
            if key not in actual:
                return False
            actual_value = actual.get(key)
            if isinstance(expected_value, dict):
                if not self._matches_expected_state(actual_value, expected_value):
                    return False
                continue
            if isinstance(expected_value, list):
                if not isinstance(actual_value, list):
                    return False
                if sorted(str(item) for item in actual_value) != sorted(str(item) for item in expected_value):
                    return False
                continue
            if actual_value != expected_value:
                return False
        return True


__all__ = ["ElementVerifier"]
