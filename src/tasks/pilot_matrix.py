"""First-stage pilot task matrix for demonstration collection.

The matrix narrows the broad prompt bank into a concrete set of tasks that are
small enough for manual/teacher demonstration and broad enough to cover the
first research design space.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Iterable, List, Optional

from newAgent.src.rl.schema import TaskSpec
from newAgent.src.tasks.prompt_bank_zh import zh_task_prompt_by_id


@dataclass(frozen=True)
class PilotTaskItem:
    """One concrete pilot collection target."""

    pilot_id: str
    seed_id: str
    chart_type: str
    task_family: str
    success_type: str
    demonstration_skill_sequence: List[str]
    required_evidence: List[str] = field(default_factory=list)
    verifier_requirements: Dict[str, Any] = field(default_factory=dict)
    collection_priority: str = "core"
    notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def to_task_spec(
        self,
        *,
        ground_truth: Optional[Dict[str, Any]] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> TaskSpec:
        """Create a TaskSpec for this pilot item."""
        seed = zh_task_prompt_by_id(self.seed_id)
        merged_metadata = dict(metadata or {})
        merged_metadata.update(
            {
                "pilot_id": self.pilot_id,
                "pilot_task_family": self.task_family,
                "required_evidence": list(self.required_evidence),
                "demonstration_skill_sequence": list(self.demonstration_skill_sequence),
                "collection_priority": self.collection_priority,
            }
        )
        return seed.to_task_spec(
            task_id=self.pilot_id,
            chart_type=self.chart_type,
            ground_truth=ground_truth,
            metadata=merged_metadata,
        )

    def demonstration_template(self) -> List[Dict[str, Any]]:
        """Return a fill-in demonstration template for this pilot item."""
        return [_template_for_skill(skill, self.task_family) for skill in self.demonstration_skill_sequence]

    def collection_plan(self, *, ground_truth: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Return the prompt, verifier, and demonstration template needed for collection."""
        task_spec = self.to_task_spec(ground_truth=ground_truth)
        return {
            "pilot_id": self.pilot_id,
            "task_spec": task_spec.to_dict(),
            "chart_type": self.chart_type,
            "task_family": self.task_family,
            "success_type": self.success_type,
            "required_evidence": list(self.required_evidence),
            "verifier_requirements": dict(self.verifier_requirements),
            "demonstration_template": self.demonstration_template(),
        }


def _template_for_skill(skill: str, task_family: str) -> Dict[str, Any]:
    if skill == "vision_analyze":
        return {"skill": skill, "params": {"focus": task_family}}
    if skill == "locate_region":
        return {"skill": skill, "params": {"target": "<target_description>", "target_bbox": "<bbox>"}}
    if skill == "hover":
        return {"skill": skill, "params": {"hover_point": "<point>", "target_bbox": "<bbox>"}}
    if skill == "click":
        return {"skill": skill, "params": {"click_point": "<point>", "target_bbox": "<bbox>"}}
    if skill == "vision_brush":
        return {"skill": skill, "params": {"target_region": {"bbox": "<bbox>"}}}
    if skill == "scroll":
        return {"skill": skill, "params": {"direction": "down", "distance_px": 600}}
    if skill == "zoom":
        return {"skill": skill, "params": {"target_region": {"bbox": "<bbox>"}, "scale": 1.5}}
    if skill == "pan":
        return {"skill": skill, "params": {"direction": "right", "distance_px": 300}}
    if skill == "stop":
        return {"skill": skill, "params": {"answer": "<final_answer_or_done>"}}
    return {"skill": skill, "params": {}}


