"""
Chart utility helpers for selecting main SVG candidates and chart bounds.
"""
from typing import Any, Dict, List, Optional, Tuple


def score_svg_candidate(svg_info: Dict[str, Any]) -> float:
    """Score an SVG candidate by size and mark richness."""
    bbox = svg_info.get("bbox", {})
    children = svg_info.get("children", {})

    width = float(bbox.get("width", 0) or 0)
    height = float(bbox.get("height", 0) or 0)
    area_score = width * height

    mark_score = (
        float(children.get("circles", 0) or 0) * 3
        + float(children.get("paths", 0) or 0) * 2
        + float(children.get("rects", 0) or 0) * 1.5
        + float(children.get("lines", 0) or 0) * 1
        + float(children.get("groups", 0) or 0) * 0.25
    )

    return area_score + mark_score


def select_main_svg(svg_elements: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Pick the most likely main chart SVG instead of assuming index 0."""
    if not svg_elements:
        return None

    return max(svg_elements, key=score_svg_candidate)


def infer_grid_size_from_elements(
    elements: List[Dict[str, Any]],
    svg_bbox: Dict[str, Any],
    fallback: int = 4,
) -> int:
    """Infer subplot grid size from mark center distribution inside an SVG."""
    if not elements:
        return fallback

    svg_x = float(svg_bbox.get("x", 0) or 0)
    svg_y = float(svg_bbox.get("y", 0) or 0)
    svg_w = float(svg_bbox.get("width", 0) or 0)
    svg_h = float(svg_bbox.get("height", 0) or 0)
    if svg_w <= 0 or svg_h <= 0:
        return fallback

    centers: List[Tuple[float, float]] = []
    for element in elements:
        bbox = element.get("bbox", {})
        width = float(bbox.get("width", 0) or 0)
        height = float(bbox.get("height", 0) or 0)
        if width <= 0 and height <= 0:
            continue

        cx = float(bbox.get("x", 0) or 0) + width / 2
        cy = float(bbox.get("y", 0) or 0) + height / 2
        if svg_x <= cx <= svg_x + svg_w and svg_y <= cy <= svg_y + svg_h:
            centers.append((cx, cy))

    if len(centers) < 8:
        return fallback

    def _cluster_axis(values: List[float], axis_span: float) -> int:
        ordered = sorted(values)
        tolerance = max(axis_span * 0.08, 12.0)
        anchors: List[float] = []
        for value in ordered:
            if not anchors or abs(value - anchors[-1]) > tolerance:
                anchors.append(value)
        return len(anchors)

    x_clusters = _cluster_axis([cx for cx, _ in centers], svg_w)
    y_clusters = _cluster_axis([cy for _, cy in centers], svg_h)
    candidates = [count for count in (x_clusters, y_clusters) if 1 < count <= 12]
    if not candidates:
        return fallback

    return max(2, min(max(candidates), 12))


def get_brush_feedback(page: Any) -> Dict[str, Any]:
    """Detect brush feedback on the page for task-level verification."""
    return page.evaluate(
        """
        () => {
            const brushGroup = document.querySelector('.brush');
            if (!brushGroup) {
                return {hasBrush: false};
            }

            const rect = brushGroup.getBoundingClientRect();
            return {
                hasBrush: true,
                position: {
                    left: rect.left,
                    top: rect.top,
                    right: rect.right,
                    bottom: rect.bottom,
                    width: rect.width,
                    height: rect.height
                }
            };
        }
        """
    )


def compute_region_iou(expected_region: List[float], actual_position: Dict[str, Any]) -> float:
    """Compute IoU between an expected [x1, y1, x2, y2] region and brush position."""
    if not expected_region or len(expected_region) != 4 or not actual_position:
        return 0.0

    ex1, ey1, ex2, ey2 = [float(value) for value in expected_region]
    ax1 = float(actual_position.get("left", 0) or 0)
    ay1 = float(actual_position.get("top", 0) or 0)
    ax2 = float(actual_position.get("right", 0) or 0)
    ay2 = float(actual_position.get("bottom", 0) or 0)

    inter_x1 = max(ex1, ax1)
    inter_y1 = max(ey1, ay1)
    inter_x2 = min(ex2, ax2)
    inter_y2 = min(ey2, ay2)

    inter_w = max(0.0, inter_x2 - inter_x1)
    inter_h = max(0.0, inter_y2 - inter_y1)
    inter_area = inter_w * inter_h
    if inter_area <= 0:
        return 0.0

    expected_area = max(0.0, ex2 - ex1) * max(0.0, ey2 - ey1)
    actual_area = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    union = expected_area + actual_area - inter_area
    if union <= 0:
        return 0.0

    return inter_area / union
