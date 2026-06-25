"""Resolve policy-level actions into legacy executable skill parameters."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from newAgent.src.core.viewport import viewport
from newAgent.src.rl.schema import SkillAction


SCREEN_PX = "screen_px"
NORM_0_1000 = "norm_0_1000"


@dataclass
class ActionResolution:
    """Result of grounding a policy action for the current executor."""

    action: SkillAction
    original_params: Dict[str, Any]
    resolved_params: Dict[str, Any]
    coordinate_space: str
    notes: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "skill": self.action.skill,
            "original_params": dict(self.original_params),
            "resolved_params": dict(self.resolved_params),
            "coordinate_space": self.coordinate_space,
            "notes": list(self.notes),
        }


class PolicyActionResolver:
    """Bridge policy JSON contracts and concrete skill executors.

    The policy layer is allowed to express actions with grounded targets such as
    click_point, target_bbox, bbox, or target_region. The current legacy skills
    still expect x/y for click/hover and region for vision_brush, mostly in the
    normalized 0-1000 coordinate space. This resolver keeps that conversion in
    one place instead of spreading coordinate heuristics through prompts.
    """

    def resolve(self, action: SkillAction, *, browser: Optional[Any] = None) -> ActionResolution:
        params = dict(action.params or {})
        notes: List[str] = []
        coordinate_space = self._coordinate_space(params)

        if action.skill == "click":
            resolved = self._resolve_point_action(params, browser=browser, coordinate_space=coordinate_space, notes=notes)
        elif action.skill == "hover":
            resolved = self._resolve_point_action(params, browser=browser, coordinate_space=coordinate_space, notes=notes)
        elif action.skill == "drag_control":
            resolved = self._resolve_drag_action(params, browser=browser, coordinate_space=coordinate_space, notes=notes)
        elif action.skill == "vision_brush":
            resolved = self._resolve_region_action(params, browser=browser, coordinate_space=coordinate_space, notes=notes)
        else:
            resolved = params

        resolved_action = SkillAction(
            skill=action.skill,
            params=resolved,
            reason=action.reason,
            confidence=action.confidence,
        )
        return ActionResolution(
            action=resolved_action,
            original_params=params,
            resolved_params=resolved,
            coordinate_space=coordinate_space,
            notes=notes,
        )

    def _resolve_point_action(
        self,
        params: Dict[str, Any],
        *,
        browser: Optional[Any],
        coordinate_space: str,
        notes: List[str],
    ) -> Dict[str, Any]:
        if "x" in params and "y" in params:
            notes.append("legacy_x_y_preserved")
            return params

        point = _as_point(params.get("click_point")) or _as_point(params.get("hover_point"))
        if point is None:
            point = _center_of_bbox(_extract_bbox(params))
            if point is not None:
                notes.append("point_from_bbox_center")

        if point is None:
            notes.append("no_point_to_resolve")
            return params

        x, y = self._point_to_legacy_norm(point, browser=browser, coordinate_space=coordinate_space)
        resolved = dict(params)
        resolved["x"] = x
        resolved["y"] = y
        notes.append(f"{coordinate_space}_point_to_legacy_x_y")
        return resolved

    def _resolve_region_action(
        self,
        params: Dict[str, Any],
        *,
        browser: Optional[Any],
        coordinate_space: str,
        notes: List[str],
    ) -> Dict[str, Any]:
        if _as_bbox(params.get("region")) is not None:
            notes.append("legacy_region_preserved")
            return params

        bbox = _extract_bbox(params)
        if bbox is None:
            notes.append("no_region_to_resolve")
            return params

        region = self._bbox_to_legacy_norm(bbox, browser=browser, coordinate_space=coordinate_space)
        resolved = dict(params)
        resolved["region"] = region
        notes.append(f"{coordinate_space}_bbox_to_legacy_region")
        return resolved

    def _resolve_drag_action(
        self,
        params: Dict[str, Any],
        *,
        browser: Optional[Any],
        coordinate_space: str,
        notes: List[str],
    ) -> Dict[str, Any]:
        start_point = _as_point(params.get("start_point"))
        end_point = _as_point(params.get("end_point"))
        bbox = _extract_bbox(params)
        if start_point is None and bbox is not None:
            start_point = _center_of_bbox(bbox)
            notes.append("drag_start_from_bbox_center")
        if end_point is None and start_point is not None:
            end_point = list(start_point)
            notes.append("drag_end_fallback_to_start")
        if start_point is None or end_point is None:
            notes.append("no_drag_points_to_resolve")
            return params
        resolved = dict(params)
        resolved["start_point"] = self._point_to_screen_px(
            start_point,
            browser=browser,
            coordinate_space=coordinate_space,
        )
        resolved["end_point"] = self._point_to_screen_px(
            end_point,
            browser=browser,
            coordinate_space=coordinate_space,
        )
        notes.append(f"{coordinate_space}_drag_points_to_screen_px")
        return resolved

    def _coordinate_space(self, params: Dict[str, Any]) -> str:
        value = params.get("coordinate_space")
        if isinstance(value, str) and value.strip():
            return _normalize_coordinate_space(value)

        target_region = params.get("target_region")
        if isinstance(target_region, dict):
            value = target_region.get("coordinate_space")
            if isinstance(value, str) and value.strip():
                return _normalize_coordinate_space(value)

        return SCREEN_PX

    def _point_to_legacy_norm(
        self,
        point: List[float],
        *,
        browser: Optional[Any],
        coordinate_space: str,
    ) -> tuple[float, float]:
        if coordinate_space == SCREEN_PX:
            self._sync_viewport(browser)
            return viewport.pixel_to_norm(int(point[0]), int(point[1]))
        return float(point[0]), float(point[1])

    def _bbox_to_legacy_norm(
        self,
        bbox: List[float],
        *,
        browser: Optional[Any],
        coordinate_space: str,
    ) -> List[float]:
        if coordinate_space == SCREEN_PX:
            self._sync_viewport(browser)
            return viewport.region_pixel_to_norm([int(value) for value in bbox])
        return [float(value) for value in bbox]

    def _point_to_screen_px(
        self,
        point: List[float],
        *,
        browser: Optional[Any],
        coordinate_space: str,
    ) -> List[float]:
        if coordinate_space == SCREEN_PX:
            return [float(point[0]), float(point[1])]
        self._sync_viewport(browser)
        width, height = viewport.get_size()
        width = float(width or 1000)
        height = float(height or 1000)
        return [float(point[0]) * width / 1000.0, float(point[1]) * height / 1000.0]

    def _sync_viewport(self, browser: Optional[Any]) -> None:
        if browser is not None:
            viewport.sync_from_browser(browser)


def resolve_policy_action(action: SkillAction, *, browser: Optional[Any] = None) -> ActionResolution:
    return PolicyActionResolver().resolve(action, browser=browser)


def _normalize_coordinate_space(value: str) -> str:
    normalized = value.strip().lower().replace("-", "_")
    if normalized in {"norm", "normalized", "norm_1000", "normalized_0_1000", "0_1000"}:
        return NORM_0_1000
    if normalized in {
        "pixel",
        "pixels",
        "screen",
        "screen_pixel",
        "screen_pixels",
        "screen_px",
        "viewport",
        "viewport_css",
        "viewport_css_px",
        "css_px",
    }:
        return SCREEN_PX
    return normalized


def _extract_bbox(params: Dict[str, Any]) -> Optional[List[float]]:
    target_region = params.get("target_region")
    return (
        _as_bbox(params.get("bbox"))
        or _as_bbox(params.get("target_bbox"))
        or _as_bbox(target_region.get("bbox") if isinstance(target_region, dict) else None)
    )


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


def _center_of_bbox(bbox: Optional[List[float]]) -> Optional[List[float]]:
    if bbox is None:
        return None
    x1, y1, x2, y2 = bbox
    return [(x1 + x2) / 2.0, (y1 + y2) / 2.0]


__all__ = ["ActionResolution", "PolicyActionResolver", "resolve_policy_action"]
