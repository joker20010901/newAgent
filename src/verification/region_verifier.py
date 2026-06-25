"""Region-level policy verification."""

from __future__ import annotations

from typing import Any, Dict

from newAgent.src.rl.schema import SkillAction, TaskSpec, VerificationResult
from newAgent.src.verification.base import as_bbox, action_bbox, bbox_iou, executed_bbox_from_result, target_bbox_from_ground_truth


class RegionVerifier:
    """Verify region-centric actions such as chart brushing."""

    def verify_region_iou(
        self,
        *,
        task_spec: TaskSpec,
        action: SkillAction,
        result: Dict[str, Any],
        details: Dict[str, Any],
    ) -> VerificationResult:
        target_bbox = target_bbox_from_ground_truth(task_spec.ground_truth)
        requested_bbox = action_bbox(action.params)
        executed_bbox = executed_bbox_from_result(result)
        state_diff = dict(details.get("state_diff") or {})
        explicit_next = bool((state_diff.get("metadata") or {}).get("explicit_next_observation"))
        brush_extent_after = as_bbox(state_diff.get("brush_extent_after"))
        if explicit_next and brush_extent_after:
            predicted_bbox = brush_extent_after
            bbox_source = "state_diff.brush_extent_after"
        else:
            predicted_bbox = executed_bbox or requested_bbox
            bbox_source = "execution_result" if executed_bbox else "action_params"
        iou = bbox_iou(predicted_bbox, target_bbox) if predicted_bbox and target_bbox else 0.0
        threshold = float(task_spec.ground_truth.get("iou_threshold", 0.5) or 0.5)
        expected_selected_count = self._expected_selected_count(task_spec.ground_truth)
        actual_selected_count = self._actual_selected_count(result, state_diff)
        species_check = self._species_selection_check(task_spec.ground_truth, result, state_diff)
        selection_changed = bool(state_diff.get("selected_count_changed"))
        selection_known = state_diff.get("selected_count_before") is not None and state_diff.get("selected_count_after") is not None
        result_state_signal_available = actual_selected_count is not None or bool(species_check.get("selected_species_counts"))
        region_state_signal_available = brush_extent_after is not None or selection_known or result_state_signal_available
        region_state_signal_missing = explicit_next and not region_state_signal_available
        state_change_supported = (
            not explicit_next
            or (
                not region_state_signal_missing
                and (not selection_known or selection_changed)
            )
        )
        selected_count_match = True
        if expected_selected_count is not None:
            selected_count_match = actual_selected_count == expected_selected_count
        species_selection_match = species_check.get("match")
        species_supported = True if species_selection_match is None else bool(species_selection_match)
        success = iou >= threshold and state_change_supported and selected_count_match and species_supported
        merged_details = {
            **details,
            "target_bbox": target_bbox,
            "predicted_bbox": predicted_bbox,
            "requested_bbox": requested_bbox,
            "executed_bbox": executed_bbox,
            "brush_extent_after": brush_extent_after,
            "bbox_source": bbox_source if predicted_bbox else None,
            "iou": iou,
            "iou_threshold": threshold,
            "state_diff_selection_changed": selection_changed,
            "state_diff_state_change_supported": state_change_supported,
            "result_state_signal_available": result_state_signal_available,
            "region_state_signal_available": region_state_signal_available,
            "region_state_signal_missing": region_state_signal_missing,
            "expected_selected_count": expected_selected_count,
            "actual_selected_count": actual_selected_count,
            "selected_count_match": selected_count_match,
            "species_selection_check": species_check,
            "region_iou_success": success,
        }
        if success:
            score = min(1.0, max(0.0, iou))
            return VerificationResult(status="success", score=score, details=merged_details)
        return VerificationResult(status="fail", score=max(0.0, min(0.49, iou)), details=merged_details)

    def _expected_selected_count(self, ground_truth: Dict[str, Any]) -> int | None:
        for key in ("selected_count", "expected_selected_count", "selection_count"):
            value = ground_truth.get(key)
            if value is None:
                continue
            try:
                return int(value)
            except (TypeError, ValueError):
                return None
        return None

    def _actual_selected_count(self, result: Dict[str, Any], state_diff: Dict[str, Any]) -> int | None:
        result_payload = result.get("result") or {}
        for value in (
            result_payload.get("selected_count"),
            result_payload.get("selection_count"),
            state_diff.get("selected_count_after"),
        ):
            if value is None:
                continue
            try:
                return int(value)
            except (TypeError, ValueError):
                return None
        return None

    def _species_selection_check(
        self,
        ground_truth: Dict[str, Any],
        result: Dict[str, Any],
        state_diff: Dict[str, Any],
    ) -> Dict[str, Any]:
        expected_species = str(
            ground_truth.get("species")
            or ground_truth.get("target_species")
            or ground_truth.get("expected_species")
            or ""
        ).strip()
        if not expected_species:
            return {"enabled": False, "match": None}
        counts = self._selected_species_counts(result, state_diff)
        if not counts:
            return {
                "enabled": True,
                "match": False,
                "failure": "selected_species_counts_missing",
                "expected_species": expected_species,
            }
        normalized = {str(key).strip().lower(): int(value) for key, value in counts.items()}
        expected_key = expected_species.lower()
        target_count = int(normalized.get(expected_key, 0))
        total = sum(max(0, int(value)) for value in normalized.values())
        purity = (target_count / total) if total else 0.0
        threshold = self._species_purity_threshold(ground_truth)
        return {
            "enabled": True,
            "match": target_count > 0 and purity >= threshold,
            "expected_species": expected_species,
            "selected_species_counts": counts,
            "target_count": target_count,
            "total_selected": total,
            "purity": purity,
            "purity_threshold": threshold,
        }

    def _selected_species_counts(self, result: Dict[str, Any], state_diff: Dict[str, Any]) -> Dict[str, int]:
        result_payload = dict(result.get("result") or {})
        sources = (
            result_payload.get("selected_species_counts"),
            result_payload.get("species_counts"),
            state_diff.get("selected_species_counts_after"),
            state_diff.get("species_counts_after"),
        )
        for source in sources:
            if not isinstance(source, dict):
                continue
            counts: dict[str, int] = {}
            for key, value in source.items():
                try:
                    counts[str(key)] = int(value)
                except (TypeError, ValueError):
                    continue
            if counts:
                return counts
        return {}

    def _species_purity_threshold(self, ground_truth: Dict[str, Any]) -> float:
        for key in ("species_purity_threshold", "purity_threshold", "target_species_purity"):
            value = ground_truth.get(key)
            if value is None:
                continue
            try:
                return max(0.0, min(1.0, float(value)))
            except (TypeError, ValueError):
                continue
        return 0.5


__all__ = ["RegionVerifier"]
