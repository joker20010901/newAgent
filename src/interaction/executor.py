"""Unified executor for interaction-level chart actions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from newAgent.src.interaction.models import PolicyContext
from newAgent.src.rl.schema import SkillAction, is_meta_action


ExecutorCallable = Callable[..., Dict[str, Any]]


@dataclass
class ExecutionEnvelope:
    """Normalized action execution result."""

    success: bool
    result: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None
    backend: str = "unknown"
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "success": bool(self.success),
            "result": dict(self.result),
            "error": self.error,
            "backend": self.backend,
            "metadata": dict(self.metadata),
        }


class InteractionExecutor:
    """Execute resolved SkillAction objects through a real runtime backend."""

    def __init__(
        self,
        *,
        executor_fn: Optional[ExecutorCallable] = None,
        runtime_backend: Optional[Any] = None,
        planner: Optional[Any] = None,
        browser: Optional[Any] = None,
        forbid_dom_mutation_success: bool = True,
    ) -> None:
        self.executor_fn = executor_fn
        self.runtime_backend = runtime_backend
        self.planner = planner
        self.browser = browser
        self.forbid_dom_mutation_success = forbid_dom_mutation_success

    def execute(
        self,
        action: SkillAction,
        *,
        context: Optional[PolicyContext] = None,
        execute: bool = True,
        task_id: Optional[str] = None,
        browser: Optional[Any] = None,
    ) -> Dict[str, Any]:
        if is_meta_action(action.skill):
            return ExecutionEnvelope(
                success=False,
                result={"meta_action": action.to_dict(), "handled_without_execution": True},
                error=action.reason or f"Meta-action emitted: {action.skill}",
                backend="meta",
            ).to_dict()

        if action.skill == "stop":
            return ExecutionEnvelope(
                success=True,
                result={
                    "stop": True,
                    "params": dict(action.params),
                    "reason": action.reason or action.params.get("reason", ""),
                },
                backend="control",
            ).to_dict()

        if not execute:
            return ExecutionEnvelope(
                success=False,
                result={"skipped": True},
                error="execution_skipped",
                backend="none",
            ).to_dict()

        raw_result = self._execute_real_action(
            action,
            context=context,
            task_id=task_id,
            browser=browser,
        )
        return self._normalize_result(raw_result)

    def _execute_real_action(
        self,
        action: SkillAction,
        *,
        context: Optional[PolicyContext],
        task_id: Optional[str],
        browser: Optional[Any],
    ) -> Dict[str, Any]:
        if self.executor_fn is not None:
            try:
                return self.executor_fn(action, context=context)
            except TypeError:
                return self.executor_fn(action)

        if self.runtime_backend is not None and (
            self.planner is not None
            or bool(getattr(self.runtime_backend, "supports_direct_policy_execution", False))
        ):
            return self.runtime_backend.execute_policy_action(self.planner, action, task_id=task_id)

        active_browser = browser if browser is not None else self.browser
        if active_browser is not None and self.planner is not None:
            return self.planner.execute_policy_action(active_browser, action, task_id=task_id)

        if active_browser is not None:
            browser_result = self._execute_browser_mouse_action(active_browser, action, task_id=task_id)
            if browser_result is not None:
                return browser_result

        return {
            "success": False,
            "result": {},
            "error": "executor_not_attached",
            "backend": "none",
        }

    def _normalize_result(self, raw_result: Dict[str, Any]) -> Dict[str, Any]:
        payload = dict(raw_result or {})
        result = payload.get("result")
        if not isinstance(result, dict):
            result = {"value": result} if result is not None else {}

        normalized = ExecutionEnvelope(
            success=bool(payload.get("success")),
            result=result,
            error=payload.get("error"),
            backend=str(payload.get("backend") or result.get("backend") or "runtime"),
            metadata=dict(payload.get("metadata") or {}),
        )
        output = normalized.to_dict()
        if self.forbid_dom_mutation_success and self._looks_like_dom_mutation_success(output):
            output["success"] = False
            output["error"] = output.get("error") or "dom_mutation_is_not_real_execution_success"
            output.setdefault("metadata", {})["dom_mutation_rejected"] = True
        return output

    def _looks_like_dom_mutation_success(self, payload: Dict[str, Any]) -> bool:
        if not payload.get("success"):
            return False
        result = dict(payload.get("result") or {})
        metadata = dict(payload.get("metadata") or {})
        backend = str(payload.get("backend") or "").lower()
        mutation_flags = {
            result.get("dom_mutation"),
            result.get("dom_mutation_applied"),
            metadata.get("dom_mutation"),
            metadata.get("dom_mutation_applied"),
        }
        return backend == "dom_mutation" or any(flag is True for flag in mutation_flags)

    def _execute_browser_mouse_action(
        self,
        browser: Any,
        action: SkillAction,
        *,
        task_id: Optional[str],
    ) -> Optional[Dict[str, Any]]:
        page = self._page_from_browser(browser)
        mouse = getattr(page, "mouse", None) if page is not None else None
        if mouse is None:
            return None

        try:
            if action.skill == "hover":
                point = self._point_from_params(action.params, page=page)
                if point is None:
                    return self._browser_mouse_error(action, "missing_hover_point", task_id)
                x, y = point
                mouse.move(x, y)
                self._wait_for_browser(page)
                return {
                    "success": True,
                    "backend": "browser_mouse",
                    "result": {
                        "skill": action.skill,
                        "actual_hover_point": [x, y],
                        "method": "browser_mouse_move",
                        "task_id": task_id,
                    },
                }

            if action.skill == "click":
                point = self._point_from_params(action.params, page=page)
                if point is None:
                    return self._browser_mouse_error(action, "missing_click_point", task_id)
                x, y = point
                mouse.click(x, y)
                self._wait_for_browser(page)
                return {
                    "success": True,
                    "backend": "browser_mouse",
                    "result": {
                        "skill": action.skill,
                        "actual_click_point": [x, y],
                        "method": "browser_mouse_click",
                        "task_id": task_id,
                    },
                }

            if action.skill == "drag_control":
                points = self._drag_points_from_params(action.params, page=page)
                if points is None:
                    return self._browser_mouse_error(action, "missing_drag_control_points", task_id)
                start, end = points
                mouse.move(start[0], start[1])
                mouse.down()
                mouse.move(end[0], end[1], steps=10)
                mouse.up()
                self._wait_for_browser(page)
                return {
                    "success": True,
                    "backend": "browser_mouse",
                    "result": {
                        "skill": action.skill,
                        "actual_drag_start": start,
                        "actual_drag_end": end,
                        "method": "browser_mouse_drag_control",
                        "task_id": task_id,
                    },
                }

            if action.skill == "vision_brush":
                bbox = self._bbox_from_params(action.params, page=page)
                if bbox is None:
                    return self._browser_mouse_error(action, "missing_brush_region", task_id)
                x1, y1, x2, y2 = bbox
                mouse.move(x1, y1)
                mouse.down()
                mouse.move(x2, y2, steps=8)
                mouse.up()
                self._wait_for_browser(page)
                return {
                    "success": True,
                    "backend": "browser_mouse",
                    "result": {
                        "skill": action.skill,
                        "actual_region_pixel": [x1, y1, x2, y2],
                        "method": "browser_mouse_drag",
                        "task_id": task_id,
                    },
                }

            if action.skill == "scroll":
                dx, dy = self._scroll_delta(action.params)
                mouse.wheel(dx, dy)
                self._wait_for_browser(page)
                return {
                    "success": True,
                    "backend": "browser_mouse",
                    "result": {
                        "skill": action.skill,
                        "scroll_delta": [dx, dy],
                        "scroll_changed": True,
                        "method": "browser_mouse_wheel",
                        "task_id": task_id,
                    },
                }

            if action.skill == "zoom":
                dx, dy = self._zoom_delta(action.params)
                mouse.wheel(dx, dy)
                self._wait_for_browser(page)
                return {
                    "success": True,
                    "backend": "browser_mouse",
                    "result": {
                        "skill": action.skill,
                        "zoom_delta": [dx, dy],
                        "zoom_changed": True,
                        "method": "browser_mouse_wheel_zoom",
                        "task_id": task_id,
                    },
                }

            if action.skill == "pan":
                dx, dy = self._pan_delta(action.params)
                mouse.wheel(dx, dy)
                self._wait_for_browser(page)
                return {
                    "success": True,
                    "backend": "browser_mouse",
                    "result": {
                        "skill": action.skill,
                        "pan_delta": [dx, dy],
                        "pan_changed": True,
                        "method": "browser_mouse_wheel_pan",
                        "task_id": task_id,
                    },
                }
        except Exception as exc:
            return {
                "success": False,
                "backend": "browser_mouse",
                "result": {"skill": action.skill, "task_id": task_id},
                "error": f"browser_mouse_execution_failed: {exc}",
            }
        return None

    def _browser_mouse_error(self, action: SkillAction, error: str, task_id: Optional[str]) -> Dict[str, Any]:
        return {
            "success": False,
            "backend": "browser_mouse",
            "result": {"skill": action.skill, "task_id": task_id},
            "error": error,
        }

    def _page_from_browser(self, browser: Any) -> Optional[Any]:
        if browser is None:
            return None
        if getattr(browser, "mouse", None) is not None:
            return browser
        page = getattr(browser, "page", None)
        if page is not None:
            return page
        pages = getattr(browser, "pages", None)
        if callable(pages):
            try:
                values = pages()
                return values[0] if values else None
            except Exception:
                return None
        return None

    def _point_from_params(self, params: Dict[str, Any], *, page: Any) -> Optional[List[float]]:
        point = _as_point(params.get("hover_point")) or _as_point(params.get("click_point"))
        if point is not None:
            return point
        bbox = self._bbox_from_params(params, page=page)
        if bbox is not None:
            return [(bbox[0] + bbox[2]) / 2.0, (bbox[1] + bbox[3]) / 2.0]
        if "x" in params and "y" in params:
            try:
                return self._norm_point_to_pixel([float(params["x"]), float(params["y"])], page=page)
            except (TypeError, ValueError):
                return None
        return None

    def _drag_points_from_params(self, params: Dict[str, Any], *, page: Any) -> Optional[tuple[List[float], List[float]]]:
        start = _as_point(params.get("start_point")) or _as_point(params.get("drag_start"))
        end = _as_point(params.get("end_point")) or _as_point(params.get("drag_end"))
        if start is None:
            bbox = self._bbox_from_params(params, page=page)
            if bbox is not None:
                start = [(bbox[0] + bbox[2]) / 2.0, (bbox[1] + bbox[3]) / 2.0]
        if end is None:
            end = start
        if start is None or end is None:
            return None
        return (start, end)

    def _bbox_from_params(self, params: Dict[str, Any], *, page: Any) -> Optional[List[float]]:
        target_region = params.get("target_region")
        bbox = (
            _as_bbox(params.get("bbox"))
            or _as_bbox(params.get("target_bbox"))
            or _as_bbox(target_region.get("bbox") if isinstance(target_region, dict) else None)
        )
        if bbox is not None:
            return bbox
        region = _as_bbox(params.get("region"))
        if region is not None:
            return self._norm_region_to_pixel(region, page=page)
        return None

    def _norm_point_to_pixel(self, point: List[float], *, page: Any) -> List[float]:
        width, height = self._viewport_size(page)
        return [point[0] * width / 1000.0, point[1] * height / 1000.0]

    def _norm_region_to_pixel(self, region: List[float], *, page: Any) -> List[float]:
        width, height = self._viewport_size(page)
        return [
            region[0] * width / 1000.0,
            region[1] * height / 1000.0,
            region[2] * width / 1000.0,
            region[3] * height / 1000.0,
        ]

    def _viewport_size(self, page: Any) -> tuple[float, float]:
        viewport = getattr(page, "viewport_size", None) or {}
        return float(viewport.get("width") or 1000), float(viewport.get("height") or 1000)

    def _wait_for_browser(self, page: Any) -> None:
        wait_for_timeout = getattr(page, "wait_for_timeout", None)
        if callable(wait_for_timeout):
            wait_for_timeout(50)

    def _scroll_delta(self, params: Dict[str, Any]) -> tuple[float, float]:
        distance = self._distance_px(params, default=500.0)
        direction = str(params.get("direction") or "down").lower()
        if direction == "up":
            return (0.0, -distance)
        if direction == "left":
            return (-distance, 0.0)
        if direction == "right":
            return (distance, 0.0)
        return (0.0, distance)

    def _zoom_delta(self, params: Dict[str, Any]) -> tuple[float, float]:
        try:
            scale = float(params.get("scale") or 1.2)
        except (TypeError, ValueError):
            scale = 1.2
        distance = self._distance_px(params, default=400.0)
        return (0.0, -distance if scale > 1.0 else distance)

    def _pan_delta(self, params: Dict[str, Any]) -> tuple[float, float]:
        return self._scroll_delta(params)

    def _distance_px(self, params: Dict[str, Any], *, default: float) -> float:
        try:
            value = float(params.get("distance_px") or default)
        except (TypeError, ValueError):
            value = default
        return max(1.0, value)


def _as_point(value: Any) -> Optional[List[float]]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    try:
        return [float(value[0]), float(value[1])]
    except (TypeError, ValueError):
        return None


def _as_bbox(value: Any) -> Optional[List[float]]:
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return None
    try:
        return [float(item) for item in value]
    except (TypeError, ValueError):
        return None


__all__ = ["ExecutionEnvelope", "ExecutorCallable", "InteractionExecutor"]
