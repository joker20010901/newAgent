"""Observation builder for the one-agent interactive chart framework."""

from __future__ import annotations

from typing import Any, Dict, Optional

from newAgent.src.perception import PageFamiliarizer
from newAgent.src.rl.schema import Observation, SurfaceMemory, TaskSpec


class ObservationBuilder:
    """Build a stable Observation from runtime state or existing payloads."""

    def __init__(self, familiarizer: Optional[PageFamiliarizer] = None) -> None:
        self.familiarizer = familiarizer or PageFamiliarizer()

    def build(
        self,
        *,
        task_spec: TaskSpec,
        state: Optional[Any] = None,
        observation: Optional[Observation | Dict[str, Any]] = None,
        analysis: Optional[Dict[str, Any]] = None,
        step_index: int = 0,
        last_verification: Optional[Dict[str, Any]] = None,
        recovery_hints: Optional[Dict[str, Any]] = None,
    ) -> Observation:
        if observation is not None:
            built = self._from_observation(observation)
            built.task = task_spec.instruction
            built.task_id = task_spec.task_id
            built.instruction = task_spec.instruction
            built.task_level = task_spec.task_level
            built.analytic_task_type = task_spec.analytic_task_type
            built.secondary_task_types = list(task_spec.secondary_task_types)
            built.success_type = task_spec.success_type
            built.interaction_forms = list(task_spec.interaction_forms)
            built.allowed_skills = list(task_spec.allowed_skills)
            built.step_index = step_index
            built.last_verification = dict(last_verification or built.last_verification or {})
            built.recovery_hints = dict(recovery_hints or built.recovery_hints or {})
            return built

        if state is None:
            raise ValueError("state or observation is required")

        page_memory = self.familiarizer.build(task_spec=task_spec, state=state).to_dict()
        surface_type = self._surface_type(task_spec)
        surface_memory = SurfaceMemory.from_page_memory(page_memory, surface_type=surface_type).to_dict()
        analysis_payload = self._analysis_payload(analysis)

        return Observation(
            task=str(_get_state_value(state, "task", task_spec.instruction) or task_spec.instruction),
            task_id=task_spec.task_id,
            instruction=task_spec.instruction,
            screenshot_path=str(_get_state_value(state, "screenshot_path", "") or ""),
            dom_hint=str(_get_state_value(state, "dom_hint", "") or ""),
            viewport=dict(_get_state_value(state, "viewport", None) or {}),
            probe_data=dict(_get_state_value(state, "probe_data", None) or {}),
            analysis={
                "decision": analysis_payload.get("decision", ""),
                "decision_type": analysis_payload.get("decision_type", ""),
            },
            step_index=step_index,
            history_summary={"history_len": len(_get_state_value(state, "history", None) or [])},
            task_level=task_spec.task_level,
            analytic_task_type=task_spec.analytic_task_type,
            secondary_task_types=list(task_spec.secondary_task_types),
            success_type=task_spec.success_type,
            interaction_forms=list(task_spec.interaction_forms),
            allowed_skills=list(task_spec.allowed_skills),
            page_memory=page_memory,
            surface_memory=surface_memory,
            last_verification=dict(last_verification or {}),
            recovery_hints=dict(recovery_hints or {}),
        )

    def _from_observation(self, observation: Observation | Dict[str, Any]) -> Observation:
        if isinstance(observation, Observation):
            return observation
        payload = dict(observation or {})
        return Observation(
            task=str(payload.get("task", "")),
            task_id=str(payload.get("task_id", "")),
            instruction=str(payload.get("instruction", payload.get("task", ""))),
            screenshot_path=str(payload.get("screenshot_path", "")),
            dom_hint=str(payload.get("dom_hint", "")),
            viewport=dict(payload.get("viewport") or {}),
            probe_data=dict(payload.get("probe_data") or {}),
            analysis=dict(payload.get("analysis") or {}),
            step_index=int(payload.get("step_index", 0) or 0),
            history_summary=dict(payload.get("history_summary") or {}),
            task_level=str(payload.get("task_level", "unknown")),
            analytic_task_type=str(payload.get("analytic_task_type", "unknown")),
            secondary_task_types=list(payload.get("secondary_task_types") or []),
            success_type=str(payload.get("success_type", "general")),
            interaction_forms=list(payload.get("interaction_forms") or []),
            allowed_skills=list(payload.get("allowed_skills") or []),
            page_memory=dict(payload.get("page_memory") or {}),
            surface_memory=dict(payload.get("surface_memory") or {}),
            grounded_target=dict(payload.get("grounded_target") or {}) or None,
            task_intent=dict(payload.get("task_intent") or {}) or None,
            chart_state=dict(payload.get("chart_state") or {}) or None,
            visual_scene=dict(payload.get("visual_scene") or {}) or None,
            grounding_candidates=list(payload.get("grounding_candidates") or []),
            last_verification=dict(payload.get("last_verification") or {}) or None,
            recovery_hints=dict(payload.get("recovery_hints") or {}) or None,
        )

    def _surface_type(self, task_spec: TaskSpec) -> str:
        backend = (task_spec.metadata or {}).get("runtime_backend") if isinstance(task_spec.metadata, dict) else {}
        if isinstance(backend, dict):
            return str(backend.get("surface_type") or "web")
        return "web"

    def _analysis_payload(self, analysis: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        result = dict((analysis or {}).get("result") or {})
        if result.get("success") and isinstance(result.get("result"), dict):
            return dict(result["result"])
        return {}


def _get_state_value(state: Any, key: str, default: Any = None) -> Any:
    if isinstance(state, dict):
        return state.get(key, default)
    return getattr(state, key, default)


__all__ = ["ObservationBuilder"]
