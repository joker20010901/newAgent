"""Base interfaces for chart state adapters."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

from newAgent.src.interaction.models import ChartState


class ChartAdapter(ABC):
    """Normalize one chart rendering/library family into ChartState."""

    adapter_name = "base"

    def supports(self, payload: Dict[str, Any]) -> bool:
        return False

    @abstractmethod
    def parse(self, payload: Dict[str, Any]) -> ChartState:
        """Parse an observation payload into semantic chart state."""

    def semantic_fields(
        self,
        *,
        probe_data: Dict[str, Any],
        page_memory: Dict[str, Any],
        surface_memory: Dict[str, Any],
        marks: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        summary = dict(probe_data.get("summary") or {})
        metadata = dict(probe_data.get("metadata") or {})
        view_state = dict(probe_data.get("view_state") or summary.get("view_state") or {})
        control_state = (
            summary.get("control_state")
            or probe_data.get("control_state")
            or probe_data.get("controls_state")
            or {}
        )
        if not isinstance(control_state, dict):
            control_state = {}
        interaction_state = {
            key: value
            for key, value in {
                "control_state": control_state,
                "selected_count": self._first_present(summary, "selected_count", "selection_count"),
                "target_visible": self._target_visible(probe_data, summary, view_state),
            }.items()
            if value not in (None, {}, [])
        }
        return {
            "panels": self._panels(metadata, page_memory, surface_memory),
            "selected_marks": self._selected_marks(marks),
            "hidden_series": self._hidden_series(control_state),
            "active_tooltip": self._tooltip_state(probe_data, summary),
            "brush_extent": self._brush_extent(probe_data, summary),
            "axis_domains": self._axis_domains(probe_data, summary, view_state),
            "view_state": view_state,
            "interaction_state": interaction_state,
        }

    def _panels(
        self,
        metadata: Dict[str, Any],
        page_memory: Dict[str, Any],
        surface_memory: Dict[str, Any],
    ) -> List[Dict[str, Any]]:
        panels = metadata.get("panels") or page_memory.get("panels") or surface_memory.get("panels") or []
        if not isinstance(panels, list):
            panels = [panels]
        result: list[dict[str, Any]] = []
        for index, panel in enumerate(panels):
            if isinstance(panel, dict):
                result.append(dict(panel))
            else:
                result.append({"id": str(panel), "label": str(panel), "index": index})
        return result

    def _selected_marks(self, marks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        selected: list[dict[str, Any]] = []
        for mark in marks:
            value = mark.get("selected")
            if value is True or str(value).strip().lower() in {"true", "selected", "active"}:
                selected.append(dict(mark))
        return selected

    def _hidden_series(self, control_state: Dict[str, Any]) -> List[str]:
        hidden = control_state.get("hiddenSeries") or control_state.get("hidden_series") or []
        if isinstance(hidden, str):
            hidden = [hidden]
        if not isinstance(hidden, list):
            return []
        return [str(item).strip() for item in hidden if str(item).strip()]

    def _tooltip_state(self, probe_data: Dict[str, Any], summary: Dict[str, Any]) -> Dict[str, Any]:
        tooltip = dict(probe_data.get("tooltip") or summary.get("tooltip") or {})
        visible = tooltip.get("visible")
        if visible is None:
            visible = summary.get("tooltip_visible")
        text = tooltip.get("text")
        if text is None:
            text = summary.get("tooltip_text")
        bbox = self._bbox_to_list(tooltip.get("bbox"))
        return {
            "visible": bool(visible) if visible is not None else False,
            "text": str(text or ""),
            "bbox": bbox,
        }

    def _brush_extent(self, probe_data: Dict[str, Any], summary: Dict[str, Any]) -> Optional[List[float]]:
        for source in (summary, probe_data):
            for key in (
                "brush_extent",
                "selection_extent",
                "selected_region",
                "selection_region",
                "brush_bbox",
                "selection_bbox",
            ):
                bbox = self._bbox_to_list(source.get(key))
                if bbox is not None:
                    return bbox
        brush_state = dict(probe_data.get("brush") or probe_data.get("selection") or {})
        for key in ("extent", "bbox", "region", "pixel_bbox"):
            bbox = self._bbox_to_list(brush_state.get(key))
            if bbox is not None:
                return bbox
        return None

    def _axis_domains(
        self,
        probe_data: Dict[str, Any],
        summary: Dict[str, Any],
        view_state: Dict[str, Any],
    ) -> Dict[str, Any]:
        domain = summary.get("axis_domain") or view_state.get("axis_domain") or view_state.get("domain")
        if isinstance(domain, dict):
            return dict(domain)
        axes = probe_data.get("axes") or []
        result: dict[str, Any] = {}
        if isinstance(axes, list):
            for axis in axes:
                if not isinstance(axis, dict):
                    continue
                key = str(axis.get("name") or axis.get("orient") or axis.get("axis") or "")
                if key and axis.get("domain") is not None:
                    result[key] = axis.get("domain")
        if domain is not None and not result:
            result["default"] = domain
        return result

    def _target_visible(
        self,
        probe_data: Dict[str, Any],
        summary: Dict[str, Any],
        view_state: Dict[str, Any],
    ) -> Optional[bool]:
        target_state = dict(probe_data.get("target") or probe_data.get("target_state") or {})
        for source in (summary, probe_data, view_state, target_state):
            for key in ("target_visible", "visible_target", "target_in_view", "target_in_viewport"):
                if key in source:
                    return bool(source.get(key))
        if "visible" in target_state:
            return bool(target_state.get("visible"))
        return None

    def _first_present(self, payload: Dict[str, Any], *keys: str) -> Any:
        for key in keys:
            if key in payload and payload.get(key) is not None:
                return payload.get(key)
        return None

    def _bbox_to_list(self, bbox: Any) -> Optional[List[float]]:
        if not bbox:
            return None
        if isinstance(bbox, (list, tuple)) and len(bbox) >= 4:
            try:
                return [float(item) for item in bbox[:4]]
            except (TypeError, ValueError):
                return None
        if isinstance(bbox, dict):
            try:
                if {"x", "y", "width", "height"}.issubset(bbox):
                    x = float(bbox.get("x") or 0)
                    y = float(bbox.get("y") or 0)
                    return [x, y, x + float(bbox.get("width") or 0), y + float(bbox.get("height") or 0)]
                if {"left", "top", "right", "bottom"}.issubset(bbox):
                    return [
                        float(bbox.get("left") or 0),
                        float(bbox.get("top") or 0),
                        float(bbox.get("right") or 0),
                        float(bbox.get("bottom") or 0),
                    ]
            except (TypeError, ValueError):
                return None
        return None


__all__ = ["ChartAdapter"]
