"""Runtime backend for live D3/SVG pages."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

from newAgent.src.agent.flow_state import FlowState
from newAgent.src.rl.schema import SkillAction
from newAgent.src.runtime.backend import BackendCapabilities
from newAgent.src.runtime.d3_probe import D3Probe


class D3RuntimeBackend:
    """Build observations and execute mouse actions on D3 SVG charts."""

    supports_direct_policy_execution = True

    def __init__(
        self,
        page: Any,
        *,
        screenshot_path: str | Path = "logs/screenshots/d3.png",
        probe: Optional[D3Probe] = None,
    ) -> None:
        self.page = page
        self.screenshot_path = Path(screenshot_path)
        self.probe = probe or D3Probe()
        self.capabilities = BackendCapabilities(
            backend_type="d3",
            surface_type="web_svg",
            executable_skills=["hover", "click", "vision_brush", "scroll", "zoom", "pan", "vision_analyze", "locate_region"],
            observation_sources=["screenshot", "dom_probe", "svg", "d3"],
            state_signals=[
                "tooltip_visible",
                "tooltip_text",
                "brush_extent",
                "selected_count",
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
        probe_data = self.probe.probe(self.page, task=task)
        tooltip = self.tooltip_state()
        if tooltip.get("visible") or tooltip.get("text"):
            probe_data["tooltip"] = tooltip
            probe_data.setdefault("summary", {})["tooltip_visible"] = bool(tooltip.get("visible"))
            probe_data.setdefault("summary", {})["tooltip_text"] = str(tooltip.get("text") or "")
        return FlowState(
            task=task,
            screenshot_path=str(self.screenshot_path),
            dom_hint="Live D3 SVG chart.",
            viewport=self._viewport_state(),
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
        if action.skill in {"scroll", "zoom", "pan"}:
            return self._execute_navigation(action, task_id=task_id)
        return {
            "success": False,
            "backend": "d3_playwright_mouse",
            "result": {"skill": action.skill, "task_id": task_id},
            "error": f"unsupported_d3_skill: {action.skill}",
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
              const candidates = Array.from(document.querySelectorAll('[role="tooltip"], .tooltip, #tooltip, .chart-tooltip'))
                .map(el => {
                  const rect = el.getBoundingClientRect();
                  const style = getComputedStyle(el);
                  const text = (el.textContent || '').trim();
                  return {
                    text,
                    visible: Boolean(text) && style.display !== 'none' && style.visibility !== 'hidden' && rect.width > 0 && rect.height > 0,
                    bbox: { x: rect.left, y: rect.top, width: rect.width, height: rect.height }
                  };
                })
                .filter(item => item.visible && item.text);
              const stateTooltip = (window.__d3ChartState && window.__d3ChartState.tooltip) || {};
              const tooltip = candidates[candidates.length - 1] || stateTooltip || { visible: false, text: '', bbox: null };
              return { visible: Boolean(tooltip.visible), text: tooltip.text || '', bbox: tooltip.bbox || null };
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
        if not self._point_in_viewport(point):
            return self._error(action, "point_out_of_viewport", task_id, {"point": point, "viewport": self._viewport_state()})
        if action.skill == "click":
            self.page.mouse.click(point[0], point[1])
        else:
            self.page.mouse.move(point[0], point[1])
        self.page.wait_for_timeout(350)
        tooltip = self.tooltip_state()
        return {
            "success": True,
            "backend": "d3_playwright_mouse",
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
        if not self._bbox_intersects_viewport(bbox):
            return self._error(action, "bbox_out_of_viewport", task_id, {"bbox": bbox, "viewport": self._viewport_state()})
        x1, y1, x2, y2 = bbox
        self.page.mouse.move(x1, y1)
        self.page.mouse.down()
        self.page.mouse.move(x2, y2, steps=8)
        self.page.mouse.up()
        self.page.wait_for_timeout(350)
        selected_count = self._selected_count()
        return {
            "success": True,
            "backend": "d3_playwright_mouse",
            "result": {
                "skill": action.skill,
                "actual_region_pixel": bbox,
                "selected_count": selected_count,
                "method": "mouse_drag",
                "task_id": task_id,
            },
        }

    def _execute_navigation(self, action: SkillAction, *, task_id: Optional[str]) -> Dict[str, Any]:
        params = dict(action.params or {})
        direction = str(params.get("direction") or "down").lower()
        distance = float(params.get("distance_px") or 400)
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
            "backend": "d3_playwright_mouse",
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

    def _selected_count(self) -> Optional[int]:
        try:
            value = self.page.evaluate("""() => {
              const state = window.__d3ChartState || {};
              const value = state.selectedCount != null ? state.selectedCount : state.selected_count;
              return value == null ? null : value;
            }""")
        except Exception:
            value = None
        try:
            return int(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    def _error(
        self,
        action: SkillAction,
        error: str,
        task_id: Optional[str],
        extra: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        result = {"skill": action.skill, "task_id": task_id}
        if extra:
            result.update(extra)
        return {
            "success": False,
            "backend": "d3_playwright_mouse",
            "result": result,
            "error": error,
        }

    def _viewport_state(self) -> Dict[str, Any]:
        viewport = dict(getattr(self.page, "viewport_size", None) or {})
        try:
            scroll = self.page.evaluate("() => ({ scrollX: window.scrollX, scrollY: window.scrollY })") or {}
        except Exception:
            scroll = {}
        return {**viewport, **dict(scroll or {})}

    def _point_in_viewport(self, point: List[float]) -> bool:
        viewport = self._viewport_state()
        width = float(viewport.get("width") or 0)
        height = float(viewport.get("height") or 0)
        if width <= 0 or height <= 0:
            return True
        return 0 <= float(point[0]) <= width and 0 <= float(point[1]) <= height

    def _bbox_intersects_viewport(self, bbox: List[float]) -> bool:
        viewport = self._viewport_state()
        width = float(viewport.get("width") or 0)
        height = float(viewport.get("height") or 0)
        if width <= 0 or height <= 0:
            return True
        x1, y1, x2, y2 = [float(value) for value in bbox]
        return max(x1, 0.0) < min(x2, width) and max(y1, 0.0) < min(y2, height)

    def _chart_center(self) -> Optional[List[float]]:
        script = """() => {
              const target = document.querySelector('[data-d3-zoom-target], .zoom-rect, svg[data-chart-library="d3"], svg[data-d3-chart], svg');
              if (!target) return null;
              const rect = target.getBoundingClientRect();
              if (!rect || rect.width <= 0 || rect.height <= 0) return null;
              return [(rect.left + rect.right) / 2, (rect.top + rect.bottom) / 2];
            }"""
        try:
            point = self.page.evaluate(script)
        except Exception:
            point = None
        if isinstance(point, (list, tuple)) and len(point) == 2:
            return [float(point[0]), float(point[1])]
        return None

    def _frame_offset(self, frame: Any) -> tuple[float, float]:
        try:
            element = frame.frame_element()
            bbox = element.bounding_box()
        except Exception:
            bbox = None
        if not isinstance(bbox, dict):
            return (0.0, 0.0)
        return (float(bbox.get("x") or 0), float(bbox.get("y") or 0))


__all__ = ["D3RuntimeBackend"]
