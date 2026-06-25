"""Canvas chart adapter."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from newAgent.src.interaction.chart_adapters.base import ChartAdapter
from newAgent.src.interaction.models import ChartState


class CanvasChartAdapter(ChartAdapter):
    """Build coarse chart state for canvas-rendered charts."""

    adapter_name = "canvas"

    def supports(self, payload: Dict[str, Any]) -> bool:
        probe_data = dict(payload.get("probe_data") or {})
        types = {str(item.get("type") or item.get("tag") or "").lower() for item in probe_data.get("elements") or []}
        render_type = str((probe_data.get("summary") or {}).get("render_type") or "").lower()
        return "canvas" in types or render_type == "canvas"

    def parse(self, payload: Dict[str, Any]) -> ChartState:
        probe_data = dict(payload.get("probe_data") or {})
        page_memory = dict(payload.get("page_memory") or {})
        surface_memory = dict(payload.get("surface_memory") or {})
        summary = dict(probe_data.get("summary") or {})
        chart_bbox = self._chart_bbox(probe_data, page_memory, surface_memory)
        marks = self._extract_marks(
            probe_data,
            page_memory,
            surface_memory,
            screenshot_path=str(payload.get("screenshot_path") or ""),
            chart_bbox=chart_bbox,
        )
        mark_summary = self._mark_summary(marks)
        interactions = self._extract_interactions(probe_data, page_memory, surface_memory, marks)
        metadata = dict(probe_data.get("metadata") or {})
        semantic = self.semantic_fields(
            probe_data=probe_data,
            page_memory=page_memory,
            surface_memory=surface_memory,
            marks=marks,
        )
        if metadata.get("event_listeners"):
            interactions.append({"type": "event_listeners", "events": metadata.get("event_listeners")})
        screenshot_mark_count = sum(1 for mark in marks if mark.get("source") == "screenshot_visual_detector")
        return ChartState(
            render_type="canvas",
            chart_type=str(summary.get("chart_type") or self._chart_type(mark_summary)),
            chart_bbox=chart_bbox,
            marks=marks,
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
            interactions=interactions[:20],
            mark_summary=mark_summary,
            metadata={
                "source": "CanvasChartAdapter",
                "adapter": self.adapter_name,
                "probe_summary": summary,
                "control_state": summary.get("control_state") or probe_data.get("control_state"),
                "panels": list(metadata.get("panels") or []),
                "probe_metadata": metadata,
                "requires_visual_grounding": True,
                "mark_count": len(marks),
                "screenshot_mark_count": screenshot_mark_count,
            },
        )

    def _extract_marks(
        self,
        probe_data: Dict[str, Any],
        page_memory: Dict[str, Any],
        surface_memory: Dict[str, Any],
        *,
        screenshot_path: str = "",
        chart_bbox: Optional[List[float]] = None,
    ) -> List[Dict[str, Any]]:
        visualization = dict(probe_data.get("visualization") or {})
        raw_items: list[dict[str, Any]] = []
        for key in ("detected_marks", "candidate_points", "visual_candidates"):
            raw_items.extend([dict(item) for item in visualization.get(key) or []])
        raw_items.extend([dict(item) for item in page_memory.get("interactive_elements") or []])
        raw_items.extend([dict(item) for item in surface_memory.get("interactive_elements") or []])

        marks: list[dict[str, Any]] = []
        seen: set[Tuple[Any, ...]] = set()
        for index, item in enumerate(raw_items):
            mark_type = self._mark_type(item)
            if mark_type is None:
                continue
            bbox = self._bbox_to_list(item.get("bbox")) or self._bbox_from_point(item)
            center = self._center(item, bbox)
            if bbox is None and center is None:
                continue
            key = self._dedupe_key(mark_type, bbox, center, item)
            if key in seen:
                continue
            seen.add(key)
            mark = {
                "id": str(item.get("id") or item.get("label") or item.get("index") or f"canvas_mark_{index}"),
                "type": mark_type,
                "bbox": bbox,
                "center": center,
                "fill": item.get("fill") or item.get("color"),
                "stroke": item.get("stroke"),
                "opacity": item.get("opacity"),
                "selected": item.get("selected"),
                "text": str(item.get("text") or item.get("label") or "")[:120],
                "source": item.get("source") or "canvas_visual_probe",
            }
            data = dict(item.get("data") or {})
            for key_name in ("label", "value", "series", "x", "y"):
                if key_name in item and key_name not in data:
                    data[key_name] = item.get(key_name)
            if data:
                mark["data"] = data
            marks.append(mark)
        if not marks:
            marks.extend(self._detect_marks_from_screenshot(screenshot_path, chart_bbox=chart_bbox))
        return marks

    def _extract_interactions(
        self,
        probe_data: Dict[str, Any],
        page_memory: Dict[str, Any],
        surface_memory: Dict[str, Any],
        marks: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        interactions: list[dict[str, Any]] = [{"type": "canvas_region", "source": "CanvasChartAdapter"}]
        for item in page_memory.get("interactive_elements") or []:
            if item.get("bbox") or item.get("center") or item.get("point"):
                interactions.append({"type": "canvas_mark_candidate", "source": item.get("source", "page_memory")})
        for item in surface_memory.get("controls") or []:
            interactions.append({"type": "control", "name": item.get("name", ""), "source": "surface_memory"})
        if marks:
            interactions.append({"type": "mark_hover_click_candidates", "count": len(marks)})
        return interactions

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
        for item in probe_data.get("elements") or []:
            if str(item.get("type") or item.get("tag") or "").lower() == "canvas":
                bbox = self._bbox_to_list(item.get("bbox"))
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

    def _mark_summary(self, marks: List[Dict[str, Any]]) -> Dict[str, Any]:
        by_type = Counter(str(item.get("type", "unknown")) for item in marks)
        by_color = Counter(self._mark_color(item) for item in marks if self._mark_color(item))
        return {
            "count": len(marks),
            "by_type": dict(by_type),
            "by_color": dict(by_color),
        }

    def _chart_type(self, mark_summary: Dict[str, Any]) -> str:
        counts = dict(mark_summary.get("by_type") or {})
        if counts.get("circle", 0) >= 5:
            return "scatter_plot"
        if counts.get("rect", 0) >= 5:
            return "bar_chart"
        if counts.get("path", 0) >= 1 or counts.get("circle", 0) >= 2:
            return "line_chart"
        return "unknown"

    def _mark_type(self, item: Dict[str, Any]) -> Optional[str]:
        raw_type = str(item.get("mark_type") or item.get("type") or item.get("tag") or "").lower()
        if raw_type in {"point", "dot", "circle"}:
            return "circle"
        if raw_type in {"bar", "rect", "column"}:
            return "rect"
        if raw_type in {"line", "path", "curve"}:
            return "path"
        if raw_type in {"area", "polygon"}:
            return "polygon"
        if raw_type in {"ellipse", "text"}:
            return raw_type
        if item.get("center") or item.get("point") or {"x", "y"}.issubset(item):
            return "circle"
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

    def _bbox_from_point(self, item: Dict[str, Any]) -> Optional[List[float]]:
        center = self._center(item, None)
        if center is None:
            return None
        radius = item.get("radius") or item.get("r") or 5
        try:
            radius_value = float(radius)
        except (TypeError, ValueError):
            radius_value = 5.0
        return [
            center[0] - radius_value,
            center[1] - radius_value,
            center[0] + radius_value,
            center[1] + radius_value,
        ]

    def _detect_marks_from_screenshot(
        self,
        screenshot_path: str,
        *,
        chart_bbox: Optional[List[float]],
    ) -> List[Dict[str, Any]]:
        if not screenshot_path or not chart_bbox:
            return []
        path = Path(screenshot_path)
        if not path.exists():
            return []
        try:
            from PIL import Image

            image = Image.open(path).convert("RGB")
        except Exception:
            return []

        bounds = self._clamp_bbox(chart_bbox, image.size)
        if bounds is None:
            return []
        x1, y1, x2, y2 = bounds
        width = x2 - x1
        height = y2 - y1
        if width < 4 or height < 4:
            return []

        pixels = image.load()
        visited = bytearray(width * height)
        components: list[dict[str, Any]] = []
        for yy in range(y1, y2):
            for xx in range(x1, x2):
                local_index = (yy - y1) * width + (xx - x1)
                if visited[local_index] or not self._is_candidate_pixel(pixels[xx, yy]):
                    continue
                component = self._flood_component(
                    pixels,
                    visited,
                    xx,
                    yy,
                    bounds=(x1, y1, x2, y2),
                    width=width,
                )
                if component:
                    components.append(component)

        marks: list[dict[str, Any]] = []
        filtered_components = self._merge_visual_line_components(self._filter_visual_components(components))
        for index, component in enumerate(filtered_components):
            bbox = [component["x1"], component["y1"], component["x2"], component["y2"]]
            center = [component["sum_x"] / component["count"], component["sum_y"] / component["count"]]
            box_width = max(1.0, bbox[2] - bbox[0])
            box_height = max(1.0, bbox[3] - bbox[1])
            density = float(component["count"]) / max(1.0, box_width * box_height)
            if self._is_path_like_component(component):
                mark_type = "path"
            else:
                mark_type = "rect" if max(box_width, box_height) / min(box_width, box_height) > 1.8 else "circle"
            marks.append(
                {
                    "id": f"screenshot_mark_{index}",
                    "type": mark_type,
                    "bbox": bbox,
                    "center": center,
                    "fill": component["color"],
                    "stroke": None,
                    "opacity": None,
                    "selected": None,
                    "text": "",
                    "source": "screenshot_visual_detector",
                    "data": {
                        "pixel_count": component["count"],
                        "bbox_width": box_width,
                        "bbox_height": box_height,
                        "pixel_density": density,
                        "top_point": component.get("top_point"),
                        "bottom_point": component.get("bottom_point"),
                    },
                }
            )
        return marks

    def _flood_component(
        self,
        pixels: Any,
        visited: bytearray,
        start_x: int,
        start_y: int,
        *,
        bounds: Tuple[int, int, int, int],
        width: int,
    ) -> Optional[Dict[str, Any]]:
        x1, y1, x2, y2 = bounds
        seed_color = pixels[start_x, start_y]
        seed_signature = self._color_signature(seed_color)
        stack = [(start_x, start_y)]
        rejected: set[int] = set()
        count = 0
        sum_x = 0.0
        sum_y = 0.0
        sum_r = 0
        sum_g = 0
        sum_b = 0
        min_x = start_x
        min_y = start_y
        max_x = start_x
        max_y = start_y
        top_sum_x = 0.0
        top_count = 0
        bottom_sum_x = 0.0
        bottom_count = 0
        while stack:
            xx, yy = stack.pop()
            if xx < x1 or xx >= x2 or yy < y1 or yy >= y2:
                continue
            local_index = (yy - y1) * width + (xx - x1)
            if visited[local_index] or local_index in rejected:
                continue
            color = pixels[xx, yy]
            if not self._is_candidate_pixel(color):
                visited[local_index] = 1
                continue
            if not self._is_component_color(color, seed_color, seed_signature):
                rejected.add(local_index)
                continue
            visited[local_index] = 1
            r, g, b = color
            count += 1
            sum_x += xx
            sum_y += yy
            sum_r += r
            sum_g += g
            sum_b += b
            min_x = min(min_x, xx)
            max_x = max(max_x, xx)
            if yy < min_y:
                min_y = yy
                top_sum_x = float(xx)
                top_count = 1
            elif yy == min_y:
                top_sum_x += xx
                top_count += 1
            if yy > max_y:
                max_y = yy
                bottom_sum_x = float(xx)
                bottom_count = 1
            elif yy == max_y:
                bottom_sum_x += xx
                bottom_count += 1
            stack.extend([(xx + 1, yy), (xx - 1, yy), (xx, yy + 1), (xx, yy - 1)])
        if count == 0:
            return None
        top_x = top_sum_x / top_count if top_count else float(min_x)
        bottom_x = bottom_sum_x / bottom_count if bottom_count else float(max_x)
        return {
            "x1": float(min_x),
            "y1": float(min_y),
            "x2": float(max_x + 1),
            "y2": float(max_y + 1),
            "count": count,
            "sum_x": sum_x,
            "sum_y": sum_y,
            "sum_r": sum_r,
            "sum_g": sum_g,
            "sum_b": sum_b,
            "color": self._rgb_to_hex(sum_r // count, sum_g // count, sum_b // count),
            "top_point": [top_x, float(min_y)],
            "bottom_point": [bottom_x, float(max_y + 1)],
        }

    def _filter_visual_components(self, components: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        filtered: list[dict[str, Any]] = []
        for component in components:
            count = int(component.get("count") or 0)
            width = float(component["x2"] - component["x1"])
            height = float(component["y2"] - component["y1"])
            area = max(1.0, width * height)
            density = count / area
            if count < 12:
                continue
            if width < 3 or height < 3:
                continue
            if width > 140 and height > 140 and density > 0.18:
                continue
            filtered.append(component)
        filtered.sort(key=lambda item: (float(item["y1"]), float(item["x1"])))
        return filtered[:80]

    def _merge_visual_line_components(self, components: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        merged: list[dict[str, Any]] = []
        line_groups: list[dict[str, Any]] = []
        for component in components:
            if not self._is_path_like_component(component):
                merged.append(dict(component))
                continue
            signature = self._color_signature(self._component_rgb(component))
            target_group = None
            for group in line_groups:
                if group.get("color_signature") != signature:
                    continue
                if self._rgb_distance(self._component_rgb(group), self._component_rgb(component)) <= 90.0:
                    target_group = group
                    break
            if target_group is None:
                group = dict(component)
                group["color_signature"] = signature
                line_groups.append(group)
            else:
                self._merge_component_into(target_group, component)

        merged.extend(line_groups)
        for component in merged:
            count = max(1, int(component.get("count") or 1))
            component["color"] = self._rgb_to_hex(
                int(component.get("sum_r") or 0) // count,
                int(component.get("sum_g") or 0) // count,
                int(component.get("sum_b") or 0) // count,
            )
            component.pop("color_signature", None)
        merged.sort(key=lambda item: (float(item["y1"]), float(item["x1"])))
        return merged[:80]

    def _is_path_like_component(self, component: Dict[str, Any]) -> bool:
        width = float(component["x2"] - component["x1"])
        height = float(component["y2"] - component["y1"])
        area = max(1.0, width * height)
        density = int(component.get("count") or 0) / area
        return density <= 0.22 and max(width, height) > 24

    def _merge_component_into(self, target: Dict[str, Any], component: Dict[str, Any]) -> None:
        target["x1"] = min(float(target["x1"]), float(component["x1"]))
        target["y1"] = min(float(target["y1"]), float(component["y1"]))
        target["x2"] = max(float(target["x2"]), float(component["x2"]))
        target["y2"] = max(float(target["y2"]), float(component["y2"]))
        for key in ("count", "sum_x", "sum_y", "sum_r", "sum_g", "sum_b"):
            target[key] = target.get(key, 0) + component.get(key, 0)
        target_top = target.get("top_point") or [target["x1"], target["y1"]]
        component_top = component.get("top_point") or [component["x1"], component["y1"]]
        if float(component_top[1]) < float(target_top[1]):
            target["top_point"] = list(component_top)
        target_bottom = target.get("bottom_point") or [target["x2"], target["y2"]]
        component_bottom = component.get("bottom_point") or [component["x2"], component["y2"]]
        if float(component_bottom[1]) > float(target_bottom[1]):
            target["bottom_point"] = list(component_bottom)

    def _component_rgb(self, component: Dict[str, Any]) -> Tuple[int, int, int]:
        count = max(1, int(component.get("count") or 1))
        return (
            int(component.get("sum_r") or 0) // count,
            int(component.get("sum_g") or 0) // count,
            int(component.get("sum_b") or 0) // count,
        )

    def _is_candidate_pixel(self, color: Any) -> bool:
        try:
            r, g, b = [int(value) for value in color[:3]]
        except (TypeError, ValueError):
            return False
        max_channel = max(r, g, b)
        min_channel = min(r, g, b)
        channel_spread = max_channel - min_channel
        if r > 235 and g > 235 and b > 235:
            return False
        if max_channel < 80:
            return False
        if channel_spread >= 45:
            return True
        return min_channel >= 60 and max_channel <= 170

    def _is_component_color(self, color: Any, seed_color: Any, seed_signature: str) -> bool:
        signature = self._color_signature(color)
        if signature == seed_signature:
            return True
        rgb = self._rgb_tuple(color)
        seed_rgb = self._rgb_tuple(seed_color)
        if rgb is None or seed_rgb is None:
            return False
        return self._rgb_distance(rgb, seed_rgb) <= 75.0

    def _color_signature(self, color: Any) -> str:
        rgb = self._rgb_tuple(color)
        if rgb is None:
            return "unknown"
        r, g, b = rgb
        max_channel = max(rgb)
        min_channel = min(rgb)
        spread = max_channel - min_channel
        if spread < 45:
            return "neutral"
        if r - b > 45 and g - b > 45 and abs(r - g) <= 80:
            return "yellow"
        if r - g > 45 and b - g > 45 and abs(r - b) <= 90:
            return "purple"
        if g - r > 45 and b - r > 45 and abs(g - b) <= 90:
            return "cyan"
        if r >= g + 35 and r >= b + 35:
            return "red"
        if g >= r + 35 and g >= b + 35:
            return "green"
        if b >= r + 35 and b >= g + 35:
            return "blue"
        channels = {"red": r, "green": g, "blue": b}
        return max(channels, key=channels.get)

    def _rgb_tuple(self, color: Any) -> Optional[Tuple[int, int, int]]:
        try:
            r, g, b = [int(value) for value in color[:3]]
        except (TypeError, ValueError):
            return None
        return (r, g, b)

    def _rgb_distance(self, first: Tuple[int, int, int], second: Tuple[int, int, int]) -> float:
        return sum((first[index] - second[index]) ** 2 for index in range(3)) ** 0.5

    def _clamp_bbox(self, bbox: List[float], image_size: Tuple[int, int]) -> Optional[Tuple[int, int, int, int]]:
        width, height = image_size
        try:
            x1, y1, x2, y2 = [float(value) for value in bbox]
        except (TypeError, ValueError):
            return None
        left = max(0, min(width, int(x1)))
        top = max(0, min(height, int(y1)))
        right = max(0, min(width, int(x2)))
        bottom = max(0, min(height, int(y2)))
        if right <= left or bottom <= top:
            return None
        return (left, top, right, bottom)

    def _rgb_to_hex(self, r: int, g: int, b: int) -> str:
        return f"#{r:02X}{g:02X}{b:02X}"

    def _center(self, item: Dict[str, Any], bbox: Optional[List[float]]) -> Optional[List[float]]:
        for key in ("center", "point"):
            point = item.get(key)
            if isinstance(point, (list, tuple)) and len(point) == 2:
                try:
                    return [float(point[0]), float(point[1])]
                except (TypeError, ValueError):
                    pass
        if "x" in item and "y" in item:
            try:
                return [float(item.get("x")), float(item.get("y"))]
            except (TypeError, ValueError):
                pass
        if "cx" in item and "cy" in item:
            try:
                return [float(item.get("cx")), float(item.get("cy"))]
            except (TypeError, ValueError):
                pass
        if bbox:
            return [(bbox[0] + bbox[2]) / 2.0, (bbox[1] + bbox[3]) / 2.0]
        return None

    def _dedupe_key(
        self,
        mark_type: str,
        bbox: Optional[List[float]],
        center: Optional[List[float]],
        item: Dict[str, Any],
    ) -> Tuple[Any, ...]:
        if bbox:
            return (mark_type, tuple(round(value, 2) for value in bbox))
        if center:
            return (mark_type, tuple(round(value, 2) for value in center))
        return (mark_type, item.get("id"), item.get("index"), item.get("label"))

    def _mark_color(self, mark: Dict[str, Any]) -> str:
        color = mark.get("fill") or mark.get("stroke") or ""
        color = str(color or "").strip().lower()
        if color in {"none", "transparent"}:
            return ""
        return color


__all__ = ["CanvasChartAdapter"]