PILOT_TASK_MATRIX: List[PilotTaskItem] = [
    PilotTaskItem(
        pilot_id="pilot_scatter_cluster_brush_001",
        seed_id="zh_region_brush_cluster_021",
        chart_type="scatter",
        task_family="region_selection",
        success_type="region_iou",
        demonstration_skill_sequence=["vision_analyze", "locate_region", "vision_brush", "stop"],
        required_evidence=["target cluster bbox", "brush extent"],
        verifier_requirements={"ground_truth": ["target_bbox", "iou_threshold"]},
    ),
    PilotTaskItem(
        pilot_id="pilot_scatter_outlier_hover_002",
        seed_id="zh_element_hover_outlier_013",
        chart_type="scatter",
        task_family="details_on_demand",
        success_type="tooltip_visible",
        demonstration_skill_sequence=["vision_analyze", "locate_region", "hover", "stop"],
        required_evidence=["outlier bbox", "tooltip visible"],
        verifier_requirements={"state_signals": ["tooltip_visible"]},
    ),
    PilotTaskItem(
        pilot_id="pilot_scatter_outlier_analysis_003",
        seed_id="zh_analysis_outlier_006",
        chart_type="scatter",
        task_family="extreme_or_outlier",
        success_type="answer_quality",
        demonstration_skill_sequence=["vision_analyze", "locate_region", "stop"],
        required_evidence=["outlier location", "answer text"],
        verifier_requirements={"ground_truth": ["expected_answer"]},
    ),
    PilotTaskItem(
        pilot_id="pilot_scatter_zoom_outlier_004",
        seed_id="zh_view_zoom_outlier_034",
        chart_type="scatter",
        task_family="view_adjustment",
        success_type="target_visible",
        demonstration_skill_sequence=["vision_analyze", "locate_region", "zoom", "pan", "stop"],
        required_evidence=["target bbox", "target visible after navigation"],
        verifier_requirements={"state_signals": ["target_visible", "viewport"]},
    ),
    PilotTaskItem(
        pilot_id="pilot_scatter_zoom_brush_005",
        seed_id="zh_composed_zoom_brush_046",
        chart_type="scatter",
        task_family="region_selection",
        success_type="region_iou",
        demonstration_skill_sequence=["vision_analyze", "locate_region", "zoom", "vision_brush", "stop"],
        required_evidence=["zoom target bbox", "brush target bbox"],
        verifier_requirements={"ground_truth": ["target_bbox", "iou_threshold"]},
    ),
    PilotTaskItem(
        pilot_id="pilot_line_trend_summary_006",
        seed_id="zh_analysis_trend_001",
        chart_type="line",
        task_family="trend_summary",
        success_type="answer_quality",
        demonstration_skill_sequence=["vision_analyze", "stop"],
        required_evidence=["trend description"],
        verifier_requirements={"ground_truth": ["expected_answer"]},
    ),
    PilotTaskItem(
        pilot_id="pilot_line_peak_hover_007",
        seed_id="zh_element_hover_local_max_020",
        chart_type="line",
        task_family="details_on_demand",
        success_type="tooltip_visible",
        demonstration_skill_sequence=["vision_analyze", "locate_region", "hover", "stop"],
        required_evidence=["peak bbox", "tooltip visible"],
        verifier_requirements={"state_signals": ["tooltip_visible"]},
    ),
    PilotTaskItem(
        pilot_id="pilot_line_interval_brush_008",
        seed_id="zh_region_brush_time_interval_025",
        chart_type="line",
        task_family="region_selection",
        success_type="region_iou",
        demonstration_skill_sequence=["vision_analyze", "locate_region", "vision_brush", "stop"],
        required_evidence=["interval bbox", "brush extent"],
        verifier_requirements={"ground_truth": ["target_bbox", "iou_threshold"]},
    ),
    PilotTaskItem(
        pilot_id="pilot_line_zoom_interval_009",
        seed_id="zh_view_zoom_interval_037",
        chart_type="line",
        task_family="view_adjustment",
        success_type="view_state",
        demonstration_skill_sequence=["vision_analyze", "locate_region", "zoom", "pan", "stop"],
        required_evidence=["target interval bbox", "viewport changed"],
        verifier_requirements={"state_signals": ["view_changed", "target_visible"]},
    ),
    PilotTaskItem(
        pilot_id="pilot_line_pan_hover_010",
        seed_id="zh_composed_pan_hover_049",
        chart_type="line",
        task_family="details_on_demand",
        success_type="tooltip_visible",
        demonstration_skill_sequence=["vision_analyze", "pan", "locate_region", "hover", "stop"],
        required_evidence=["post-pan peak bbox", "tooltip visible"],
        verifier_requirements={"state_signals": ["view_changed", "tooltip_visible"]},
    ),
    PilotTaskItem(
        pilot_id="pilot_bar_highest_analysis_011",
        seed_id="zh_analysis_extreme_004",
        chart_type="bar",
        task_family="extreme_or_outlier",
        success_type="answer_quality",
        demonstration_skill_sequence=["vision_analyze", "locate_region", "stop"],
        required_evidence=["highest bar label", "answer text"],
        verifier_requirements={"ground_truth": ["expected_answer"]},
    ),
    PilotTaskItem(
        pilot_id="pilot_bar_highest_hover_012",
        seed_id="zh_element_hover_bar_012",
        chart_type="bar",
        task_family="details_on_demand",
        success_type="tooltip_visible",
        demonstration_skill_sequence=["vision_analyze", "locate_region", "hover", "stop"],
        required_evidence=["highest bar bbox", "tooltip visible"],
        verifier_requirements={"state_signals": ["tooltip_visible"]},
    ),
    PilotTaskItem(
        pilot_id="pilot_bar_topk_brush_013",
        seed_id="zh_region_brush_bar_group_026",
        chart_type="bar",
        task_family="region_selection",
        success_type="region_iou",
        demonstration_skill_sequence=["vision_analyze", "locate_region", "vision_brush", "stop"],
        required_evidence=["top-k bar bbox", "brush extent"],
        verifier_requirements={"ground_truth": ["target_bbox", "iou_threshold"]},
    ),
    PilotTaskItem(
        pilot_id="pilot_bar_rank_summary_014",
        seed_id="zh_analysis_bar_rank_009",
        chart_type="bar",
        task_family="extreme_or_outlier",
        success_type="answer_quality",
        demonstration_skill_sequence=["vision_analyze", "locate_region", "stop"],
        required_evidence=["top-k labels", "answer text"],
        verifier_requirements={"ground_truth": ["expected_answer"]},
    ),
    PilotTaskItem(
        pilot_id="pilot_bar_filter_click_015",
        seed_id="zh_element_click_filter_017",
        chart_type="bar",
        task_family="legend_or_filter",
        success_type="ui_state_change",
        demonstration_skill_sequence=["vision_analyze", "locate_region", "click", "stop"],
        required_evidence=["filter button bbox", "state changed"],
        verifier_requirements={"state_signals": ["ui_state_changed"]},
    ),
    PilotTaskItem(
        pilot_id="pilot_multi_series_fastest_016",
        seed_id="zh_analysis_series_008",
        chart_type="multi_series",
        task_family="trend_summary",
        success_type="answer_quality",
        demonstration_skill_sequence=["vision_analyze", "locate_region", "stop"],
        required_evidence=["series trend comparison", "answer text"],
        verifier_requirements={"ground_truth": ["expected_answer"]},
    ),
    PilotTaskItem(
        pilot_id="pilot_multi_series_legend_red_017",
        seed_id="zh_element_click_legend_015",
        chart_type="multi_series",
        task_family="legend_or_filter",
        success_type="ui_state_change",
        demonstration_skill_sequence=["vision_analyze", "locate_region", "click", "stop"],
        required_evidence=["legend bbox", "series visibility or highlight changed"],
        verifier_requirements={"state_signals": ["ui_state_changed"]},
    ),
    PilotTaskItem(
        pilot_id="pilot_multi_series_legend_compare_018",
        seed_id="zh_composed_legend_compare_048",
        chart_type="multi_series",
        task_family="legend_or_filter",
        success_type="answer_quality",
        demonstration_skill_sequence=["vision_analyze", "locate_region", "click", "vision_analyze", "stop"],
        required_evidence=["legend state changed", "post-click trend answer"],
        verifier_requirements={"ground_truth": ["expected_answer"], "state_signals": ["ui_state_changed"]},
    ),
    PilotTaskItem(
        pilot_id="pilot_multi_series_red_cluster_019",
        seed_id="zh_region_brush_red_cluster_022",
        chart_type="multi_series",
        task_family="region_selection",
        success_type="region_iou",
        demonstration_skill_sequence=["vision_analyze", "locate_region", "vision_brush", "stop"],
        required_evidence=["red cluster bbox", "brush extent"],
        verifier_requirements={"ground_truth": ["target_bbox", "iou_threshold"]},
    ),
    PilotTaskItem(
        pilot_id="pilot_multi_series_legend_brush_020",
        seed_id="zh_composed_legend_brush_041",
        chart_type="multi_series",
        task_family="region_selection",
        success_type="region_iou",
        demonstration_skill_sequence=["vision_analyze", "locate_region", "click", "vision_brush", "stop"],
        required_evidence=["legend bbox", "post-filter cluster bbox", "brush extent"],
        verifier_requirements={"ground_truth": ["target_bbox", "iou_threshold"], "state_signals": ["ui_state_changed"]},
    ),
    PilotTaskItem(
        pilot_id="pilot_dashboard_scroll_chart_021",
        seed_id="zh_view_scroll_chart_031",
        chart_type="dashboard",
        task_family="view_adjustment",
        success_type="target_visible",
        demonstration_skill_sequence=["scroll", "vision_analyze", "stop"],
        required_evidence=["target subchart visible"],
        verifier_requirements={"state_signals": ["target_visible"]},
        collection_priority="secondary",
    ),
    PilotTaskItem(
        pilot_id="pilot_dashboard_scroll_hover_022",
        seed_id="zh_view_scroll_hover_032",
        chart_type="dashboard",
        task_family="details_on_demand",
        success_type="tooltip_visible",
        demonstration_skill_sequence=["scroll", "vision_analyze", "locate_region", "hover", "stop"],
        required_evidence=["target subchart visible", "tooltip visible"],
        verifier_requirements={"state_signals": ["target_visible", "tooltip_visible"]},
        collection_priority="secondary",
    ),
    PilotTaskItem(
        pilot_id="pilot_dashboard_filter_answer_023",
        seed_id="zh_composed_filter_answer_044",
        chart_type="dashboard",
        task_family="legend_or_filter",
        success_type="answer_quality",
        demonstration_skill_sequence=["vision_analyze", "locate_region", "click", "vision_analyze", "stop"],
        required_evidence=["filter state changed", "post-filter trend answer"],
        verifier_requirements={"ground_truth": ["expected_answer"], "state_signals": ["ui_state_changed"]},
        collection_priority="secondary",
    ),
    PilotTaskItem(
        pilot_id="pilot_dashboard_scroll_click_024",
        seed_id="zh_composed_scroll_click_043",
        chart_type="dashboard",
        task_family="legend_or_filter",
        success_type="ui_state_change",
        demonstration_skill_sequence=["scroll", "vision_analyze", "locate_region", "click", "stop"],
        required_evidence=["target subchart visible", "legend state changed"],
        verifier_requirements={"state_signals": ["target_visible", "ui_state_changed"]},
        collection_priority="secondary",
    ),
    PilotTaskItem(
        pilot_id="pilot_dashboard_subchart_brush_025",
        seed_id="zh_composed_subchart_brush_050",
        chart_type="dashboard",
        task_family="region_selection",
        success_type="region_iou",
        demonstration_skill_sequence=["scroll", "vision_analyze", "locate_region", "vision_brush", "stop"],
        required_evidence=["target subchart visible", "brush target bbox"],
        verifier_requirements={"ground_truth": ["target_bbox", "iou_threshold"], "state_signals": ["target_visible"]},
        collection_priority="secondary",
    ),
]


