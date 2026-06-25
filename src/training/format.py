from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional


def _compact_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _state_from_transition(record: Dict[str, Any]) -> Dict[str, Any]:
    return dict(record.get("state") or record.get("observation") or {})


def _resolve_image_path(image_path: str, base_dir: Optional[Path]) -> str:
    if not image_path:
        return ""
    if image_path.startswith("http://") or image_path.startswith("https://"):
        return image_path
    path = Path(image_path)
    if path.is_absolute() or base_dir is None:
        return str(path)
    return str((base_dir / path).resolve())


def _build_state_text(state: Dict[str, Any]) -> str:
    viewport = state.get("viewport") or {}
    probe_summary = (state.get("probe_data") or {}).get("summary") or {}
    lines = [
        f"task={state.get('task', '')}",
        f"dom_hint={state.get('dom_hint', '')}",
        f"analysis_decision={state.get('analysis_decision', '')}",
        f"analysis_type={state.get('analysis_type', '')}",
        f"history_len={state.get('history_len', 0)}",
        f"viewport={_compact_json(viewport)}",
        f"probe_summary={_compact_json(probe_summary)}",
    ]
    return "\n".join(lines)


def build_prompt_text(task: str, state_text: str, history: List[Dict[str, Any]]) -> str:
    history_text = _compact_json(history[-3:]) if history else "[]"
    return (
        "You are an interactive chart agent. Given the screenshot and current state, output the next action.\n\n"
        f"Task:\n{task}\n\n"
        f"State:\n{state_text}\n\n"
        f"Recent history:\n{history_text}\n\n"
        "Output exactly one JSON object with this schema:\n"
        '{"skill":"<allowed skill>","params":{...},"reason":"brief execution reason","confidence":0.0}'
    )


def normalize_action_for_policy(action: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize legacy tool-call rows into the runtime SkillAction protocol."""
    return {
        "skill": action.get("skill") or action.get("tool") or "",
        "params": action.get("params") or action.get("args") or {},
        "reason": action.get("reason") or action.get("description") or "",
        "confidence": float(action.get("confidence", 0.0) or 0.0),
    }


def transition_to_sft_record(
    record: Dict[str, Any],
    *,
    history: List[Dict[str, Any]],
    base_dir: Optional[Path] = None,
    require_image: bool = True,
) -> Optional[Dict[str, Any]]:
    if record.get("record_type") not in {None, "transition"}:
        return None

    action = record.get("action") or {}
    if not action:
        return None

    state = _state_from_transition(record)
    task = state.get("task") or record.get("task") or record.get("task_id") or ""
    image = _resolve_image_path(str(state.get("screenshot_path") or ""), base_dir)
    if require_image and not image:
        return None

    target_action = normalize_action_for_policy(action)
    if not target_action["skill"]:
        return None

    state_text = _build_state_text(state)
    result = record.get("result") or {}

    return {
        "id": f"{record.get('episode_id', 'ep')}:{record.get('step_index', 0)}",
        "episode_id": record.get("episode_id"),
        "task_id": record.get("task_id"),
        "step_index": int(record.get("step_index") or 0),
        "task": task,
        "image": image,
        "state_text": state_text,
        "history": list(history[-3:]),
        "prompt_text": build_prompt_text(task, state_text, history),
        "target_action": target_action,
        "target_text": _compact_json(target_action),
        "success": bool(result.get("success", True)),
        "done": bool(record.get("done", False)),
        "reward": float(record.get("reward") or 0.0),
    }


def summarize_step_for_history(record: Dict[str, Any]) -> Dict[str, Any]:
    action = record.get("action") or {}
    result = record.get("result") or {}
    normalized_action = normalize_action_for_policy(action)
    return {
        "step_index": int(record.get("step_index") or 0),
        "skill": normalized_action["skill"],
        "params": normalized_action["params"],
        "success": bool(result.get("success", False)),
        "error": result.get("error"),
    }
