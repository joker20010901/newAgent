"""Training schema models for RL and Agent Lightning integration."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional
from uuid import uuid4


TASK_LEVELS = {
    "analysis_only",
    "element_centric",
    "region_centric",
    "view_navigation",
    "composed",
    "unknown",
}

INTERACTION_FORMS = {"analysis", "element", "region", "view"}

ANALYTIC_TASK_TYPES = {
    "retrieve_value",
    "compare_values",
    "find_extremum",
    "determine_range",
    "discover_distribution",
    "find_trends",
    "correlate",
    "locate_outliers",
    "cluster",
    "part_to_whole",
    "summarize",
    "explore_topology",
    "filter_or_select",
    "compute_derived_value",
    "unknown",
}

EXECUTABLE_SKILL_ACTIONS = {
    "vision_analyze",
    "locate_region",
    "click",
    "hover",
    "drag_control",
    "vision_brush",
    "scroll",
    "zoom",
    "pan",
    "stop",
}

META_SKILL_ACTIONS = {
    "decompose_task",
    "request_capability",
    "ask_human",
    "stage1_replan",
    "unsupported",
    "propose_new_skill",
    "invalid_action",
}

SKILL_ACTION_GROUPS = {
    "control": {"stop"},
    "perception": {"vision_analyze", "locate_region"},
    "element_interaction": {"click", "hover", "drag_control"},
    "region_interaction": {"vision_brush"},
    "view_navigation": {"scroll", "zoom", "pan"},
    "meta": META_SKILL_ACTIONS,
}

SKILL_ACTIONS = EXECUTABLE_SKILL_ACTIONS | META_SKILL_ACTIONS

DEFAULT_ALLOWED_SKILLS = {
    "analysis_only": ["vision_analyze", "stop"],
    "element_centric": ["vision_analyze", "locate_region", "click", "hover", "drag_control", "stop"],
    "region_centric": ["vision_analyze", "locate_region", "vision_brush", "stop"],
    "view_navigation": ["scroll", "zoom", "pan", "vision_analyze", "locate_region", "click", "hover", "drag_control", "vision_brush", "stop"],
    "composed": ["scroll", "zoom", "pan", "vision_analyze", "locate_region", "click", "hover", "drag_control", "vision_brush", "stop"],
    "unknown": ["vision_analyze", "locate_region", "click", "hover", "drag_control", "vision_brush", "scroll", "zoom", "pan", "stop"],
}


def _normalize_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple, set)):
        return [str(item) for item in value if item is not None]
    return [str(value)]


def _valid_or_default(value: str, allowed: set[str], default: str) -> str:
    normalized = (value or default).strip().lower()
    return normalized if normalized in allowed else default


def default_allowed_skills(task_level: str) -> List[str]:
    return list(DEFAULT_ALLOWED_SKILLS.get(task_level, DEFAULT_ALLOWED_SKILLS["unknown"]))


def is_meta_action(skill: str) -> bool:
    return skill in META_SKILL_ACTIONS


def skill_group(skill: str) -> str:
    for group, skills in SKILL_ACTION_GROUPS.items():
        if skill in skills:
            return group
    return "unknown"


def skill_groups_for(skills: Any, *, include_meta: bool = False) -> Dict[str, List[str]]:
    groups: Dict[str, List[str]] = {}
    for skill in _normalize_list(skills):
        group = skill_group(skill)
        if group == "unknown":
            continue
        groups.setdefault(group, []).append(skill)
    if include_meta:
        groups["meta"] = sorted(META_SKILL_ACTIONS)
    return groups


@dataclass
class TaskSpec:
    task_id: str
    instruction: str
    page: Dict[str, Any] = field(default_factory=dict)
    success_type: str = "general"
    task_level: str = "unknown"
    analytic_task_type: str = "unknown"
    secondary_task_types: List[str] = field(default_factory=list)
    interaction_forms: List[str] = field(default_factory=list)
    allowed_skills: List[str] = field(default_factory=list)
    ground_truth: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.task_level = _valid_or_default(self.task_level, TASK_LEVELS, "unknown")
        self.analytic_task_type = _valid_or_default(self.analytic_task_type, ANALYTIC_TASK_TYPES, "unknown")
        self.secondary_task_types = [
            item for item in _normalize_list(self.secondary_task_types)
            if item in ANALYTIC_TASK_TYPES and item != self.analytic_task_type
        ]
        self.interaction_forms = [
            item for item in _normalize_list(self.interaction_forms)
            if item in INTERACTION_FORMS
        ]
        self.allowed_skills = [
            item for item in _normalize_list(self.allowed_skills)
            if item in SKILL_ACTIONS
        ]
        if not self.allowed_skills:
            self.allowed_skills = default_allowed_skills(self.task_level)

    @classmethod
    def from_input(cls, task: Any) -> "TaskSpec":
        if isinstance(task, cls):
            return task
        if isinstance(task, str):
            return cls(task_id=task, instruction=task)
        if isinstance(task, dict):
            task_id = task.get("task_id") or task.get("instruction") or task.get("task") or "task"
            instruction = task.get("instruction") or task.get("task") or task_id
            return cls(
                task_id=task_id,
                instruction=instruction,
                page=dict(task.get("page") or {}),
                success_type=task.get("success_type", "general"),
                task_level=task.get("task_level", "unknown"),
                analytic_task_type=task.get("analytic_task_type", "unknown"),
                secondary_task_types=_normalize_list(task.get("secondary_task_types")),
                interaction_forms=_normalize_list(task.get("interaction_forms")),
                allowed_skills=_normalize_list(task.get("allowed_skills")),
                ground_truth=dict(task.get("ground_truth") or {}),
                metadata=dict(task.get("metadata") or {}),
            )
        raise TypeError(f"Unsupported task input type: {type(task)}")

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class PageMemory:
    page_url: str = ""
    viewport: Dict[str, Any] = field(default_factory=dict)
    screenshot_path: str = ""
    page_summary: str = ""
    chart_regions: List[Dict[str, Any]] = field(default_factory=list)
    axes: List[Dict[str, Any]] = field(default_factory=list)
    legends: List[Dict[str, Any]] = field(default_factory=list)
    controls: List[Dict[str, Any]] = field(default_factory=list)
    interactive_elements: List[Dict[str, Any]] = field(default_factory=list)
    candidate_regions: List[Dict[str, Any]] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, payload: Optional[Dict[str, Any]]) -> "PageMemory":
        payload = dict(payload or {})
        return cls(
            page_url=str(payload.get("page_url", "")),
            viewport=dict(payload.get("viewport") or {}),
            screenshot_path=str(payload.get("screenshot_path", "")),
            page_summary=str(payload.get("page_summary", "")),
            chart_regions=list(payload.get("chart_regions") or []),
            axes=list(payload.get("axes") or []),
            legends=list(payload.get("legends") or []),
            controls=list(payload.get("controls") or []),
            interactive_elements=list(payload.get("interactive_elements") or []),
            candidate_regions=list(payload.get("candidate_regions") or []),
            metadata=dict(payload.get("metadata") or {}),
        )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SurfaceMemory:
    surface_type: str = "unknown"
    source: str = ""
    locator: str = ""
    viewport: Dict[str, Any] = field(default_factory=dict)
    screenshot_path: str = ""
    summary: str = ""
    regions: List[Dict[str, Any]] = field(default_factory=list)
    controls: List[Dict[str, Any]] = field(default_factory=list)
    interactive_elements: List[Dict[str, Any]] = field(default_factory=list)
    candidate_regions: List[Dict[str, Any]] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, payload: Optional[Dict[str, Any]]) -> "SurfaceMemory":
        payload = dict(payload or {})
        return cls(
            surface_type=str(payload.get("surface_type", "unknown")),
            source=str(payload.get("source", "")),
            locator=str(payload.get("locator", "")),
            viewport=dict(payload.get("viewport") or {}),
            screenshot_path=str(payload.get("screenshot_path", "")),
            summary=str(payload.get("summary", "")),
            regions=list(payload.get("regions") or []),
            controls=list(payload.get("controls") or []),
            interactive_elements=list(payload.get("interactive_elements") or []),
            candidate_regions=list(payload.get("candidate_regions") or []),
            metadata=dict(payload.get("metadata") or {}),
        )

    @classmethod
    def from_page_memory(cls, page_memory: PageMemory | Dict[str, Any], *, surface_type: str = "web") -> "SurfaceMemory":
        page = page_memory.to_dict() if isinstance(page_memory, PageMemory) else dict(page_memory or {})
        metadata = dict(page.get("metadata") or {})
        metadata.setdefault("legacy_memory_type", "PageMemory")
        return cls(
            surface_type=surface_type,
            source=str(metadata.get("source", "page_memory")),
            locator=str(page.get("page_url", "")),
            viewport=dict(page.get("viewport") or {}),
            screenshot_path=str(page.get("screenshot_path", "")),
            summary=str(page.get("page_summary", "")),
            regions=list(page.get("chart_regions") or []),
            controls=list(page.get("controls") or []),
            interactive_elements=list(page.get("interactive_elements") or []),
            candidate_regions=list(page.get("candidate_regions") or []),
            metadata=metadata,
        )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class GroundedTarget:
    target_type: str = "unknown"
    description: str = ""
    target_chart_id: str = ""
    candidate_bbox: Optional[List[float]] = None
    required_skill: str = ""
    confidence: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, payload: Optional[Dict[str, Any]]) -> "GroundedTarget":
        payload = dict(payload or {})
        bbox = payload.get("candidate_bbox")
        return cls(
            target_type=str(payload.get("target_type", "unknown")),
            description=str(payload.get("description", "")),
            target_chart_id=str(payload.get("target_chart_id", "")),
            candidate_bbox=[float(item) for item in bbox] if isinstance(bbox, (list, tuple)) else None,
            required_skill=str(payload.get("required_skill", "")),
            confidence=float(payload.get("confidence", 0.0) or 0.0),
            metadata=dict(payload.get("metadata") or {}),
        )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SkillAction:
    skill: str
    params: Dict[str, Any] = field(default_factory=dict)
    reason: str = ""
    confidence: float = 0.0

    def __post_init__(self) -> None:
        if self.skill not in SKILL_ACTIONS:
            raise ValueError(f"Unsupported skill action: {self.skill}")
        self.confidence = max(0.0, min(1.0, float(self.confidence or 0.0)))

    @classmethod
    def from_dict(cls, payload: Dict[str, Any], *, allowed_skills: Optional[List[str]] = None) -> "SkillAction":
        action = cls(
            skill=str(payload.get("skill", "")),
            params=dict(payload.get("params") or {}),
            reason=str(payload.get("reason") or payload.get("description") or ""),
            confidence=float(payload.get("confidence", 0.0) or 0.0),
        )
        if allowed_skills and action.skill not in allowed_skills and not is_meta_action(action.skill):
            raise ValueError(f"Skill {action.skill} is not allowed for this task")
        return action

    def to_step(self) -> Dict[str, Any]:
        return {
            "action_type": "meta_action" if is_meta_action(self.skill) else "skill_call",
            "action_group": skill_group(self.skill),
            "skill": self.skill,
            "params": dict(self.params),
            "description": self.reason,
            "reason": self.reason,
            "confidence": self.confidence,
        }

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class VerificationResult:
    status: str
    score: float = 0.0
    details: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.status not in {"success", "partial", "fail", "unknown"}:
            self.status = "unknown"
        self.score = max(0.0, min(1.0, float(self.score or 0.0)))

    @classmethod
    def from_dict(cls, payload: Optional[Dict[str, Any]]) -> "VerificationResult":
        payload = dict(payload or {})
        return cls(
            status=str(payload.get("status", "unknown")),
            score=float(payload.get("score", 0.0) or 0.0),
            details=dict(payload.get("details") or {}),
        )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Observation:
    task: str
    screenshot_path: str
    dom_hint: str
    task_id: str = ""
    instruction: str = ""
    viewport: Dict[str, Any] = field(default_factory=dict)
    probe_data: Dict[str, Any] = field(default_factory=dict)
    analysis: Dict[str, Any] = field(default_factory=dict)
    step_index: int = 0
    history_summary: Dict[str, Any] = field(default_factory=dict)
    task_level: str = "unknown"
    analytic_task_type: str = "unknown"
    secondary_task_types: List[str] = field(default_factory=list)
    success_type: str = "general"
    interaction_forms: List[str] = field(default_factory=list)
    allowed_skills: List[str] = field(default_factory=list)
    page_memory: Optional[Dict[str, Any]] = None
    surface_memory: Optional[Dict[str, Any]] = None
    grounded_target: Optional[Dict[str, Any]] = None
    task_intent: Optional[Dict[str, Any]] = None
    chart_state: Optional[Dict[str, Any]] = None
    visual_scene: Optional[Dict[str, Any]] = None
    grounding_candidates: List[Dict[str, Any]] = field(default_factory=list)
    last_verification: Optional[Dict[str, Any]] = None
    recovery_hints: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        if payload.get("surface_memory") is None and self.page_memory:
            payload["surface_memory"] = SurfaceMemory.from_page_memory(self.page_memory).to_dict()
        payload["analysis_decision"] = self.analysis.get("decision", "")
        payload["analysis_type"] = self.analysis.get("decision_type", "")
        payload["history_len"] = self.history_summary.get("history_len", 0)
        return payload


@dataclass
class Action:
    action_type: str
    skill: str
    params: Dict[str, Any] = field(default_factory=dict)
    description: str = ""
    reason: str = ""
    confidence: float = 0.0

    @classmethod
    def from_step(cls, step: Dict[str, Any]) -> "Action":
        return cls(
            action_type=step.get("action_type", "skill_call"),
            skill=step.get("skill", ""),
            params=dict(step.get("params") or {}),
            description=step.get("description", ""),
            reason=step.get("reason", step.get("description", "")),
            confidence=float(step.get("confidence", 0.0) or 0.0),
        )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Result:
    success: bool
    result: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None

    @classmethod
    def from_result(cls, result: Dict[str, Any]) -> "Result":
        return cls(
            success=bool(result.get("success")),
            result=dict(result.get("result") or {}),
            error=result.get("error"),
        )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Transition:
    episode_id: str
    task_id: str
    step_index: int
    observation: Observation
    action: Action
    result: Result
    next_observation: Observation
    reward: float
    done: bool
    verification: Optional[Dict[str, Any]] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        done_reason = self.metadata.get("done_reason")
        return {
            "episode_id": self.episode_id,
            "task_id": self.task_id,
            "step_index": self.step_index,
            "observation": self.observation.to_dict(),
            "action": self.action.to_dict(),
            "result": self.result.to_dict(),
            "next_observation": self.next_observation.to_dict(),
            "reward": self.reward,
            "done": self.done,
            "verification": self.verification,
            "metadata": self.metadata,
            "info": {
                "done_reason": done_reason,
                "verification": self.verification,
            },
        }


@dataclass
class EpisodeRecord:
    episode_id: str = field(default_factory=lambda: str(uuid4()))
    task_id: str = ""
    task_spec: Optional[TaskSpec] = None
    transitions: List[Transition] = field(default_factory=list)
    final_verification: Optional[Dict[str, Any]] = None
    success: bool = False
    total_reward: float = 0.0
    source: str = "policy"
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "episode_id": self.episode_id,
            "task_id": self.task_id,
            "task_spec": self.task_spec.to_dict() if self.task_spec else None,
            "transitions": [t.to_dict() for t in self.transitions],
            "final_verification": self.final_verification,
            "success": self.success,
            "total_reward": self.total_reward,
            "source": self.source,
            "metadata": self.metadata,
        }


__all__ = [
    "TASK_LEVELS",
    "ANALYTIC_TASK_TYPES",
    "INTERACTION_FORMS",
    "EXECUTABLE_SKILL_ACTIONS",
    "META_SKILL_ACTIONS",
    "SKILL_ACTION_GROUPS",
    "SKILL_ACTIONS",
    "DEFAULT_ALLOWED_SKILLS",
    "default_allowed_skills",
    "is_meta_action",
    "skill_group",
    "skill_groups_for",
    "TaskSpec",
    "PageMemory",
    "SurfaceMemory",
    "GroundedTarget",
    "SkillAction",
    "VerificationResult",
    "Observation",
    "Action",
    "Result",
    "Transition",
    "EpisodeRecord",
]
