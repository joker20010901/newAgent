"""Build structured page memory from screenshots and probe data."""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from newAgent.src.rl.schema import PageMemory, TaskSpec


class PageFamiliarizer:
    """Create task-aware page memory without directly solving the task."""

    VISUAL_TAGS = {"circle", "rect", "path", "line", "polygon", "polyline", "ellipse", "text"}
    CONTROL_ROLES = {"button", "link", "checkbox", "combobox", "menuitem", "radio", "slider", "textbox"}

    def build(self, *, task_spec: TaskSpec, state: Any) -> PageMemory:
        probe_data = dict(getattr(state, "probe_data", None) or {})
        viewport = dict(getattr(state, "viewport", None) or {})
        screenshot_path = str(getattr(state, "screenshot_path", "") or "")
        page_url = self._get_page_url(getattr(state, "browser", None))

        chart_regions = self._extract_chart_regions(probe_data)
        elements = self._extract_elements(probe_data)
        axes = self._extract_axes(probe_data, elements)
        legends = self._extract_legends(elements)
        controls = self._extract_controls(probe_data)
        interactive_elements = self._extract_interactive_elements(probe_data, controls)
        candidate_regions = self._extract_candidate_regions(task_spec, probe_data, chart_regions, elements)
        page_summary = self._build_summary(task_spec, probe_data, chart_regions, controls, candidate_regions)

        return PageMemory(
            page_url=page_url,
            viewport=viewport,
            screenshot_path=screenshot_path,
            page_summary=page_summary,
            chart_regions=chart_regions,
            axes=axes,
            legends=legends,
            controls=controls,
            interactive_elements=interactive_elements,
            candidate_regions=candidate_regions,
            metadata={
                "source": "probe",
                "analytic_task_type": task_spec.analytic_task_type,
                "secondary_task_types": list(task_spec.secondary_task_types),
                "task_level": task_spec.task_level,
                "interaction_forms": list(task_spec.interaction_forms),
                "probe_type": probe_data.get("type") or self._probe_type(probe_data),
                "summary": dict(probe_data.get("summary") or {}),
            },
        )

    def _extract_chart_regions(self, probe_data: Dict[str, Any]) -> List[Dict[str, Any]]:
        regions: list[dict[str, Any]] = []
        visualization = dict(probe_data.get("visualization") or {})
        chart_bounds = visualization.get("chart_bounds")
        if chart_bounds:
            regions.append(
                {
                    "id": "chart_main",
                    "type": self._chart_type(probe_data),
                    "bbox": self._bbox_to_list(chart_bounds),
                    "source": "visualization.chart_bounds",
                }
            )

        for svg in visualization.get("svg_elements") or []:
            bbox = svg.get("bbox")
            if bbox:
                regions.append(
                    {
                        "id": f"svg_{svg.get('index', len(regions))}",
                        "type": "svg",
                        "bbox": self._bbox_to_list(bbox),
                        "children": dict(svg.get("children") or {}),
                        "source": "visualization.svg_elements",
                    }
                )

        for element in probe_data.get("elements") or []:
            if element.get("type") == "svg" and element.get("bbox"):
                regions.append(
                    {
                        "id": f"svg_{element.get('index', len(regions))}",
                        "type": "svg",
                        "bbox": self._bbox_to_list(element.get("bbox")),
                        "source": "dom.elements",
                    }
                )

        return self._dedupe_by_bbox(regions)

    def _extract_elements(self, probe_data: Dict[str, Any]) -> List[Dict[str, Any]]:
        elements = list(probe_data.get("elements") or [])
        if elements:
            return elements
        visualization = dict(probe_data.get("visualization") or {})
        return list(visualization.get("svg_elements") or [])

    def _extract_axes(self, probe_data: Dict[str, Any], elements: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        axes: list[dict[str, Any]] = []
        for element in elements:
            tag = element.get("type") or element.get("tag")
            if tag in {"line", "text"} and element.get("bbox"):
                axes.append(
                    {
                        "type": tag,
                        "bbox": self._bbox_to_list(element.get("bbox")),
                        "text": str(element.get("text", ""))[:80],
                        "source": "dom.elements",
                    }
                )
        counts = dict((probe_data.get("visualization") or {}).get("element_count") or {})
        if counts.get("lines", 0) or counts.get("texts", 0):
            axes.append({"type": "axis_candidates", "counts": counts, "source": "visualization.element_count"})
        return axes[:20]

    def _extract_legends(self, elements: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        legends: list[dict[str, Any]] = []
        for element in elements:
            text = str(element.get("text", "") or "")
            if "legend" in text.lower():
                legend = {
                    "id": element.get("id") or element.get("index"),
                    "text": text[:80],
                    "bbox": self._bbox_to_list(element.get("bbox")),
                    "center": list(element.get("center") or []),
                    "fill": element.get("fill"),
                    "stroke": element.get("stroke"),
                    "source": "dom.elements",
                }
                if element.get("data"):
                    legend["data"] = dict(element.get("data") or {})
                legends.append(legend)
        return legends[:10]

    def _extract_controls(self, probe_data: Dict[str, Any]) -> List[Dict[str, Any]]:
        controls = self._controls_from_accessibility(probe_data.get("accessibility") or {})
        for element in probe_data.get("elements") or []:
            tag = str(element.get("type") or element.get("tag") or "").lower()
            if tag in {"button", "a", "input", "select", "slider"}:
                controls.append(
                    {
                        "id": element.get("id") or element.get("index"),
                        "type": tag,
                        "name": str(
                            element.get("name")
                            or element.get("aria_label")
                            or element.get("label")
                            or element.get("text", "")
                            or element.get("value", "")
                            or ""
                        )[:80],
                        "text": str(element.get("text", "") or "")[:80],
                        "value": element.get("value"),
                        "min": element.get("min"),
                        "max": element.get("max"),
                        "step": element.get("step"),
                        "center": list(element.get("center") or []),
                        "bbox": self._bbox_to_list(element.get("bbox")),
                        "source": "dom.elements",
                        "data": dict(element.get("data") or {}),
                    }
                )
        return controls[:30]

    def _extract_interactive_elements(
        self,
        probe_data: Dict[str, Any],
        controls: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        interactive = list(controls)
        for element in probe_data.get("elements") or []:
            tag = str(element.get("type") or element.get("tag") or "").lower()
            if tag in self.VISUAL_TAGS and element.get("bbox"):
                item = {
                    "id": element.get("id") or element.get("index"),
                    "type": tag,
                    "bbox": self._bbox_to_list(element.get("bbox")),
                    "center": list(element.get("center") or []),
                    "fill": element.get("fill"),
                    "stroke": element.get("stroke"),
                    "opacity": element.get("opacity"),
                    "selected": element.get("selected"),
                    "text": str(element.get("text", "") or "")[:80],
                    "source": "visual_mark",
                }
                if element.get("data"):
                    item["data"] = dict(element.get("data") or {})
                interactive.append(item)
        return interactive[:60]

    def _extract_candidate_regions(
        self,
        task_spec: TaskSpec,
        probe_data: Dict[str, Any],
        chart_regions: List[Dict[str, Any]],
        elements: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        candidates: list[dict[str, Any]] = []
        if "region" in task_spec.interaction_forms:
            candidates.extend(self._color_group_regions(elements))
            if chart_regions:
                candidates.append(
                    {
                        "description": "main chart interaction region",
                        "bbox": chart_regions[0].get("bbox"),
                        "required_skill": "vision_brush",
                        "source": "chart_region",
                    }
                )
        if "element" in task_spec.interaction_forms:
            for item in self._extract_interactive_elements(probe_data, self._extract_controls(probe_data))[:12]:
                candidates.append(
                    {
                        "description": f"{item.get('type', 'element')} target candidate",
                        "bbox": item.get("bbox"),
                        "required_skill": "hover" if "hover" in task_spec.instruction.lower() else "click",
                        "source": item.get("source", "interactive"),
                    }
                )
        if "view" in task_spec.interaction_forms:
            candidates.append(
                {
                    "description": "viewport navigation candidate",
                    "bbox": None,
                    "required_skill": "scroll",
                    "source": "viewport",
                }
            )
        return [item for item in candidates if item.get("bbox") or item.get("source") == "viewport"][:30]

    def _color_group_regions(self, elements: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        groups: dict[str, list[list[float]]] = {}
        for element in elements:
            color = element.get("fill") or element.get("stroke")
            if not color or color in {"none", "transparent"}:
                continue
            bbox = self._bbox_to_list(element.get("bbox"))
            if bbox:
                groups.setdefault(str(color), []).append(bbox)

        candidates: list[dict[str, Any]] = []
        for color, boxes in groups.items():
            if len(boxes) < 2:
                continue
            candidates.append(
                {
                    "description": f"{color} visual group",
                    "bbox": self._union_bbox(boxes),
                    "element_count": len(boxes),
                    "required_skill": "vision_brush",
                    "source": "color_group",
                }
            )
        candidates.sort(key=lambda item: item.get("element_count", 0), reverse=True)
        return candidates[:8]

    def _controls_from_accessibility(self, node: Dict[str, Any]) -> List[Dict[str, Any]]:
        controls: list[dict[str, Any]] = []
        stack = [node] if node else []
        while stack:
            current = stack.pop()
            role = str(current.get("role", "") or "").lower()
            if role in self.CONTROL_ROLES:
                controls.append(
                    {
                        "type": role,
                        "name": str(current.get("name", "") or "")[:80],
                        "source": "accessibility",
                    }
                )
            stack.extend(current.get("children") or [])
        return controls

    def _build_summary(
        self,
        task_spec: TaskSpec,
        probe_data: Dict[str, Any],
        chart_regions: List[Dict[str, Any]],
        controls: List[Dict[str, Any]],
        candidate_regions: List[Dict[str, Any]],
    ) -> str:
        summary = dict(probe_data.get("summary") or {})
        chart_type = self._chart_type(probe_data)
        parts = [
            f"task_level={task_spec.task_level}",
            f"chart_type={chart_type}",
            f"charts={len(chart_regions)}",
            f"controls={len(controls)}",
            f"candidates={len(candidate_regions)}",
        ]
        if summary:
            parts.append(f"probe_summary={summary}")
        return "; ".join(parts)

    def _chart_type(self, probe_data: Dict[str, Any]) -> str:
        summary = dict(probe_data.get("summary") or {})
        if summary.get("chart_type"):
            return str(summary["chart_type"])
        metadata = dict(probe_data.get("metadata") or {})
        element_types = dict(metadata.get("element_types") or {})
        if element_types.get("circle", 0) > 20:
            return "scatter_plot"
        if element_types.get("rect", 0) > 10:
            return "bar_chart"
        if element_types.get("path", 0) > 5:
            return "line_chart"
        return "unknown"

    def _probe_type(self, probe_data: Dict[str, Any]) -> str:
        if "visualization" in probe_data or "accessibility" in probe_data:
            return "hybrid"
        return "dom"

    def _get_page_url(self, browser: Optional[Any]) -> str:
        try:
            page = getattr(browser, "page", None)
            return str(getattr(page, "url", "") or "")
        except Exception:
            return ""

    def _bbox_to_list(self, bbox: Any) -> Optional[List[float]]:
        if not bbox:
            return None
        if isinstance(bbox, (list, tuple)) and len(bbox) >= 4:
            return [float(item) for item in bbox[:4]]
        if isinstance(bbox, dict):
            if {"x", "y", "width", "height"}.issubset(bbox):
                x = float(bbox.get("x") or 0)
                y = float(bbox.get("y") or 0)
                width = float(bbox.get("width") or 0)
                height = float(bbox.get("height") or 0)
                return [x, y, x + width, y + height]
            if {"left", "top", "right", "bottom"}.issubset(bbox):
                return [
                    float(bbox.get("left") or 0),
                    float(bbox.get("top") or 0),
                    float(bbox.get("right") or 0),
                    float(bbox.get("bottom") or 0),
                ]
        return None

    def _union_bbox(self, boxes: Iterable[List[float]]) -> List[float]:
        boxes = list(boxes)
        return [
            min(box[0] for box in boxes),
            min(box[1] for box in boxes),
            max(box[2] for box in boxes),
            max(box[3] for box in boxes),
        ]

    def _dedupe_by_bbox(self, regions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        seen = set()
        result: list[dict[str, Any]] = []
        for region in regions:
            bbox = region.get("bbox")
            key = tuple(round(float(item), 2) for item in bbox) if bbox else (region.get("id"),)
            if key in seen:
                continue
            seen.add(key)
            result.append(region)
        return result


__all__ = ["PageFamiliarizer"]