def list_pilot_tasks(
    *,
    chart_type: Optional[str] = None,
    task_family: Optional[str] = None,
    collection_priority: Optional[str] = None,
) -> List[PilotTaskItem]:
    """List pilot tasks, optionally filtered by chart, task family, or priority."""
    items: Iterable[PilotTaskItem] = PILOT_TASK_MATRIX
    if chart_type:
        items = [item for item in items if item.chart_type == chart_type]
    if task_family:
        items = [item for item in items if item.task_family == task_family]
    if collection_priority:
        items = [item for item in items if item.collection_priority == collection_priority]
    return list(items)


def pilot_task_by_id(pilot_id: str) -> PilotTaskItem:
    """Return one pilot task by id."""
    for item in PILOT_TASK_MATRIX:
        if item.pilot_id == pilot_id:
            return item
    raise KeyError(f"Unknown pilot task: {pilot_id}")


def pilot_collection_plans(
    items: Optional[Iterable[PilotTaskItem]] = None,
) -> List[Dict[str, Any]]:
    """Return collection-ready plans for pilot tasks."""
    selected = list(items) if items is not None else PILOT_TASK_MATRIX
    return [item.collection_plan() for item in selected]


__all__ = [
    "PILOT_TASK_MATRIX",
    "PilotTaskItem",
    "list_pilot_tasks",
    "pilot_collection_plans",
    "pilot_task_by_id",
]
