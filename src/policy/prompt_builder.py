"""Build structured policy prompts for skill-level chart actions."""

from __future__ import annotations

import json
from typing import Any, Dict, Iterable, List, Optional

from newAgent.src.rl.schema import META_SKILL_ACTIONS, Observation, skill_groups_for
from newAgent.src.policy.skill_contracts import SKILL_PARAMETER_CONTRACTS, parameter_contracts_for
from newAgent.src.policy.task_skill_policy import task_skill_policy


class PolicyPromptBuilder:
    """Build deterministic prompts for one-step policy decisions."""

    def build(
        self,
        observation: Observation | Dict[str, Any],
        *,
        history: Optional[Iterable[Dict[str, Any]]] = None,
        grounded_target: Optional[Dict[str, Any]] = None,
    ) -> str:
        payload = observation.to_dict() if isinstance(observation, Observation) else dict(observation)
        allowed_skills = list(payload.get("allowed_skills") or [])
        meta_actions = sorted(META_SKILL_ACTIONS)
        allowed_skill_groups = skill_groups_for(allowed_skills, include_meta=True)
        skill_policy = task_skill_policy(
            {
                "task_id": payload.get("task_id", ""),
                "instruction": payload.get("instruction", payload.get("task", "")),
                "analytic_task_type": payload.get("analytic_task_type", "unknown"),
                "secondary_task_types": list(payload.get("secondary_task_types") or []),
                "task_level": payload.get("task_level", "unknown"),
                "interaction_forms": list(payload.get("interaction_forms") or []),
                "allowed_skills": allowed_skills,
                "success_type": payload.get("success_type", "general"),
                "metadata": ((payload.get("task_intent") or {}).get("metadata") or {}),
            }
        )
        policy_input = {
            "task": payload.get("task", ""),
            "task_id": payload.get("task_id", ""),
            "instruction": payload.get("instruction", payload.get("task", "")),
            "analytic_task_type": payload.get("analytic_task_type", "unknown"),
            "secondary_task_types": list(payload.get("secondary_task_types") or []),
            "task_level": payload.get("task_level", "unknown"),
            "interaction_forms": list(payload.get("interaction_forms") or []),
            "target_semantics": ((payload.get("task_intent") or {}).get("metadata") or {}).get("target_semantics", {}),
            "success_criteria": ((payload.get("task_intent") or {}).get("metadata") or {}).get("success_criteria", {}),
            "allowed_skills": allowed_skills,
            "allowed_skill_groups": allowed_skill_groups,
            "skill_policy": skill_policy,
            "meta_actions": meta_actions,
            "surface_memory": self._compact_surface_memory(payload.get("surface_memory") or {}),
            "page_memory": self._compact_page_memory(payload.get("page_memory") or {}),
            "grounded_target": grounded_target or payload.get("grounded_target"),
            "task_intent": payload.get("task_intent") or {},
            "interaction_plan": payload.get("interaction_plan") or {},
            "chart_state": self._compact_chart_state(payload.get("chart_state") or {}),
            "visual_scene": self._compact_visual_scene(payload.get("visual_scene") or {}),
            "grounding_candidates": self._limit(payload.get("grounding_candidates") or [], 8),
            "last_verification": payload.get("last_verification") or {},
            "recovery_hints": payload.get("recovery_hints") or {},
            "history": list(history or []),
            "screenshot_path": payload.get("screenshot_path", ""),
            "step_index": payload.get("step_index", 0),
        }
        available_contracts = parameter_contracts_for(allowed_skills + meta_actions)

        return "\n".join(
            [
                "You are a skill-level chart interaction policy.",
                "Return exactly one JSON object for the next step. Do not include prose, markdown, or explanations outside JSON.",
                "Use the action hierarchy: perception skills inspect or locate targets, interaction skills manipulate elements or regions, view_navigation changes the viewport, control ends the rollout, and meta actions report capability gaps.",
                "If the available executable skills cannot safely complete the next step, use a meta_action such as ask_human, stage1_replan, request_capability, unsupported, decompose_task, or propose_new_skill.",
                "",
                "Required output schema:",
                json.dumps(
                    {
                        "skill": "<one allowed skill or meta_action>",
                        "params": {},
                        "reason": "<brief reason>",
                        "confidence": 0.0,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                "",
                "Parameter contracts:",
                json.dumps(available_contracts, ensure_ascii=False, indent=2),
                "",
                "Policy input:",
                json.dumps(policy_input, ensure_ascii=False, indent=2),
            ]
        )

    def _compact_page_memory(self, page_memory: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "page_summary": page_memory.get("page_summary", ""),
            "viewport": page_memory.get("viewport", {}),
            "chart_regions": self._limit(page_memory.get("chart_regions") or [], 5),
            "controls": self._limit(page_memory.get("controls") or [], 8),
            "interactive_elements": self._limit(page_memory.get("interactive_elements") or [], 10),
            "candidate_regions": self._limit(page_memory.get("candidate_regions") or [], 10),
            "metadata": page_memory.get("metadata", {}),
        }

    def _compact_surface_memory(self, surface_memory: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "surface_type": surface_memory.get("surface_type", "unknown"),
            "source": surface_memory.get("source", ""),
            "locator": surface_memory.get("locator", ""),
            "summary": surface_memory.get("summary", ""),
            "viewport": surface_memory.get("viewport", {}),
            "regions": self._limit(surface_memory.get("regions") or [], 5),
            "controls": self._limit(surface_memory.get("controls") or [], 8),
            "interactive_elements": self._limit(surface_memory.get("interactive_elements") or [], 10),
            "candidate_regions": self._limit(surface_memory.get("candidate_regions") or [], 10),
            "metadata": surface_memory.get("metadata", {}),
        }

    def _compact_chart_state(self, chart_state: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "render_type": chart_state.get("render_type", "unknown"),
            "chart_type": chart_state.get("chart_type", "unknown"),
            "chart_bbox": chart_state.get("chart_bbox"),
            "mark_summary": chart_state.get("mark_summary", {}),
            "marks": self._limit(chart_state.get("marks") or [], 20),
            "legends": self._limit(chart_state.get("legends") or [], 8),
            "controls": self._limit(chart_state.get("controls") or [], 8),
            "panels": self._limit(chart_state.get("panels") or [], 8),
            "selected_marks": self._limit(chart_state.get("selected_marks") or [], 12),
            "hidden_series": list(chart_state.get("hidden_series") or []),
            "active_tooltip": chart_state.get("active_tooltip") or {},
            "brush_extent": chart_state.get("brush_extent"),
            "axis_domains": chart_state.get("axis_domains") or {},
            "view_state": chart_state.get("view_state") or {},
            "interaction_state": chart_state.get("interaction_state") or {},
            "interactions": self._limit(chart_state.get("interactions") or [], 8),
            "metadata": chart_state.get("metadata", {}),
        }

    def _compact_visual_scene(self, visual_scene: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "chart_genre": visual_scene.get("chart_genre", "unknown"),
            "layout": visual_scene.get("layout") or {},
            "interaction_affordances": self._limit(visual_scene.get("interaction_affordances") or [], 6),
            "target_grounding_hints": self._limit(visual_scene.get("target_grounding_hints") or [], 6),
            "recommended_skills": list(visual_scene.get("recommended_skills") or []),
            "confidence": visual_scene.get("confidence", 0.0),
            "source": visual_scene.get("source", ""),
            "metadata": visual_scene.get("metadata") or {},
        }

    def _limit(self, values: List[Dict[str, Any]], limit: int) -> List[Dict[str, Any]]:
        return [dict(item) for item in values[:limit]]


def build_policy_prompt(
    observation: Observation | Dict[str, Any],
    *,
    history: Optional[Iterable[Dict[str, Any]]] = None,
    grounded_target: Optional[Dict[str, Any]] = None,
) -> str:
    return PolicyPromptBuilder().build(observation, history=history, grounded_target=grounded_target)


PARAMETER_CONTRACTS = SKILL_PARAMETER_CONTRACTS


__all__ = ["PARAMETER_CONTRACTS", "PolicyPromptBuilder", "build_policy_prompt"]
