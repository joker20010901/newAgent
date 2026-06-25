"""Parse raw chart observations into semantic chart state."""

from __future__ import annotations

from collections import Counter
from typing import Any, Dict, Iterable, List, Optional, Tuple

from newAgent.src.interaction.chart_adapters import ChartAdapterDetector
from newAgent.src.interaction.models import ChartState
from newAgent.src.rl.schema import Observation


VISUAL_TAGS = {"circle", "rect", "path", "line", "polygon", "polyline", "ellipse", "text"}


class ChartStateParser:
    """Turn DOM/SVG/canvas probes into a compact chart state."""

    def __init__(self, adapter_detector: Optional[ChartAdapterDetector] = None) -> None:
        self.adapter_detector = adapter_detector or ChartAdapterDetector()

    def parse(self, observation: Observation | Dict[str, Any]) -> ChartState:
        payload = observation.to_dict() if isinstance(observation, Observation) else dict(observation or {})
        adapter = self.adapter_detector.select(payload)
        chart_state = adapter.parse(payload)
        chart_state.metadata.setdefault("parser", "ChartStateParser")
        chart_state.metadata.setdefault("adapter", getattr(adapter, "adapter_name", "unknown"))
        return chart_state

    def _extract_marks(
        self,
        probe_data: Dict[str, Any],
        page_memory: Dict[str, Any],
        surface_memory: Dict[str, Any],
    ) -> List[Dict[str, Any]]:
        raw_items: list[dict[str, Any]] = []
        raw_items.extend([dict(item) for item in probe_data.get("elements") or []])
        raw_items.extend([dict(item) for item in (probe_data.get("visualization") or {}).get("svg_elements") or []])
        raw_items.extend([dict(item) for item in page_memory.get("interactive_elements") or []])
        raw_items.extend([dict(item) for item in surface_memory.get("interactive_elements") or []])

        marks: list[dict[str, Any]] = []
        seen: set[Tuple[Any, ...]] = set()
        for index, item in enumerate(raw_items):
            tag = str(item.get("tag") or item.get("type") or "").lower()
            if tag not in VISUAL_TAGS:
                continue
            bbox = self._bbox_to_list(item.get("bbox"))
            center = self._center(item, bbox)
            key = self._dedupe_key(tag, bbox, center, item)
            if key in seen:
                continue
            seen.add(key)
            mark = {
                "id": str(item.get("id") or item.get("index") or f"mark_{index}"),
                "type": tag,
                "bbox": bbox,
                "center": center,
                "fill": item.get("fill"),
                "stroke": item.get("stroke"),
                "text": str(item.get("text", "") or "")[:120],
                "source": item.get("source") or "probe",
            }
            if item.get("data"):
                mark["data"] = dict(item.get("data") or {})
            marks.append(mark)
        return marks

    def _extract_interactions(
        self,
        probe_data: Dict[str, Any],
        page_memory: Dict[str, Any],
        surface_memory: Dict[str, Any],
        marks: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        interactions: list[dict[str, Any]] = []
        for item in page_memory.get("interactive_elements") or []:
            if item.get("bbox"):
                interactions.append({"type": "mark_candidate", "source": item.get("source", "page_memory")})
        for item in surface_memory.get("controls") or []:
            interactions.append({"type": "control", "name": item.get("name", ""), "source": "surface_memory"})
        metadata = dict(probe_data.get("metadata") or {})
        if metadata.get("event_listeners"):
            interactions.append({"type": "event_listeners", "events": metadata.get("event_listeners")})
        if marks:
            interactions.append({"type": "mark_hover_click_candidates", "count": len(marks)})
        return interactions[:20]

    def _mark_summary(self, marks: List[Dict[str, Any]]) -> Dict[str, Any]:
        by_type = Counter(str(item.get("type", "unknown")) for item in marks)
        by_color = Counter(self._mark_color(item) for item in marks if self._mark_color(item))
        return {
            "count": len(marks),
            "by_type": dict(by_type),
            "by_color": dict(by_color),
        }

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

    def _render_type(self, probe_data: Dict[str, Any], marks: List[Dict[str, Any]]) -> str:
        if (probe_data.get("visualization") or {}).get("svg_elements"):
            return "svg"
        types = {str(item.get("type", "")).lower() for item in probe_data.get("elements") or []}
        if "canvas" in types:
            return "canvas"
        if marks:
            return "svg"
        return "unknown"

    def _chart_type(self, probe_data: Dict[str, Any], mark_summary: Dict[str, Any]) -> str:
        summary = dict(probe_data.get("summary") or {})
        if summary.get("chart_type"):
            return str(summary["chart_type"])
        counts = dict(mark_summary.get("by_type") or {})
        if counts.get("circle", 0) >= 5:
            return "scatter_plot"
        if counts.get("rect", 0) >= 5:
            return "bar_chart"
        if counts.get("path", 0) >= 2 or counts.get("polyline", 0) >= 1:
            return "line_chart"
        return "unknown"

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

    def _center(self, item: Dict[str, Any], bbox: Optional[List[float]]) -> Optional[List[float]]:
        center = item.get("center")
        if isinstance(center, (list, tuple)) and len(center) == 2:
            try:
                return [float(center[0]), float(center[1])]
            except (TypeError, ValueError):
                pass
        if bbox:
            return [(bbox[0] + bbox[2]) / 2.0, (bbox[1] + bbox[3]) / 2.0]
        return None

    def _dedupe_key(
        self,
        tag: str,
        bbox: Optional[List[float]],
        center: Optional[List[float]],
        item: Dict[str, Any],
    ) -> Tuple[Any, ...]:
        if bbox:
            return (tag, tuple(round(value, 2) for value in bbox))
        if center:
            return (tag, tuple(round(value, 2) for value in center))
        return (tag, item.get("id"), item.get("index"), item.get("text"))

    def _mark_color(self, mark: Dict[str, Any]) -> str:
        color = mark.get("fill") or mark.get("stroke") or ""
        color = str(color or "").strip().lower()
        if color in {"none", "transparent"}:
            return ""
        return color


def parse_chart_state(observation: Observation | Dict[str, Any]) -> ChartState:
    return ChartStateParser().parse(observation)


__all__ = ["ChartStateParser", "parse_chart_state"]
