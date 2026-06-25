"""State-diff utilities for verifying real chart interactions."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Optional


@dataclass
class StateDiff:
    """Compact before/after state change summary."""

    changed: bool = False
    summary_changes: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    selected_count_before: Optional[int] = None
    selected_count_after: Optional[int] = None
    selected_count_delta: int = 0
    selected_count_changed: bool = False
    brush_extent_before: Any = None
    brush_extent_after: Any = None
    brush_extent_changed: bool = False
    tooltip_before: Dict[str, Any] = field(default_factory=dict)
    tooltip_after: Dict[str, Any] = field(default_factory=dict)
    tooltip_changed: bool = False
    viewport_before: Dict[str, Any] = field(default_factory=dict)
    viewport_after: Dict[str, Any] = field(default_factory=dict)
    viewport_changed: bool = False
    axis_domain_before: Any = None
    axis_domain_after: Any = None
    axis_domain_changed: bool = False
    target_visible_before: Optional[bool] = None
    target_visible_after: Optional[bool] = None
    target_visible_changed: bool = False
    control_state_before: Any = None
    control_state_after: Any = None
    control_state_changed: bool = False
    mark_state_changed: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class StateDiffComputer:
    """Compare two observations and extract verifier-ready state signals."""

    def compare(self, before: Dict[str, Any], after: Dict[str, Any]) -> StateDiff:
        before_payload = dict(before or {})
        after_payload = dict(after or {})
        before_summary = self._summary(before_payload)
        after_summary = self._summary(after_payload)
        summary_changes = self._summary_changes(before_summary, after_summary)
        before_selected = self._selected_count(before_summary)
        after_selected = self._selected_count(after_summary)
        selected_changed = before_selected is not None and after_selected is not None and before_selected != after_selected
        brush_extent_before = self._brush_extent(before_payload, before_summary)
        brush_extent_after = self._brush_extent(after_payload, after_summary)
        brush_extent_changed = brush_extent_before != brush_extent_after
        tooltip_before = self._tooltip_state(before_payload, before_summary)
        tooltip_after = self._tooltip_state(after_payload, after_summary)
        viewport_before = self._viewport(before_payload)
        viewport_after = self._viewport(after_payload)
        axis_before = self._axis_domain(before_payload, before_summary)
        axis_after = self._axis_domain(after_payload, after_summary)
        target_visible_before = self._target_visible(before_payload, before_summary)
        target_visible_after = self._target_visible(after_payload, after_summary)
        target_visible_changed = (
            target_visible_before is not None
            and target_visible_after is not None
            and target_visible_before != target_visible_after
        )
        control_before = self._control_state(before_payload, before_summary)
        control_after = self._control_state(after_payload, after_summary)
        mark_state_changed = self._mark_state(before_payload) != self._mark_state(after_payload)
        changed = any(
            [
                bool(summary_changes),
                selected_changed,
                brush_extent_changed,
                tooltip_before != tooltip_after,
                viewport_before != viewport_after,
                axis_before != axis_after,
                target_visible_changed,
                control_before != control_after,
                mark_state_changed,
            ]
        )
        return StateDiff(
            changed=changed,
            summary_changes=summary_changes,
            selected_count_before=before_selected,
            selected_count_after=after_selected,
            selected_count_delta=(after_selected or 0) - (before_selected or 0),
            selected_count_changed=selected_changed,
            brush_extent_before=brush_extent_before,
            brush_extent_after=brush_extent_after,
            brush_extent_changed=brush_extent_changed,
            tooltip_before=tooltip_before,
            tooltip_after=tooltip_after,
            tooltip_changed=tooltip_before != tooltip_after,
            viewport_before=viewport_before,
            viewport_after=viewport_after,
            viewport_changed=viewport_before != viewport_after,
            axis_domain_before=axis_before,
            axis_domain_after=axis_after,
            axis_domain_changed=axis_before != axis_after,
            target_visible_before=target_visible_before,
            target_visible_after=target_visible_after,
            target_visible_changed=target_visible_changed,
            control_state_before=control_before,
            control_state_after=control_after,
            control_state_changed=control_before != control_after,
            mark_state_changed=mark_state_changed,
            metadata={
                "source": "StateDiffComputer",
                "before_step_index": before_payload.get("step_index"),
                "after_step_index": after_payload.get("step_index"),
            },
        )

    def _summary(self, observation: Dict[str, Any]) -> Dict[str, Any]:
        probe_data = dict(observation.get("probe_data") or {})
        summary = dict(probe_data.get("summary") or {})
        chart_state = dict(observation.get("chart_state") or {})
        interaction_state = dict(chart_state.get("interaction_state") or {})
        if "selected_count" not in summary and interaction_state.get("selected_count") is not None:
            summary["selected_count"] = interaction_state.get("selected_count")
        if "selected_count" not in summary and chart_state.get("selected_marks"):
            summary["selected_count"] = len(chart_state.get("selected_marks") or [])
        if "control_state" not in summary and interaction_state.get("control_state") is not None:
            summary["control_state"] = interaction_state.get("control_state")
        if "tooltip" not in summary and chart_state.get("active_tooltip"):
            summary["tooltip"] = chart_state.get("active_tooltip")
        if "brush_extent" not in summary and chart_state.get("brush_extent") is not None:
            summary["brush_extent"] = chart_state.get("brush_extent")
        if "axis_domain" not in summary and chart_state.get("axis_domains"):
            summary["axis_domain"] = chart_state.get("axis_domains")
        if "view_state" not in summary and chart_state.get("view_state"):
            summary["view_state"] = chart_state.get("view_state")
        if "target_visible" not in summary and interaction_state.get("target_visible") is not None:
            summary["target_visible"] = interaction_state.get("target_visible")
        return summary

    def _summary_changes(
        self,
        before: Dict[str, Any],
        after: Dict[str, Any],
    ) -> Dict[str, Dict[str, Any]]:
        changes: dict[str, dict[str, Any]] = {}
        for key in sorted(set(before) | set(after)):
            before_value = before.get(key)
            after_value = after.get(key)
            if before_value != after_value:
                changes[key] = {"before": before_value, "after": after_value}
        return changes

    def _selected_count(self, summary: Dict[str, Any]) -> Optional[int]:
        value = summary.get("selected_count")
        if value is None:
            value = summary.get("selection_count")
        try:
            return int(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    def _brush_extent(self, observation: Dict[str, Any], summary: Dict[str, Any]) -> Any:
        probe_data = dict(observation.get("probe_data") or {})
        for source in (summary, probe_data):
            for key in (
                "brush_extent",
                "selection_extent",
                "selected_region",
                "selection_region",
                "brush_bbox",
                "selection_bbox",
            ):
                bbox = self._bbox(source.get(key))
                if bbox is not None:
                    return bbox
        brush_state = dict(probe_data.get("brush") or probe_data.get("selection") or {})
        for key in ("extent", "bbox", "region", "pixel_bbox"):
            bbox = self._bbox(brush_state.get(key))
            if bbox is not None:
                return bbox
        return None

    def _tooltip_state(self, observation: Dict[str, Any], summary: Dict[str, Any]) -> Dict[str, Any]:
        probe_data = dict(observation.get("probe_data") or {})
        tooltip = dict(probe_data.get("tooltip") or summary.get("tooltip") or {})
        visible = tooltip.get("visible")
        if visible is None:
            visible = summary.get("tooltip_visible")
        text = tooltip.get("text")
        if text is None:
            text = summary.get("tooltip_text")
        return {
            "visible": bool(visible) if visible is not None else False,
            "text": str(text or ""),
        }

    def _viewport(self, observation: Dict[str, Any]) -> Dict[str, Any]:
        viewport = dict(observation.get("viewport") or {})
        return {
            key: viewport.get(key)
            for key in ("width", "height", "scrollX", "scrollY", "scale", "zoom")
            if key in viewport
        }

    def _axis_domain(self, observation: Dict[str, Any], summary: Dict[str, Any]) -> Any:
        probe_data = dict(observation.get("probe_data") or {})
        view_state = dict(probe_data.get("view_state") or {})
        return summary.get("axis_domain") or view_state.get("axis_domain") or view_state.get("domain")

    def _target_visible(self, observation: Dict[str, Any], summary: Dict[str, Any]) -> Optional[bool]:
        probe_data = dict(observation.get("probe_data") or {})
        view_state = dict(probe_data.get("view_state") or {})
        target_state = dict(probe_data.get("target") or probe_data.get("target_state") or {})
        for source in (summary, probe_data, view_state, target_state):
            for key in ("target_visible", "visible_target", "target_in_view", "target_in_viewport"):
                if key in source:
                    return bool(source.get(key))
        if "visible" in target_state:
            return bool(target_state.get("visible"))
        return None

    def _control_state(self, observation: Dict[str, Any], summary: Dict[str, Any]) -> Any:
        probe_data = dict(observation.get("probe_data") or {})
        return summary.get("control_state") or probe_data.get("control_state") or probe_data.get("controls_state")

    def _mark_state(self, observation: Dict[str, Any]) -> Any:
        chart_state = dict(observation.get("chart_state") or {})
        marks = []
        for mark in chart_state.get("marks") or []:
            if not isinstance(mark, dict):
                continue
            marks.append(
                (
                    mark.get("id"),
                    mark.get("fill"),
                    mark.get("stroke"),
                    mark.get("selected"),
                    mark.get("opacity"),
                )
            )
        return tuple(marks)

    def _bbox(self, value: Any) -> Optional[list[float]]:
        if isinstance(value, (list, tuple)) and len(value) == 4:
            try:
                return [float(item) for item in value]
            except (TypeError, ValueError):
                return None
        if isinstance(value, dict):
            if {"x", "y", "width", "height"}.issubset(value):
                try:
                    x = float(value.get("x") or 0)
                    y = float(value.get("y") or 0)
                    width = float(value.get("width") or 0)
                    height = float(value.get("height") or 0)
                    return [x, y, x + width, y + height]
                except (TypeError, ValueError):
                    return None
            if {"left", "top", "right", "bottom"}.issubset(value):
                try:
                    return [
                        float(value.get("left") or 0),
                        float(value.get("top") or 0),
                        float(value.get("right") or 0),
                        float(value.get("bottom") or 0),
                    ]
                except (TypeError, ValueError):
                    return None
        return None


def compare_observations(before: Dict[str, Any], after: Dict[str, Any]) -> StateDiff:
    return StateDiffComputer().compare(before, after)


__all__ = ["StateDiff", "StateDiffComputer", "compare_observations"]
