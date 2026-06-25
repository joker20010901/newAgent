"""Fallback chart adapter for unknown surfaces."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from newAgent.src.interaction.chart_adapters.base import ChartAdapter
from newAgent.src.interaction.models import ChartState


class FallbackChartAdapter(ChartAdapter):
    """Return a conservative chart state when no specific adapter matches."""

    adapter_name = "fallback"

    def supports(self, payload: Dict[str, Any]) -> bool:
        return True

    def parse(self, payload: Dict[str, Any]) -> ChartState:
        probe_data = dict(payload.get("probe_data") or {})
        page_memory = dict(payload.get("page_memory") or {})
        surface_memory = dict(payload.get("surface_memory") or {})
        summary = dict(probe_data.get("summary") or {})
        metadata = dict(probe_data.get("metadata") or {})
        semantic = self.semantic_fields(
            probe_data=probe_data,
            page_memory=page_memory,
            surface_memory=surface_memory,
            marks=[],
        )
        return ChartState(
            render_type=str(summary.get("render_type") or "unknown"),
            chart_type=str(summary.get("chart_type") or "unknown"),
            chart_bbox=self._chart_bbox(probe_data, page_memory, surface_memory),
            marks=[],
            axes=self._memory_list(page_memory, surface_memory, "axes"),
            legends=self._memory_list(page_memory, surface_memory, "legends"),
            controls=self._memory_list(page_memory, surface_memory, "controls"),
            panels=semantic["panels"],
            selected_marks=semantic["selected_marks"],
            hidden_series=semantic["hidden_series"],
            active_tooltip=semantic["active_tooltip"],
            brush_extent=semantic["brush_extent"],
            axis_domains=semantic["axis_domains"],
            view_state=semantic["view_state"],
            interaction_state=semantic["interaction_state"],
            interactions=[],
            mark_summary={"count": 0, "by_type": {}, "by_color": {}},
            metadata={
                "source": "FallbackChartAdapter",
                "adapter": self.adapter_name,
                "probe_summary": summary,
                "control_state": summary.get("control_state") or probe_data.get("control_state"),
                "panels": list(metadata.get("panels") or []),
                "probe_metadata": metadata,
            },
        )

    def _chart_bbox(
        self,
        probe_data: Dict[str, Any],
        page_memory: Dict[str, Any],
        surface_memory: Dict[str, Any],
    ) -> Optional[List[float]]:
        visualization = dict(probe_data.get("visualization") or {})
        bbox = self._bbox_to_list(visualization.get("chart_bounds"))
        if bbox:
            return bbox
        for collection_name in ("chart_regions", "regions"):
            for region in page_memory.get(collection_name) or surface_memory.get(collection_name) or []:
                bbox = self._bbox_to_list(region.get("bbox"))
                if bbox:
                    return bbox
        return None

    def _memory_list(
        self,
        page_memory: Dict[str, Any],
        surface_memory: Dict[str, Any],
        key: str,
    ) -> List[Dict[str, Any]]:
        values = page_memory.get(key) or surface_memory.get(key) or []
        return [dict(item) for item in values[:30]]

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


__all__ = ["FallbackChartAdapter"]
