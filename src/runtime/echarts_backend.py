"""Runtime backend for live ECharts pages."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

from newAgent.src.agent.flow_state import FlowState
from newAgent.src.rl.schema import SkillAction
from newAgent.src.runtime.backend import BackendCapabilities
from newAgent.src.runtime.echarts_probe import EChartsProbe


class EChartsRuntimeBackend:
    """Build observations and execute mouse actions on ECharts canvas charts."""

    supports_direct_policy_execution = True

    def __init__(
        self,
        page: Any,
        *,
        screenshot_path: str | Path = "logs/screenshots/echarts.png",
        probe: Optional[EChartsProbe] = None,
    ) -> None:
        self.page = page
        self.screenshot_path = Path(screenshot_path)
        self.probe = probe or EChartsProbe()
        self.capabilities = BackendCapabilities(
            backend_type="echarts",
            surface_type="web_canvas",
            executable_skills=["hover", "click", "drag_control", "vision_brush", "scroll", "zoom", "pan", "vision_analyze", "locate_region"],
            observation_sources=["screenshot", "dom_probe", "canvas", "echarts"],
            state_signals=[
                "tooltip_visible",
                "tooltip_text",
                "brush_extent",
                "axis_domain",
                "control_state",
                "mark_state",
                "execution_success",
            ],
        )

    @property
    def browser(self) -> Any:
        return SimpleNamespace(page=self.page)

    def build_state(self, planner: Any, task: str, history: Optional[List[Dict[str, Any]]] = None) -> FlowState:
        self.screenshot_path.parent.mkdir(parents=True, exist_ok=True)
        self.page.screenshot(path=str(self.screenshot_path), full_page=False)
        probe_data = self.probe.probe(self.page)
        tooltip = self.tooltip_state()
        probe_data["tooltip"] = tooltip
        probe_data.setdefault("summary", {})["tooltip_visible"] = bool(tooltip.get("visible"))
        probe_data.setdefault("summary", {})["tooltip_text"] = str(tooltip.get("text") or "")
        return FlowState(
            task=task,
            screenshot_path=str(self.screenshot_path),
            dom_hint="Live ECharts canvas chart.",
            viewport=dict(getattr(self.page, "viewport_size", None) or {}),
            probe_data=probe_data,
            history=list(history or []),
            browser=self.browser,
        )

    def analyze_state(self, planner: Any, task: str, state: FlowState) -> Dict[str, Any]:
        return {}

    def decide_next_action(self, planner: Any, task: str, state: FlowState, analysis: Dict[str, Any]) -> Dict[str, Any]:
        return {"steps": []}

    def execute_policy_action(self, planner: Any, action: SkillAction, *, task_id: Optional[str] = None) -> Dict[str, Any]:
        if action.skill in {"hover", "click"}:
            return self._execute_point_action(action, task_id=task_id)
        if action.skill == "vision_brush":
            return self._execute_brush(action, task_id=task_id)
        if action.skill == "drag_control":
            return self._execute_drag_control(action, task_id=task_id)
        if action.skill in {"scroll", "zoom", "pan"}:
            return self._execute_navigation(action, task_id=task_id)
        return {
            "success": False,
            "backend": "echarts_playwright_mouse",
            "result": {"skill": action.skill, "task_id": task_id},
            "error": f"unsupported_echarts_skill: {action.skill}",
        }

    def execute_step(self, planner: Any, step: Dict[str, Any], *, task_id: Optional[str] = None) -> Dict[str, Any]:
        return self.execute_policy_action(planner, SkillAction.from_step(step), task_id=task_id)

    def run_layered_task(
        self,
        planner: Any,
        task: str,
        *,
        task_id: Optional[str] = None,
        history: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        state = self.build_state(planner, task, history=history)
        return {"state": state, "success": False, "analysis_only": False}

    def tooltip_state(self) -> Dict[str, Any]:
        script = """() => {
              const texts = Array.from(document.querySelectorAll('div'))
                .map(el => {
                  const style = getComputedStyle(el);
                  const rect = el.getBoundingClientRect();
                  const text = (el.innerText || '').trim();
                  return {
                    text,
                    visible: Boolean(text) && style.display !== 'none' && style.visibility !== 'hidden' && rect.width > 0 && rect.height > 0,
                    bbox: { x: rect.left, y: rect.top, width: rect.width, height: rect.height },
                    position: style.position,
                    zIndex: style.zIndex,
                    pointerEvents: style.pointerEvents,
                    background: style.backgroundColor,
                    boxShadow: style.boxShadow
                  };
                })
                .filter(item => {
                  if (!item.visible || !item.text) return false;
                  const text = item.text.trim();
                  if (text.includes('Download') || text.includes('Examples')) return false;
                  if (text.includes('Close Controls')) return false;
                  if (text.includes('Chart has been generated')) return false;
                  if (text === 'Run' || text === 'Screenshot' || text === 'Share') return false;
                  const zIndex = Number.parseInt(item.zIndex || '0', 10) || 0;
                  const isOverlay = item.position === 'absolute' && item.pointerEvents === 'none';
                  const compact = item.bbox && item.bbox.width < 420 && item.bbox.height < 320;
                  if (!(isOverlay && compact && (zIndex >= 1000 || item.background !== 'rgba(0, 0, 0, 0)'))) return false;
                  return true;
                });
              const tooltip = texts[texts.length - 1] || { visible: false, text: '', bbox: null };
              return { visible: Boolean(tooltip.visible), text: tooltip.text || '', bbox: tooltip.bbox };
            }"""
        candidates: list[dict[str, Any]] = []
        try:
            candidates.append(dict(self.page.evaluate(script) or {}))
        except Exception:
            pass
        for frame in getattr(self.page, "frames", []) or []:
            if frame == getattr(self.page, "main_frame", None):
                continue
            try:
                tooltip = dict(frame.evaluate(script) or {})
            except Exception:
                continue
            bbox = tooltip.get("bbox")
            if tooltip.get("visible") and isinstance(bbox, dict):
                dx, dy = self._frame_offset(frame)
                bbox["x"] = float(bbox.get("x") or 0) + dx
                bbox["y"] = float(bbox.get("y") or 0) + dy
            candidates.append(tooltip)
        for item in reversed(candidates):
            if item.get("visible") and str(item.get("text") or "").strip():
                return item
        return candidates[0] if candidates else {"visible": False, "text": "", "bbox": None}

    def _execute_point_action(self, action: SkillAction, *, task_id: Optional[str]) -> Dict[str, Any]:
        point = self._point_from_action(action)
        if point is None:
            return self._error(action, "missing_point", task_id)
        point = [float(round(point[0])), float(round(point[1]))]
        if action.skill == "click":
            self.page.mouse.click(point[0], point[1])
        else:
            self.page.mouse.move(point[0], point[1])
        self.page.wait_for_timeout(350)
        tooltip = self.tooltip_state()
        return {
            "success": True,
            "backend": "echarts_playwright_mouse",
            "result": {
                "skill": action.skill,
                "actual_hover_point": point if action.skill == "hover" else None,
                "actual_click_point": point if action.skill == "click" else None,
                "tooltip_visible": bool(tooltip.get("visible")),
                "tooltip_text": str(tooltip.get("text") or ""),
                "method": "mouse_move" if action.skill == "hover" else "mouse_click",
                "task_id": task_id,
            },
        }

    def _execute_brush(self, action: SkillAction, *, task_id: Optional[str]) -> Dict[str, Any]:
        bbox = self._bbox_from_action(action)
        if bbox is None:
            return self._error(action, "missing_brush_bbox", task_id)
        x1, y1, x2, y2 = [float(round(value)) for value in bbox]
        bbox = [x1, y1, x2, y2]
        self.page.mouse.move(x1, y1)
        self.page.mouse.down()
        self.page.mouse.move(x2, y2, steps=8)
        self.page.mouse.up()
        self.page.wait_for_timeout(350)
        return {
            "success": True,
            "backend": "echarts_playwright_mouse",
            "result": {
                "skill": action.skill,
                "actual_region_pixel": bbox,
                "method": "mouse_drag",
                "task_id": task_id,
            },
        }

    def _execute_drag_control(self, action: SkillAction, *, task_id: Optional[str]) -> Dict[str, Any]:
        params = dict(action.params or {})
        if str(params.get("mode") or "") == "range_select":
            result = self._execute_range_select_control(action, task_id=task_id)
            if result is not None:
                return result
        points = self._drag_points_from_action(action)
        if points is None:
            return self._error(action, "missing_drag_control_points", task_id)
        start, end = points
        start = [float(round(start[0])), float(round(start[1]))]
        end = [float(round(end[0])), float(round(end[1]))]
        self.page.mouse.move(start[0], start[1])
        self.page.mouse.down()
        self.page.mouse.move(end[0], end[1], steps=10)
        self.page.mouse.up()
        self.page.wait_for_timeout(350)
        return {
            "success": True,
            "backend": "echarts_playwright_mouse",
            "result": {
                "skill": action.skill,
                "actual_drag_start": start,
                "actual_drag_end": end,
                "method": "mouse_drag_control",
                "task_id": task_id,
            },
        }

    def _execute_range_select_control(self, action: SkillAction, *, task_id: Optional[str]) -> Optional[Dict[str, Any]]:
        points = self._drag_points_from_action(action)
        if points is None:
            return None
        target_start, target_end = points
        if target_end[0] < target_start[0]:
            target_start, target_end = target_end, target_start
        handles = self._datazoom_handle_centers()
        if len(handles) < 2:
            return None
        left_handle, right_handle = sorted(handles[:2], key=lambda point: point[0])
        drag_log: list[dict[str, list[float]]] = []
        for source, target in ((left_handle, target_start), (right_handle, target_end)):
            source_point = [float(round(source[0])), float(round(source[1]))]
            target_point = [float(round(target[0])), float(round(source[1]))]
            self.page.mouse.move(source_point[0], source_point[1])
            self.page.mouse.down()
            self.page.mouse.move(target_point[0], target_point[1], steps=12)
            self.page.mouse.up()
            self.page.wait_for_timeout(180)
            drag_log.append({"from": source_point, "to": target_point})
        self.page.wait_for_timeout(350)
        return {
            "success": True,
            "backend": "echarts_playwright_mouse",
            "result": {
                "skill": action.skill,
                "actual_drag_start": [float(round(target_start[0])), float(round(target_start[1]))],
                "actual_drag_end": [float(round(target_end[0])), float(round(target_end[1]))],
                "handle_drags": drag_log,
                "method": "mouse_drag_control_handles",
                "task_id": task_id,
            },
        }

    def _execute_navigation(self, action: SkillAction, *, task_id: Optional[str]) -> Dict[str, Any]:
        params = dict(action.params or {})
        direction = str(params.get("direction") or "down").lower()
        default_distance = 400
        distance = float(params.get("distance_px") or default_distance)
        wheel_steps = int(params.get("wheel_steps") or (3 if action.skill == "zoom" else 1))
        dx, dy = 0.0, distance
        if action.skill == "zoom":
            dy = -distance if float(params.get("scale") or 1.2) > 1 else distance
        elif direction == "up":
            dy = -distance
        elif direction == "left":
            dx, dy = -distance, 0.0
        elif direction == "right":
            dx, dy = distance, 0.0
        center = self._chart_center()
        if center is not None:
            self.page.mouse.move(center[0], center[1])
        for _ in range(max(1, wheel_steps)):
            self.page.mouse.wheel(dx, dy)
            self.page.wait_for_timeout(120)
        self.page.wait_for_timeout(350)
        changed_key = "zoom_changed" if action.skill == "zoom" else f"{action.skill}_changed"
        return {
            "success": True,
            "backend": "echarts_playwright_mouse",
            "result": {
                "skill": action.skill,
                "delta": [dx * max(1, wheel_steps), dy * max(1, wheel_steps)],
                "method": "mouse_wheel",
                "wheel_steps": max(1, wheel_steps),
                "target_point": center,
                changed_key: True,
                "task_id": task_id,
            },
        }

    def _point_from_action(self, action: SkillAction) -> Optional[List[float]]:
        params = dict(action.params or {})
        for key in ("hover_point", "click_point"):
            value = params.get(key)
            if isinstance(value, (list, tuple)) and len(value) == 2:
                return [float(value[0]), float(value[1])]
        bbox = self._bbox_from_action(action)
        if bbox:
            return [(bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2]
        return None

    def _bbox_from_action(self, action: SkillAction) -> Optional[List[float]]:
        params = dict(action.params or {})
        target_region = params.get("target_region")
        bbox = params.get("target_bbox") or params.get("bbox")
        if isinstance(target_region, dict):
            bbox = bbox or target_region.get("bbox")
        if isinstance(bbox, (list, tuple)) and len(bbox) == 4:
            return [float(item) for item in bbox]
        return None

    def _drag_points_from_action(self, action: SkillAction) -> Optional[List[List[float]]]:
        params = dict(action.params or {})
        start = params.get("start_point") or params.get("drag_start")
        end = params.get("end_point") or params.get("drag_end")
        if isinstance(start, (list, tuple)) and len(start) == 2 and isinstance(end, (list, tuple)) and len(end) == 2:
            return [[float(start[0]), float(start[1])], [float(end[0]), float(end[1])]]
        bbox = self._bbox_from_action(action)
        if bbox:
            y = (bbox[1] + bbox[3]) / 2.0
            return [[bbox[0], y], [bbox[2], y]]
        return None

    def _error(self, action: SkillAction, error: str, task_id: Optional[str]) -> Dict[str, Any]:
        return {
            "success": False,
            "backend": "echarts_playwright_mouse",
            "result": {"skill": action.skill, "task_id": task_id},
            "error": error,
        }

    def _chart_center(self) -> Optional[List[float]]:
        script = """() => {
              const canvas = document.querySelector('[_echarts_instance_] canvas, canvas');
              if (!canvas) return null;
              const rect = canvas.getBoundingClientRect();
              if (!rect || rect.width <= 0 || rect.height <= 0) return null;
              return [(rect.left + rect.right) / 2, (rect.top + rect.bottom) / 2];
            }"""
        try:
            point = self.page.evaluate(script)
        except Exception:
            point = None
        if isinstance(point, (list, tuple)) and len(point) == 2:
            return [float(point[0]), float(point[1])]
        for frame in getattr(self.page, "frames", []) or []:
            if frame == getattr(self.page, "main_frame", None):
                continue
            try:
                frame_point = frame.evaluate(script)
            except Exception:
                continue
            if not isinstance(frame_point, (list, tuple)) or len(frame_point) != 2:
                continue
            dx, dy = self._frame_offset(frame)
            return [float(frame_point[0]) + dx, float(frame_point[1]) + dy]
        return None

    def _datazoom_handle_centers(self) -> List[List[float]]:
        script = r"""() => {
              const host = document.querySelector('div[_echarts_instance_]');
              if (!host || !window.echarts) return [];
              const chart = window.echarts.getInstanceByDom(host);
              if (!chart || !chart.getZr) return [];
              const canvas = host.querySelector('canvas') || host;
              const rect = canvas.getBoundingClientRect();
              function bbox(display) {
                let raw = null;
                let transform = null;
                try {
                  raw = display.getBoundingRect && display.getBoundingRect();
                  transform = display.getComputedTransform && display.getComputedTransform();
                } catch (error) {
                  raw = null;
                  transform = null;
                }
                if (!raw) return null;
                const matrix = Array.isArray(transform) ? transform : [1, 0, 0, 1, 0, 0];
                const corners = [
                  [raw.x, raw.y],
                  [raw.x + raw.width, raw.y],
                  [raw.x, raw.y + raw.height],
                  [raw.x + raw.width, raw.y + raw.height]
                ].map(point => [
                  rect.left + matrix[0] * point[0] + matrix[2] * point[1] + matrix[4],
                  rect.top + matrix[1] * point[0] + matrix[3] * point[1] + matrix[5]
                ]);
                return [
                  Math.min(...corners.map(point => point[0])),
                  Math.min(...corners.map(point => point[1])),
                  Math.max(...corners.map(point => point[0])),
                  Math.max(...corners.map(point => point[1]))
                ];
              }
              return chart.getZr().storage.getDisplayList()
                .map(display => ({
                  bbox: bbox(display),
                  cursor: display && display.cursor,
                  draggable: Boolean(display && display.draggable),
                  type: display && display.type,
                  z: display && display.z,
                  z2: display && display.z2
                }))
                .filter(item => item.bbox && item.draggable && item.cursor === 'ew-resize' && item.type === 'path')
                .sort((left, right) => left.bbox[0] - right.bbox[0])
                .slice(0, 2)
                .map(item => [(item.bbox[0] + item.bbox[2]) / 2, (item.bbox[1] + item.bbox[3]) / 2]);
            }"""
        points = self._evaluate_page_and_frames(script)
        if not isinstance(points, list):
            return []
        result: list[list[float]] = []
        for item in points:
            if isinstance(item, (list, tuple)) and len(item) == 2:
                result.append([float(item[0]), float(item[1])])
        return result

    def _evaluate_page_and_frames(self, script: str) -> Any:
        try:
            value = self.page.evaluate(script)
        except Exception:
            value = None
        if value:
            return value
        for frame in getattr(self.page, "frames", []) or []:
            if frame == getattr(self.page, "main_frame", None):
                continue
            try:
                frame_value = frame.evaluate(script)
            except Exception:
                continue
            if not frame_value:
                continue
            dx, dy = self._frame_offset(frame)
            return self._offset_points(frame_value, dx, dy)
        return value

    def _offset_points(self, points: Any, dx: float, dy: float) -> Any:
        if not isinstance(points, list):
            return points
        adjusted = []
        for point in points:
            if isinstance(point, (list, tuple)) and len(point) == 2:
                adjusted.append([float(point[0]) + dx, float(point[1]) + dy])
            else:
                adjusted.append(point)
        return adjusted

    def _frame_offset(self, frame: Any) -> tuple[float, float]:
        try:
            element = frame.frame_element()
            bbox = element.bounding_box()
        except Exception:
            bbox = None
        if not isinstance(bbox, dict):
            return (0.0, 0.0)
        return (float(bbox.get("x") or 0), float(bbox.get("y") or 0))


__all__ = ["EChartsRuntimeBackend"]
