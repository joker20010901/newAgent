"""Candidate construction for candidate-grounded chart interaction."""

from __future__ import annotations

from collections import Counter
from typing import Any, Dict, Iterable, List, Optional

from newAgent.src.interaction.grounding_tools import GroundingTools
from newAgent.src.interaction.models import (
    CandidateBuildResult,
    ChartState,
    GroundingCandidate,
    InteractionPlan,
    TaskIntent,
    VisualScene,
)


VIEWPORT_CSS_PX = "viewport_css_px"


class CandidateBuilder:
    """Build deterministic target candidates without deciding the final target."""

    def __init__(self, grounding_tools: Optional[GroundingTools] = None) -> None:
        self.grounding_tools = grounding_tools or GroundingTools()

    def build(
        self,
        task_intent: TaskIntent | Dict[str, Any],
        chart_state: ChartState | Dict[str, Any],
        *,
        plan: Optional[InteractionPlan | Dict[str, Any]] = None,
        visual_scene: Optional[VisualScene | Dict[str, Any]] = None,
        recovery_hints: Optional[Dict[str, Any]] = None,
        max_candidates: int = 16,
    ) -> CandidateBuildResult:
        tool_candidates = self.grounding_tools.ground(
            task_intent,
            chart_state,
            plan=plan,
            visual_scene=visual_scene,
            recovery_hints=recovery_hints,
            max_candidates=max_candidates,
        )
        generic_candidates = self._generic_candidates(chart_state, plan=plan)
        chart_affordances = self._chart_affordances(chart_state)
        candidates = self._dedupe_by_id_and_geometry(
            [
                self._normalize_candidate(item, chart_affordances=chart_affordances)
                for item in [*tool_candidates, *generic_candidates]
            ]
        )
        if max_candidates > 0:
            candidates = candidates[:max_candidates]
        return CandidateBuildResult(
            candidates=candidates,
            summary=self._summary(candidates),
            evidence={
                "generic_candidate_count": len(generic_candidates),
                "strategy_candidate_count": len(tool_candidates),
                "coordinate_space": VIEWPORT_CSS_PX,
            },
        )

    def _generic_candidates(
        self,
        chart_state: ChartState | Dict[str, Any],
        *,
        plan: Optional[InteractionPlan | Dict[str, Any]] = None,
    ) -> List[GroundingCandidate]:
        state = chart_state.to_dict() if hasattr(chart_state, "to_dict") else dict(chart_state or {})
        plan_payload = plan.to_dict() if hasattr(plan, "to_dict") else dict(plan or {})
        chart_affordances = self._chart_affordances(chart_state)
        preferred_skill = str(plan_payload.get("primary_skill") or "")
        candidates: list[GroundingCandidate] = []
        for index, panel in enumerate(state.get("panels") or []):
            required_skill = "locate_region"
            if preferred_skill == "vision_brush" and chart_affordances.get("supports_brush"):
                required_skill = "vision_brush"
            candidate = self._candidate_from_item(
                panel,
                candidate_id=str(panel.get("id") or f"panel_{index}"),
                target_type="panel",
                required_skill=required_skill,
                source="CandidateBuilder.panel",
                fallback_description=f"panel {index}",
                extra_evidence={"affordances": chart_affordances},
            )
            if candidate:
                candidates.append(candidate)
        for index, mark in enumerate(state.get("marks") or []):
            candidate = self._candidate_from_item(
                mark,
                candidate_id=self._mark_candidate_id(mark, index),
                target_type="element",
                required_skill="hover",
                source="CandidateBuilder.mark",
                fallback_description=f"mark {index}",
                extra_evidence={"affordances": chart_affordances},
            )
            if candidate:
                candidates.append(candidate)
        for index, legend in enumerate(state.get("legends") or []):
            candidate = self._candidate_from_item(
                legend,
                candidate_id=str(legend.get("id") or f"legend_{index}"),
                target_type="legend",
                required_skill="click",
                source="CandidateBuilder.legend",
                fallback_description=f"legend {index}",
                extra_evidence={"affordances": chart_affordances},
            )
            if candidate:
                candidates.append(candidate)
        for index, control in enumerate(state.get("controls") or []):
            candidate = self._candidate_from_item(
                control,
                candidate_id=str(control.get("id") or f"control_{index}"),
                target_type="control",
                required_skill="click",
                source="CandidateBuilder.control",
                fallback_description=f"control {index}",
                extra_evidence={"affordances": chart_affordances},
            )
            if candidate:
                candidates.append(candidate)
        return candidates

    def _candidate_from_item(
        self,
        item: Dict[str, Any],
        *,
        candidate_id: str,
        target_type: str,
        required_skill: str,
        source: str,
        fallback_description: str,
        extra_evidence: Optional[Dict[str, Any]] = None,
    ) -> Optional[GroundingCandidate]:
        bbox = self._bbox(item)
        point = self._point(item) or self._bbox_center(bbox)
        if bbox is None and point is None:
            return None
        description = str(
            item.get("label")
            or item.get("text")
            or item.get("name")
            or item.get("id")
            or fallback_description
        )
        data = dict(item.get("data") or {})
        return GroundingCandidate(
            candidate_id=candidate_id,
            target_type=target_type,
            description=description,
            bbox=bbox,
            point=point,
            coordinate_space=VIEWPORT_CSS_PX,
            required_skill=required_skill,
            confidence=float(item.get("confidence") or 0.5),
            evidence={
                **dict(extra_evidence or {}),
                "source_item": dict(item),
                "semantic_hints": {
                    "label": description,
                    "data": data,
                    "fill": item.get("fill") or item.get("color"),
                    "type": item.get("type"),
                },
            },
            source=source,
        )

    def _mark_candidate_id(self, mark: Dict[str, Any], index: int) -> str:
        explicit = mark.get("candidate_id") or mark.get("id")
        if explicit and not str(explicit).isdigit():
            return str(explicit)
        if index < 26:
            return f"candidate_{chr(ord('a') + index)}"
        return f"candidate_{index}"

    def _normalize_candidate(
        self,
        candidate: GroundingCandidate,
        *,
        chart_affordances: Optional[Dict[str, Any]] = None,
    ) -> GroundingCandidate:
        evidence = dict(candidate.evidence or {})
        if chart_affordances and not isinstance(evidence.get("affordances"), dict):
            evidence["affordances"] = dict(chart_affordances)
        return GroundingCandidate(
            candidate_id=str(candidate.candidate_id),
            target_type=str(candidate.target_type),
            description=str(candidate.description or ""),
            bbox=self._bbox({"bbox": candidate.bbox}),
            point=self._point({"center": candidate.point}),
            coordinate_space=VIEWPORT_CSS_PX,
            required_skill=str(candidate.required_skill or ""),
            confidence=float(candidate.confidence or 0.0),
            evidence=evidence,
            source=str(candidate.source or ""),
        )

    def _dedupe_by_id_and_geometry(self, candidates: Iterable[GroundingCandidate]) -> List[GroundingCandidate]:
        seen_ids: set[str] = set()
        seen_geometry: set[tuple[Any, ...]] = set()
        result: list[GroundingCandidate] = []
        for candidate in candidates:
            geometry = (
                candidate.target_type,
                tuple(round(float(value), 2) for value in (candidate.bbox or [])),
                tuple(round(float(value), 2) for value in (candidate.point or [])),
            )
            if candidate.candidate_id in seen_ids or geometry in seen_geometry:
                continue
            seen_ids.add(candidate.candidate_id)
            seen_geometry.add(geometry)
            result.append(candidate)
        return result

    def _summary(self, candidates: List[GroundingCandidate]) -> Dict[str, Any]:
        by_type = Counter(candidate.target_type for candidate in candidates)
        by_skill = Counter(candidate.required_skill for candidate in candidates)
        return {
            "total": len(candidates),
            "by_type": dict(by_type),
            "by_required_skill": dict(by_skill),
            "coordinate_space": VIEWPORT_CSS_PX,
        }

    def _bbox(self, item: Dict[str, Any]) -> Optional[List[float]]:
        bbox = item.get("bbox")
        if isinstance(bbox, (list, tuple)) and len(bbox) == 4:
            try:
                return [float(value) for value in bbox]
            except (TypeError, ValueError):
                return None
        return None

    def _point(self, item: Dict[str, Any]) -> Optional[List[float]]:
        point = item.get("center") or item.get("point")
        if isinstance(point, (list, tuple)) and len(point) == 2:
            try:
                return [float(point[0]), float(point[1])]
            except (TypeError, ValueError):
                return None
        return None

    def _bbox_center(self, bbox: Optional[List[float]]) -> Optional[List[float]]:
        if bbox is None:
            return None
        return [(bbox[0] + bbox[2]) / 2.0, (bbox[1] + bbox[3]) / 2.0]

    def _chart_affordances(self, chart_state: ChartState | Dict[str, Any]) -> Dict[str, Any]:
        state = chart_state.to_dict() if hasattr(chart_state, "to_dict") else dict(chart_state or {})
        metadata = dict(state.get("metadata") or {})
        affordances = metadata.get("affordances")
        if not isinstance(affordances, dict):
            probe_summary = dict(metadata.get("probe_summary") or {})
            affordances = probe_summary.get("affordances")
        return dict(affordances or {})


def build_candidates(
    task_intent: TaskIntent | Dict[str, Any],
    chart_state: ChartState | Dict[str, Any],
    **kwargs: Any,
) -> CandidateBuildResult:
    return CandidateBuilder().build(task_intent, chart_state, **kwargs)


__all__ = ["CandidateBuilder", "VIEWPORT_CSS_PX", "build_candidates"]
