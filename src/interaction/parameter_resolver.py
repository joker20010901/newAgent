"""Resolve selected target candidates into executable action parameters."""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from newAgent.src.interaction.candidate_builder import VIEWPORT_CSS_PX
from newAgent.src.interaction.models import GroundingCandidate, ParameterResolution, TargetSelection
from newAgent.src.policy import PolicyActionResolver
from newAgent.src.rl.schema import SkillAction


class ParameterResolver:
    """Convert candidate ids into deterministic browser action parameters."""

    def __init__(self, action_resolver: Optional[PolicyActionResolver] = None) -> None:
        self.action_resolver = action_resolver or PolicyActionResolver()

    def resolve(
        self,
        *,
        action: SkillAction,
        target_selection: TargetSelection,
        candidates: Iterable[GroundingCandidate],
        browser: Optional[Any] = None,
        recovery_hints: Optional[Dict[str, Any]] = None,
    ) -> ParameterResolution:
        candidate = self._selected_candidate(target_selection, candidates)
        grounded_action, notes = self._ground_action(
            action,
            candidate,
            target_selection=target_selection,
            recovery_hints=dict(recovery_hints or {}),
        )
        action_resolution = self.action_resolver.resolve(grounded_action, browser=browser)
        return ParameterResolution(
            grounded_action=grounded_action,
            action_resolution=action_resolution,
            target_selection=target_selection,
            notes=notes,
            metadata={
                "selected_candidate_id": target_selection.selected_candidate_id,
                "candidate_found": candidate is not None,
                "resolver": "ParameterResolver",
            },
        )

    def _selected_candidate(
        self,
        target_selection: TargetSelection,
        candidates: Iterable[GroundingCandidate],
    ) -> Optional[GroundingCandidate]:
        candidate_id = target_selection.selected_candidate_id
        for candidate in candidates:
            if candidate.candidate_id == candidate_id:
                return self._normalize_candidate(candidate)
        selected = dict(target_selection.selected_candidate or {})
        if selected:
            return self._normalize_candidate(
                GroundingCandidate(
                    candidate_id=str(selected.get("candidate_id") or candidate_id),
                    target_type=str(selected.get("target_type") or selected.get("type") or ""),
                    description=str(selected.get("description") or ""),
                    bbox=self._bbox(selected.get("bbox")),
                    point=self._point(selected.get("point")),
                    coordinate_space=str(selected.get("coordinate_space") or VIEWPORT_CSS_PX),
                    required_skill=str(selected.get("required_skill") or ""),
                    confidence=float(selected.get("confidence") or 0.0),
                    evidence=dict(selected.get("evidence") or {}),
                    source=str(selected.get("source") or "target_selection"),
                )
            )
        return None

    def _ground_action(
        self,
        action: SkillAction,
        candidate: Optional[GroundingCandidate],
        *,
        target_selection: TargetSelection,
        recovery_hints: Dict[str, Any],
    ) -> tuple[SkillAction, List[str]]:
        if candidate is None:
            params = dict(action.params or {})
            selection_source = str((target_selection.metadata or {}).get("selection_source") or "")
            if selection_source:
                params["target_selection_failure"] = selection_source
            if target_selection.reason:
                params["target_selection_failure_reason"] = target_selection.reason
            return (
                SkillAction(
                    skill=action.skill,
                    params=params,
                    reason=action.reason or target_selection.reason or "No selected candidate to resolve.",
                    confidence=float(action.confidence or 0.0),
                ),
                ["no_selected_candidate_to_resolve"],
            )
        params = dict(action.params or {})
        notes: list[str] = []
        params["selected_candidate_id"] = candidate.candidate_id
        params["coordinate_space"] = VIEWPORT_CSS_PX

        if action.skill in {"hover", "click"}:
            point_key = "hover_point" if action.skill == "hover" else "click_point"
            if point_key not in params:
                if candidate.point:
                    params[point_key] = list(candidate.point)
                    notes.append(f"{point_key}_from_selected_candidate_point")
                elif candidate.bbox:
                    params[point_key] = self._bbox_center(candidate.bbox)
                    notes.append(f"{point_key}_from_selected_candidate_bbox")
            if candidate.bbox and "target_bbox" not in params:
                params["target_bbox"] = list(candidate.bbox)
                notes.append("target_bbox_from_selected_candidate")

        elif action.skill == "vision_brush":
            if candidate.bbox and "target_region" not in params:
                params["target_region"] = {
                    "description": candidate.description,
                    "bbox": list(candidate.bbox),
                    "coordinate_space": VIEWPORT_CSS_PX,
                }
                notes.append("target_region_from_selected_candidate")

        elif action.skill == "drag_control":
            if candidate.bbox and "target_bbox" not in params:
                params["target_bbox"] = list(candidate.bbox)
                notes.append("drag_target_bbox_from_selected_candidate")
            drag_params = dict((candidate.evidence or {}).get("drag_params") or {})
            for key, value in drag_params.items():
                params.setdefault(key, value)
                notes.append(f"drag_{key}_from_selected_candidate")

        if recovery_hints:
            params.setdefault(
                "recovery_hint",
                {
                    "failure_type": recovery_hints.get("failure_type"),
                    "strategy": recovery_hints.get("strategy"),
                    "retry_scope": recovery_hints.get("retry_scope"),
                },
            )
        return (
            SkillAction(
                skill=action.skill,
                params=params,
                reason=action.reason or f"Use selected candidate: {candidate.description}",
                confidence=max(float(action.confidence or 0.0), float(candidate.confidence or 0.0)),
            ),
            notes,
        )

    def _normalize_candidate(self, candidate: GroundingCandidate) -> GroundingCandidate:
        return GroundingCandidate(
            candidate_id=candidate.candidate_id,
            target_type=candidate.target_type,
            description=candidate.description,
            bbox=self._bbox(candidate.bbox),
            point=self._point(candidate.point),
            coordinate_space=VIEWPORT_CSS_PX,
            required_skill=candidate.required_skill,
            confidence=candidate.confidence,
            evidence=dict(candidate.evidence or {}),
            source=candidate.source,
        )

    def _bbox(self, value: Any) -> Optional[List[float]]:
        if isinstance(value, (list, tuple)) and len(value) == 4:
            try:
                return [float(item) for item in value]
            except (TypeError, ValueError):
                return None
        return None

    def _point(self, value: Any) -> Optional[List[float]]:
        if isinstance(value, (list, tuple)) and len(value) == 2:
            try:
                return [float(value[0]), float(value[1])]
            except (TypeError, ValueError):
                return None
        return None

    def _bbox_center(self, bbox: List[float]) -> List[float]:
        return [(bbox[0] + bbox[2]) / 2.0, (bbox[1] + bbox[3]) / 2.0]


__all__ = ["ParameterResolver"]
