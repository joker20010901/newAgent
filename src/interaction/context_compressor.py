"""Compact rollout history before it enters policy prompts."""

from __future__ import annotations

from typing import Any, Dict, Iterable, List


def compact_history_step(step: Dict[str, Any]) -> Dict[str, Any]:
    """Keep only policy-relevant retry signals from one prior step."""
    payload = dict(step or {})
    action = dict(payload.get("action") or {})
    verification = dict(payload.get("verification") or {})
    recovery = dict(payload.get("recovery") or {})
    details = dict(verification.get("details") or {})
    result = dict(payload.get("execution_result") or payload.get("result") or {})
    return {
        "step_index": payload.get("step_index"),
        "skill": action.get("skill") or action.get("action", {}).get("skill"),
        "status": verification.get("status", "unknown"),
        "score": verification.get("score", 0.0),
        "reward": payload.get("reward", 0.0),
        "failure_type": recovery.get("failure_type") or payload.get("failure_type") or "",
        "retry_scope": recovery.get("retry_scope") or "",
        "strategy": recovery.get("strategy") or "",
        "subgoal": payload.get("subgoal") or recovery.get("subgoal") or "",
        "completed_subgoals": list(payload.get("completed_subgoals") or recovery.get("completed_subgoals") or []),
        "target_summary": _target_summary(action, recovery),
        "key_signal": _key_signal(details, result),
    }


def compact_policy_history(history: Iterable[Dict[str, Any]], *, limit: int = 6) -> List[Dict[str, Any]]:
    """Return the recent compact policy memory used by InteractionPolicyAgent."""
    rows = [compact_history_step(dict(item or {})) for item in history or []]
    return rows[-max(0, int(limit)) :]


def _key_signal(details: Dict[str, Any], result: Dict[str, Any]) -> Dict[str, Any]:
    keys = [
        "success_type",
        "execution_success",
        "state_changed",
        "tooltip_visible",
        "tooltip_text_match",
        "click_hit",
        "ui_state_changed",
        "control_state_match",
        "overlap_iou",
        "iou",
        "selected_count_match",
        "view_changed",
        "view_state_match",
        "target_visible_after",
        "action_validity",
    ]
    signal = {key: details[key] for key in keys if key in details}
    if result.get("error"):
        signal["result_error"] = result.get("error")
    return signal


def _target_summary(action: Dict[str, Any], recovery: Dict[str, Any]) -> Dict[str, Any]:
    params = dict(action.get("params") or {})
    target_region = params.get("target_region")
    if isinstance(target_region, dict):
        bbox = target_region.get("bbox")
        description = target_region.get("description")
    else:
        bbox = params.get("target_bbox") or params.get("bbox")
        description = params.get("target") or params.get("description")
    return {
        "bbox": bbox,
        "description": description or "",
        "preserve_skill": bool(recovery.get("preserve_skill")),
        "preserve_target": bool(recovery.get("preserve_target")),
    }


__all__ = ["compact_history_step", "compact_policy_history"]
