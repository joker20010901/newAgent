"""Local parameter refinement for planned chart interaction actions."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from newAgent.src.interaction.models import GroundingCandidate, InteractionPlan, PolicyContext
from newAgent.src.rl.schema import SkillAction


class GroundedActionRefiner:
    """Fill or repair SkillAction parameters without changing the policy skill."""

    LOCAL_RETRY_SCOPES = {"grounding", "resolver"}

    def refine(
        self,
        action: SkillAction,
        context: PolicyContext,
        *,
        plan: Optional[InteractionPlan] = None,
        recovery_hints: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        recovery = dict(recovery_hints or context.recovery_hints or {})
        candidate = self._candidate_for_action(action, context.grounding_candidates, plan=plan)
        refined = action
        notes: list[str] = []

        if candidate is not None:
            refined, notes = self._ground_action(action, candidate, recovery=recovery)

        return {
            "action": refined,
            "candidate": candidate.to_dict() if candidate is not None else None,
            "notes": notes,
            "retry_scope": recovery.get("retry_scope") or "",
            "preserved_skill": refined.skill == action.skill,
            "plan": plan.to_dict() if plan is not None else None,
        }

    def _candidate_for_action(
        self,
        action: SkillAction,
        candidates: List[GroundingCandidate],
        *,
        plan: Optional[InteractionPlan],
    ) -> Optional[GroundingCandidate]:
        if not candidates:
            return None
        for candidate in candidates:
            if candidate.required_skill == action.skill:
                return candidate
        if plan is not None and plan.primary_skill:
            for candidate in candidates:
                if candidate.required_skill == plan.primary_skill:
                    return candidate
        return candidates[0]

    def _ground_action(
        self,
        action: SkillAction,
        candidate: GroundingCandidate,
        *,
        recovery: Dict[str, Any],
    ) -> tuple[SkillAction, list[str]]:
        params = dict(action.params or {})
        notes: list[str] = []
        retry_scope = str(recovery.get("retry_scope") or "")
        local_retry = retry_scope in self.LOCAL_RETRY_SCOPES

        if action.skill in {"hover", "click"}:
            point_key = "hover_point" if action.skill == "hover" else "click_point"
            if local_retry or point_key not in params:
                if candidate.point:
                    params[point_key] = list(candidate.point)
                    notes.append(f"{point_key}_from_candidate_point")
                elif candidate.bbox:
                    params[point_key] = _bbox_center(candidate.bbox)
                    notes.append(f"{point_key}_from_candidate_bbox_center")
            if candidate.bbox and ("target_bbox" not in params or local_retry):
                params["target_bbox"] = list(candidate.bbox)
                notes.append("target_bbox_from_candidate")
            candidate_strategy = str((candidate.evidence or {}).get("strategy") or "")
            needs_recovery_hint = (
                local_retry
                or candidate_strategy == "clear_unexpected_filter_state"
                or str(recovery.get("failure_type") or "") == "wrong_ui_state"
            )
            if needs_recovery_hint:
                strategy = str(recovery.get("strategy") or "")
                if action.skill == "hover":
                    strategy = strategy or "reground_hover_point"
                elif action.skill == "click":
                    strategy = "reground_click_target"
                params["recovery_hint"] = {
                    "failure_type": recovery.get("failure_type"),
                    "strategy": strategy,
                }
                notes.append("recovery_hint_from_recovery_controller")
            params.setdefault("coordinate_space", candidate.coordinate_space)

        elif action.skill == "vision_brush":
            if candidate.bbox and (local_retry or not _has_region(params)):
                params["target_region"] = {
                    "description": candidate.description,
                    "bbox": list(candidate.bbox),
                    "coordinate_space": candidate.coordinate_space,
                }
                notes.append("target_region_from_candidate_bbox")
            params.setdefault("coordinate_space", candidate.coordinate_space)

        elif action.skill == "drag_control":
            if candidate.bbox and ("target_bbox" not in params or local_retry):
                params["target_bbox"] = list(candidate.bbox)
                notes.append("drag_target_bbox_from_candidate")
            drag_params = dict((candidate.evidence or {}).get("drag_params") or {})
            for key, value in drag_params.items():
                if local_retry or key not in params:
                    params[key] = value
                    notes.append(f"drag_{key}_from_candidate")
            params.setdefault("coordinate_space", candidate.coordinate_space)

        return (
            SkillAction(
                skill=action.skill,
                params=params,
                reason=self._refined_reason(action, candidate, recovery=recovery),
                confidence=max(action.confidence, candidate.confidence),
            ),
            notes,
        )

    def _refined_reason(
        self,
        action: SkillAction,
        candidate: GroundingCandidate,
        *,
        recovery: Dict[str, Any],
    ) -> str:
        strategy = str(recovery.get("strategy") or "")
        if action.skill == "hover" and strategy == "reground_hover_point":
            return f"Retry hover after verifier feedback: {candidate.description}"
        if action.skill == "click" and strategy == "reground_click_target":
            return f"Retry click after verifier feedback: {candidate.description}"
        if action.reason:
            return action.reason
        return f"Use grounded candidate: {candidate.description}"


def _bbox_center(bbox: List[float]) -> List[float]:
    return [(float(bbox[0]) + float(bbox[2])) / 2.0, (float(bbox[1]) + float(bbox[3])) / 2.0]


def _has_region(params: Dict[str, Any]) -> bool:
    if params.get("region") is not None:
        return True
    target_region = params.get("target_region")
    return isinstance(target_region, dict) and target_region.get("bbox") is not None


__all__ = ["GroundedActionRefiner"]
