"""View/navigation-oriented policy verification."""

from __future__ import annotations

from typing import Any, Dict, Optional

from newAgent.src.rl.schema import SkillAction, TaskSpec, VerificationResult


class ViewVerifier:
    """Verify viewport and target-visibility outcomes."""

    def verify_target_visible(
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
        if explicit_next:
            visible = self._bool_or_none(state_diff.get("target_visible_after"))
            visible_source = "state_diff.target_visible_after"
        else:
            visible = self._bool_or_none(result_payload.get("target_visible"))
            visible_source = "execution_result.target_visible"
            if visible is None:
                visible = self._bool_or_none(result_payload.get("visible"))
                visible_source = "execution_result.visible"
            if visible is None and (result_payload.get("target_bbox") or result_payload.get("bbox")):
                visible = True
                visible_source = "execution_result.target_bbox"
            if visible is None:
                visible = self._bool_or_none(state_diff.get("target_visible_after"))
                visible_source = "state_diff.target_visible_after"
        if visible is None:
            visible = False
            visible_source = "missing_actual_signal"
        expected_visible = self._bool_or_none(task_spec.ground_truth.get("target_visible"))
        if expected_visible is None:
            expected_visible = True
        visible_match = visible == expected_visible
        score = 1.0 if visible_match else 0.0
        return VerificationResult(
            status="success" if visible_match else "fail",
            score=score,
            details={
                **details,
                "target_visible": visible,
                "target_visible_source": visible_source,
                "expected_target_visible": expected_visible,
                "target_visible_match": visible_match,
            },
        )

    def verify_view_state(
        self,
        *,
        task_spec: TaskSpec,
        action: SkillAction,
        result: Dict[str, Any],
        details: Dict[str, Any],
    ) -> VerificationResult:
        result_payload = result.get("result") or {}
        state_diff = dict(details.get("state_diff") or {})
        summary_changes = dict(state_diff.get("summary_changes") or {})
        view_state_changed = "view_state" in summary_changes
        explicit_next = bool((state_diff.get("metadata") or {}).get("explicit_next_observation"))
        view_changed_source = "execution_result"
        if explicit_next:
            changed = state_diff.get("viewport_changed") or state_diff.get("axis_domain_changed") or view_state_changed
            view_changed_source = "state_diff"
        else:
            changed = result_payload.get("view_changed")
            if changed is None:
                if action.skill == "scroll":
                    changed = result_payload.get("scroll_changed")
                elif action.skill == "zoom":
                    changed = result_payload.get("zoom_changed")
                elif action.skill == "pan":
                    changed = result_payload.get("pan_changed")
            if changed is None and state_diff:
                changed = state_diff.get("viewport_changed") or state_diff.get("axis_domain_changed") or view_state_changed
                view_changed_source = "state_diff"
            if changed is None:
                changed = bool(result.get("success")) and action.skill in {"scroll", "zoom", "pan", "drag_control"}
        changed = bool(changed)
        expected_view_state = self._expected_view_state(task_spec.ground_truth)
        actual_view_state = self._actual_view_state(result_payload, state_diff, prefer_state_diff=explicit_next)
        view_state_match = True
        if expected_view_state:
            view_state_match = self._matches_expected_state(actual_view_state, expected_view_state)
        interval_match = self._matches_target_time_interval(action, actual_view_state)
        if interval_match:
            view_state_match = view_state_match and bool(interval_match["match"])
        success = changed and view_state_match
        score = 1.0 if success else 0.0
        failure_type = ""
        if not success:
            failure_type = "view_state_evidence_missing" if not changed else "view_state_mismatch"
        return VerificationResult(
            status="success" if success else "fail",
            score=score,
            details={
                **details,
                "failure_type": failure_type,
                "view_changed": changed,
                "view_changed_source": view_changed_source,
                "view_skill": action.skill,
                "expected_view_state": expected_view_state,
                "actual_view_state": actual_view_state,
                "view_state_match": view_state_match,
                "target_time_interval_match": interval_match,
            },
        )

    def _bool_or_none(self, value: Any) -> Optional[bool]:
        if value is None:
            return None
        return bool(value)

    def _expected_view_state(self, ground_truth: Dict[str, Any]) -> Dict[str, Any]:
        expected = dict(ground_truth.get("view_state") or {})
        if "axis_domain" in ground_truth:
            expected.setdefault("axis_domain", ground_truth.get("axis_domain"))
        if "viewport" in ground_truth:
            expected.setdefault("viewport", ground_truth.get("viewport"))
        return expected

    def _actual_view_state(
        self,
        result_payload: Dict[str, Any],
        state_diff: Dict[str, Any],
        *,
        prefer_state_diff: bool = False,
    ) -> Dict[str, Any]:
        actual = {} if prefer_state_diff else dict(result_payload.get("view_state") or {})
        view_state_change = dict((state_diff.get("summary_changes") or {}).get("view_state") or {})
        view_state_after = view_state_change.get("after")
        if prefer_state_diff and isinstance(view_state_after, dict):
            actual.update(view_state_after)
        if "axis_domain" not in actual:
            axis_domain = state_diff.get("axis_domain_after") if prefer_state_diff else result_payload.get("axis_domain")
            if axis_domain is None and not prefer_state_diff:
                axis_domain = state_diff.get("axis_domain_after")
            if axis_domain is not None:
                actual["axis_domain"] = axis_domain
        if "viewport" not in actual:
            viewport = state_diff.get("viewport_after") if prefer_state_diff else result_payload.get("viewport")
            if viewport is None and not prefer_state_diff:
                viewport = state_diff.get("viewport_after")
            if viewport is not None:
                actual["viewport"] = viewport
        return actual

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
            if isinstance(expected_value, (list, tuple)):
                if not self._numeric_sequence_close(actual_value, expected_value):
                    return False
                continue
            if actual_value != expected_value:
                return False
        return True

    def _matches_target_time_interval(self, action: SkillAction, actual_view_state: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        params = dict(action.params or {})
        target = dict(params.get("target_value") or {})
        if not target.get("start") or not target.get("end"):
            return None
        data_zoom = actual_view_state.get("data_zoom")
        if not isinstance(data_zoom, list) or not data_zoom:
            return None
        zoom = dict(data_zoom[0] or {})
        start_value = zoom.get("startValue")
        end_value = zoom.get("endValue")
        if start_value is None or end_value is None:
            return None
        use_utc = bool(target.get("use_utc"))
        expected_start = self._time_label_minutes(str(target.get("start") or ""))
        expected_end = self._time_label_minutes(str(target.get("end") or ""))
        actual_start = self._timestamp_minutes(start_value, use_utc=use_utc)
        actual_end = self._timestamp_minutes(end_value, use_utc=use_utc)
        if None in {expected_start, expected_end, actual_start, actual_end}:
            return None
        tolerance = float(target.get("tolerance_minutes") or 5)
        start_error = float(actual_start - expected_start)
        end_error = float(actual_end - expected_end)
        return {
            "match": abs(start_error) <= tolerance and abs(end_error) <= tolerance,
            "expected": {"start": target.get("start"), "end": target.get("end")},
            "actual_minutes": {"start": actual_start, "end": actual_end},
            "error_minutes": {"start": start_error, "end": end_error},
            "tolerance_minutes": tolerance,
            "use_utc": use_utc,
        }

    def _time_label_minutes(self, label: str) -> Optional[float]:
        import re

        match = re.search(r"(?<!\d)([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?(?!\d)", str(label or ""))
        if not match:
            return None
        return int(match.group(1)) * 60 + int(match.group(2)) + int(match.group(3) or 0) / 60.0

    def _timestamp_minutes(self, value: Any, *, use_utc: bool = False) -> Optional[float]:
        from datetime import datetime, timezone

        try:
            timestamp = float(value)
            if timestamp > 1_000_000_000_000:
                timestamp /= 1000.0
            dt = datetime.fromtimestamp(timestamp, tz=timezone.utc) if use_utc else datetime.fromtimestamp(timestamp)
        except (TypeError, ValueError, OSError, OverflowError):
            return None
        return dt.hour * 60 + dt.minute + dt.second / 60.0

    def _numeric_sequence_close(self, actual: Any, expected: Any, *, tolerance: float = 1e-6) -> bool:
        if not isinstance(actual, (list, tuple)) or len(actual) != len(expected):
            return False
        for actual_item, expected_item in zip(actual, expected):
            try:
                if abs(float(actual_item) - float(expected_item)) > tolerance:
                    return False
            except (TypeError, ValueError):
                if actual_item != expected_item:
                    return False
        return True


__all__ = ["ViewVerifier"]
