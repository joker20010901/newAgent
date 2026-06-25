"""Candidate-grounded target selection."""

from __future__ import annotations

from typing import Any, Callable, Dict, Iterable, List, Optional

from newAgent.src.interaction.models import GroundingCandidate, InteractionPlan, TargetSelection, TaskIntent
from newAgent.src.rl.schema import SkillAction


TargetSelectorCallable = Callable[[Dict[str, Any]], Any]


class CandidateGroundedTargetSelector:
    """Select a semantic target candidate after the policy chooses a tool."""

    def __init__(self, selector_fn: Optional[TargetSelectorCallable] = None) -> None:
        self.selector_fn = selector_fn

    def select(
        self,
        *,
        action: SkillAction,
        candidates: Iterable[GroundingCandidate],
        task_intent: TaskIntent | Dict[str, Any],
        plan: Optional[InteractionPlan | Dict[str, Any]] = None,
        chart_context: Optional[Dict[str, Any]] = None,
        recovery_hints: Optional[Dict[str, Any]] = None,
    ) -> TargetSelection:
        candidate_list = list(candidates or [])
        payload = {
            "action": action.to_dict(),
            "candidates": [candidate.to_dict() for candidate in candidate_list],
            "task_intent": task_intent.to_dict() if hasattr(task_intent, "to_dict") else dict(task_intent or {}),
            "plan": plan.to_dict() if hasattr(plan, "to_dict") else dict(plan or {}),
            "chart_context": dict(chart_context or {}),
            "recovery_hints": dict(recovery_hints or {}),
        }
        if self.selector_fn is not None:
            selected = self.selector_fn(payload)
            coerced = self._selection_from_payload(selected, candidate_list)
            if coerced.selected_candidate_id:
                return coerced

        explicit_id = self._explicit_candidate_id(action)
        if explicit_id:
            candidate = self._candidate_by_id(candidate_list, explicit_id)
            if candidate is not None:
                return self._selection(
                    candidate,
                    candidate_list,
                    reason=f"Policy selected candidate_id={explicit_id}.",
                    source="policy_selected_candidate_id",
                )

        avoided = set(self._avoid_candidate_ids(recovery_hints))
        skill_matches = [
            candidate
            for candidate in candidate_list
            if candidate.candidate_id not in avoided and self._candidate_compatible(candidate, action.skill)
        ]
        if skill_matches:
            return self._selection(
                skill_matches[0],
                candidate_list,
                reason=f"First candidate matching selected tool {action.skill}.",
                source="skill_match_fallback",
            )
        if self._requires_compatible_candidate(action.skill):
            return TargetSelection(
                reason=f"No candidate is compatible with selected tool {action.skill}.",
                confidence=0.0,
                metadata={
                    "selection_source": "no_compatible_candidate",
                    "required_skill": action.skill,
                    "candidate_count": len(candidate_list),
                },
            )
        available = [candidate for candidate in candidate_list if candidate.candidate_id not in avoided]
        if available:
            return self._selection(
                available[0],
                candidate_list,
                reason="Fallback to first available candidate.",
                source="first_available_fallback",
            )
        return TargetSelection(
            reason="No target candidate is available.",
            confidence=0.0,
            metadata={"selection_source": "no_candidate"},
        )

    def _selection_from_payload(
        self,
        payload: Any,
        candidates: List[GroundingCandidate],
    ) -> TargetSelection:
        if isinstance(payload, TargetSelection):
            return payload
        if not isinstance(payload, dict):
            return TargetSelection()
        candidate_id = str(payload.get("selected_candidate_id") or payload.get("candidate_id") or "")
        candidate = self._candidate_by_id(candidates, candidate_id)
        if candidate is None:
            return TargetSelection(
                selected_candidate_id=candidate_id,
                reason=str(payload.get("reason") or "Selector returned an unknown candidate id."),
                confidence=float(payload.get("confidence") or 0.0),
                metadata={"selection_source": "selector_fn_unknown_candidate"},
            )
        return self._selection(
            candidate,
            candidates,
            reason=str(payload.get("reason") or "Selector function selected candidate."),
            source="selector_fn",
            confidence=float(payload.get("confidence") or candidate.confidence),
        )

    def _explicit_candidate_id(self, action: SkillAction) -> str:
        params = dict(action.params or {})
        for key in ("selected_candidate_id", "candidate_id", "target_candidate_id"):
            value = str(params.get(key) or "").strip()
            if value:
                return value
        return ""

    def _candidate_by_id(
        self,
        candidates: List[GroundingCandidate],
        candidate_id: str,
    ) -> Optional[GroundingCandidate]:
        for candidate in candidates:
            if candidate.candidate_id == candidate_id:
                return candidate
        return None

    def _selection(
        self,
        candidate: GroundingCandidate,
        candidates: List[GroundingCandidate],
        *,
        reason: str,
        source: str,
        confidence: Optional[float] = None,
    ) -> TargetSelection:
        alternatives = [
            item.candidate_id
            for item in candidates
            if item.candidate_id != candidate.candidate_id
        ][:5]
        return TargetSelection(
            selected_candidate_id=candidate.candidate_id,
            selected_candidate=candidate.to_dict(),
            alternative_candidate_ids=alternatives,
            reason=reason,
            confidence=float(candidate.confidence if confidence is None else confidence),
            metadata={"selection_source": source},
        )

    def _avoid_candidate_ids(self, recovery_hints: Optional[Dict[str, Any]]) -> List[str]:
        recovery = dict(recovery_hints or {})
        constraints = dict(recovery.get("constraints") or {})
        values = constraints.get("avoid_candidate_ids") or recovery.get("avoid_candidate_ids") or []
        if isinstance(values, str):
            return [values]
        if isinstance(values, (list, tuple, set)):
            return [str(value) for value in values if value]
        return []

    def _candidate_compatible(self, candidate: GroundingCandidate, skill: str) -> bool:
        if candidate.required_skill == skill:
            return True
        affordances = self._candidate_affordances(candidate)
        if skill == "vision_brush":
            return bool(affordances.get("supports_brush")) and candidate.bbox is not None
        if skill == "hover":
            return bool(affordances.get("supports_hover_tooltip")) and (candidate.point is not None or candidate.bbox is not None)
        if skill == "click":
            return bool(affordances.get("supports_click")) and (candidate.point is not None or candidate.bbox is not None)
        if skill in {"zoom", "pan"}:
            return bool(affordances.get("supports_zoom"))
        return False

    def _requires_compatible_candidate(self, skill: str) -> bool:
        return skill in {"hover", "click", "vision_brush", "drag_control"}

    def _candidate_affordances(self, candidate: GroundingCandidate) -> Dict[str, Any]:
        evidence = dict(candidate.evidence or {})
        affordances = evidence.get("affordances")
        if isinstance(affordances, dict):
            return dict(affordances)
        source_item = dict(evidence.get("source_item") or {})
        affordances = source_item.get("affordances")
        return dict(affordances or {})


__all__ = ["CandidateGroundedTargetSelector", "TargetSelectorCallable"]
