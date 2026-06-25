"""Task-level skill policy metadata for training-time prompts and audits."""

from __future__ import annotations

from typing import Any, Dict, Iterable, List

from newAgent.src.rl.schema import META_SKILL_ACTIONS, TaskSpec, default_allowed_skills, skill_groups_for


TASK_LEVEL_SKILL_GUIDANCE: Dict[str, Dict[str, Any]] = {
    "analysis_only": {
        "primary_goal": "Answer or inspect without manipulating an interactive surface.",
        "preferred_skills": ["vision_analyze", "stop"],
        "avoid_unless_needed": ["click", "hover", "vision_brush", "scroll", "zoom", "pan"],
    },
    "element_centric": {
        "primary_goal": "Locate and interact with a specific mark, control, or UI element.",
        "preferred_skills": ["vision_analyze", "locate_region", "click", "hover", "stop"],
        "avoid_unless_needed": ["vision_brush", "zoom", "pan"],
    },
    "region_centric": {
        "primary_goal": "Locate and manipulate a chart region such as a cluster, range, or brush area.",
        "preferred_skills": ["vision_analyze", "locate_region", "vision_brush", "stop"],
        "avoid_unless_needed": ["click", "hover", "scroll", "zoom", "pan"],
    },
    "view_navigation": {
        "primary_goal": "Change the visible surface before or while locating the target.",
        "preferred_skills": ["scroll", "zoom", "pan", "vision_analyze", "locate_region", "click", "hover", "vision_brush", "stop"],
        "avoid_unless_needed": [],
    },
    "composed": {
        "primary_goal": "Solve a multi-form task by combining navigation, perception, and interaction steps.",
        "preferred_skills": ["scroll", "zoom", "pan", "vision_analyze", "locate_region", "click", "hover", "vision_brush", "stop"],
        "avoid_unless_needed": [],
    },
    "unknown": {
        "primary_goal": "Infer the safest next step from the observation and request capability when unsupported.",
        "preferred_skills": default_allowed_skills("unknown"),
        "avoid_unless_needed": [],
    },
}


INTERACTION_FORM_SKILL_HINTS: Dict[str, List[str]] = {
    "analysis": ["vision_analyze", "locate_region", "stop"],
    "element": ["locate_region", "click", "hover"],
    "region": ["locate_region", "vision_brush"],
    "view": ["scroll", "zoom", "pan", "vision_analyze"],
}


def _ordered_unique(values: Iterable[str]) -> List[str]:
    seen: set[str] = set()
    output: list[str] = []
    for value in values:
        if value not in seen:
            output.append(value)
            seen.add(value)
    return output


def task_skill_policy(task_spec: TaskSpec | Dict[str, Any]) -> Dict[str, Any]:
    """Return explicit skill guidance for a classified task."""
    spec = task_spec if isinstance(task_spec, TaskSpec) else TaskSpec.from_input(task_spec)
    classifier_meta = dict((spec.metadata or {}).get("task_classifier") or {})
    if classifier_meta.get("interaction_strategy_deferred"):
        allowed = list(spec.allowed_skills or default_allowed_skills("unknown"))
        executable_allowed = [skill for skill in allowed if skill not in META_SKILL_ACTIONS]
        return {
            "analytic_task_type": spec.analytic_task_type,
            "secondary_task_types": list(spec.secondary_task_types),
            "task_level": spec.task_level,
            "interaction_forms": list(spec.interaction_forms),
            "success_type": spec.success_type,
            "primary_goal": "Satisfy the analytic intent and success criteria; choose the interaction strategy from observation, candidates, and feedback.",
            "allowed_skills": allowed,
            "allowed_skill_groups": skill_groups_for(allowed, include_meta=True),
            "form_skill_hints": [],
            "preferred_skills": [skill for skill in ["vision_analyze", "locate_region", "hover", "click", "vision_brush", "scroll", "zoom", "pan", "drag_control", "stop"] if skill in allowed],
            "avoid_unless_needed": [],
            "meta_actions": sorted(META_SKILL_ACTIONS),
            "rule": "Do not treat task_level or interaction_forms as fixed actions. The policy must decide tool choice and multi-step strategy dynamically.",
            "note": "Interaction strategy is intentionally deferred to the decision agent; legacy task routing is diagnostic metadata only.",
            "legacy_task_routing": {
                "task_level": classifier_meta.get("legacy_inferred_task_level", ""),
                "interaction_forms": list(classifier_meta.get("legacy_inferred_interaction_forms") or []),
            },
            "executable_allowed_count": len(executable_allowed),
        }
    guidance = dict(TASK_LEVEL_SKILL_GUIDANCE.get(spec.task_level) or TASK_LEVEL_SKILL_GUIDANCE["unknown"])
    form_hints = _ordered_unique(
        skill
        for form in spec.interaction_forms
        for skill in INTERACTION_FORM_SKILL_HINTS.get(form, [])
    )
    allowed = list(spec.allowed_skills or default_allowed_skills(spec.task_level))
    executable_allowed = [skill for skill in allowed if skill not in META_SKILL_ACTIONS]
    return {
        "analytic_task_type": spec.analytic_task_type,
        "secondary_task_types": list(spec.secondary_task_types),
        "task_level": spec.task_level,
        "interaction_forms": list(spec.interaction_forms),
        "success_type": spec.success_type,
        "primary_goal": guidance["primary_goal"],
        "allowed_skills": allowed,
        "allowed_skill_groups": skill_groups_for(allowed, include_meta=True),
        "form_skill_hints": [skill for skill in form_hints if skill in allowed],
        "preferred_skills": [skill for skill in guidance["preferred_skills"] if skill in allowed],
        "avoid_unless_needed": [skill for skill in guidance["avoid_unless_needed"] if skill in allowed],
        "meta_actions": sorted(META_SKILL_ACTIONS),
        "rule": "Use only allowed_skills for executable actions. Use meta_actions when the task needs a capability outside this list.",
        "note": "These are task-action constraints, not proof that the model is trained or correct.",
        "executable_allowed_count": len(executable_allowed),
    }


__all__ = [
    "INTERACTION_FORM_SKILL_HINTS",
    "TASK_LEVEL_SKILL_GUIDANCE",
    "task_skill_policy",
]
