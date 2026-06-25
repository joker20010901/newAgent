"""Synthetic scatter chart task specs."""

from __future__ import annotations

from typing import Any, Dict

from newAgent.src.rl.schema import TaskSpec


def synthetic_scatter_brush_task(task_id: str = "synthetic_scatter_brush_001") -> TaskSpec:
    """Create a deterministic region-IoU brush task for dry-run training records."""
    return TaskSpec(
        task_id=task_id,
        instruction="Brush the densest red cluster.",
        page={
            "kind": "synthetic",
            "chart_type": "scatter",
            "url": "file:///synthetic/scatter_brush.html",
        },
        task_level="region_centric",
        interaction_forms=["analysis", "region"],
        success_type="region_iou",
        allowed_skills=["vision_analyze", "locate_region", "vision_brush", "stop"],
        ground_truth={
            "target_bbox": [300, 360, 520, 500],
            "target_description": "densest red cluster",
            "target_color": "red",
            "iou_threshold": 0.5,
        },
        metadata={"source": "synthetic", "family": "scatter_brush"},
    )


def synthetic_scatter_brush_expert_action() -> Dict[str, Any]:
    """Return an expert SkillAction payload matching the synthetic target bbox."""
    return {
        "skill": "vision_brush",
        "params": {
            "target_region": {
                "description": "densest red cluster",
                "bbox": [300, 360, 520, 500],
                "coordinate_space": "screen_px",
            },
            "interaction": {
                "mode": "drag_rectangle",
                "start": [300, 360],
                "end": [520, 500],
                "tolerance_px": 12,
            },
            "verification_hint": {"expected_iou_min": 0.5},
        },
        "reason": "The target region matches the synthetic red cluster ground truth.",
        "confidence": 1.0,
    }
