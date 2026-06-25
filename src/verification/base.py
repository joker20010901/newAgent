"""Shared helpers for policy verification."""

from __future__ import annotations

from typing import Any, Dict, List, Optional


def as_bbox(value: Any) -> Optional[List[float]]:
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return None
    try:
        return [float(item) for item in value]
    except (TypeError, ValueError):
        return None


def as_point(value: Any) -> Optional[List[float]]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    try:
        return [float(item) for item in value]
    except (TypeError, ValueError):
        return None


def point_in_bbox(point: List[float], bbox: List[float]) -> bool:
    x, y = point
    x1, y1, x2, y2 = bbox
    left, right = sorted([x1, x2])
    top, bottom = sorted([y1, y2])
    return left <= x <= right and top <= y <= bottom


def bbox_iou(a: List[float], b: List[float]) -> float:
    ax1, ay1, ax2, ay2 = _normalized_bbox(a)
    bx1, by1, bx2, by2 = _normalized_bbox(b)
    inter_w = max(0.0, min(ax2, bx2) - max(ax1, bx1))
    inter_h = max(0.0, min(ay2, by2) - max(ay1, by1))
    intersection = inter_w * inter_h
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = area_a + area_b - intersection
    if union <= 0:
        return 0.0
    return intersection / union


def target_bbox_from_ground_truth(ground_truth: Dict[str, Any]) -> Optional[List[float]]:
    return (
        as_bbox(ground_truth.get("target_bbox"))
        or as_bbox(ground_truth.get("bbox"))
        or as_bbox((ground_truth.get("target_region") or {}).get("bbox") if isinstance(ground_truth.get("target_region"), dict) else None)
    )


def action_bbox(params: Dict[str, Any]) -> Optional[List[float]]:
    target_region = params.get("target_region")
    return (
        as_bbox(params.get("bbox"))
        or as_bbox(params.get("target_bbox"))
        or as_bbox(target_region.get("bbox") if isinstance(target_region, dict) else None)
    )


def action_point(params: Dict[str, Any]) -> Optional[List[float]]:
    return as_point(params.get("click_point")) or as_point(params.get("hover_point")) or _center_of_bbox(as_bbox(params.get("target_bbox")))


def result_payload(result: Dict[str, Any]) -> Dict[str, Any]:
    payload = result.get("result") if isinstance(result, dict) else None
    return dict(payload) if isinstance(payload, dict) else {}


def executed_point_from_result(result: Dict[str, Any]) -> Optional[List[float]]:
    payload = result_payload(result)
    if "x_pixel" in payload and "y_pixel" in payload:
        return as_point([payload.get("x_pixel"), payload.get("y_pixel")])
    return (
        as_point(payload.get("actual_click_point"))
        or as_point(payload.get("executed_click_point"))
        or as_point(payload.get("click_point"))
        or as_point(payload.get("actual_hover_point"))
        or as_point(payload.get("hover_point"))
    )


def executed_bbox_from_result(result: Dict[str, Any]) -> Optional[List[float]]:
    payload = result_payload(result)
    return (
        as_bbox(payload.get("actual_region_pixel"))
        or as_bbox(payload.get("executed_region_pixel"))
        or as_bbox(payload.get("region_pixel"))
        or as_bbox(payload.get("selection_pixel"))
        or as_bbox(payload.get("brush_bbox"))
        or as_bbox(payload.get("selection_bbox"))
        or as_bbox(payload.get("actual_bbox"))
        or as_bbox(payload.get("bbox"))
    )


def _center_of_bbox(bbox: Optional[List[float]]) -> Optional[List[float]]:
    if bbox is None:
        return None
    x1, y1, x2, y2 = bbox
    return [(x1 + x2) / 2.0, (y1 + y2) / 2.0]


def _normalized_bbox(bbox: List[float]) -> List[float]:
    x1, y1, x2, y2 = bbox
    left, right = sorted([x1, x2])
    top, bottom = sorted([y1, y2])
    return [left, top, right, bottom]
