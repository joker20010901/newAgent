"""Seed task catalog for pre-SFT chart interaction data collection.

The catalog defines user-facing prompts and their expected interaction structure.
It is not a benchmark result table and not a training trace by itself. Each seed
can be paired with a concrete chart surface and demonstration/teacher skills to
produce verified triplets.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Iterable, List, Optional

from newAgent.src.rl.schema import TaskSpec
from newAgent.src.tasks.classifier import classify_task_spec


CORE_CHART_TYPES = {
    "scatter",
    "line",
    "bar",
    "multi_series",
}

EXTENDED_CHART_TYPES = {
    "heatmap",
    "area",
    "boxplot",
    "map",
    "dashboard",
}

CHART_TYPES = CORE_CHART_TYPES | EXTENDED_CHART_TYPES

TASK_FAMILIES = {
    "trend_summary",
    "extreme_or_outlier",
    "details_on_demand",
    "legend_or_filter",
    "region_selection",
    "view_adjustment",
    "unknown",
}


def infer_task_family(
    *,
    seed_id: str = "",
    task_level: str = "",
    success_type: str = "",
    interaction_forms: Optional[List[str]] = None,
    expected_skills: Optional[List[str]] = None,
) -> str:
    """Infer a first-stage research task family from seed metadata."""
    text = f"{seed_id} {success_type} {task_level}".lower()
    forms = set(interaction_forms or [])
    skills = set(expected_skills or [])
    if success_type == "region_iou" or "brush" in text or "vision_brush" in skills:
        return "region_selection"
    if success_type == "tooltip_visible" or "hover" in text or "hover" in skills:
        return "details_on_demand"
    if success_type == "ui_state_change" or "legend" in text or "filter" in text or "click" in skills:
        return "legend_or_filter"
    if success_type in {"target_visible", "view_state"} or "view" in forms or {"scroll", "zoom", "pan"} & skills:
        return "view_adjustment"
    if "outlier" in text or "extreme" in text or "rank" in text or "highest" in text or "lowest" in text:
        return "extreme_or_outlier"
    if task_level == "analysis_only":
        return "trend_summary"
    return "unknown"


@dataclass(frozen=True)
class TaskSeed:
    """A user prompt template with chart/task metadata for rollout collection."""

    seed_id: str
    user_prompt: str
    task_level: str
    interaction_forms: List[str]
    chart_types: List[str]
    success_type: str
    expected_skills: List[str]
    task_family: str = ""
    difficulty: str = "basic"
    variants: List[str] = field(default_factory=list)
    notes: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        family = self.task_family or infer_task_family(
            seed_id=self.seed_id,
            task_level=self.task_level,
            success_type=self.success_type,
            interaction_forms=self.interaction_forms,
            expected_skills=self.expected_skills,
        )
        if family not in TASK_FAMILIES:
            family = "unknown"
        object.__setattr__(self, "task_family", family)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def to_task_spec(
        self,
        *,
        task_id: Optional[str] = None,
        chart_type: Optional[str] = None,
        instruction: Optional[str] = None,
        ground_truth: Optional[Dict[str, Any]] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> TaskSpec:
        """Create a TaskSpec for one concrete collection episode."""
        selected_chart_type = chart_type or (self.chart_types[0] if self.chart_types else "")
        merged_metadata = dict(self.metadata)
        merged_metadata.update(metadata or {})
        merged_metadata.update(
            {
                "task_seed_id": self.seed_id,
                "chart_type": selected_chart_type,
                "task_family": self.task_family,
                "difficulty": self.difficulty,
                "expected_skills": list(self.expected_skills),
            }
        )
        return TaskSpec(
            task_id=task_id or self.seed_id,
            instruction=instruction or self.user_prompt,
            task_level=self.task_level,
            interaction_forms=list(self.interaction_forms),
            allowed_skills=list(self.expected_skills),
            success_type=self.success_type,
            ground_truth=dict(ground_truth or {}),
            metadata=merged_metadata,
        )


TASK_SEEDS: List[TaskSeed] = [
    TaskSeed(
        seed_id="analysis_trend_basic",
        user_prompt="What overall trend does this chart show?",
        task_level="analysis_only",
        interaction_forms=["analysis"],
        chart_types=["line", "bar", "scatter", "multi_series"],
        success_type="answer_quality",
        expected_skills=["vision_analyze", "stop"],
        variants=[
            "Summarize the main pattern in this chart.",
            "Describe the most important change shown in the chart.",
        ],
    ),
    TaskSeed(
        seed_id="analysis_extreme_value",
        user_prompt="Which data item has the highest value in this chart?",
        task_level="analysis_only",
        interaction_forms=["analysis"],
        chart_types=["bar", "line", "scatter"],
        success_type="answer_quality",
        expected_skills=["vision_analyze", "locate_region", "stop"],
        variants=[
            "Identify the lowest value in this chart.",
            "Find the most prominent outlier in this chart.",
        ],
    ),
    TaskSeed(
        seed_id="element_hover_tooltip",
        user_prompt="Hover the highest point to reveal its tooltip.",
        task_level="element_centric",
        interaction_forms=["analysis", "element"],
        chart_types=["scatter", "line", "bar", "multi_series"],
        success_type="tooltip_visible",
        expected_skills=["vision_analyze", "locate_region", "hover", "stop"],
        variants=[
            "Show the tooltip for the largest bar.",
            "Hover the red point with the highest value.",
        ],
    ),
    TaskSeed(
        seed_id="element_click_legend",
        user_prompt="Click the legend item for the red series.",
        task_level="element_centric",
        interaction_forms=["analysis", "element"],
        chart_types=["multi_series", "line", "scatter", "bar"],
        success_type="ui_state_change",
        expected_skills=["vision_analyze", "locate_region", "click", "stop"],
        variants=[
            "Click the blue category in the legend.",
            "Toggle the selected series from the legend.",
        ],
    ),
    TaskSeed(
        seed_id="region_brush_dense_cluster",
        user_prompt="Brush the densest cluster of points.",
        task_level="region_centric",
        interaction_forms=["analysis", "region"],
        chart_types=["scatter"],
        success_type="region_iou",
        expected_skills=["vision_analyze", "locate_region", "vision_brush", "stop"],
        variants=[
            "Brush the densest red point cluster.",
            "Select the compact cluster in the upper-right area.",
        ],
    ),
    TaskSeed(
        seed_id="region_brush_value_range",
        user_prompt="Brush the region covering values between the target range.",
        task_level="region_centric",
        interaction_forms=["analysis", "region"],
        chart_types=["scatter", "line", "bar"],
        success_type="region_iou",
        expected_skills=["vision_analyze", "locate_region", "vision_brush", "stop"],
        difficulty="medium",
        variants=[
            "Select the bars whose values fall in the highlighted range.",
            "Brush the time interval where the series rises sharply.",
        ],
    ),
    TaskSeed(
        seed_id="view_zoom_outlier",
        user_prompt="Zoom into the lower-right region and inspect the outlier.",
        task_level="view_navigation",
        interaction_forms=["view", "analysis", "element"],
        chart_types=["scatter", "line"],
        success_type="target_visible",
        expected_skills=["vision_analyze", "locate_region", "zoom", "pan", "hover", "stop"],
        difficulty="medium",
        variants=[
            "Pan to the right side of the chart, then hover the outlier.",
            "Zoom into the dense area before answering which point is isolated.",
        ],
    ),
    TaskSeed(
        seed_id="view_scroll_to_chart",
        user_prompt="Scroll to the target chart and hover the highest point.",
        task_level="view_navigation",
        interaction_forms=["view", "analysis", "element"],
        chart_types=["dashboard", "line", "bar"],
        success_type="tooltip_visible",
        expected_skills=["scroll", "vision_analyze", "locate_region", "hover", "stop"],
        difficulty="medium",
        variants=[
            "Scroll down to the second chart, then identify its maximum.",
            "Move the viewport until the target chart is visible.",
        ],
    ),
    TaskSeed(
        seed_id="composed_filter_brush_answer",
        user_prompt="Click the red legend item, brush the densest visible cluster, then summarize the selected region.",
        task_level="composed",
        interaction_forms=["analysis", "element", "region"],
        chart_types=["scatter", "multi_series", "dashboard"],
        success_type="region_iou",
        expected_skills=["vision_analyze", "locate_region", "click", "vision_brush", "stop"],
        difficulty="advanced",
        variants=[
            "First select the target series, then brush its densest cluster.",
            "Toggle the category, select the visible cluster, and report what changed.",
        ],
    ),
    TaskSeed(
        seed_id="composed_navigate_hover_answer",
        user_prompt="Zoom into the target interval, hover the peak, then report its value.",
        task_level="composed",
        interaction_forms=["view", "analysis", "element"],
        chart_types=["line", "multi_series"],
        success_type="tooltip_visible",
        expected_skills=["vision_analyze", "locate_region", "zoom", "pan", "hover", "stop"],
        difficulty="advanced",
        variants=[
            "Navigate to the target period and reveal the tooltip at the local maximum.",
            "Adjust the view, locate the peak, and answer using the tooltip.",
        ],
    ),
]


def list_task_seeds(
    *,
    task_level: Optional[str] = None,
    task_family: Optional[str] = None,
    chart_type: Optional[str] = None,
    difficulty: Optional[str] = None,
) -> List[TaskSeed]:
    """List task seeds, optionally filtered by task level, family, chart type, or difficulty."""
    seeds: Iterable[TaskSeed] = TASK_SEEDS
    if task_level:
        seeds = [seed for seed in seeds if seed.task_level == task_level]
    if task_family:
        seeds = [seed for seed in seeds if seed.task_family == task_family]
    if chart_type:
        seeds = [seed for seed in seeds if chart_type in seed.chart_types]
    if difficulty:
        seeds = [seed for seed in seeds if seed.difficulty == difficulty]
    return list(seeds)


def task_seed_by_id(seed_id: str) -> TaskSeed:
    """Return one seed by id."""
    for seed in TASK_SEEDS:
        if seed.seed_id == seed_id:
            return seed
    raise KeyError(f"Unknown task seed: {seed_id}")


def task_specs_from_seeds(
    seeds: Optional[Iterable[TaskSeed]] = None,
    *,
    chart_type: Optional[str] = None,
) -> List[TaskSpec]:
    """Convert seeds into TaskSpec objects for collection or dry runs."""
    return [
        seed.to_task_spec(chart_type=chart_type if chart_type in seed.chart_types else None)
        for seed in (list(seeds) if seeds is not None else TASK_SEEDS)
    ]


def classify_user_prompt(prompt: str) -> TaskSpec:
    """Classify a raw user prompt into the current TaskSpec schema."""
    return classify_task_spec(prompt)


__all__ = [
    "CHART_TYPES",
    "CORE_CHART_TYPES",
    "EXTENDED_CHART_TYPES",
    "TASK_SEEDS",
    "TASK_FAMILIES",
    "TaskSeed",
    "classify_user_prompt",
    "infer_task_family",
    "list_task_seeds",
    "task_seed_by_id",
    "task_specs_from_seeds",
]
