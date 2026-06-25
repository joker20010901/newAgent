"""Serializable models for the interactive chart agent framework."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


def _dict(value: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    return dict(value or {})


@dataclass
class TaskIntent:
    """Task-level intent used by the single trainable policy."""

    task_id: str
    instruction: str
    task_level: str
    analytic_task_type: str = "unknown"
    secondary_task_types: List[str] = field(default_factory=list)
    interaction_forms: List[str] = field(default_factory=list)
    success_type: str = "general"
    allowed_skills: List[str] = field(default_factory=list)
    intent_family: str = "unknown"
    target_hints: Dict[str, Any] = field(default_factory=dict)
    output_requirements: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ChartState:
    """Semantic state parsed from raw DOM/SVG/canvas probes."""

    render_type: str = "unknown"
    chart_type: str = "unknown"
    chart_bbox: Optional[List[float]] = None
    marks: List[Dict[str, Any]] = field(default_factory=list)
    axes: List[Dict[str, Any]] = field(default_factory=list)
    legends: List[Dict[str, Any]] = field(default_factory=list)
    controls: List[Dict[str, Any]] = field(default_factory=list)
    panels: List[Dict[str, Any]] = field(default_factory=list)
    selected_marks: List[Dict[str, Any]] = field(default_factory=list)
    hidden_series: List[str] = field(default_factory=list)
    active_tooltip: Dict[str, Any] = field(default_factory=dict)
    brush_extent: Optional[List[float]] = None
    axis_domains: Dict[str, Any] = field(default_factory=dict)
    view_state: Dict[str, Any] = field(default_factory=dict)
    interaction_state: Dict[str, Any] = field(default_factory=dict)
    interactions: List[Dict[str, Any]] = field(default_factory=list)
    mark_summary: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class GroundingCandidate:
    """A candidate action target grounded in screen coordinates."""

    candidate_id: str
    target_type: str
    description: str = ""
    bbox: Optional[List[float]] = None
    point: Optional[List[float]] = None
    coordinate_space: str = "screen_px"
    required_skill: str = ""
    confidence: float = 0.0
    evidence: Dict[str, Any] = field(default_factory=dict)
    source: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class CandidateBuildResult:
    """Deterministic candidate set built from chart evidence before target selection."""

    candidates: List[GroundingCandidate] = field(default_factory=list)
    summary: Dict[str, Any] = field(default_factory=dict)
    evidence: Dict[str, Any] = field(default_factory=dict)
    source: str = "CandidateBuilder"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "candidates": [candidate.to_dict() for candidate in self.candidates],
            "summary": dict(self.summary),
            "evidence": dict(self.evidence),
            "source": self.source,
        }


@dataclass
class TargetSelection:
    """Semantic target choice over the deterministic candidate set."""

    selected_candidate_id: str = ""
    selected_candidate: Dict[str, Any] = field(default_factory=dict)
    alternative_candidate_ids: List[str] = field(default_factory=list)
    reason: str = ""
    confidence: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ParameterResolution:
    """Code-resolved executable parameters for the selected candidate."""

    grounded_action: Any
    action_resolution: Any
    target_selection: TargetSelection
    notes: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        grounded_action = (
            self.grounded_action.to_dict()
            if hasattr(self.grounded_action, "to_dict")
            else dict(self.grounded_action or {})
        )
        action_resolution = (
            self.action_resolution.to_dict()
            if hasattr(self.action_resolution, "to_dict")
            else dict(self.action_resolution or {})
        )
        return {
            "grounded_action": grounded_action,
            "action_resolution": action_resolution,
            "target_selection": self.target_selection.to_dict(),
            "notes": list(self.notes),
            "preserved_skill": grounded_action.get("skill") == action_resolution.get("skill"),
            "metadata": dict(self.metadata),
        }


@dataclass
class VisualScene:
    """Coarse visual understanding from screenshots and chart semantics."""

    chart_genre: str = "unknown"
    layout: Dict[str, Any] = field(default_factory=dict)
    interaction_affordances: List[Dict[str, Any]] = field(default_factory=list)
    target_grounding_hints: List[Dict[str, Any]] = field(default_factory=list)
    recommended_skills: List[str] = field(default_factory=list)
    confidence: float = 0.0
    source: str = "heuristic"
    raw_response: Any = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class InteractionPlan:
    """Stable skill-level plan used before coordinate-level refinement."""

    plan_id: str
    task_id: str
    intent_family: str = "unknown"
    target_semantics: Dict[str, Any] = field(default_factory=dict)
    primary_skill: str = ""
    success_type: str = "general"
    allowed_skills: List[str] = field(default_factory=list)
    fallback_skills: List[str] = field(default_factory=list)
    constraints: Dict[str, Any] = field(default_factory=dict)
    status: str = "active"
    confidence: float = 0.0
    rationale: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class StaticChartContext:
    """Episode-level chart context cached before the dynamic interaction loop."""

    chart_type: str = "unknown"
    render_type: str = "unknown"
    chart_bbox: Optional[List[float]] = None
    chart_library: str = "unknown"
    axes: List[Dict[str, Any]] = field(default_factory=list)
    legends: List[Dict[str, Any]] = field(default_factory=list)
    controls: List[Dict[str, Any]] = field(default_factory=list)
    panels: List[Dict[str, Any]] = field(default_factory=list)
    page_structure: Dict[str, Any] = field(default_factory=dict)
    visual_layout: Dict[str, Any] = field(default_factory=dict)
    backend_capabilities: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class HighLevelInteractionPlan:
    """Tool-agnostic plan passed from planning into the grounded interaction loop."""

    goal: str = ""
    target_control: str = ""
    operation: str = ""
    success_criteria: Dict[str, Any] = field(default_factory=dict)
    target_semantics: Dict[str, Any] = field(default_factory=dict)
    primary_skill_hint: str = ""
    fallback_skill_hints: List[str] = field(default_factory=list)
    constraints: Dict[str, Any] = field(default_factory=dict)
    rationale: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class CandidatePlan:
    """Human-reviewable high-level plan candidate before execution.

    Candidate plans are coordinate-free: they may describe semantic targets,
    evidence needs, tools, checks, and fallbacks, but not final pixels/bboxes.
    """

    plan_id: str
    name: str
    steps: List[str] = field(default_factory=list)
    subgoals: List[Dict[str, Any]] = field(default_factory=list)
    expected_tools: List[str] = field(default_factory=list)
    success_criteria: List[str] = field(default_factory=list)
    fallbacks: List[Dict[str, Any]] = field(default_factory=list)
    risk: str = ""
    rationale: str = ""
    confidence: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class InteractionBrief:
    """Stage 1 checkpoint presented to humans or auto-approval logic."""

    brief_id: str
    task_summary: str
    analytic_task_type: str = "unknown"
    chart_context_summary: Dict[str, Any] = field(default_factory=dict)
    candidate_summary: Dict[str, Any] = field(default_factory=dict)
    success_criteria: List[str] = field(default_factory=list)
    candidate_plans: List[CandidatePlan] = field(default_factory=list)
    uncertainties: List[str] = field(default_factory=list)
    requires_human_approval: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload["candidate_plans"] = [plan.to_dict() for plan in self.candidate_plans]
        return payload


@dataclass
class PlanSelection:
    """Human or automatic plan selection result."""

    selected_plan_id: str
    checkpoint: str = "plan_selection"
    mode: str = "auto"
    decision: str = "auto_approve"
    user_decision: str = ""
    human_feedback: str = ""
    user_feedback: str = ""
    timestamp: float = 0.0
    requires_replanning: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class HumanFeedback:
    """Human feedback captured at semantic checkpoints."""

    checkpoint: str
    mode: str = "auto"
    decision: str = ""
    feedback: str = ""
    selected_plan_id: str = ""
    target_candidate_id: str = ""
    timestamp: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class FeedbackGateResult:
    """Route verifier/recovery output to success, retry, human feedback, or replanning."""

    decision: str
    retry_scope: str = ""
    ask_human: bool = False
    reason: str = ""
    confidence: float = 0.0
    retry_count: int = 0
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class PolicyContext:
    """Complete policy input for one interaction decision."""

    task_intent: TaskIntent
    observation: Dict[str, Any]
    chart_state: ChartState
    visual_scene: Optional[VisualScene] = None
    grounding_candidates: List[GroundingCandidate] = field(default_factory=list)
    history: List[Dict[str, Any]] = field(default_factory=list)
    last_verification: Optional[Dict[str, Any]] = None
    recovery_hints: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_intent": self.task_intent.to_dict(),
            "observation": _dict(self.observation),
            "chart_state": self.chart_state.to_dict(),
            "visual_scene": self.visual_scene.to_dict() if self.visual_scene is not None else {},
            "grounding_candidates": [item.to_dict() for item in self.grounding_candidates],
            "history": list(self.history),
            "last_verification": _dict(self.last_verification),
            "recovery_hints": _dict(self.recovery_hints),
        }


@dataclass
class OpenTraceStep:
    """Open trace record for replay, SFT, RL, and failure analysis."""

    episode_id: str
    task_id: str
    step_index: int
    task_intent: Dict[str, Any]
    observation: Dict[str, Any]
    chart_state: Dict[str, Any]
    grounding_candidates: List[Dict[str, Any]]
    prompt: str
    raw_policy_response: Any
    action: Dict[str, Any]
    high_level_interaction_plan: Dict[str, Any] = field(default_factory=dict)
    static_chart_context: Dict[str, Any] = field(default_factory=dict)
    visual_scene: Dict[str, Any] = field(default_factory=dict)
    candidate_build: Dict[str, Any] = field(default_factory=dict)
    target_selection: Dict[str, Any] = field(default_factory=dict)
    parameter_resolution: Dict[str, Any] = field(default_factory=dict)
    interaction_brief: Dict[str, Any] = field(default_factory=dict)
    selected_plan: Dict[str, Any] = field(default_factory=dict)
    human_feedback: Dict[str, Any] = field(default_factory=dict)
    feedback_gate: Dict[str, Any] = field(default_factory=dict)
    resolved_action: Dict[str, Any] = field(default_factory=dict)
    execution_result: Dict[str, Any] = field(default_factory=dict)
    next_observation: Dict[str, Any] = field(default_factory=dict)
    state_diff: Dict[str, Any] = field(default_factory=dict)
    verification: Dict[str, Any] = field(default_factory=dict)
    recovery: Dict[str, Any] = field(default_factory=dict)
    failure_type: str = ""
    reward: float = 0.0
    timestamp: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
